"""One authorized first-launch observation. Raw app output stays in runner scratch."""
import hashlib
import json
from html.parser import HTMLParser
from http.cookiejar import CookieJar
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, build_opener
import xml.etree.ElementTree as ET

from android_acceleration import main
from android_appium import ELEMENT, run_appium, save_screenshot, webdriver
from android_boot import SERIAL, boot_settings, hierarchy_metadata
from android_runtime import SetupFailure

PACKAGE = "net.ragham.booking"
VERSION = "4.29.1"
DRIVE_HOSTS = {"drive.google.com", "drive.usercontent.google.com"}
SIZE = 35310291
DIGEST = "cdfb41e67939f7bb1a00a434c544ab191d74d29a6d4aa049f726d2e3f08c656e"
LABELS = {
    "sign in", "log in", "verify", "phone number", "continue", "next", "skip",
    "ثبت نام", "ثبت‌نام", "ورود", "تأیید", "تایید", "شماره موبایل",
    "شماره تلفن", "ادامه", "بعدی", "رد کردن", "خوش آمدید",
    "کد تایید", "کد تأیید", "شماره همراه", "شماره تلفن همراه", "ورود به رقم",
    "رد شدن", "شروع", "حساب کاربری", "سبد خرید", "تنظیمات",
    "مشتریان", "محصولات", "گزارش‌ها", "فاکتورها", "اشتراک",
    "sign up", "welcome", "settings", "customers", "products", "reports", "subscription",
    "update", "update required", "try again", "retry", "loading", "no internet connection",
    "ok", "cancel", "close", "later", "onboarding", "privacy policy", "terms of use",
    "به‌روزرسانی", "بروزرسانی", "به روز رسانی", "بروز رسانی", "نسخه جدید",
    "تلاش مجدد", "دوباره تلاش کنید", "در حال بارگذاری", "در حال بررسی",
    "اتصال به اینترنت", "عدم اتصال به اینترنت", "خطا", "خروج", "انصراف",
    "باشه", "بستن", "بعدا", "رد کردن آموزش", "ورود یا ثبت نام", "خوش آمدید به رقم",
    "قوانین و مقررات", "حریم خصوصی", "فعال‌سازی", "خرید اشتراک", "پرداخت",
}


class HTTPSRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        if urlsplit(new_url).scheme != "https":
            raise SetupFailure("The APK download redirected away from HTTPS")
        return super().redirect_request(request, response, code, message, headers, new_url)


class ConfirmationForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.action = None
        self.fields = {}
        self.in_form = False

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "form" and attrs.get("id") == "download-form":
            self.action = attrs.get("action")
            self.in_form = attrs.get("method", "get").lower() == "get"
        elif tag == "input" and self.in_form and attrs.get("type") == "hidden":
            if attrs.get("name") in {"id", "export", "confirm", "uuid", "resourcekey"}:
                self.fields[attrs["name"]] = attrs.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.in_form = False


def drive_download_url(url):
    parts = urlsplit(url)
    if parts.hostname not in DRIVE_HOSTS:
        return url, None
    file_id = parse_qs(parts.query).get("id", [None])[0]
    if match := re.fullmatch(r"/file/d/([^/]+)/(?:view|preview)/?", parts.path):
        file_id = match[1]
    if not file_id or not re.fullmatch(r"[A-Za-z0-9_-]+", file_id):
        raise SetupFailure("Google Drive link does not contain a valid file identifier")
    if parts.path in {"/uc", "/download"}:
        return url, file_id
    params = {"id": file_id, "export": "download"}
    if key := parse_qs(parts.query).get("resourcekey"):
        params["resourcekey"] = key[0]
    return "https://drive.google.com/uc?" + urlencode(params), file_id


def confirmation_url(response, file_id):
    if not file_id or urlsplit(response.url).hostname not in DRIVE_HOSTS:
        raise SetupFailure("The download returned HTML instead of an APK")
    form = ConfirmationForm()
    form.feed(response.read(256 * 1024).decode("utf-8", errors="replace"))
    action = urlsplit(urljoin(response.url, form.action or ""))
    if (action.scheme != "https" or action.netloc not in DRIVE_HOSTS
            or action.path not in {"/uc", "/download"}
            or form.fields.get("id") != file_id or not form.fields.get("confirm")):
        raise SetupFailure("Google Drive did not return a recognized confirmation for the approved file")
    return action._replace(query=urlencode(form.fields), fragment="").geturl()


