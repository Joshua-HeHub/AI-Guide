#!/usr/bin/env python3
"""Prepare, submit once, and verify an explicitly approved Track reply."""

import copy
import argparse
import ctypes
import ctypes.util
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import stat
import sys
import tempfile
from urllib.parse import parse_qs, urlparse


BASE_URL = "https://service.example.invalid/ipCTrack/"
CREDENTIALS = Path.home() / ".config/track_handler/credentials"
STATUSES = {"Open", "Assign", "Answered", "Fixed", "Verified", "Closed", "Waived", "Pending"}
REQUEST_FIELDS = {
    "defect_id", "project", "theme", "root_cause", "comments", "status", "owner"
}
LOGIN_SCRIPT = """
const f = document.forms[0];
if (!f || !f.txtUserID || !f.txtPassword) throw new Error("Login form missing");
if (new URL(f.action).origin !== location.origin) throw new Error("Login origin changed");
f.txtUserID.value = arguments[0];
f.txtPassword.value = arguments[1];
const h = document.createElement("input");
h.type = "hidden";
h.name = "cmdAction";
h.value = "Login";
f.appendChild(h);
f.submit();
"""


def load_credentials(path=CREDENTIALS, required=("TRACK_USER", "TRACK_PASSWORD")):
    path = Path(path)
    information = path.stat()
    if not stat.S_ISREG(information.st_mode) or stat.S_IMODE(information.st_mode) != 0o600:
        raise ValueError("Credentials must be a regular private file with permissions 600")
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, separator, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if not separator or name not in required:
            continue
        if name in values:
            raise ValueError("Duplicate credential field")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[name] = value
    if any(not values.get(name) for name in required):
        raise ValueError("Required credential fields are missing")
    return values


def _plain_text(value, label, *, allow_empty=False):
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ValueError(f"{label} must be plain text")
    if any((ord(character) < 32 and character != "\n") or 127 <= ord(character) <= 159
           for character in value):
        raise ValueError(f"{label} contains control characters")
    if re.search(r"\\[rnt]", value):
        raise ValueError(f"{label} contains literal formatting escapes")
    return value


def validate_request(reply):
    if not isinstance(reply, dict) or set(reply) != REQUEST_FIELDS:
        raise ValueError("Reply must contain exactly the documented request fields")
    for name in REQUEST_FIELDS:
        _plain_text(reply[name], name, allow_empty=name == "root_cause")
    if not re.fullmatch(r"\d{8}", reply["defect_id"]):
        raise ValueError("Defect ID must contain eight digits")
    if reply["status"] not in STATUSES:
        raise ValueError("Unknown Track status")
    for name in ("defect_id", "project", "theme", "status", "owner"):
        if "\n" in reply[name] or reply[name] != reply[name].strip():
            raise ValueError(f"{name} must be a single trimmed line")
    return copy.deepcopy(reply)


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _hash(value):
    return hashlib.sha256(_canonical(value)).hexdigest()


def _baseline(current):
    required = {
        "defect_id", "project", "synopsis", "status", "owner", "last_change",
        "priority", "verify", "root_cause", "comments"
    }
    if not isinstance(current, dict) or not required.issubset(current):
        raise ValueError("Incomplete server snapshot")
    if not isinstance(current["verify"], dict):
        raise ValueError("Verification counters were not captured")
    result = {name: copy.deepcopy(current[name]) for name in (
        "defect_id", "project", "status", "owner", "last_change", "priority", "verify"
    )}
    for name in ("synopsis", "root_cause", "comments"):
        result[name + "_sha256"] = _hash(current[name])
    return result


def prepare_plan(reply, current):
    reply = validate_request(reply)
    before = _baseline(current)
    if (reply["defect_id"] != current["defect_id"]
            or reply["project"] != current["project"]
            or reply["theme"] not in current["synopsis"]):
        raise ValueError("Defect ID, project, or theme does not match the live record")
    return {
        "schema": 1,
        "post_url": BASE_URL + "DefectForm.aspx",
        "reply": reply,
        "before": before,
        "synopsis": current["synopsis"],
    }


def approval_digest(plan):
    return _hash(plan)


def approval_preview(plan):
    reply = validate_request(plan["reply"])
    before = plan["before"]
    return "\n\n".join((
        "本单主题：" + _plain_text(plan["synopsis"], "synopsis"),
        "目标单号：" + reply["defect_id"],
        "提交地址：" + plan["post_url"],
        "状态：" + before["status"] + " -> " + reply["status"],
        "Owner：" + before["owner"] + " -> " + reply["owner"],
        "Root Cause\n" + reply["root_cause"],
        "Comments / Answer\n" + reply["comments"],
    ))


def _normalize(value):
    return value.replace("\r\n", "\n").replace("\r", "\n").strip()


