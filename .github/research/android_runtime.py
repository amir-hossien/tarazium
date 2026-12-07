"""Diagnose the official Linux Emulator launcher and repair verified runtime gaps."""
import gzip
import os
import posixpath
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tarfile
import time
from urllib.request import urlopen
import xml.etree.ElementTree as ET

from android_preflight import known_error

SONAME = r"lib[A-Za-z0-9_+.-]+\.so(?:\.[A-Za-z0-9_+.-]+)?"
LOADER_MISSING = re.compile(rf"error while loading shared libraries: ({SONAME}): cannot open shared object file: No such file or directory")
LDD_MISSING = re.compile(rf"(?m)^\s*({SONAME})\s+=>\s+not found\s*$")
VERSION = re.compile(r"\bAndroid emulator version\s+([0-9]+(?:\.[0-9]+)+(?:[-+][A-Za-z0-9.-]+)?)", re.I)
PROVIDERS = {
    "libX11.so.6": "libx11-6", "libxcb.so.1": "libxcb1",
    "libX11-xcb.so.1": "libx11-xcb1", "libXcomposite.so.1": "libxcomposite1",
    "libXdamage.so.1": "libxdamage1", "libXcursor.so.1": "libxcursor1",
    "libXi.so.6": "libxi6", "libXinerama.so.1": "libxinerama1",
    "libXrandr.so.2": "libxrandr2", "libXtst.so.6": "libxtst6",
    "libasound.so.2": "libasound2t64", "libpulse.so.0": "libpulse0",
    "libnss3.so": "libnss3", "libnspr4.so": "libnspr4",
    "libGL.so.1": "libgl1", "libEGL.so.1": "libegl1", "libGLU.so.1": "libglu1-mesa",
    "libxcb-cursor.so.0": "libxcb-cursor0", "libxcb-xinerama.so.0": "libxcb-xinerama0",
    "libxkbcommon-x11.so.0": "libxkbcommon-x11-0", "libxkbcommon.so.0": "libxkbcommon0",
    "libdbus-1.so.3": "libdbus-1-3", "libdrm.so.2": "libdrm2",
    "libusb-1.0.so.0": "libusb-1.0-0", "libstdc++.so.6": "libstdc++6",
    "libglib-2.0.so.0": "libglib2.0-0t64", "libfontconfig.so.1": "libfontconfig1",
}
MAX_REMEDIATIONS = 3


class SetupFailure(Exception):
    """Carries a pre-sanitized diagnostic for public CI output."""


def safe_output(output):
    """Reconstruct actionable lines using constrained names and known message forms."""
    messages = []
    for line in output.splitlines():
        if match := LOADER_MISSING.search(line):
            messages.append(f"error while loading shared libraries: {match[1]}: cannot open shared object file: No such file or directory")
        elif match := LDD_MISSING.fullmatch(line):
            messages.append(f"{match[1]} => not found")
        elif match := VERSION.search(line):
            messages.append(f"Android emulator version {match[1]}")
        elif match := re.search(r"version [`']((?:GLIBC|GLIBCXX|CXXABI)_[0-9.]+)' not found", line):
            messages.append(f"Required runtime symbol version {match[1]} not found")
        elif match := re.search(r"\b((?:qemu-system-[a-zA-Z0-9_-]+|qemu-img|emulator(?:64-[a-zA-Z0-9_-]+)?|ld-linux-[a-zA-Z0-9_.-]+))(?=['\":\s]|$)", line):
            lowered = line.lower()
            for reason in ("no such file or directory", "permission denied", "not found",
                           "could not launch", "cannot execute", "exec format error"):
                if reason in lowered:
                    messages.append(f"{match[1]}: {reason}")
                    break
        elif re.fullmatch(r"(?i)KVM\s*\(version [0-9]+\) is installed and usable\.?", line.strip()):
            messages.append(line.strip())
    return "; ".join(dict.fromkeys(messages)) or "no recognized diagnostic lines"


