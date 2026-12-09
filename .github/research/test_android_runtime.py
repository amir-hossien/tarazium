"""Regression tests for the CI-only Ubuntu runtime package checks."""
import io
from pathlib import Path
import tarfile
import tempfile
import unittest

from android_runtime import archive_supplies_library, official_noble_candidate, trusted_ubuntu_sources


class AptSourceTests(unittest.TestCase):
    version = "1:16.1+dfsg1-2ubuntu10.1"

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.mirrors = Path(work.name) / "apt-mirrors.txt"
        self.mirrors.write_text(
            "# GitHub Ubuntu 24.04 mirrors\n"
            "http://azure.archive.ubuntu.com/ubuntu/\tpriority:1\n"
            "https://archive.ubuntu.com/ubuntu/\tpriority:2\n"
            "https://security.ubuntu.com/ubuntu/\tpriority:3\n",
            encoding="utf-8",
        )
        self.indirect = f"mirror+file:{self.mirrors}"
        self.direct = "https://archive.ubuntu.com/ubuntu"

    def policy(self, *rows):
        return f"  Candidate: {self.version}\n  Version table:\n     {self.version} 500\n" + "\n".join(rows)

    def source(self, uri, suite="noble", component="main"):
        return (f"# Ubuntu repositories\n\nTypes: deb\nURIs: {uri}\nSuites: {suite}\n"
                f"Components: {component}\nSigned-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n")

    def test_trusted_direct_policy_and_source(self):
        self.assertTrue(official_noble_candidate(
            self.policy(f"        500 {self.direct} noble-updates/main amd64 Packages"),
            self.version, self.mirrors,
        ))
        self.assertTrue(trusted_ubuntu_sources(self.source(self.direct), self.mirrors))

    def test_trusted_runner_mirror_policy_and_source(self):
        for uri in (self.indirect, self.indirect + "/"):
            with self.subTest(uri=uri):
                self.assertTrue(official_noble_candidate(
                    self.policy(f"        500 {uri} noble-security/main amd64 Packages"),
                    self.version, self.mirrors,
                ))
        source = self.source(self.indirect, "noble noble-updates noble-backports",
                             "main restricted universe multiverse")
        self.assertTrue(trusted_ubuntu_sources(source + "\n" + self.source(self.indirect, "noble-security"),
                                               self.mirrors))

    def test_malformed_mirror_list_fails_closed(self):
        policy = self.policy(f"        500 {self.indirect} noble/main amd64 Packages")
        for content in ("", "# no active mirrors", f"{self.direct} invalid:1", f"{self.direct} priority:abc"):
            with self.subTest(content=content):
                self.mirrors.write_text(content, encoding="utf-8")
                self.assertFalse(official_noble_candidate(policy, self.version, self.mirrors))
        self.mirrors.unlink()
        self.assertFalse(official_noble_candidate(policy, self.version, self.mirrors))

    def test_untrusted_or_malformed_policy_rows_fail_closed(self):
        for row in (
            "500 https://external.example/ubuntu noble/main amd64 Packages",
            f"500 {self.direct} jammy/main amd64 Packages",
            f"500 {self.direct} noble/external amd64 Packages",
            f"500 {self.direct} noble/main arm64 Packages",
            f"500 mirror+file:{self.mirrors}.other noble/main amd64 Packages",
            f"500 {self.direct} noble/main",
        ):
            with self.subTest(row=row):
                self.assertFalse(official_noble_candidate(
                    self.policy(f"        500 {self.direct} noble/main amd64 Packages", f"        {row}"),
                    self.version, self.mirrors,
                ))

    def test_untrusted_mirror_and_deb822_configuration_fail_closed(self):
        self.mirrors.write_text(f"{self.direct}\nhttps://external.example/ubuntu\n", encoding="utf-8")
        for source in (
            self.source(self.indirect),
            self.source(self.direct, "jammy"),
            self.source(self.direct, component="external"),
            self.source(self.direct) + "Trusted: yes\n",
            self.source(self.direct) + "\n" + self.source("https://external.example/ubuntu"),
        ):
            with self.subTest(source=source):
                self.assertFalse(trusted_ubuntu_sources(source, self.mirrors))


class LibraryArchiveTests(unittest.TestCase):
    def archive(self, link_target):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w") as archive:
            library = tarfile.TarInfo("./usr/lib/x86_64-linux-gnu/libpulse.so.0.24.2")
            library.size = 3
            archive.addfile(library, io.BytesIO(b"ELF"))
            link = tarfile.TarInfo("./usr/lib/x86_64-linux-gnu/libpulse.so.0")
            link.type = tarfile.SYMTYPE
            link.linkname = link_target
            archive.addfile(link)
        data.seek(0)
        return tarfile.open(fileobj=data)

    def test_valid_relative_package_symlink(self):
        with self.archive("libpulse.so.0.24.2") as payload:
            self.assertTrue(archive_supplies_library(payload, "libpulse.so.0"))

    def test_invalid_missing_escape_and_loop_symlinks(self):
        for target in ("missing.so", "../../../tmp/libpulse.so", "libpulse.so.0"):
            with self.subTest(target=target), self.archive(target) as payload:
                self.assertFalse(archive_supplies_library(payload, "libpulse.so.0"))


if __name__ == "__main__":
    unittest.main()
