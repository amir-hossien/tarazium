"""Regression checks for Settings source formats and emulator process cleanup."""
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from android_boot import hierarchy_metadata, live_group_members, png_metadata
from android_runtime import SetupFailure


def one_pixel_png():
    def chunk(kind, payload):
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload)))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00"))
            + chunk(b"IEND", b""))


class ScreenshotTests(unittest.TestCase):
    def test_valid_png_reports_dimensions_and_digest(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "screen.png"
            path.write_bytes(one_pixel_png())
            width, height, digest = png_metadata(path)
            self.assertEqual((width, height), (1, 1))
            self.assertRegex(digest, r"^[0-9a-f]{64}$")

    def test_corrupt_png_reports_checksum_failure(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "screen.png"
            data = bytearray(one_pixel_png())
            data[-1] ^= 1
            path.write_bytes(data)
            with self.assertRaisesRegex(SetupFailure, "invalid PNG checksum"):
                png_metadata(path)


class HierarchyTests(unittest.TestCase):
    def metadata(self, xml, **options):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "settings.xml"
            source.write_text(xml, encoding="utf-8")
            return hierarchy_metadata(source, **options)

    def test_native_and_appium_class_tags_identify_same_settings_state(self):
        node = 'package="com.android.settings" resource-id="android:id/title" text="Display"'
        native = self.metadata(f'<hierarchy><node class="android.widget.TextView" {node}/></hierarchy>')
        appium = self.metadata(f'<hierarchy><android.widget.TextView {node}/></hierarchy>')
        self.assertEqual(native, appium)
        self.assertEqual(appium[:2], (1, 1))

    def test_appium_hierarchy_requires_settings_nodes(self):
        with self.assertRaises(SetupFailure):
            self.metadata('<hierarchy><android.widget.TextView package="com.android.launcher3"/></hierarchy>')

    def test_custom_package_requires_and_counts_only_target_nodes(self):
        xml = ('<hierarchy><android.widget.TextView package="com.android.settings"/>'
               '<android.widget.EditText package="net.example.app"/></hierarchy>')
        self.assertEqual(self.metadata(xml, package="net.example.app")[:2], (2, 1))
        with self.assertRaisesRegex(SetupFailure, "no nodes for the target package"):
            self.metadata(xml, package="net.example.other")

    def test_rejects_malformed_xml(self):
        with self.assertRaisesRegex(SetupFailure, "not parseable XML"):
            self.metadata("<hierarchy><node></hierarchy>")

    def test_rejects_empty_hierarchy(self):
        with self.assertRaisesRegex(SetupFailure, "no Android Settings nodes"):
            self.metadata("<hierarchy/>")

    def test_rejects_arbitrary_xml_even_with_settings_package(self):
        with self.assertRaises(SetupFailure):
            self.metadata('<hierarchy><arbitrary package="com.android.settings"/></hierarchy>')
        with self.assertRaisesRegex(SetupFailure, "unexpected XML root"):
            self.metadata('<document><android.widget.TextView package="com.android.settings"/></document>')


class ProcessGroupTests(unittest.TestCase):
    def test_counts_only_live_members_of_target_group(self):
        with tempfile.TemporaryDirectory() as work:
            files = []
            for pid, state, group in ((7, "S", 8), (8, "Z", 8), (9, "R", 42)):
                status = Path(work) / str(pid)
                status.write_text(f"{pid} (a process) {state} 1 {group} 0", encoding="utf-8")
                files.append(status)
            with patch.object(Path, "glob", return_value=files):
                self.assertEqual(live_group_members(8), 1)


if __name__ == "__main__":
    unittest.main()
