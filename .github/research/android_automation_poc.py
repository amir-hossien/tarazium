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

EVIDENCE = Path("android-evidence")
IMAGE = "system-images;android-34;default;x86_64"
SERIAL = "emulator-5554"
APPIUM_URL = "http://127.0.0.1:4723"


def run(*args, seconds=30, input_text=None):
    print("+", *args, flush=True)
    return subprocess.run(
        args, input=input_text, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, timeout=seconds, check=True,
    ).stdout.strip()


def save(name, value):
    (EVIDENCE / name).write_text(json.dumps(value, indent=2) + "\n")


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


def capture(name):
    png = EVIDENCE / f"{name}.png"
    with png.open("wb") as stream:
        subprocess.run(["adb", "-s", SERIAL, "exec-out", "screencap", "-p"],
                       stdout=stream, check=True, timeout=25)
    verify_png(png)
    device_xml = f"/sdcard/{name}.xml"
    adb("shell", "uiautomator", "dump", device_xml)
    path = EVIDENCE / f"{name}.xml"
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


def test_appium(binary, log):
    import base64

    result = {"status": "FAIL", "session_closed": False}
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
            shot = EVIDENCE / "settings-appium.png"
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
                save("appium-test-report.json", result)
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()


def main():
    EVIDENCE.mkdir(exist_ok=True)
    versions = {}
    boot = {"status": "NOT TESTED"}
    capture_results = {}
    status = "FAIL"
    started = time.monotonic()
    stage = "KVM preflight"
    save("appium-test-report.json", {"status": "NOT TESTED"})
    try:
        cpu = Path("/proc/cpuinfo").read_text()
        memory = Path("/proc/meminfo").read_text()
        kvm = Path("/dev/kvm")
        disk = shutil.disk_usage(".")
        environment = {
            "runner": os.environ.get("RUNNER_OS"), "sha": os.environ.get("GITHUB_SHA"),
            "image_os": os.environ.get("ImageOS"), "image_version": os.environ.get("ImageVersion"),
            "cpu_count": os.cpu_count(), "virtualization_flag": bool(re.search(r"\b(vmx|svm)\b", cpu)),
            "memory_available_kib": int(re.search(r"MemAvailable:\s+(\d+)", memory)[1]),
            "memory_total_kib": int(re.search(r"MemTotal:\s+(\d+)", memory)[1]),
            "disk_available_bytes": disk.free,
            "kvm_character_device": kvm.exists() and stat.S_ISCHR(kvm.stat().st_mode),
            "kvm_initial_read_write": os.access(kvm, os.R_OK | os.W_OK),
        }
        save("environment-report.json", environment)
        if not environment["virtualization_flag"] or not environment["kvm_character_device"]:
            raise RuntimeError("Required Linux KVM capability is absent")
        if not environment["kvm_initial_read_write"]:
            run("sudo", "-n", "chgrp", str(os.getgid()), str(kvm))
            run("sudo", "-n", "chmod", "0660", str(kvm))
        environment["kvm_read_write"] = os.access(kvm, os.R_OK | os.W_OK)
        try:
            environment["acceleration"] = run("emulator", "-accel-check")
        except subprocess.CalledProcessError as error:
            environment["acceleration"] = error.stdout.strip()
            raise
        finally:
            save("environment-report.json", environment)
        if not environment["kvm_read_write"] or not re.search(
            r"(?m)^accel:\s*0\s*\n.*KVM.*\bis usable\b", environment["acceleration"]
        ):
            raise RuntimeError("KVM acceleration did not pass")
        stage = "SDK and Appium installation"
        versions.update(sdkmanager=run("sdkmanager", "--version"), adb=run("adb", "version"),
                        emulator=run("emulator", "-version").splitlines()[0],
                        java=run("java", "-version"), node=run("node", "--version"), system_image=IMAGE)
        run("sdkmanager", IMAGE, seconds=230)
        with tempfile.TemporaryDirectory() as work:
            scratch = Path(work)
            os.environ["APPIUM_HOME"] = str(scratch / "appium-home")
            avd_home = scratch / "avd"
            avd_home.mkdir()
            os.environ["ANDROID_AVD_HOME"] = str(avd_home)
            run("npm", "install", "--prefix", work, "--no-audit", "--no-fund", "appium@4.0.2", seconds=130)
            binary = scratch / "node_modules/.bin/appium"
            run(str(binary), "driver", "install", "uiautomator2@10.6.0", seconds=110)
            versions.update(appium=run(str(binary), "--version"),
                            appium_drivers=run(str(binary), "driver", "list", "--installed"))
            print(run(str(binary), "driver", "doctor", "uiautomator2", seconds=45), flush=True)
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
                        capture_results[name] = capture(name)
                    if (EVIDENCE / "settings-home.xml").read_bytes() == (EVIDENCE / "settings-secondary.xml").read_bytes():
                        raise RuntimeError("Settings screens have identical hierarchies")
                    adb("shell", "am", "force-stop", "com.android.settings")
                    stage = "Appium"
                    test_appium(binary, scratch / "appium.log")
                    status = "PASS"
                finally:
                    boot["elapsed_until_cleanup_seconds"] = round(time.monotonic() - boot_start, 2)
                    emulator.terminate()
                    try:
                        emulator.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        emulator.kill()
                    if status != "PASS":
                        print((scratch / "emulator.log").read_text(errors="replace")[-6000:], flush=True)
                        if (scratch / "appium.log").exists():
                            print((scratch / "appium.log").read_text(errors="replace")[-4000:], flush=True)
    except subprocess.CalledProcessError as error:
        print((error.stdout or "")[-4000:], flush=True)
        raise
    finally:
        save("tool-versions.json", versions)
        save("emulator-boot-report.json", boot)
        lines = [
            "# Tarazium Android runner smoke test", "", f"Overall status **{status}**", "",
            f"- Last stage reached `{stage}`",
            f"- Job commit `{os.environ.get('GITHUB_SHA', 'local')}`",
            f"- Script elapsed seconds {round(time.monotonic() - started, 2)}",
            f"- Emulator boot {boot['status']}",
            f"- Android evidence {json.dumps(capture_results, sort_keys=True)}",
        ]
        if shutil.which("free"):
            lines.extend(["", "## Resource snapshot at cleanup", "", "```", run("free", "-m"), run("df", "-h", "."), "```"])
        report = "\n".join(lines) + "\n"
        (EVIDENCE / "feasibility-report.md").write_text(report)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as summary:
                summary.write(report)


if __name__ == "__main__":
    main()
