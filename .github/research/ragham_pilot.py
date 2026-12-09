"""One authorized first-launch observation. Raw app output stays in runner scratch."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
import xml.etree.ElementTree as ET

from android_acceleration import main
from android_appium import run_appium, save_screenshot, webdriver
from android_boot import SERIAL, boot_settings, hierarchy_metadata
from android_runtime import SetupFailure

PACKAGE = "net.ragham.booking"
VERSION = "4.29.1"
SIZE = 35310291
DIGEST = "cdfb41e67939f7bb1a00a434c544ab191d74d29a6d4aa049f726d2e3f08c656e"
LABELS = {
    "sign in", "log in", "verify", "phone number", "continue", "next", "skip",
    "ثبت نام", "ثبت‌نام", "ورود", "تأیید", "تایید", "شماره موبایل",
    "شماره تلفن", "ادامه", "بعدی", "رد کردن", "خوش آمدید",
}


class HTTPSRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        if urlsplit(new_url).scheme != "https":
            raise SetupFailure("The APK download redirected away from HTTPS")
        return super().redirect_request(request, response, code, message, headers, new_url)


def download_apk(url, path):
    if urlsplit(url).scheme != "https":
        raise SetupFailure("An approved HTTPS download secret is required")
    digest = hashlib.sha256()
    opener = build_opener(HTTPSRedirectHandler())
    with opener.open(url, timeout=45) as response, path.open("wb") as output:
        count = 0
        while chunk := response.read(256 * 1024):
            count += len(chunk)
            if count > SIZE:
                raise SetupFailure("APK exceeds the approved byte count")
            digest.update(chunk)
            output.write(chunk)
    if count != SIZE or digest.hexdigest() != DIGEST:
        raise SetupFailure("APK byte count or SHA-256 does not match the approved build")


def checked_output(label, *command, environment=None, seconds=45):
    result = subprocess.run(command, env=environment, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=seconds, check=False)
    if result.returncode:
        details = re.search(rb"INSTALL_(?:FAILED|PARSE_FAILED)_[A-Z_]+",
                            result.stdout + result.stderr)
        suffix = f" ({details[0].decode()})" if details else ""
        raise SetupFailure(f"{label} failed with exit {result.returncode}{suffix}")
    return result.stdout.decode("utf-8", errors="replace")


def inspect_apk(report, sdk, apk):
    tools = [p for p in (sdk / "build-tools").glob("[0-9]*")
             if (p / "aapt").is_file() and (p / "apksigner").is_file()]
    if not tools:
        raise SetupFailure("Android Build Tools with aapt and apksigner were unavailable")
    tool = max(tools, key=lambda p: tuple(map(int, re.findall(r"\d+", p.name))))
    signature = checked_output("API 34 APK signature", tool / "apksigner", "verify",
                               "--min-sdk-version", "34", "--max-sdk-version", "34",
                               "--print-certs", apk)
    certificate = re.search(r"certificate SHA-256 digest: ([a-f0-9]{64})", signature)
    if not certificate:
        raise SetupFailure("Could not identify the verified signer certificate")
    report.append(f"- API 34 APK signature verification: PASS, signer SHA-256 {certificate[1]}")
    badging = checked_output("APK badging", tool / "aapt", "dump", "badging", apk)
    manifest = re.search(r"(?m)^package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'", badging)
    if not manifest or manifest.groups() != (PACKAGE, "211", VERSION):
        raise SetupFailure("Unexpected signed APK package or version")
    minimum = re.search(r"(?m)^sdkVersion:'(\d+)'", badging)
    abi = re.search(r"(?m)^native-code:(.*)$", badging)
    if not minimum or int(minimum[1]) > 34 or not abi or "'x86_64'" not in abi[1]:
        raise SetupFailure("APK did not declare an API-34-compatible minimum and x86_64 native code")
    report.append(f"- Signed APK metadata: {PACKAGE} {VERSION}, minSdk {minimum[1]}, x86_64 present")


def observe(report, scratch, session):
    package = webdriver("GET", session + "/appium/device/current_package", "foreground package")
    if package != PACKAGE:
        raise SetupFailure("Appium did not confirm Ragham as the foreground package")
    report.append("- Appium foreground package: PASS")
    source = webdriver("GET", session + "/source", "get first-launch page source")
    if not isinstance(source, str):
        raise SetupFailure("Appium page source was not XML text")
    xml = scratch / "ragham-first-launch.xml"
    xml.write_text(source, encoding="utf-8")
    total, target, _ = hierarchy_metadata(xml, PACKAGE)
    root = ET.parse(xml).getroot()
    nodes = [node for node in root.iter() if node.get("package") == PACKAGE]
    labels = sorted({label for node in nodes for key in ("text", "content-desc")
                     if (label := node.get(key, "").strip().casefold()) in LABELS})
    edits = sum((node.get("class") or node.tag).endswith("EditText") for node in nodes)
    report.append(f"- First-launch page source: PASS ({total} total nodes, {target} Ragham nodes)")
    report.append(f"- First-launch UI: {edits} editable node(s); recognized labels: "
                  + (", ".join(labels) if labels else "none in the fixed research vocabulary"))
    save_screenshot(report, scratch, session, "ragham-first-launch")


def pilot(report, sdk, sdkmanager, emulator, library_path, apk):
    report.append("- Approved APK size and SHA-256: PASS")
    inspect_apk(report, sdk, apk)

    def after_boot(report, environment, scratch):
        adb = (sdk / "platform-tools/adb", "-s", SERIAL)
        checked_output("Ragham install", *adb, "install", apk, environment=environment, seconds=90)
        if not checked_output("Installed package lookup", *adb, "shell", "pm", "path", PACKAGE,
                              environment=environment).startswith("package:"):
            raise SetupFailure("Package manager did not confirm Ragham installation")
        report.append("- ADB install and installed package lookup: PASS")
        output = checked_output("Resolve launcher", *adb, "shell", "cmd", "package",
                                "resolve-activity", "--brief", "-a", "android.intent.action.MAIN",
                                "-c", "android.intent.category.LAUNCHER", PACKAGE, environment=environment)
        component = re.search(rf"(?m)^{re.escape(PACKAGE)}/([A-Za-z0-9_.$]+)\s*$", output)
        if not component:
            raise SetupFailure("Package manager did not resolve the Ragham launcher")
        activity = component[1]
        report.append(f"- Resolved Ragham launcher: {PACKAGE}/{activity}")
        launch = checked_output("Launch Ragham", *adb, "shell", "am", "start", "-W", "-n",
                                f"{PACKAGE}/{activity}", environment=environment)
        if not re.search(r"(?m)^Status: ok\s*$", launch):
            raise SetupFailure("Android did not report a successful launcher start")
        report.append("- Android launcher start: PASS")
        run_appium(report, environment, scratch, package=PACKAGE, activity=activity, flow=observe)

    boot_settings(report, sdk, sdkmanager, emulator, library_path, after_boot=after_boot)


def run_pilot():
    url = os.environ.pop("RAGHAM_APK_URL", "")
    with tempfile.TemporaryDirectory(prefix="ragham-pilot-") as directory:
        apk = Path(directory) / "ragham.apk"
        try:
            download_apk(url, apk)
        except SetupFailure as error:
            print(f"Private APK acquisition failed: {error}", flush=True)
            result = 1
        except Exception as error:
            print(f"Private APK acquisition failed ({type(error).__name__})", flush=True)
            result = 1
        else:
            result = main(lambda *args: pilot(*args, apk))
    print("Temporary APK directory removed.", flush=True)
    return result


if __name__ == "__main__":
    raise SystemExit(run_pilot())
