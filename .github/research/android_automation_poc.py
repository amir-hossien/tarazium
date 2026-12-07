"""Measure Android Settings automation on a disposable standard Linux runner."""
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import tempfile
import time
from urllib.error import URLError
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
import zlib

from android_preflight import known_error, publish

IMAGE = "system-images;android-34;default;x86_64"
SERIAL = "emulator-5554"
APPIUM_URL = "http://127.0.0.1:4723"


def run(*args, seconds=30, input_text=None):
    return subprocess.run(
        args, input=input_text, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, timeout=seconds, check=True,
    ).stdout.strip()


def adb(*args, seconds=30):
    return run("adb", "-s", SERIAL, *args, seconds=seconds)


def verify_png(path):
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path}: missing PNG signature")
    offset, kinds = 8, []
    while offset + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + 8 + length
        if end + 4 > len(data):
            raise ValueError(f"{path}: truncated PNG")
        payload = data[offset + 8:end]
        if zlib.crc32(kind + payload) != struct.unpack_from(">I", data, end)[0]:
            raise ValueError(f"{path}: invalid PNG checksum")
        if not kinds and (kind != b"IHDR" or length != 13 or not all(struct.unpack_from(">II", payload))):
            raise ValueError(f"{path}: invalid PNG header")
        kinds.append(kind)
        offset = end + 4
        if kind == b"IEND":
            break
    if offset != len(data) or b"IDAT" not in kinds or not kinds or kinds[-1] != b"IEND":
        raise ValueError(f"{path}: incomplete PNG")


def capture(evidence, name):
    png = evidence / f"{name}.png"
    with png.open("wb") as stream:
        subprocess.run(["adb", "-s", SERIAL, "exec-out", "screencap", "-p"],
                       stdout=stream, stderr=subprocess.PIPE, check=True, timeout=25)
    verify_png(png)
    device_xml = f"/sdcard/{name}.xml"
    adb("shell", "uiautomator", "dump", device_xml)
    path = evidence / f"{name}.xml"
    adb("pull", device_xml, str(path))
    root = ET.parse(path).getroot()
    nodes = root.findall(".//node")
    if root.tag != "hierarchy" or not any(node.get("package") == "com.android.settings" for node in nodes):
        raise ValueError(f"{path}: missing Settings hierarchy")
    return {"png_bytes": png.stat().st_size, "xml_bytes": path.stat().st_size, "nodes": len(nodes)}


def appium(method, endpoint, payload=None, seconds=45):
    body = json.dumps(payload).encode() if payload is not None else None
    request = Request(APPIUM_URL + endpoint, data=body, method=method,
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=seconds) as response:
        return json.load(response)["value"]


def test_appium(binary, log, evidence, result):
    import base64

    result.update(status="FAIL", session_closed=False)
    session = None
    with log.open("wb") as output, subprocess.Popen(
        [str(binary), "--address", "127.0.0.1", "--port", "4723"],
        stdout=output, stderr=subprocess.STDOUT,
    ) as server:
        try:
            for _ in range(25):
                if server.poll() is not None:
                    raise RuntimeError("Appium server exited during startup")
                try:
                    if appium("GET", "/status", seconds=2)["ready"]:
                        result["ready"] = True
                        break
                except (URLError, TimeoutError):
                    pass
                time.sleep(1)
            else:
                raise TimeoutError("Appium server did not become ready")
            session = appium("POST", "/session", {"capabilities": {"alwaysMatch": {
                "platformName": "Android", "appium:automationName": "UiAutomator2",
                "appium:udid": SERIAL, "appium:appPackage": "com.android.settings",
                "appium:appActivity": ".Settings", "appium:noReset": True,
                "appium:newCommandTimeout": 60,
            }}}, seconds=110)["sessionId"]
            result["session_created"] = True
            path = f"/session/{session}"
            elements = appium("POST", path + "/elements", {
                "using": "xpath", "value": "//*[@package='com.android.settings' and @text='Display']",
            })
            if not elements:
                raise RuntimeError("Display entry was not exposed in Settings")
            result["elements_found"] = len(elements)
            element = elements[0]["element-6066-11e4-a52e-4f735466cecf"]
            before = appium("GET", path + "/source")
            appium("POST", path + f"/element/{element}/click", {})
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                after = appium("GET", path + "/source", seconds=5)
                if after != before and any("Brightness level" in node.get("text", "")
                                           for node in ET.fromstring(after).iter()):
                    break
                time.sleep(1)
            else:
                raise RuntimeError("Appium did not reach Display settings")
            result["display_navigation"] = True
            shot = evidence / "settings-appium.png"
            shot.write_bytes(base64.b64decode(appium("GET", path + "/screenshot"), validate=True))
            verify_png(shot)
            result["screenshot_bytes"] = shot.stat().st_size
            result["status"] = "PASS"
        finally:
            try:
                if session:
                    appium("DELETE", f"/session/{session}", seconds=20)
                    result["session_closed"] = True
            except Exception:
                result["status"] = "FAIL"
                raise
            finally:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()