def execute(report, stage, identifier, *command, seconds=25, input_text=None, cwd=None, library_path=None):
    start = time.monotonic()
    environment = {**os.environ, "LC_ALL": "C"}
    if library_path:
        environment["LD_LIBRARY_PATH"] = library_path
    try:
        result = subprocess.run(
            command, input=input_text, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, errors="replace", timeout=seconds, check=False, cwd=cwd,
            env=environment,
        )
    except (OSError, subprocess.SubprocessError) as error:
        report.append(f"- {stage} | {identifier} | {time.monotonic() - start:.2f}s | "
                      f"{type(error).__name__}: {known_error(error)}")
        for stream in ("stdout", "stderr"):
            output = getattr(error, stream, None)
            if isinstance(output, bytes):
                output = output.decode(errors="replace")
            if output:
                report.append(f"  - {stream}: {safe_output(output)}")
        raise
    report.append(f"- {stage} | {identifier} | exit {result.returncode} | {time.monotonic() - start:.2f}s")
    for stream in ("stdout", "stderr"):
        if output := getattr(result, stream):
            report.append(f"  - {stream}: {safe_output(output)}")
    return result


def package_revisions(report, sdk, sdkmanager):
    properties = sdk / "emulator/source.properties"
    if properties.is_file():
        match = re.search(r"(?m)^Pkg\.Revision\s*=\s*([0-9]+(?:\.[0-9]+)+)\s*$",
                          properties.read_text(encoding="utf-8"))
        if match:
            report.append(f"- source.properties Emulator revision: {match[1]}")

    metadata = sdk / "emulator/package.xml"
    if metadata.is_file():
        try:
            revision = ET.parse(metadata).getroot().find(".//{*}localPackage/{*}revision")
            if revision is not None:
                parts = [revision.findtext(f"{{*}}{part}") for part in ("major", "minor", "micro")]
                if all(value and value.isdecimal() for value in parts):
                    report.append(f"- package.xml Emulator revision: {'.'.join(parts)}")
        except ET.ParseError:
            report.append("- package.xml malformed")

    result = execute(report, "SDK metadata", "sdkmanager --list_installed", str(sdkmanager),
                     f"--sdk_root={sdk}", "--list_installed", seconds=35)
    match = re.search(r"(?m)^\s*emulator\s*\|\s*([0-9]+(?:\.[0-9]+)+)\s*\|", result.stdout)
    if match:
        report.append(f"- SDK Manager installed Emulator revision: {match[1]}")


def bundled_library_path(emulator):
    return ":".join(str(path) for path in (emulator.parent / "lib64", emulator.parent / "lib64/qt/lib")
                    if path.is_dir())


def inspect_binaries(report, emulator):
    unresolved = set()
    def inspect(identifier, *command, library_path=None):
        if not shutil.which(command[0]):
            report.append(f"- ELF inspection | {identifier} | executable unavailable")
            return None
        try:
            result = execute(report, "ELF inspection", identifier, *command, library_path=library_path)
            return result.stdout if result.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None  # The failed supplemental probe was already recorded.

    machine = inspect("uname -m", "uname", "-m")
    if machine and machine.strip() in {"x86_64", "aarch64"}:
        report.append(f"- Runner architecture: {machine.strip()}")
    targets = [emulator, emulator.parent / "qemu/linux-x86_64/qemu-system-x86_64"]
    for target in targets:
        name = target.name
        if not target.is_file():
            report.append(f"- Expected launcher component absent: {name}")
            continue
        description = inspect(f"file {name}", "file", "-b", str(target)) or ""
        if match := re.search(r"ELF (32|64)-bit.*?\b(x86-64|ARM aarch64|Intel 80386)\b", description):
            report.append(f"- {name}: ELF {match[1]}-bit {match[2]}, mode {target.stat().st_mode & 0o777:04o}")
        headers = inspect(f"readelf -l {name}", "readelf", "-l", str(target)) or ""
        if match := re.search(r"Requesting program interpreter:\s*(/[A-Za-z0-9_./+-]+)\]", headers):
            interpreter = Path(match[1])
            report.append(f"- {name} interpreter: {interpreter.name}, present={interpreter.is_file()}")
        needed = inspect(f"objdump -p {name}", "objdump", "-p", str(target)) or ""
        sonames = re.findall(rf"(?m)^\s*NEEDED\s+({SONAME})\s*$", needed)
        if sonames:
            report.append(f"- {name} direct dependencies: {', '.join(sonames)}")
        links = inspect(f"ldd {name}", "ldd", str(target),
                        library_path=bundled_library_path(emulator) if target != emulator else None)
        if links is not None:
            unresolved.update(LDD_MISSING.findall(links))
    return unresolved


