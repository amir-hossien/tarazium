"""Regression checks for Google Drive's ordinary confirmation form."""
from io import BytesIO
import unittest
from urllib.parse import parse_qs, urlsplit

from android_runtime import SetupFailure
from ragham_pilot import confirmation_url, drive_download_url


DRIVE_ID = "example_file_id"


class Response(BytesIO):
    url = "https://drive.usercontent.google.com/download"


class DriveTests(unittest.TestCase):
    def test_view_url_preserves_file_identifier_and_resource_key(self):
        url, file_id = drive_download_url(f"https://drive.google.com/file/d/{DRIVE_ID}/view?resourcekey=example")
        self.assertEqual(file_id, DRIVE_ID)
        self.assertEqual(parse_qs(urlsplit(url).query),
                         {"id": [DRIVE_ID], "export": ["download"], "resourcekey": ["example"]})
        with self.assertRaises(SetupFailure):
            drive_download_url("https://drive.google.com/uc?export=download")

    def test_drive_confirmation_keeps_form_token_and_file_id(self):
        page = (f'<form id="download-form" method="get" action="/download">'
                f'<input name="id" type="hidden" value="{DRIVE_ID}">'
                '<input name="confirm" type="hidden" value="t">'
                '<input name="uuid" type="hidden" value="example"></form>')
        url = urlsplit(confirmation_url(Response(page.encode()), DRIVE_ID))
        self.assertEqual(url.hostname, "drive.usercontent.google.com")
        self.assertEqual(parse_qs(url.query), {"id": [DRIVE_ID], "confirm": ["t"], "uuid": ["example"]})
        with self.assertRaises(SetupFailure):
            confirmation_url(Response(page.replace('"/download"', '"https://example.org/download"').encode()), DRIVE_ID)
