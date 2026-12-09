"""One loopback-only UiAutomator2 session against the built-in Settings app."""
import base64
import binascii
import json
import os
import re
import signal
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from android_acceleration import main
from android_boot import SERIAL, boot_settings, hierarchy_metadata, png_metadata, run, wait_group_exit
from android_runtime import SetupFailure

APPIUM = "4.0.2"
DRIVER = "10.6.0"
SETTINGS = "com.android.settings"
URL = "http://127.0.0.1:4723"
ELEMENT = "element-6066-11e4-a52e-4f735466cecf"
HTTP = build_opener(ProxyHandler({}))


def diagnostic(text):
    """Report known failure classes without command arguments, paths or payloads."""
    markers = {
        "unsupported engine": "unsupported Node or npm engine",
        "ebadengine": "unsupported Node or npm engine",
        "eaddrinuse": "loopback port already in use",
        "device offline": "ADB device offline",
        "unauthorized": "ADB device unauthorized",
        "install_failed": "UiAutomator2 helper installation failed",
        "instrumentation process cannot be initialized": "UiAutomator2 instrumentation failed to initialize",
        "permission denied": "permission denied",
        "etimedout": "operation timed out",
        "econnrefused": "connection refused",
        "enotfound": "hostname lookup failed",
        "could not find a driver": "UiAutomator2 was not found",
        "not found": "required resource not found",
        "unable to launch": "activity launch failed",
        "cannot start the": "activity or instrumentation could not start",
    }
    value = text.lower()
    return ", ".join(dict.fromkeys(reason for marker, reason in markers.items() if marker in value))


def webdriver(method, endpoint, label, payload=None, seconds=20):
    request = Request(URL + endpoint, method=method,
                      headers={"Content-Type": "application/json"},
                      data=json.dumps(payload).encode() if payload is not None else None)
    try:
        with HTTP.open(request, timeout=seconds) as response:
            reply = json.load(response)
    except HTTPError as error:
        with error:
            reason = diagnostic(error.read(65536).decode(errors="replace"))
        suffix = f" ({reason})" if reason else ""
        raise SetupFailure(f"Appium {label} returned HTTP {error.code}{suffix}") from None
    except (TimeoutError, URLError) as error:
        raise SetupFailure(f"Appium {label} transport failed ({type(error).__name__})") from None
    except (ValueError, UnicodeError):
        raise SetupFailure(f"Appium {label} did not return valid JSON") from None
    if not isinstance(reply, dict) or "value" not in reply:
        raise SetupFailure(f"Appium {label} returned an invalid W3C response")
    return reply["value"]


def install_tool(report, environment, label, *command, expected=None, seconds=150):
    result = run(environment, *command, seconds=seconds)
    output = result.stdout.decode(errors="replace")
    if result.returncode:
        reason = diagnostic(output + result.stderr.decode(errors="replace")) or "no recognized diagnostic"
        raise SetupFailure(f"{label} exited {result.returncode} ({reason})")
    if expected and not re.search(expected, output):
        raise SetupFailure(f"{label} did not confirm the requested pinned version")
    report.append(f"- {label}: PASS")
    return output


def wait_ready(server):
    for _ in range(25):
        if server.poll() is not None:
            raise SetupFailure(f"Appium server exited during readiness check (exit {server.returncode})")
        try:
            status = webdriver("GET", "/status", "readiness", seconds=2)
            if isinstance(status, dict) and status.get("ready") is True:
                return
        except SetupFailure:
            pass
        time.sleep(1)
    raise SetupFailure("Appium /status did not report readiness")


def save_source(report, scratch, session_path, name, matches=lambda _state: True):
    for attempt in range(5):
        source = webdriver("GET", session_path + "/source", "get page source")
        if not isinstance(source, str):
            raise SetupFailure("Appium page source was not XML text")
        path = scratch / f"appium-{name}.xml"
        path.write_text(source, encoding="utf-8")
        try:
            nodes, settings, state = hierarchy_metadata(path)
        except SetupFailure:
            if attempt == 4:
                raise
        else:
            if matches(state):
                report.append(f"- Appium {name} page source: PASS ({nodes} nodes, {settings} Settings nodes)")
                return state
        if attempt < 4:
            time.sleep(0.5)
    raise SetupFailure(f"Appium {name} page source did not contain the expected distinct Settings state")