def main():
    boot = {"status": "NOT TESTED"}
    capture_results = {}
    appium_result = {}
    environment = {}
    kvm_passed = False
    error_type = None
    failure_reason = None
    status = "FAIL"
    started = time.monotonic()
    stage = "KVM preflight"
    try:
        cpu = Path("/proc/cpuinfo").read_text()
        memory = Path("/proc/meminfo").read_text()
        kvm = Path("/dev/kvm")
        disk = shutil.disk_usage(".")
        environment = {
            "cpu_count": os.cpu_count(), "virtualization_flag": bool(re.search(r"\b(vmx|svm)\b", cpu)),
            "memory_available_kib": int(re.search(r"MemAvailable:\s+(\d+)", memory)[1]),
            "memory_total_kib": int(re.search(r"MemTotal:\s+(\d+)", memory)[1]),
            "disk_available_bytes": disk.free,
            "kvm_character_device": kvm.exists() and stat.S_ISCHR(kvm.stat().st_mode),
            "kvm_initial_read_write": os.access(kvm, os.R_OK | os.W_OK),
        }
        if not environment["virtualization_flag"] or not environment["kvm_character_device"]:
            raise RuntimeError("Required Linux KVM capability is absent")
        if not environment["kvm_initial_read_write"]:
            run("sudo", "-n", "chgrp", str(os.getgid()), str(kvm))
            run("sudo", "-n", "chmod", "0660", str(kvm))
        environment["kvm_read_write"] = os.access(kvm, os.R_OK | os.W_OK)
        acceleration = run("emulator", "-accel-check")
        kvm_passed = environment["kvm_read_write"] and bool(re.search(
            r"(?m)^accel:\s*0\s*\n.*\bKVM\b.*\b(?:is usable|installed and usable)\b",
            acceleration,
        ))
        if not kvm_passed:
            raise RuntimeError("KVM acceleration did not pass")
        stage = "Android SDK version checks"
        for command in [("sdkmanager", "--version"), ("adb", "version"), ("emulator", "-version")]:
            run(*command)
        stage = "Android SDK image installation"
        run("sdkmanager", IMAGE, seconds=230)
        with tempfile.TemporaryDirectory() as work:
            scratch = Path(work)
            evidence = scratch / "evidence"
            evidence.mkdir()
            os.environ["APPIUM_HOME"] = str(scratch / "appium-home")
            os.environ["npm_config_cache"] = str(scratch / "npm-cache")
            os.environ["XDG_CACHE_HOME"] = str(scratch / "cache")
            avd_home = scratch / "avd"
            avd_home.mkdir()
            os.environ["ANDROID_AVD_HOME"] = str(avd_home)
            stage = "Appium installation"
            run("npm", "install", "--prefix", work, "--no-audit", "--no-fund", "appium@4.0.2", seconds=130)
            binary = scratch / "node_modules/.bin/appium"
            run(str(binary), "driver", "install", "uiautomator2@10.6.0", seconds=110)
            stage = "Appium driver diagnostics"
            run(str(binary), "driver", "doctor", "uiautomator2", seconds=45)
            appium_result["diagnostics"] = "PASS"
            stage = "AVD creation"
            run("avdmanager", "create", "avd", "--name", "tarazium-poc", "--package", IMAGE,
                "--device", "pixel_2", input_text="no\n")
            stage = "Accelerated emulator boot"
            with (scratch / "emulator.log").open("wb") as output, subprocess.Popen(
                ["emulator", "-avd", "tarazium-poc", "-port", "5554", "-accel", "on", "-no-window",
                 "-gpu", "swiftshader_indirect", "-no-audio", "-no-snapshot", "-no-boot-anim",
                 "-memory", "2048", "-cores", "2"], stdout=output, stderr=subprocess.STDOUT,
            ) as emulator:
                boot_start = time.monotonic()
                boot.update(status="FAIL", serial=SERIAL)
                try:
                    while time.monotonic() - boot_start < 180:
                        if emulator.poll() is not None:
                            raise RuntimeError(f"Emulator exited {emulator.returncode}")
                        try:
                            if adb("get-state", seconds=4) == "device" and adb(
                                "shell", "getprop", "sys.boot_completed", seconds=4
                            ) == "1":
                                break
                        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                            pass
                        time.sleep(3)
                    else:
                        raise TimeoutError("Emulator did not boot within 180 seconds")
                    boot.update(boot_seconds=round(time.monotonic() - boot_start, 2),
                                adb_state="device", sys_boot_completed="1")
                    package = adb("shell", "pm", "path", "com.android.settings")
                    if not package.startswith("package:"):
                        raise RuntimeError("Package Manager did not find Android Settings")
                    boot.update(status="PASS", settings_package=package)
                    stage = "ADB and UI Automator"
                    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
                    adb("shell", "wm", "dismiss-keyguard")
                    for name, action in [("settings-home", "SETTINGS"), ("settings-secondary", "DISPLAY_SETTINGS")]:
                        launch = adb("shell", "am", "start", "-W", "-a", f"android.settings.{action}")
                        if "Status: ok" not in launch:
                            raise RuntimeError(launch)
                        time.sleep(2)
                        capture_results[name] = capture(evidence, name)
                    if (evidence / "settings-home.xml").read_bytes() == (evidence / "settings-secondary.xml").read_bytes():
                        raise RuntimeError("Settings screens have identical hierarchies")
                    adb("shell", "am", "force-stop", "com.android.settings")
                    stage = "Appium"
                    test_appium(binary, scratch / "appium.log", evidence, appium_result)
                    status = "PASS"
                finally:
                    emulator.terminate()
                    try:
                        emulator.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        emulator.kill()
                        emulator.wait(timeout=5)
    except Exception as error:
        # Command output, exception messages and service logs can contain raw payloads.
        error_type = type(error).__name__
        failure_reason = known_error(error)
        status = "FAIL"
    finally:
        lines = [
            "# Tarazium Android runner smoke test", "", f"Overall status **{status}**", "",
            f"- Last stage reached **{stage}**",
            f"- KVM **{'PASS' if kvm_passed else 'FAIL'}**",
            f"- Emulator boot **{boot['status']}**",
            f"- UI Automator screens validated **{len(capture_results)}/2**",
            f"- Appium **{appium_result.get('status', 'NOT TESTED')}**",
            f"- Runtime {time.monotonic() - started:.1f} seconds",
        ]
        if environment:
            lines.append(
                f"- Runner {environment['cpu_count']} CPUs, "
                f"{environment['memory_available_kib'] / 1048576:.1f} GiB available memory, "
                f"{environment['disk_available_bytes'] / 1073741824:.1f} GiB free disk"
            )
            lines.append(
                f"- CPU virtualization flag {environment['virtualization_flag']}, "
                f"KVM device present {environment['kvm_character_device']}, "
                f"KVM read/write {environment.get('kvm_read_write', False)}"
            )
        for name, metadata in capture_results.items():
            lines.append(
                f"- {name}: valid PNG ({metadata['png_bytes']} bytes), "
                f"valid XML ({metadata['xml_bytes']} bytes, {metadata['nodes']} nodes)"
            )
        if 'boot_seconds' in boot:
            lines.append(f"- ADB device online and Android boot completed in {boot['boot_seconds']} seconds")
        else:
            lines.append("- ADB boot-ready device unverified")
        if appium_result:
            lines.append(
                f"- Appium milestones: diagnostics {appium_result.get('diagnostics', 'NOT TESTED')}, "
                f"server ready {bool(appium_result.get('ready'))}, session created "
                f"{bool(appium_result.get('session_created'))}, Display reached "
                f"{bool(appium_result.get('display_navigation'))}, validated screenshot "
                f"{bool(appium_result.get('screenshot_bytes'))}, session closed "
                f"{bool(appium_result.get('session_closed'))}"
            )
        if error_type:
            publish([
                f"Execution stage: {stage} | {error_type} | {failure_reason}",
                f"CPU virtualization flag: {environment.get('virtualization_flag')}",
                f"/dev/kvm character device: {environment.get('kvm_character_device')}",
                f"/dev/kvm read/write: {environment.get('kvm_read_write')}",
                f"Emulator acceleration verified: {kvm_passed}",
            ])
        publish(lines)
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
