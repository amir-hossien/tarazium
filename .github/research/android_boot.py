"""One disposable, accelerated API 34 boot and read-only Settings smoke test."""
import hashlib
import os
from pathlib import Path
import re
import signal
import struct
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
import zlib

from android_acceleration import installation_reason, main
from android_runtime import SetupFailure, execute, safe_output

IMAGE = "system-images;android-34;default;x86_64"
SERIAL = "emulator-5554"
AVD = "tarazium-android14"
BOOT_TIMEOUT = 240


def run(environment, *command, seconds=20, input_text=None):
    return subprocess.run(command, env=environment, input=input_text, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=seconds, check=False)


def checked(environment, label, *command, seconds=20, input_text=None):
    result = run(environment, *command, seconds=seconds, input_text=input_text)
    if result.returncode:
        reason = safe_output(result.stderr.decode(errors="replace") + "\n" +
                             result.stdout.decode(errors="replace"))
        raise SetupFailure(f"{label} exited {result.returncode}: {reason}")
    return result.stdout


def wait_for_boot(environment, adb, emulator, started):
    last_state = "not detected"
    while time.monotonic() - started < BOOT_TIMEOUT:
        if emulator.poll() is not None:
            raise SetupFailure(f"Emulator exited before Android boot completed (exit {emulator.returncode})")
        try:
            status = run(environment, *adb, "get-state", seconds=4)
            state = status.stdout.strip()
            if state in {b"device", b"offline", b"unauthorized"}:
                last_state = state.decode()
            elif b"device offline" in status.stderr:
                last_state = "offline"
            elif b"device unauthorized" in status.stderr:
                last_state = "unauthorized"
            if status.returncode == 0 and state == b"device":
                boot = run(environment, *adb, "shell", "getprop", "sys.boot_completed", seconds=4)
                if boot.returncode == 0 and boot.stdout.strip() == b"1":
                    return time.monotonic() - started
        except subprocess.TimeoutExpired:
            pass
        time.sleep(2)
    raise SetupFailure(f"Android boot exceeded {BOOT_TIMEOUT}s; last ADB state: {last_state}")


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


def png_metadata(path):
    try:
        verify_png(path)
    except ValueError as error:
        # The existing validator prefixes its fixed reason with a private temporary path.
        raise SetupFailure("Screenshot PNG validation failed: " + str(error).rsplit(": ", 1)[-1]) from None
    data = path.read_bytes()
    width, height = struct.unpack_from(">II", data, 16)
    return width, height, hashlib.sha256(data).hexdigest()


def hierarchy_metadata(path, package="com.android.settings"):
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as error:
        raise SetupFailure(f"UI Automator output is not parseable XML (line {error.position[0]})") from None
    if root.tag != "hierarchy":
        raise SetupFailure("UI hierarchy has an unexpected XML root")
    # ADB uses <node class="...">; Appium uses Android class names as the XML tags.
    nodes = []
    for node in root.iter():
        if node is root or not node.get("package"):
            continue
        if node.tag == "node":
            class_name = node.get("class", "")
        else:
            class_name = node.tag
        if re.fullmatch(r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)+", class_name):
            nodes.append((node, class_name))
    target_nodes = [(node, name) for node, name in nodes if node.get("package") == package]
    if not target_nodes:
        raise SetupFailure("UI hierarchy contains no Android Settings nodes"
                           if package == "com.android.settings"
                           else "UI hierarchy contains no nodes for the target package")
    meaningful_state = frozenset(
        (node.get("class") or name, node.get("resource-id", ""), node.get("text", ""), node.get("content-desc", ""))
        for node, name in target_nodes
    )
    return len(nodes), len(target_nodes), meaningful_state