def mobile(session_path, command, *args):
    return webdriver("POST", session_path + "/execute/sync", command,
                     {"script": f"mobile: {command}", "args": list(args)})


def wait_activity(session_path, matches, label):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        activity = mobile(session_path, "getCurrentActivity")
        if isinstance(activity, str) and matches(activity):
            return
        time.sleep(0.5)
    raise SetupFailure(f"Appium did not confirm the {label} activity")



def settings_flow(report, scratch, session_path):
    if mobile(session_path, "queryAppState", {"appId": SETTINGS}) != 4:
        raise SetupFailure("Appium did not confirm that Settings is in the foreground")
    home_activity = mobile(session_path, "getCurrentActivity")
    if not isinstance(home_activity, str) or not home_activity:
        raise SetupFailure("Appium did not identify the foreground Settings activity")
    report.append("- Settings foreground confirmed by Appium: PASS")
    home = save_source(report, scratch, session_path, "home")

    # The disposable session is configured for en-US. Prefer the preference title ID.
    display_selector = 'new UiSelector().text("Display")'
    title_selector = 'new UiSelector().resourceId("android:id/title").text("Display")'
    try:
        element = webdriver("POST", session_path + "/element", "find visible Display preference",
                            {"using": "-android uiautomator", "value": title_selector})
    except SetupFailure:
        scroll = ('new UiScrollable(new UiSelector().scrollable(true)).setMaxSearchSwipes(8)'
                  f'.scrollIntoView({display_selector})')
        element = webdriver("POST", session_path + "/element", "find Display preference after scrolling",
                            {"using": "-android uiautomator", "value": scroll}, seconds=35)
    if not isinstance(element, dict) or not isinstance(element.get(ELEMENT), str):
        raise SetupFailure("UiAutomator2 did not return a W3C element for Display")
    report.append("- Appium element discovery (Display preference via Android UI Automator): PASS")
    webdriver("POST", session_path + f"/element/{element[ELEMENT]}/click", "click Display", {})
    def display_marker(state):
        return state != home and any(
            text.casefold() in {"brightness level", "adaptive brightness"}
            or resource_id.rsplit("/", 1)[-1] in {"brightness_level", "adaptive_brightness"}
            for _, resource_id, text, _ in state
        )

    display = save_source(report, scratch, session_path, "display", display_marker)
    if mobile(session_path, "queryAppState", {"appId": SETTINGS}) != 4:
        raise SetupFailure("Settings did not remain in the foreground on the Display screen")
    report.append("- Appium Settings → Display navigation: PASS (foreground Settings and Display marker verified)")

    display_digest = save_screenshot(report, scratch, session_path, "display")

    webdriver("POST", session_path + "/back", "navigate back", {})
    wait_activity(session_path, lambda activity: activity == home_activity, "Settings home after Back")
    save_source(report, scratch, session_path, "returned-home", lambda state: state != display)
    returned_digest = save_screenshot(report, scratch, session_path, "returned-home")
    if returned_digest == display_digest:
        raise SetupFailure("Appium screenshots were identical after navigating back")
    report.append("- Appium Display → Settings home: PASS (activity, distinct XML and PNG verified)")


def save_screenshot(report, scratch, session_path, name):
    screenshot = webdriver("GET", session_path + "/screenshot", "capture screenshot")
    try:
        png = base64.b64decode(screenshot, validate=True)
    except (TypeError, ValueError, binascii.Error):
        raise SetupFailure("Appium screenshot was not valid base64") from None
    path = scratch / f"appium-{name}.png"
    path.write_bytes(png)
    width, height, digest = png_metadata(path)
    report.append(f"- Appium {name} screenshot PNG: PASS ({width}×{height}, SHA-256 {digest})")

    return digest