def verify_saved(reply, current, before):
    try:
        validate_request(reply)
        _baseline(current)
        protected = before if "comments_sha256" in before else _baseline(before)
        comments = _normalize(current["comments"])
        expected = _normalize(reply["comments"])
        return (
            current["defect_id"] == reply["defect_id"]
            and current["project"] == reply["project"]
            and reply["theme"] in current["synopsis"]
            and _normalize(current["root_cause"]) == _normalize(reply["root_cause"])
            and comments.count(expected) == 1
            and current["status"] == reply["status"]
            and current["owner"] == reply["owner"]
            and current["priority"] == protected["priority"]
            and current["verify"] == protected["verify"]
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def submit_once(client, plan, approved_digest):
    if (not isinstance(plan, dict) or plan.get("schema") != 1
            or plan.get("post_url") != BASE_URL + "DefectForm.aspx"):
        raise ValueError("Unknown plan schema or POST destination")
    if (not isinstance(approved_digest, str)
            or not hmac.compare_digest(approval_digest(plan), approved_digest)):
        raise ValueError("Approved content changed; obtain approval for the new preview")
    reply = validate_request(plan["reply"])
    current = client.read(reply["defect_id"], reply["project"])
    if verify_saved(reply, current, plan["before"]):
        return {"verified": True, "already_saved": True, "response_uncertain": False}
    if _baseline(current) != plan["before"]:
        raise ValueError("Server record changed; prepare and approve a fresh preview")
    response_uncertain = False
    try:
        client.write(reply)
    except Exception:
        response_uncertain = True
    saved = client.read(reply["defect_id"], reply["project"])
    if not verify_saved(reply, saved, plan["before"]):
        raise RuntimeError("Write not verified; do not retry. Read back before a new approval")
    return {"verified": True, "already_saved": False,
            "response_uncertain": response_uncertain}


def _trusted_browser_home(directory):
    context = ssl.create_default_context()
    host = urlparse(BASE_URL).hostname
    with socket.create_connection((host, 443), timeout=10) as raw:
        with context.wrap_socket(raw, server_hostname=host) as connection:
            verified_chain = getattr(connection, "get_verified_chain", None)
            if verified_chain:
                chain = verified_chain()
            else:
                verified_chain = getattr(connection._sslobj, "get_verified_chain", None)
                if verified_chain is None:
                    raise RuntimeError("Python cannot export its verified CA chain")
                chain = verified_chain()
    certificate = chain[-1]
    if isinstance(certificate, bytes):
        der = certificate
    else:
        pem = certificate.public_bytes()
        der = ssl.PEM_cert_to_DER_cert(pem.decode() if isinstance(pem, bytes) else pem)
    database = Path(directory) / ".pki/nssdb"
    database.mkdir(parents=True, mode=0o700)
    library = ctypes.util.find_library("nss3")
    if not library:
        raise RuntimeError("NSS library is required for the temporary CA store")
    nss = ctypes.CDLL(library)
    pointer = ctypes.c_void_p
    integer = ctypes.c_int

    class Item(ctypes.Structure):
        _fields_ = [("kind", ctypes.c_uint), ("data", ctypes.POINTER(ctypes.c_ubyte)),
                    ("length", ctypes.c_uint)]

    class Trust(ctypes.Structure):
        _fields_ = [("sslFlags", ctypes.c_uint), ("emailFlags", ctypes.c_uint),
                    ("objectSigningFlags", ctypes.c_uint)]

    def bind(name, arguments, result):
        function = getattr(nss, name)
        function.argtypes, function.restype = arguments, result
        return function

    initialize = bind("NSS_InitReadWrite", [ctypes.c_char_p], integer)
    get_database = bind("CERT_GetDefaultCertDB", [], pointer)
    create = bind("CERT_NewTempCertificate", [pointer, ctypes.POINTER(Item), ctypes.c_char_p,
                                           integer, integer], pointer)
    get_slot = bind("PK11_GetInternalKeySlot", [], pointer)
    needs_pin = bind("PK11_NeedUserInit", [pointer], integer)
    initialize_pin = bind("PK11_InitPin", [pointer, ctypes.c_char_p, ctypes.c_char_p], integer)
    import_certificate = bind("PK11_ImportCert", [pointer, pointer, ctypes.c_ulong,
                                              ctypes.c_char_p, integer], integer)
    change_trust = bind("CERT_ChangeCertTrust", [pointer, pointer, ctypes.POINTER(Trust)], integer)
    destroy_certificate = bind("CERT_DestroyCertificate", [pointer], None)
    free_slot = bind("PK11_FreeSlot", [pointer], None)
    shutdown = bind("NSS_Shutdown", [], integer)
    if initialize(("sql:" + str(database)).encode()) != 0:
        raise RuntimeError("Temporary CA database initialization failed")
    certificate = slot = None
    try:
        database_handle = get_database()
        buffer = (ctypes.c_ubyte * len(der)).from_buffer_copy(der)
        item = Item(0, buffer, len(der))
        nickname = b"Track system-verified CA"
        certificate = create(database_handle, ctypes.byref(item), nickname, 0, 1)
        slot = get_slot()
        if not certificate or not slot:
            raise RuntimeError("Temporary CA import prerequisites are unavailable")
        if needs_pin(slot) and initialize_pin(slot, None, b"") != 0:
            raise RuntimeError("Temporary CA database initialization failed")
        if import_certificate(slot, certificate, 0, nickname, 0) != 0:
            raise RuntimeError("Temporary CA import failed")
        trust = Trust(24, 0, 0)
        if change_trust(database_handle, certificate, ctypes.byref(trust)) != 0:
            raise RuntimeError("Temporary CA trust configuration failed")
    finally:
        if certificate:
            destroy_certificate(certificate)
        if slot:
            free_slot(slot)
        shutdown()


class BrowserTrack:
    def __init__(self, credentials=CREDENTIALS):
        self.credentials_path = credentials
        self.browser = None
        self.temporary = None
        self.current = None

    def __enter__(self):
        from selenium import webdriver
        from selenium.webdriver.chrome.service import Service
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support.ui import Select, WebDriverWait
        from selenium.webdriver.support import expected_conditions

        self.By, self.Select = By, Select
        self.expected_conditions = expected_conditions
        credentials = load_credentials(self.credentials_path)
        chrome = shutil.which("google-chrome") or shutil.which("chromium")
        driver = shutil.which("chromedriver")
        cached = sorted((Path.home() / ".cache/selenium/chromedriver").glob("**/chromedriver"))
        if not driver and cached:
            driver = str(max(cached, key=lambda path: path.stat().st_mtime))
        if not chrome or not driver:
            raise RuntimeError("Existing Chrome and ChromeDriver are required; nothing was installed")
        try:
            self.temporary = tempfile.TemporaryDirectory(prefix="track-handler-")
            home = self.temporary.name
            _trusted_browser_home(home)
            options = webdriver.ChromeOptions()
            options.binary_location = chrome
            for argument in ("--headless=new", "--disable-dev-shm-usage", "--window-size=1440,1000",
                             "--user-data-dir=" + str(Path(home) / "profile")):
                options.add_argument(argument)
            environment = dict(os.environ, HOME=home, XDG_CONFIG_HOME=str(Path(home) / ".config"))
            self.browser = webdriver.Chrome(service=Service(driver, env=environment), options=options)
            self.browser.set_page_load_timeout(30)
            self.wait = WebDriverWait(self.browser, 20)
            self.browser.get(BASE_URL + "Default.aspx")
            self.wait.until(expected_conditions.presence_of_element_located((By.NAME, "txtUserID")))
            self.browser.execute_script(LOGIN_SCRIPT, credentials["TRACK_USER"], credentials["TRACK_PASSWORD"])
            self.wait.until(lambda browser: urlparse(browser.current_url).path.endswith("/DefectMain.aspx"))
            self.browser.get(BASE_URL + "DefectMain.aspx")
            self.wait.until(expected_conditions.presence_of_element_located((By.NAME, "lstProjects")))
            if self.browser.find_elements(By.NAME, "txtPassword"):
                raise RuntimeError("Track did not confirm authentication")
            return self
        except Exception:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *unused):
        try:
            if self.browser:
                self.browser.quit()
        finally:
            if self.temporary:
                self.temporary.cleanup()
            self.browser = self.temporary = None

    def _value(self, name):
        return self.browser.find_element(self.By.NAME, name).get_property("value")

    def _target(self, defect_id, project):
        if self._value("ctlDefectID") != defect_id:
            raise ValueError("Live Defect ID differs from the requested target")
        banner = self.browser.execute_script("return document.body.innerText.slice(0, 1000)")
        if not re.search(r"Form View\s*-\s*" + re.escape(project) + r"(?:\s|$)", banner):
            raise ValueError("Live project differs from the requested project")

    def read(self, defect_id, project):
        self.browser.get(BASE_URL + "DefectMain.aspx")
        self.wait.until(self.expected_conditions.presence_of_element_located((self.By.NAME, "lstProjects")))
        self.Select(self.browser.find_element(self.By.NAME, "lstProjects")).select_by_visible_text(project)
        self.Select(self.browser.find_element(self.By.NAME, "lstStatus")).select_by_visible_text("(All)")
        self.browser.find_element(self.By.CSS_SELECTOR, 'input[name="rdoFuncType"][value="View"]').click()
        self.browser.find_element(self.By.CSS_SELECTOR, 'input[name="cmdAction"][value="GO"]').click()
        self.browser.get(BASE_URL + "DefectList.aspx?cmdAction=List")
        link = self.wait.until(self.expected_conditions.presence_of_element_located((self.By.LINK_TEXT, defect_id)))
        destination = link.get_attribute("href")
        if urlparse(destination).netloc != urlparse(BASE_URL).netloc:
            raise ValueError("Track detail link left the approved origin")
        if not parse_qs(urlparse(destination).query).get("Bookmark"):
            raise ValueError("Current list has no detail bookmark")
        self.browser.get(destination)
        self.wait.until(self.expected_conditions.presence_of_element_located((self.By.NAME, "ctlDefectID")))
        self._target(defect_id, project)
        protected = self.browser.execute_script(
            'return Object.fromEntries(Array.from(document.querySelectorAll("[name]"))'
            '.filter(e=>/Verify/i.test(e.name)).map(e=>[e.name,e.value]));'
        )
        self.current = {
            "defect_id": self._value("ctlDefectID"), "project": project,
            "synopsis": self._value("ctlSynopsis"), "root_cause": self._value("ctlRtCause"),
            "comments": self._value("ctlComments"), "status": self._value("ctlStatus"),
            "owner": self._value("ctlAssignTo"), "last_change": self._value("ctlLastChng"),
            "priority": self._value("ctlPriority"), "verify": protected,
        }
        return copy.deepcopy(self.current)

    def write(self, reply):
        reply = validate_request(reply)
        self._target(reply["defect_id"], reply["project"])
        self.browser.find_element(self.By.CSS_SELECTOR,
                                  'input[name="cmdAction"][value="Answer/Change"]').click()
        self.wait.until(self.expected_conditions.presence_of_element_located(
            (self.By.CSS_SELECTOR, 'input[name="cmdAction"][value="Enter"]')))
        self._target(reply["defect_id"], reply["project"])
        for name in ("ctlRtCause", "ctlComments"):
            if self.browser.find_element(self.By.NAME, name).get_dom_attribute("readonly") is not None:
                raise ValueError("Track edit form is read-only; no Enter sent")
        self.browser.execute_script(
            'for(const [name,value] of Object.entries(arguments[0])){'
            'const el=document.querySelector("[name="+name+"]");el.value=value;'
            'el.dispatchEvent(new Event("input",{bubbles:true}));'
            'el.dispatchEvent(new Event("change",{bubbles:true}));}',
            {"ctlRtCause": reply["root_cause"], "ctlComments": reply["comments"]},
        )
        self.Select(self.browser.find_element(self.By.NAME, "ctlStatus")).select_by_value(reply["status"])
        self.Select(self.browser.find_element(self.By.NAME, "ctlAssignTo")).select_by_visible_text(reply["owner"])
        expected = {"ctlDefectID": reply["defect_id"], "ctlRtCause": reply["root_cause"],
                    "ctlComments": reply["comments"], "ctlStatus": reply["status"],
                    "ctlAssignTo": reply["owner"]}
        if any(_normalize(self._value(name)) != _normalize(text) for name, text in expected.items()):
            raise ValueError("Track fields differ from the approved reply; no Enter sent")
        form = self.browser.find_element(self.By.CSS_SELECTOR, 'input[name="cmdAction"][value="Enter"]')
        destination = self.browser.execute_script("return arguments[0].form.action", form)
        if destination != BASE_URL + "DefectForm.aspx":
            raise ValueError("Track POST destination changed; no Enter sent")
        form.click()
        if self.expected_conditions.alert_is_present()(self.browser):
            self.browser.switch_to.alert.accept()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credentials", type=Path, default=CREDENTIALS)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="Read one live record; never update it")
    inspect.add_argument("--defect-id", required=True)
    inspect.add_argument("--project", required=True)
    commands.add_parser("prepare", help="Read a request JSON from stdin; print an approval plan")
    commands.add_parser("preview", help="Print a plan from stdin as normal display text")
    submit = commands.add_parser("submit", help="Submit an approved plan from stdin exactly once")
    submit.add_argument("--approved-digest", required=True)
    args = parser.parse_args(argv)
    if args.command == "preview":
        plan = json.load(sys.stdin)
        print(approval_preview(plan))
        print("\nApproval SHA-256: " + approval_digest(plan))
        return 0
    if args.command == "inspect":
        if not re.fullmatch(r"\d{8}", args.defect_id):
            parser.error("--defect-id must contain eight digits")
        with BrowserTrack(args.credentials) as client:
            result = client.read(args.defect_id, args.project)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    data = json.load(sys.stdin)
    with BrowserTrack(args.credentials) as client:
        if args.command == "prepare":
            reply = validate_request(data)
            result = prepare_plan(reply, client.read(reply["defect_id"], reply["project"]))
        else:
            result = submit_once(client, data, args.approved_digest)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print("Track operation stopped (" + type(error).__name__
              + "). No automatic retry; inspect the target before continuing.", file=sys.stderr)
        sys.exit(1)