def capture(report, environment, adb, scratch, name, action):
    launch = checked(environment, f"launch {name}", *adb, "shell", "am", "start", "-W", "-a", action)
    if not re.search(rb"(?m)^Status: ok\r?$", launch):
        raise SetupFailure(f"Android did not confirm activity launch for {name}")
    # Wait for the accessibility hierarchy before capturing the corresponding frame.
    device_xml = f"/sdcard/{name}.xml"
    xml = scratch / f"{name}.xml"
    for attempt in range(3):
        try:
            checked(environment, f"{name} UI Automator dump", *adb, "shell", "uiautomator", "dump",
                    device_xml, seconds=20)
            checked(environment, f"{name} XML pull", *adb, "pull", device_xml, str(xml))
            counts = hierarchy_metadata(xml)
            break
        except (SetupFailure, subprocess.TimeoutExpired):
            if attempt == 2:
                raise
            time.sleep(2)
    png = scratch / f"{name}.png"
    png.write_bytes(checked(environment, f"{name} screenshot", *adb, "exec-out", "screencap", "-p"))
    width, height, digest = png_metadata(png)
    report.append(f"- {name}: launch PASS, PNG signature/dimensions/chunk CRCs PASS "
                  f"({width}×{height}, SHA-256 {digest}), UI Automator XML PASS "
                  f"({counts[0]} nodes, {counts[1]} Settings nodes)")
    return digest, counts[2]


def live_group_members(group):
    """Count live processes only. A zombie can retain a group ID until its parent reaps it."""
    count = 0
    for status in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = status.read_text(encoding="utf-8", errors="replace").rsplit(")", 1)[-1].split()
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        if len(fields) >= 3 and fields[0] != "Z" and fields[2] == str(group):
            count += 1
    return count



def wait_group_exit(group, seconds=4):
    deadline = time.monotonic() + seconds
    remaining = live_group_members(group)
    while remaining and time.monotonic() < deadline:
        time.sleep(0.2)
        remaining = live_group_members(group)
    return remaining



def stop_emulator(report, environment, adb, emulator):
    clean = False
    forced = False
    try:
        if emulator.poll() is None:
            stop = run(environment, *adb, "emu", "kill", seconds=10)
            if stop.returncode == 0:
                clean = emulator.wait(timeout=20) == 0
    except (OSError, subprocess.TimeoutExpired):
        pass
    finally:
        if emulator.poll() is None:
            for sig, timeout in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
                try:
                    os.killpg(emulator.pid, sig)
                    forced = True
                except ProcessLookupError:
                    pass
                try:
                    emulator.wait(timeout=timeout)
                    break
                except subprocess.TimeoutExpired:
                    continue
        remaining = wait_group_exit(emulator.pid)
        if remaining:
            try:
                os.killpg(emulator.pid, signal.SIGKILL)
                forced = True
            except ProcessLookupError:
                pass
            remaining = wait_group_exit(emulator.pid)
        clean = clean and not forced and remaining == 0 and emulator.poll() is not None
        report.append(f"- Emulator cleanup: graceful={'PASS' if clean else 'FAIL'}, "
                      f"forced termination={forced}, launcher exited={emulator.poll() is not None}, "
                      f"live process-group members={remaining}")
    return clean