def run_appium(report, environment, scratch, *, package=SETTINGS,
               activity=".homepage.SettingsHomepageActivity", flow=settings_flow):
    environment = environment | {"APPIUM_HOME": str(scratch / "appium-home"),
                                 "npm_config_cache": str(scratch / "npm-cache"),
                                 "XDG_CACHE_HOME": str(scratch / "cache")}
    appium_prefix = scratch / "appium-install"
    node = run(environment, "node", "--version")
    npm = run(environment, "npm", "--version")
    if node.returncode or npm.returncode:
        raise SetupFailure("Node or npm executable unavailable")
    node_version, npm_version = (result.stdout.decode(errors="replace").strip() for result in (node, npm))
    if re.fullmatch(r"v\d+\.\d+\.\d+", node_version) and re.fullmatch(r"\d+\.\d+\.\d+", npm_version):
        report.append(f"- Node {node_version}, npm {npm_version}")
    install_tool(report, environment, f"Install Appium Server {APPIUM}", "npm", "install", "--prefix",
                 str(appium_prefix), "--no-audit", "--no-fund", f"appium@{APPIUM}", seconds=180)
    appium = str(appium_prefix / "node_modules/.bin/appium")
    install_tool(report, environment, f"Appium Server version {APPIUM}", appium, "--version",
                 expected=rf"(?m)^{re.escape(APPIUM)}\s*$", seconds=30)
    install_tool(report, environment, f"Install UiAutomator2 Driver {DRIVER}", appium, "driver",
                 "install", f"uiautomator2@{DRIVER}", seconds=180)
    install_tool(report, environment, f"UiAutomator2 Driver version {DRIVER}", appium, "driver", "list",
                 "--installed", expected=rf"uiautomator2@{re.escape(DRIVER)}\b", seconds=30)
    install_tool(report, environment, "UiAutomator2 driver diagnostics", appium, "driver", "doctor",
                 "uiautomator2", seconds=45)

    log = scratch / "appium-server.log"
    with log.open("wb") as stream:
        server = subprocess.Popen([appium, "--address", "127.0.0.1", "--port", "4723"],
                                  env=environment, stdout=stream, stderr=subprocess.STDOUT,
                                  start_new_session=True)
        session_path = None
        complete = False
        cleanup_failed = False
        try:
            wait_ready(server)
            report.append("- Appium Server loopback /status readiness: PASS")
            value = webdriver("POST", "/session", "create W3C session", {"capabilities": {"alwaysMatch": {
                "platformName": "Android", "appium:automationName": "UiAutomator2",
                "appium:udid": SERIAL, "appium:appPackage": package,
                "appium:appActivity": activity,
                "appium:noReset": True, "appium:forceAppLaunch": True,
                "appium:language": "en", "appium:locale": "US",
                "appium:newCommandTimeout": 60, "appium:adbExecTimeout": 30000,
                "appium:uiautomator2ServerLaunchTimeout": 45000,
                "appium:uiautomator2ServerInstallTimeout": 45000,
            }}}, seconds=120)
            session = value.get("sessionId") if isinstance(value, dict) else None
            if not isinstance(session, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", session):
                raise SetupFailure("Appium did not return a valid W3C session ID")
            session_path = f"/session/{session}"
            report.append("- W3C UiAutomator2 session creation: PASS (session ID present)")
            flow(report, scratch, session_path)
            complete = True
        finally:
            try:
                if session_path:
                    webdriver("DELETE", session_path, "delete session", seconds=25)
                    report.append("- W3C Appium session deletion: PASS")
            except SetupFailure as error:
                cleanup_failed = True
                report.append(f"- Appium session deletion: FAIL ({error})")
            finally:
                forced = False
                if server.poll() is None:
                    try:
                        os.killpg(server.pid, signal.SIGTERM)
                        server.wait(timeout=15)
                    except ProcessLookupError:
                        server.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        try:
                            os.killpg(server.pid, signal.SIGKILL)
                            forced = True
                        except ProcessLookupError:
                            pass
                        server.wait(timeout=5)
                remaining = wait_group_exit(server.pid)
                if remaining:
                    try:
                        os.killpg(server.pid, signal.SIGKILL)
                        forced = True
                    except ProcessLookupError:
                        pass
                    remaining = wait_group_exit(server.pid)
                graceful = not forced and remaining == 0 and server.poll() is not None
                cleanup_failed |= not graceful
                report.append(f"- Appium server cleanup: graceful={'PASS' if graceful else 'FAIL'}, "
                              f"forced termination={forced}, live process-group members={remaining}")
                if not complete or cleanup_failed:
                    reason = diagnostic(log.read_text(encoding="utf-8", errors="replace"))
                    if reason:
                        report.append(f"- Sanitized Appium server diagnostics: {reason}")
        if cleanup_failed:
            raise SetupFailure("Appium session or server cleanup did not complete cleanly")


def appium_on_android(report, sdk, sdkmanager, emulator, library_path):
    boot_settings(report, sdk, sdkmanager, emulator, library_path, after_boot=run_appium)


if __name__ == "__main__":
    raise SystemExit(main(appium_on_android))