def download_apk(url, path):
    if urlsplit(url).scheme != "https":
        raise SetupFailure("An approved HTTPS download secret is required")
    digest = hashlib.sha256()
    opener = build_opener(HTTPSRedirectHandler(), HTTPCookieProcessor(CookieJar()))
    url, file_id = drive_download_url(url)
    with opener.open(url, timeout=45) as response:
        if response.headers.get_content_type() == "text/html":
            url = confirmation_url(response, file_id)
            print("Google Drive download confirmation recognized.", flush=True)
        else:
            url = None
            write_apk(response, path, digest)
    if url is not None:
        with opener.open(url, timeout=45) as response:
            if response.headers.get_content_type() == "text/html":
                raise SetupFailure("Google Drive confirmation returned HTML instead of an APK")
            write_apk(response, path, digest)


def write_apk(response, path, digest):
    count = 0
    with path.open("wb") as output:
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
    native = sorted(set(re.findall(r"'(arm64-v8a|armeabi-v7a|x86|x86_64|riscv64)'", abi[1])))
    if re.search(r"(?m)^(uses-split:|package:.*\bsplit=)", badging):
        raise SetupFailure("APK metadata declares a split or split dependency")
    report.append(f"- Signed APK metadata: {PACKAGE} {VERSION}, minSdk {minimum[1]}, ABIs {', '.join(native)}")
    report.append("- APK badging showed no split declaration or uses-split dependency")


def safe_label(value):
    label = (value or "").strip().casefold()
    if not label:
        return "empty"
    return label if label in LABELS else "present (redacted)"


def node_metadata(node):
    class_name = node.get("class") or node.tag
    resource = node.get("resource-id") or ""
    bounds = node.get("bounds") or ""
    return {
        "class": class_name if re.fullmatch(
            r"(?:android\.|androidx\.|net\.ragham\.booking\.)[A-Za-z][A-Za-z0-9_.$]{0,110}", class_name
        ) else "redacted",
        "resource_id": resource if re.fullmatch(
            r"(?:android|net\.ragham\.booking):id/[a-zA-Z_][a-zA-Z0-9_]{0,75}", resource
        ) else ("present (redacted)" if resource else "empty"),
        "text": safe_label(node.get("text")),
        "content_description": safe_label(node.get("content-desc")),
        "bounds": bounds if re.fullmatch(r"(?:\[-?\d{1,5},-?\d{1,5}\]){2}", bounds) else "unavailable",
        "enabled": node.get("enabled") == "true",
        "clickable": node.get("clickable") == "true",
    }


def report_clickable(report, root, controls):
    if len(controls) != 1:
        report.append("- Clickable metadata withheld because the app does not have exactly one clickable node")
        return
    parents = {child: parent for parent in root.iter() for child in parent}
    control = controls[0]
    chain = []
    parent = parents.get(control)
    while parent is not None and parent is not root and len(chain) < 4:
        chain.append(node_metadata(parent))
        parent = parents.get(parent)
    report.append("- Clickable metadata: " + json.dumps(node_metadata(control), ensure_ascii=False))
    report.append("- Clickable parents (nearest first): " + json.dumps(chain, ensure_ascii=False))
    surrounding = sorted({node_metadata(node)["resource_id"] for node in root.iter()
                          if node.get("package") == PACKAGE and node.get("resource-id")})
    report.append("- Surrounding resource IDs: " + json.dumps(surrounding, ensure_ascii=False))