def boot_settings(report, sdk, sdkmanager, emulator, library_path, after_boot=None):
    platform = sdk / "platform-tools/adb"
    avdmanager = sdkmanager.with_name("avdmanager")
    for binary, name in ((platform, "ADB"), (avdmanager, "avdmanager")):
        if not binary.is_file() or not os.access(binary, os.X_OK):
            raise SetupFailure(f"Explicit SDK {name} executable is unavailable")

    image = execute(report, "Android image setup", "sdkmanager install API 34 AOSP x86_64",
                    str(sdkmanager), f"--sdk_root={sdk}", "--install", IMAGE, input_text="", seconds=300)
    if image.returncode != 0:
        raise SetupFailure(installation_reason(image.stdout + "\n" + image.stderr))
    properties = sdk / "system-images/android-34/default/x86_64/source.properties"
    metadata = properties.read_text(encoding="utf-8")
    revision = re.search(r"(?m)^Pkg\.Revision\s*=\s*(\d+(?:\.\d+)*)\s*$", metadata)
    if not revision:
        raise SetupFailure("API 34 image install completed but the installed revision was not verified")
    report.append(f"- Official Android 14 API 34 AOSP x86_64 image installation: PASS, revision {revision[1]}")

    with tempfile.TemporaryDirectory(prefix="tarazium-android-") as directory:
        scratch = Path(directory)
        avd_home = scratch / "avd"
        avd_home.mkdir()
        environment = {**os.environ, "ANDROID_AVD_HOME": str(avd_home),
                       "ANDROID_USER_HOME": str(scratch), "ANDROID_EMULATOR_HOME": str(scratch),
                       "ANDROID_HOME": str(sdk), "ANDROID_SDK_ROOT": str(sdk)}
        adb = (str(platform), "-s", SERIAL)
        checked(environment, "create AVD", str(avdmanager), "create", "avd", "--name", AVD,
                "--package", IMAGE, "--device", "pixel_2", input_text=b"no\n", seconds=60)
        if not (avd_home / f"{AVD}.avd/config.ini").is_file():
            raise SetupFailure("AVD Manager did not create an AVD configuration in the temporary directory")
        report.append("- AVD creation: PASS, Pixel 2 profile, 2 cores, 2048 MiB RAM, "
                      "headless, KVM required, SwiftShader, no audio, boot animation or snapshots")
        checked(environment, "start ADB server", str(platform), "start-server")
        try:
            emulator_env = environment | ({"LD_LIBRARY_PATH": library_path} if library_path else {})
            log_path = scratch / "emulator.log"
            with log_path.open("wb") as stream:
                started = time.monotonic()
                emulator_process = subprocess.Popen(
                    [str(emulator), "-avd", AVD, "-port", "5554", "-accel", "on", "-no-window",
                     "-gpu", "swiftshader", "-no-audio", "-no-snapshot", "-no-boot-anim",
                     "-memory", "2048", "-cores", "2"],
                    env=emulator_env, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True,
                )
                completed = False
                try:
                    duration = wait_for_boot(environment, adb, emulator_process, started)
                    report.append(f"- Android boot: PASS in {duration:.2f}s, ADB {SERIAL}=device, sys.boot_completed=1")
                    api = checked(environment, "read Android API level", *adb, "shell", "getprop", "ro.build.version.sdk")
                    if api.strip() != b"34":
                        raise SetupFailure("Running Android guest did not report API level 34")
                    package = checked(environment, "find Android Settings package", *adb, "shell", "pm", "path",
                                      "com.android.settings")
                    if not package.startswith(b"package:"):
                        raise SetupFailure("Package Manager could not verify Android Settings")
                    checked(environment, "wake Android", *adb, "shell", "input", "keyevent", "KEYCODE_WAKEUP")
                    checked(environment, "dismiss emulator keyguard", *adb, "shell", "wm", "dismiss-keyguard")
                    if after_boot is not None:
                        after_boot(report, environment, scratch)
                    else:
                        home = capture(report, environment, adb, scratch, "settings-home", "android.settings.SETTINGS")
                        display = capture(report, environment, adb, scratch, "settings-display", "android.settings.DISPLAY_SETTINGS")
                        if home[0] == display[0] or home[1] == display[1]:
                            raise SetupFailure("Settings navigation did not produce two distinct screenshot and hierarchy states")
                        report.append("- Settings → Display navigation: PASS, different PNG digests and Settings node signatures")
                    completed = True
                finally:
                    clean = stop_emulator(report, environment, adb, emulator_process)
                    if not completed:
                        diagnostic = log_path.read_text(encoding="utf-8", errors="replace")
                        report.append(f"- Emulator startup diagnostics: {safe_output(diagnostic)}")
                        symptoms = {
                            "not enough space": "insufficient disk space",
                            "failed to initialize": "initialization failed",
                            "requires hardware acceleration": "hardware acceleration required",
                            "failed to open /dev/kvm": "failed to open KVM",
                            "could not find the system image": "system image lookup failed",
                            "panic: broken avd system path": "invalid AVD system path",
                        }
                        for marker, message in symptoms.items():
                            if marker in diagnostic.lower():
                                report.append(f"- Emulator startup symptom: {message}")
                if not clean:
                    raise SetupFailure("Android checks passed, but clean Emulator shutdown could not be verified")
        finally:
            checked(environment, "stop ADB server", str(platform), "kill-server")
            report.append("- ADB server shutdown: PASS")
    if scratch.exists():
        raise SetupFailure("Temporary AVD and captures were not removed")
    report.append("- Temporary AVD and test files removed: PASS")


if __name__ == "__main__":
    raise SystemExit(main(boot_settings))