def ubuntu_candidates(soname):
    if soname in PROVIDERS:
        return [PROVIDERS[soname]]
    # Contents is discovery only. APT and the archive contents separately verify any candidate.
    url = "https://archive.ubuntu.com/ubuntu/dists/noble/Contents-amd64.gz"
    deadline = time.monotonic() + 40
    matches = set()
    with urlopen(url, timeout=12) as response, gzip.GzipFile(fileobj=response) as index:
        for record in index:
            if time.monotonic() > deadline:
                raise SetupFailure("Timed out searching the official Ubuntu Noble package contents")
            fields = record.decode(errors="replace").split()
            if len(fields) == 2 and fields[0].startswith(("usr/lib/x86_64-linux-gnu/", "lib/x86_64-linux-gnu/")):
                if Path(fields[0]).name == soname:
                    matches.update(name.rsplit("/", 1)[-1] for name in fields[1].split(","))
    return sorted(name for name in matches if re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", name))


NOBLE_SUITES = {"noble", "noble-updates", "noble-security", "noble-backports"}
UBUNTU_COMPONENTS = {"main", "restricted", "universe", "multiverse"}
RUNNER_MIRRORS = Path("/etc/apt/apt-mirrors.txt")
UBUNTU_SOURCES = Path("/etc/apt/sources.list.d/ubuntu.sources")
UBUNTU_URL = re.compile(r"https?://(?:[a-z0-9-]+\.)*ubuntu\.com/ubuntu/?")


def trusted_ubuntu_uri(uri, mirror_list):
    if UBUNTU_URL.fullmatch(uri):
        return True
    # APT can normalize the mirror method URI with a trailing slash in policy output.
    if uri.rstrip("/") != f"mirror+file:{mirror_list}":
        return False
    try:
        records = [line.split() for line in mirror_list.read_text(encoding="utf-8").splitlines()
                   if line.strip() and not line.lstrip().startswith("#")]
    except (OSError, UnicodeError):
        return False
    return bool(records) and all(
        UBUNTU_URL.fullmatch(record[0])
        and (len(record) == 1 or (len(record) == 2 and re.fullmatch(r"priority:[0-9]+", record[1])))
        for record in records
    )


def trusted_ubuntu_sources(text, mirror_list=RUNNER_MIRRORS):
    """Validate all configured sources before APT resolves transitive dependencies."""
    uncommented = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    sections = re.split(r"(?:\n[ \t]*){2,}", uncommented.strip())
    for section in sections:
        fields = {}
        for line in section.splitlines():
            key, separator, value = line.partition(":")
            if not separator or key in fields or key not in {
                "Types", "URIs", "Suites", "Components", "Signed-By", "Architectures",
            }:
                return False
            fields[key] = value.split()
        if not fields:
            return False
        if fields.get("Types") != ["deb"] or fields.get("Signed-By") != [
            "/usr/share/keyrings/ubuntu-archive-keyring.gpg"
        ]:
            return False
        if not fields.get("Suites") or not set(fields["Suites"]) <= NOBLE_SUITES:
            return False
        if not fields.get("Components") or not set(fields["Components"]) <= UBUNTU_COMPONENTS:
            return False
        if not fields.get("URIs") or not all(trusted_ubuntu_uri(uri, mirror_list) for uri in fields["URIs"]):
            return False
    return True


def official_noble_candidate(policy, version, mirror_list=RUNNER_MIRRORS):
    """Validate the selected version's package-index rows, ignoring the dpkg status row."""
    candidate = re.search(
        rf"(?m)^[ \t]*(?:\*\*\*[ \t]*)?{re.escape(version)}[ \t]+\d+[ \t]*\n"
        r"((?:[ \t]+\d+[ \t]+[^\n]*\n?)*)",
        policy,
    )
    if not candidate:
        return False
    rows = [line.split()[1:] for line in candidate[1].splitlines()]
    sources = [row for row in rows if row != ["/var/lib/dpkg/status"]]
    for row in sources:
        if len(row) != 4 or row[2:] != ["amd64", "Packages"]:
            return False
        uri, distribution = row[:2]
        suite, _, component = distribution.partition("/")
        if suite not in NOBLE_SUITES or component not in UBUNTU_COMPONENTS:
            return False
        if not trusted_ubuntu_uri(uri, mirror_list):
            return False
    return bool(sources)


def archive_supplies_library(payload, soname):
    """Verify a regular library or an in-package link to one, without extracting the archive."""
    members = {posixpath.normpath(member.name): member for member in payload}
    for directory in ("usr/lib/x86_64-linux-gnu", "lib/x86_64-linux-gnu"):
        path = f"{directory}/{soname}"
        seen = set()
        while path in members and path not in seen:
            seen.add(path)
            member = members[path]
            if member.isfile():
                return member.size > 0
            if member.issym():
                path = posixpath.normpath(posixpath.join(posixpath.dirname(path), member.linkname))
            elif member.islnk():
                path = posixpath.normpath(member.linkname)
            else:
                break
            if posixpath.dirname(path) != directory:
                break
    return False


def repair(report, soname, refresh):
    apt_sources = ("-o", f"Dir::Etc::sourcelist={UBUNTU_SOURCES}",
                   "-o", "Dir::Etc::sourceparts=-")
    release = Path("/etc/os-release").read_text(encoding="utf-8")
    if not re.search(r'(?m)^ID="?ubuntu"?$', release) or not re.search(r'(?m)^VERSION_CODENAME="?noble"?$', release):
        raise SetupFailure("Runtime package remediation is restricted to Ubuntu Noble")
    machine = execute(report, "package resolution", "dpkg --print-architecture", "dpkg", "--print-architecture")
    if machine.stdout.strip() != "amd64":
        raise SetupFailure("Runtime package remediation is restricted to amd64")
    if not trusted_ubuntu_sources(UBUNTU_SOURCES.read_text(encoding="utf-8")):
        raise SetupFailure("Runner Ubuntu repository configuration could not be verified")
    if refresh:
        update = execute(report, "package resolution", "apt-get update Ubuntu sources", "sudo", "-n",
                         "apt-get", *apt_sources, "update", seconds=90)
        if update.returncode:
            raise SetupFailure("Could not refresh the official Ubuntu Noble package index")
    candidates = ubuntu_candidates(soname)
    if len(candidates) != 1:
        raise SetupFailure(f"No unambiguous official Ubuntu Noble package found for {soname}")
    package = candidates[0]
    execute(report, "package resolution", f"dpkg-query {package}", "dpkg-query", "-W", package)
    policy = execute(report, "package resolution", f"apt-cache policy {package}", "apt-cache", *apt_sources, "policy", package)
    match = re.search(r"(?m)^\s*Candidate:\s*([a-zA-Z0-9.+:~_-]+)\s*$", policy.stdout)
    if not match:
        raise SetupFailure(f"No APT candidate exists for {package}")
    version = match[1]
    if not official_noble_candidate(policy.stdout, version):
        raise SetupFailure(f"APT candidate for {package} is not from a verified Ubuntu Noble source")
    with tempfile.TemporaryDirectory() as work:
        download = execute(report, "package verification", f"apt-get download {package}", "apt-get",
                           *apt_sources, "download", f"{package}={version}", seconds=60, cwd=work)
        archives = list(Path(work).glob("*.deb"))
        if download.returncode or len(archives) != 1:
            raise SetupFailure(f"Could not download the verified Ubuntu package {package}")
        archive = archives[0]
        metadata = execute(report, "package verification", f"dpkg-deb fields {package}",
                           "dpkg-deb", "--field", str(archive), "Package", "Version", "Architecture")
        fields = dict(line.split(": ", 1) for line in metadata.stdout.splitlines() if ": " in line)
        if metadata.returncode or fields != {"Package": package, "Version": version, "Architecture": "amd64"}:
            raise SetupFailure("Downloaded Ubuntu package metadata does not match the verified candidate")
        archive_data = Path(work) / "package.tar"
        with archive_data.open("wb") as stream:
            contents = subprocess.run(
                ["dpkg-deb", "--fsys-tarfile", str(archive)], stdout=stream, stderr=subprocess.PIPE,
                timeout=25, check=False,
            )
        report.append(f"- package verification | dpkg-deb --fsys-tarfile {package} | exit {contents.returncode}")
        if contents.returncode:
            raise SetupFailure(f"Could not inspect the verified Ubuntu package {package}")
        with tarfile.open(archive_data) as payload:
            if not archive_supplies_library(payload, soname):
                raise SetupFailure(f"Ubuntu package {package} does not supply {soname} as a valid file or link")
        report.append(f"- Remediation: official Ubuntu Noble {package} {version} provides {soname}")
        result = execute(report, "runtime remediation", f"apt-get install {package}", "sudo", "-n",
                         "apt-get", *apt_sources, "install", "-y", "--no-install-recommends",
                         str(archive), seconds=95)
        if result.returncode:
            raise SetupFailure(f"Installation failed for Ubuntu package {package}")
    installed = execute(report, "package verification", f"dpkg-query installed {package}",
                        "dpkg-query", "-W", "-f=${Status}\t${Version}", package)
    if installed.returncode or installed.stdout.strip() != f"install ok installed\t{version}":
        raise SetupFailure(f"dpkg did not verify installation of {package} {version}")
    report.append(f"- Remediation result: {package} {version} installed")


def verify_runtime(report, emulator):
    unresolved = inspect_binaries(report, emulator)
    repaired = set()
    library_path = None
    refreshed = False
    for attempt in range(MAX_REMEDIATIONS + 1):
        version = execute(report, "launcher version", "emulator -version", str(emulator), "-version",
                          library_path=library_path)
        output = version.stdout + "\n" + version.stderr
        if version.returncode == 0:
            match = VERSION.search(output)
            if not match:
                raise SetupFailure("Launcher executed successfully but Emulator version was not identified")
            report.append(f"- Emulator version: {match[1]} (process exit 0)")
            if unresolved:
                report.append(f"- Additional ELF dependencies reported unresolved by ldd: {', '.join(sorted(unresolved))}")
            else:
                report.append("- No unresolved dependencies reported by available ldd probes")
            return library_path
        missing = LOADER_MISSING.search(output)
        if not missing:
            raise SetupFailure(f"Emulator launcher exited {version.returncode}; no verified missing library to remediate")
        soname = missing[1]
        if attempt == MAX_REMEDIATIONS or soname in repaired:
            raise SetupFailure(f"Emulator still reports missing {soname}; stopping bounded remediation")
        report.append(f"- Confirmed launcher failure: {soname} missing; ldd corroborated={soname in unresolved}")
        bundle = bundled_library_path(emulator)
        if not library_path and any((Path(directory) / soname).is_file() for directory in bundle.split(":") if directory):
            library_path = bundle
            report.append(f"- Remediation: expose official SDK bundled library directories to the Emulator for {soname}")
        else:
            repair(report, soname, refresh=not refreshed)
            refreshed = True
        repaired.add(soname)
        unresolved = inspect_binaries(report, emulator)
        backend = emulator.parent / "qemu/linux-x86_64/qemu-system-x86_64"
        links = execute(report, "dependency recheck", f"ldd confirms {soname}", "ldd", str(backend),
                        library_path=bundled_library_path(emulator))
        resolved = links.returncode == 0 and bool(re.search(
            rf"(?m)^\s*{re.escape(soname)}\s+=>\s+/\S+\s+\(", links.stdout
        ))
        report.append(f"- Dependency recheck: {soname} resolved by QEMU ldd={resolved}")
        if not resolved:
            raise SetupFailure(f"The QEMU dependency check did not confirm {soname} was resolved")
