"""Read-only Android readiness probes for the research runner."""
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess

TOOLS = ("sdkmanager", "adb", "emulator")
SDK_PATHS = {
    "sdkmanager": "cmdline-tools/latest/bin/sdkmanager",
    "adb": "platform-tools/adb",
    "emulator": "emulator/emulator",
}
LEGACY_ACCELERATION = re.compile(r"(?m)^accel:\s*0\s*\n.*\bKVM\b.*\b(?:is usable|installed and usable)\b")


def publish(lines):
    report = "\n".join(lines)
    print(report, flush=True)
    try:
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with Path(summary).open("a", encoding="utf-8") as stream:
                stream.write(report + "\n")
    except (OSError, ValueError) as error:
        print(f"Execution stage: summary publication | {type(error).__name__} | Could not write job summary",
              flush=True)


def known_error(error):
    # Never render an exception, command line, captured output or environment value.
    if isinstance(error, subprocess.TimeoutExpired):
        return "Probe timed out"
    if isinstance(error, subprocess.CalledProcessError):
        return "Probe exited unsuccessfully"
    if isinstance(error, FileNotFoundError):
        return "Required executable or system file was not found"
    if isinstance(error, PermissionError):
        return "Executable or system read permission was denied"
    if isinstance(error, UnicodeError):
        return "Probe output could not be decoded"
    if isinstance(error, ValueError):
        return "Expected system metadata was unavailable"
    return "Probe could not complete"


def sdk_executable(name):
    for variable in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if root := os.environ.get(variable):
            candidate = Path(root) / SDK_PATHS[name]
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
    return None


def preflight():
    lines = ["## Android runner preflight"]
    errors = []

    def probe(stage, operation):
        try:
            return operation()
        except Exception as error:
            errors.append(stage)
            lines.append(f"- Execution stage: {stage} | {type(error).__name__} | {known_error(error)}")
            return None

    def virtualization():
        cpu = Path("/proc/cpuinfo").read_text(encoding="utf-8")
        return bool(re.search(r"(?m)^flags\s*:.*\b(?:vmx|svm)\b", cpu))

    def kvm_device():
        try:
            return stat.S_ISCHR(Path("/dev/kvm").stat().st_mode)
        except FileNotFoundError:
            return False

    def original_environment_reads():
        memory = Path("/proc/meminfo").read_text(encoding="utf-8")
        if not all(re.search(rf"^{field}:\s+\d+", memory, re.M)
                   for field in ("MemAvailable", "MemTotal")):
            raise ValueError("Expected memory fields unavailable")
        shutil.disk_usage(".")

    probe("original memory and disk reads", original_environment_reads)
    flag = probe("CPU virtualization", virtualization)
    device = probe("KVM device", kvm_device)
    permission = probe("KVM read/write", lambda: os.access("/dev/kvm", os.R_OK | os.W_OK))
    lines.extend([f"- CPU virtualization flag: {flag}", f"- /dev/kvm character device: {device}",
                  f"- /dev/kvm read/write: {permission}"])
    paths = {}
    sdk_paths = {}
    for tool in TOOLS:
        paths[tool] = probe(f"{tool} PATH lookup", lambda: shutil.which(tool))
        sdk_paths[tool] = probe(f"{tool} SDK lookup", lambda: sdk_executable(tool))
        lines.append(f"- Android SDK executable {tool}: PATH={bool(paths[tool])}, SDK path={bool(sdk_paths[tool])}")

    def execute(binary, *args):
        return subprocess.run([binary, *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=20, text=True, errors="replace", check=False)

    acceleration_ok = False
    legacy_match = False
    emulator = paths["emulator"] or sdk_paths["emulator"]
    if emulator:
        result = probe("emulator acceleration check", lambda: execute(emulator, "-accel-check"))
        if result is not None:
            output = result.stdout
            match = re.search(r"(?m)^accel:[ \t]*\r?\n[ \t]*(-?\d{1,4})[ \t]*\r?$", output)
            code = int(match[1]) if match else None
            kvm_reported = bool(re.search(r"\bKVM\b", output, re.I))
            legacy_match = bool(LEGACY_ACCELERATION.search(output))
            acceleration_ok = result.returncode == 0 and code == 0 and kvm_reported
            lines.append(
                f"- Emulator acceleration check: exit={result.returncode}, status={code}, "
                f"KVM mentioned={kvm_reported}, old parser matched={legacy_match}"
            )
    else:
        lines.append("- Emulator acceleration check: NOT TESTED (emulator executable unavailable)")

    reasons = []
    if flag is False:
        reasons.append("CPU virtualization flag absent")
    if device is False:
        reasons.append("/dev/kvm character device absent")
    if device and permission is False:
        reasons.append("/dev/kvm read/write denied at runner startup")
    if missing := [tool for tool in TOOLS if not paths[tool]]:
        reasons.append("Original workflow PATH missing: " + ", ".join(missing))
    if acceleration_ok and not legacy_match:
        reasons.append("Usable acceleration rejected by the original output parser")
    if not acceleration_ok and emulator:
        reasons.append("Emulator acceleration could not be verified")
    if errors:
        reasons.append("One or more probes raised an exception")
    lines.extend(f"- Sanitized reason: {reason}" for reason in reasons)
    passed = flag is True and device is True and permission is True and not reasons
    lines.append(f"- Execution stage: preflight complete | Result: {'PASS' if passed else 'FAIL'}")
    publish(lines)
    return 0 if passed else 1


def main():
    try:
        return preflight()
    except Exception as error:
        publish([f"Execution stage: preflight reporting | {type(error).__name__} | {known_error(error)}"])
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
