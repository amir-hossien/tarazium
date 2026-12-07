"""Install only the official emulator package and verify KVM acceleration."""
import grp
import os
from pathlib import Path
import pwd
import re
import stat

from android_preflight import known_error, publish
from android_runtime import SetupFailure, execute, package_revisions, verify_runtime

KVM = Path("/dev/kvm")
KVM_RULE = 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"\n'


class Diagnostics(list):
    def append(self, line):
        super().append(line)
        publish([line])


def inspect_kvm():
    info = KVM.stat()
    if not stat.S_ISCHR(info.st_mode):
        raise SetupFailure("/dev/kvm exists but is not a character device")
    owner = pwd.getpwuid(info.st_uid).pw_name
    group = grp.getgrgid(info.st_gid).gr_name
    mode = stat.S_IMODE(info.st_mode)
    access = os.access(KVM, os.R_OK | os.W_OK)
    # Account names on this disposable VM are reduced to role labels.
    return f"owner={'root' if owner == 'root' else 'non-root'}, group={'kvm' if group == 'kvm' else 'other'}, mode={mode:04o}, job user read/write={access}", access


def find_sdk():
    for variable in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        if not (root := os.environ.get(variable)):
            continue
        sdk = Path(root)
        cli = sdk / "cmdline-tools"
        candidates = [cli / "latest/bin/sdkmanager", *sorted(cli.glob("*/bin/sdkmanager")), sdk / "tools/bin/sdkmanager"]
        for candidate in candidates:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return sdk, candidate, variable
    raise SetupFailure("No executable sdkmanager found at either configured Android SDK location")


def installation_reason(output):
    text = output.lower()
    for markers, reason in (
        (("license", "not accepted"), "The emulator package license was not accepted"),
        (("failed to find package",), "The SDK repository did not offer the emulator package"),
        (("failed to download",), "SDK Manager could not download the emulator package"),
        (("no space left",), "The runner ran out of disk space"),
        (("permission denied",), "SDK Manager reported a permission error"),
        (("unknownhost",), "SDK Manager could not resolve the SDK repository host"),
        (("java", "not found"), "SDK Manager could not find Java"),
    ):
        if all(marker in text for marker in markers):
            return reason
    return "SDK Manager exited unsuccessfully without a recognized safe reason"


def interpret_acceleration(result):
    lines = result.stdout.splitlines()
    markers = [i for i, line in enumerate(lines) if line.strip() == "accel:"]
    code = None
    if len(markers) >= 1 and markers[0] + 1 < len(lines):
        value = lines[markers[0] + 1].strip()
        if re.fullmatch(r"-?\d{1,4}", value):
            code = int(value)
    message = " ".join(line.lower() for line in lines if line.strip() != "accel:")
    if "permission denied" in message:
        outcome = "KVM permission denied"
    elif "requires a cpu" in message:
        outcome = "CPU virtualization unavailable to the emulator"
    elif re.search(r"\bkvm\b", message) and re.search(r"\busable\b", message) and not re.search(
        r"\b(?:not|isn't)\s+(?:(?:installed|available)\s+(?:and|or)\s+)?usable\b", message
    ):
        outcome = "KVM reported usable"
    else:
        outcome = "No positive KVM usability result"
    return code, outcome


def main(after_acceleration=None):
    report = Diagnostics()
    report.append("## Android Emulator startup and KVM diagnostics")
    stage = "resolve Android SDK"
    try:
        sdk, sdkmanager, source = find_sdk()
        report.append(f"- SDK resolved from {source}, explicit sdkmanager executable available")

        stage = "inspect CPU virtualization"
        flags = Path("/proc/cpuinfo").read_text(encoding="utf-8")
        has_virtualization = bool(re.search(r"(?m)^flags\s*:.*\b(?:vmx|svm)\b", flags))
        report.append(f"- CPU virtualization flag: {has_virtualization}")
        if not has_virtualization:
            raise SetupFailure("The runner CPU does not expose a virtualization flag")

        stage = "inspect KVM before setup"
        before, _ = inspect_kvm()
        report.append(f"- /dev/kvm before setup: {before}")

        stage = "apply documented KVM udev rule"
        for command, contents in (
            (("sudo", "-n", "tee", "/etc/udev/rules.d/99-kvm4all.rules"), KVM_RULE),
            (("sudo", "-n", "udevadm", "control", "--reload-rules"), None),
            (("sudo", "-n", "udevadm", "trigger", "--name-match=kvm"), None),
            (("sudo", "-n", "udevadm", "settle", "--timeout=15"), None),
        ):
            result = execute(report, stage, " ".join(command[2:4]), *command, input_text=contents)
            if result.returncode:
                raise SetupFailure(f"Documented KVM setup command {' '.join(command[2:4])} exited {result.returncode}")

        stage = "verify KVM access"
        after, access = inspect_kvm()
        report.append(f"- /dev/kvm after setup: {after}")
        if not access:
            raise SetupFailure("The job user still lacks /dev/kvm read/write after applying the udev rule")
        # A successful open tests effective access, including device restrictions beyond mode bits.
        descriptor = os.open(KVM, os.O_RDWR | os.O_CLOEXEC)
        os.close(descriptor)
        report.append("- /dev/kvm read/write open: PASS")

        stage = "install official emulator package"
        emulator = sdk / "emulator" / "emulator"
        if not emulator.is_file() or not os.access(emulator, os.X_OK):
            result = execute(report, stage, "sdkmanager --install emulator", str(sdkmanager),
                             f"--sdk_root={sdk}", "--install", "emulator", input_text="", seconds=240)
            if result.returncode:
                raise SetupFailure(installation_reason(result.stdout + "\n" + result.stderr))
        if not emulator.is_file() or not os.access(emulator, os.X_OK):
            raise SetupFailure("The explicit official Emulator executable is missing or not executable")
        report.append("- Official Android Emulator installed: PASS")
        stage = "verify installed SDK metadata"
        package_revisions(report, sdk, sdkmanager)

        stage = "diagnose and verify emulator launcher"
        library_path = verify_runtime(report, emulator)

        stage = "verify emulator acceleration"
        _, access = inspect_kvm()
        if not access:
            raise SetupFailure("The job user lost /dev/kvm read/write access before acceleration verification")
        descriptor = os.open(KVM, os.O_RDWR | os.O_CLOEXEC)
        os.close(descriptor)
        report.append("- /dev/kvm read/write open before acceleration check: PASS")
        result = execute(report, stage, "emulator -accel-check", str(emulator), "-accel-check",
                         library_path=library_path)
        code, outcome = interpret_acceleration(result)
        report.append(f"- Emulator acceleration check: process exit={result.returncode}, acceleration status={code}, {outcome}")
        if result.returncode != 0 or code != 0 or outcome != "KVM reported usable":
            raise SetupFailure("The emulator did not confirm usable KVM acceleration")
        if after_acceleration is not None:
            stage = "Android boot and Settings smoke test"
            after_acceleration(report, sdk, sdkmanager, emulator, library_path)
        report.append("- Overall result: PASS")
        return 0
    except Exception as error:
        reason = str(error) if isinstance(error, SetupFailure) else known_error(error)
        report.append(f"- Failure at {stage}: {type(error).__name__} | {reason}")
        report.append("- Overall result: FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