def inspect_image(report, path):
    tesseract = shutil.which("tesseract")
    if not tesseract:
        report.append("- Private image OCR unavailable on this runner")
        return
    try:
        available = subprocess.run([tesseract, "--list-langs"], capture_output=True,
                                   check=False, timeout=5).stdout.decode(errors="replace").splitlines()
        languages = "+".join(code for code in ("eng", "fas") if code in available)
        if not languages:
            report.append("- Private image OCR has no English or Persian language data")
            return
        result = subprocess.run([tesseract, str(path), "stdout", "-l", languages],
                                capture_output=True, check=False, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        report.append("- Private image OCR could not complete")
        return
    if result.returncode:
        report.append("- Private image OCR returned no usable result")
        return
    words = " ".join(result.stdout.decode(errors="replace").casefold().split())
    labels = sorted(label for label in LABELS if re.search(rf"(?<!\w){re.escape(label)}(?!\w)", words))
    report.append(f"- Private image OCR ({languages}), fixed vocabulary only: "
                  + (", ".join(labels) if labels else "no match"))


def capture_screen(report, scratch, session, name):
    package = webdriver("GET", session + "/appium/device/current_package", "foreground package")
    if package != PACKAGE:
        raise SetupFailure("Appium did not confirm Ragham as the foreground package")
    report.append("- Appium foreground package: PASS")
    source = webdriver("GET", session + "/source", "get page source")
    if not isinstance(source, str):
        raise SetupFailure("Appium page source was not XML text")
    xml = scratch / f"{name}.xml"
    xml.write_text(source, encoding="utf-8")
    total, target, _ = hierarchy_metadata(xml, PACKAGE)
    root = ET.parse(xml).getroot()
    nodes = [node for node in root.iter() if node.get("package") == PACKAGE]
    labels = sorted({label for node in nodes for key in ("text", "content-desc")
                     if (label := node.get(key, "").strip().casefold()) in LABELS})
    edits = sum((node.get("class") or node.tag).endswith("EditText") for node in nodes)
    controls = [node for node in nodes if node.get("clickable") == "true"]
    report.append(f"- {name} page source: PASS ({total} total nodes, {target} Ragham nodes)")
    report.append(f"- {name} UI: {edits} editable node(s), {len(controls)} clickable node(s); recognized labels: "
                  + (", ".join(labels) if labels else "none in the fixed research vocabulary"))
    report_clickable(report, root, controls)
    save_screenshot(report, scratch, session, name)
    inspect_image(report, scratch / f"appium-{name}.png")
    return labels, edits, controls


def observe(report, scratch, session):
    labels, edits, controls = capture_screen(report, scratch, session, "ragham-first-launch")
    safe_skip = {"skip", "رد کردن", "رد شدن", "رد کردن آموزش"}
    auth = {"sign in", "log in", "sign up", "verify", "phone number", "ورود",
            "ورود به رقم", "ثبت نام", "ثبت‌نام", "تایید", "تأیید", "شماره همراه",
            "شماره موبایل", "شماره تلفن همراه", "شماره تلفن", "کد تایید", "کد تأیید"}
    candidates = safe_skip.intersection(labels)
    if (edits or auth.intersection(labels) or len(candidates) != 1 or len(controls) != 1
            or controls[0].get("enabled") != "true"):
        report.append("- Control classification: uncertain; no unambiguous enabled optional Skip control")
        return
    if not any(safe_label(controls[0].get(field)) in candidates for field in ("text", "content-desc")):
        report.append("- Control classification: uncertain; the only clickable node is not labeled Skip")
        return
    label, = candidates
    query = (f"//*[@package='{PACKAGE}' and @clickable='true' and @enabled='true' and "
             f"(@text='{label}' or @content-desc='{label}')]")
    elements = webdriver("POST", session + "/elements", "find optional skip",
                         {"using": "xpath", "value": query})
    if not isinstance(elements, list) or len(elements) != 1:
        report.append("- Control classification: uncertain; optional Skip could not be uniquely resolved")
        return
    element = elements[0].get(ELEMENT) if isinstance(elements[0], dict) else None
    if not isinstance(element, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", element):
        raise SetupFailure("Optional Skip element identifier was invalid")
    report.append("- Control classification: safe; uniquely resolved enabled optional Skip")
    webdriver("POST", f"{session}/element/{element}/click", "skip optional onboarding", {})
    report.append("- Clicked one unambiguous optional onboarding Skip control")
    capture_screen(report, scratch, session, "ragham-after-skip")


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
            if url:
                print("Runner download secret is present.", flush=True)
            download_apk(url, apk)
        except SetupFailure as error:
            print(f"Private APK acquisition failed: {error}", flush=True)
            result = 1
        except HTTPError as error:
            print(f"Private APK acquisition failed (HTTP {error.code})", flush=True)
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
