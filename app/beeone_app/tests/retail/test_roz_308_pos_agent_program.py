# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE
"""ROZ-308: the cash program (Go localhost agent) against the MG emulator and through the server.

Sources: docs/роздріб/програма-каси.md (Встановлення, Зв'язок зі сторінкою РМК, Автопошук А2,
Автентифікація, Автореєстрація, Команди, Сканери, Журнал, Поведінка при помилці) and the MG section
of docs/роздріб/фіскальні-пристрої.md. The binaries are built by agent/build.sh once per class when Go
is available; otherwise the published installers of beeone_app/public/agent/ are used (the agent binary is
taken out of the .deb). The server side runs in this process: a local HTTP endpoint dispatches the agent's
calls of beeone_app.retail.agent.* in the test transaction, exactly as /api/method would.
"""

import base64
import copy
import gzip
import io
import json
import os
import pty
import queue
import shutil
import signal
import socket
import struct
import subprocess
import tarfile
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4

import frappe
import requests
from frappe.utils.password import get_decrypted_password
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from beeone_app.retail import agent as server_agent
from beeone_app.retail import fiscalization
from beeone_app.retail.fiscal.mg_helpmicro import PAPER, MGDevice
from beeone_app.retail.fiscal.registry import resolve_device
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_user
from beeone_app.tests.factories.retail import make_pos_receipt, make_pos_register, make_pos_shift

APP = Path(frappe.get_app_path("beeone_app"))
REPO = APP.parent
# one BeeOne repository (T-2725): the app is <repo>/app, the program on the PC — <repo>/agent
AGENT_DIR = REPO / "agent" if (REPO / "agent").is_dir() else REPO.parent / "agent"
PUBLIC = APP / "public" / "agent"
EMULATOR = AGENT_DIR / "dist" / "linux-amd64" / "mg-emulator"

MSG_NOT_FOUND = "Касовий апарат не знайдено: перевірте, що він увімкнений і кабель USB підключений"
MSG_CREDENTIALS = "Введіть номер і пароль оператора апарата"
MSG_NOT_PAIRED = "Сторінку не сполучено з програмою каси"
MSG_PAPER = "Закінчився папір — вставте рулон і натисніть „Повторити“"
MSG_PENDING = "Вставте папір — чек допечатається"
MSG_LOST = "Зв'язок з апаратом перервано. Перед повтором програма перевірить останній чек апарата"


def data(row):
    """POS Event Log.data as a dict (the JSON field comes back parsed)."""
    return row.data if isinstance(row.data, dict) else json.loads(row.data or "{}")


def text(row):
    return json.dumps(data(row), ensure_ascii=False)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def deb_binary(deb: bytes) -> bytes:
    """The program out of the .deb: ar archive → data.tar.gz → usr/bin/beeone-kasa."""
    assert deb.startswith(b"!<arch>\n")
    rest = deb[8:]
    while len(rest) >= 60:
        name = rest[:16].decode().strip().rstrip("/")
        size = int(rest[48:58].decode().strip())
        body, rest = rest[60 : 60 + size], rest[60 + size + (size % 2) :]
        if name == "data.tar.gz":
            with tarfile.open(fileobj=io.BytesIO(gzip.decompress(body))) as tar:
                return tar.extractfile("./usr/bin/beeone-kasa").read()
    raise AssertionError("no data.tar.gz in the deb")


class AgentSite:
    """The HiveFirm site of the agent: requests are queued and dispatched on the test thread (frappe.local)."""

    def __init__(self):
        self.queue = queue.Queue()
        self.offline = False
        self.calls = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                if site.offline:
                    self._send(503, {"exc_type": "ServiceUnavailable"})
                    return
                item = {"method": self.command, "path": self.path, "headers": dict(self.headers), "body": body,
                        "done": threading.Event()}
                site.queue.put(item)
                if not item["done"].wait(25):
                    self._send(504, {"exc_type": "Timeout"})
                    return
                self._send(item["status"], item["payload"], item.get("raw"))

            def _send(self, status, payload, raw=None):
                data = raw if raw is not None else json.dumps(payload, default=str).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/octet-stream" if raw is not None else "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass

            do_GET = do_POST = _handle

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.offline = True
        self.httpd.shutdown()
        self.httpd.server_close()
        while not self.queue.empty():
            item = self.queue.get_nowait()
            item.update(status=503, payload={})
            item["done"].set()

    def pump(self, until, timeout=15, what="condition"):
        deadline = time.monotonic() + timeout
        while True:
            if until():
                return
            try:
                self.handle(self.queue.get(timeout=0.02))
            except queue.Empty:
                pass
            if time.monotonic() > deadline:
                raise AssertionError(f"timeout waiting for {what}")

    def handle(self, item):
        url = urlsplit(item["path"])
        name = url.path.removeprefix("/api/method/")
        self.calls.append(name)
        args = json.loads(item["body"] or b"{}") if item["body"] else dict(parse_qsl(url.query))
        previous = (frappe.session.user, getattr(frappe.local, "request", None), frappe.local.response,
                    frappe.local.form_dict, list(getattr(frappe.local, "message_log", [])))
        frappe.set_user("Guest")
        frappe.local.request = Request(EnvironBuilder(path=url.path, method=item["method"], headers=item["headers"],
                                                      data=item["body"]).get_environ())
        frappe.local.response = frappe._dict()
        frappe.local.form_dict = frappe._dict(args)
        frappe.db.savepoint("agent_site")
        try:
            fn = frappe.get_attr(name)
            if fn not in frappe.whitelisted or fn not in frappe.guest_methods:
                raise frappe.PermissionError(name)
            # authenticated_agent commits a denial; the test transaction stays open
            with patch.object(frappe.db, "commit"):
                result = frappe.call(fn, **args)
            item["status"] = frappe.local.response.get("http_status_code") or 200
            if frappe.local.response.get("type") == "download":
                item["raw"], item["payload"] = frappe.local.response["filecontent"], None
            else:
                item["payload"] = {"message": result}
        except Exception as exc:
            frappe.db.rollback(save_point="agent_site")
            item["status"] = frappe.local.response.get("http_status_code") or getattr(exc, "http_status_code", 500)
            item["payload"] = {"exc_type": type(exc).__name__, "exception": f"{type(exc).__name__}: {exc}",
                               "_server_messages": json.dumps([json.dumps({"message": str(exc)})])}
        finally:
            user, frappe.local.request, frappe.local.response, frappe.local.form_dict, frappe.local.message_log = previous
            frappe.set_user(user)
            item["done"].set()


class Process:
    def __init__(self, args, ready):
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.lines = {}
        deadline = time.monotonic() + 10
        while len(self.lines) < len(ready):
            if time.monotonic() > deadline or self.proc.poll() is not None:
                raise AssertionError(f"{args[0]} did not start: {self.proc.stderr.read() if self.proc.poll() is not None else ''}")
            line = self.proc.stdout.readline().strip()
            for prefix in ready:
                if line.startswith(prefix + " "):
                    self.lines[prefix] = line.split(" ", 1)[1]

    def stop(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait(5)


class WebSocket:
    """A minimal WebSocket client of the event channel (text frames from the program)."""

    def __init__(self, port, path, origin):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nOrigin: {origin}\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += self.sock.recv(1)
        self.status = int(head.split(b" ")[1])

    def _read(self, n):
        data = b""
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise ConnectionError("closed")
            data += chunk
        return data

    def receive(self):
        b1, b2 = self._read(2)
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack(">H", self._read(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._read(8))[0]
        return json.loads(self._read(n))

    def close(self):
        self.sock.close()


class TestRoz308PosAgentProgram(HiveFirmTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.version = server_agent.server_version()
        cls.built = False
        if shutil.which("go") and shutil.which("mksquashfs"):
            subprocess.run([str(AGENT_DIR / "build.sh")], check=True, capture_output=True, timeout=600)
            cls.built = True
        cls.tmp = Path(tempfile.mkdtemp(prefix="roz308-"))
        cls.binary = cls.tmp / "beeone-kasa"
        cls.binary.write_bytes(deb_binary((PUBLIC / f"HiveFirm-Kasa-{cls.version}.deb").read_bytes()))
        cls.binary.chmod(0o755)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value("BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1})
        clear_settings_cache()
        self.cashier = make_user(roles=["Касир"]).name
        self.register = make_pos_register(allow_negative_stock=1, cashiers=[{"user": self.cashier, "can_close_shift": 1}])
        self.site = AgentSite()
        self.processes, self.tokens = [], []
        self.data_dir = Path(tempfile.mkdtemp(prefix="agent-", dir=self.tmp))
        self.session = None

    def tearDown(self):
        for p in self.processes:
            p.stop()
        self.site.close()
        frappe.set_user("Administrator")
        for token in self.tokens:
            frappe.cache().delete_value(server_agent._token_key(token))
        super().tearDown()

    # ---------------------------------------------------------------- processes

    def emulator(self, host="127.0.0.1", password="", serial=None, fiscal_number=None, **flags):
        self.serial = serial or "MG" + uuid4().hex[:8].upper()
        self.fiscal_number = fiscal_number or "40" + str(uuid4().int)[:8]
        args = [str(EMULATOR), "--listen", f"{host}:0", "--ssdp", f"{host}:0", "--serial", self.serial,
                "--fiscal-number", self.fiscal_number, "--operators", f"1={password}"]
        for key, value in flags.items():
            args += [f"--{key.replace('_', '-')}", str(value)]
        p = Process(args, ["LISTEN", "SSDP"])
        self.processes.append(p)
        self.emu, self.ssdp = p.lines["LISTEN"], p.lines["SSDP"]
        return p

    def start_agent(self, serial_ports="none"):
        port = free_port()
        args = [str(self.binary), "--data-dir", str(self.data_dir), "--port", str(port), "--port-last", str(port + 10),
                "--fixed", "192.168.8.2", "--ssdp", self.ssdp, "--ssdp-wait", "300ms", "--probe-timeout", "300ms",
                "--device-timeout", "5s", "--flush-interval", "200ms", "--heartbeat-interval", "1h",
                "--serial-ports", serial_ports, "--no-rndis", "--no-update"]
        p = Process(args, ["LISTEN"])
        self.processes.append(p)
        self.agent_proc = p
        self.port = int(p.lines["LISTEN"].rsplit(":", 1)[1])
        return p

    def emu_get(self, what):
        return requests.get(f"http://{self.emu}/emu/{what}", timeout=5).json()

    def emu_mode(self, **mode):
        return requests.post(f"http://{self.emu}/emu/mode", json={"paper": False, "shift24": False, "pending": False, "drop": 0, **mode}, timeout=5).json()

    # ---------------------------------------------------------------- calls

    def call(self, path, body=None, method="POST", origin="site", session="own", headers=None):
        """A request of the page to the program; the site is served while the program works."""
        h = {"Origin": self.site.url if origin == "site" else origin} if origin else {}
        if session == "own":
            session = self.session
        if session:
            h["X-HiveFirm-Session"] = session
        h.update(headers or {})
        result = {}

        def run():
            try:
                result["r"] = requests.request(method, f"http://127.0.0.1:{self.port}{path}", json=body, headers=h, timeout=40)
            except Exception as exc:
                result["e"] = exc

        thread = threading.Thread(target=run)
        thread.start()
        self.site.pump(lambda: not thread.is_alive(), timeout=40, what=path)
        if "e" in result:
            raise result["e"]
        return result["r"]

    def ok(self, path, body=None, status=200):
        r = self.call(path, body)
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def pair(self):
        frappe.set_user(self.cashier)
        token = server_agent.pairing_token(self.register.name)
        self.tokens.append(token)
        frappe.set_user("Administrator")
        r = self.call("/v1/pair", {"token": token}, session=None)
        self.assertEqual(r.status_code, 200, r.text)
        self.session = r.json()["session"]
        self.agent_id = r.json()["agent_id"]
        self.assertTrue(frappe.db.exists("POS Agent", self.agent_id))
        return self.session

    def events(self, event, **filters):
        return frappe.get_all("POS Event Log", filters={"event": event, "pos_register": self.register.name, **filters},
                              fields=["name", "source", "level", "message", "data", "seq", "duration_ms"], order_by="creation asc")

    def wait_event(self, event, check=lambda rows: bool(rows), **filters):
        holder = {}

        def ready():
            holder["rows"] = self.events(event, **filters)
            return check(holder["rows"])

        self.site.pump(ready, what=event)
        return holder["rows"]

    def local_journal(self):
        lines = []
        for name in ("journal.1.log", "journal.log"):
            path = self.data_dir / name
            if path.exists():
                lines += [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        return lines

    def registered(self):
        frappe.set_user("Administrator")
        self.site.pump(lambda: (frappe.db.get_value("Fiscal Device Setting", frappe.db.get_value("POS Register", self.register.name, "fiscal_device"),
                                                    "serial_number") == self.serial), what="register_device")
        return frappe.get_doc("Fiscal Device Setting", frappe.db.get_value("POS Register", self.register.name, "fiscal_device"))

    def ready_device(self, password=""):
        self.emulator(password=password)
        self.start_agent()
        self.pair()
        found = self.ok("/v1/discover")
        self.assertEqual(found["device"]["address"], self.emu)
        return self.registered()

    def receipt(self):
        shift = make_pos_shift(pos_register=self.register.name, cashier=self.cashier)
        doc = make_pos_receipt(shift=shift.name, vat_taxation="not_taxable")
        frappe.db.set_value("Item", doc.inventory[0].item, "item_code", str(int(doc.receipt_uid.replace("-", "")[:10], 16)))
        return shift, doc

    def prepare(self, doc):
        tables = self.ok("/v1/fiscal/tables")
        self.assertEqual(tables["fiscal_number"], self.fiscal_number)
        frappe.set_user(self.cashier)
        task = fiscalization.prepare(doc.name, tables["Tax"], tables["Pay"])["task"]
        frappe.set_user("Administrator")
        return task

    def accept(self, doc, envelope):
        frappe.set_user(self.cashier)
        try:
            return fiscalization.accept(doc.name, envelope)
        finally:
            frappe.set_user("Administrator")

    # ---------------------------------------------------------------- tests

    def test_agent_binaries_built(self):
        """build.sh gives the Windows and Linux files of the server version; the server hands them out."""
        exe = (PUBLIC / f"HiveFirm-Kasa-{self.version}.exe").read_bytes()
        self.assertEqual(exe[:2], b"MZ")
        pe = struct.unpack("<I", exe[0x3C:0x40])[0]
        self.assertEqual(exe[pe : pe + 4], b"PE\0\0")
        self.assertEqual(struct.unpack("<H", exe[pe + 4 : pe + 6])[0], 0x8664)  # amd64
        appimage = (PUBLIC / f"HiveFirm-Kasa-{self.version}.AppImage").read_bytes()
        self.assertEqual(appimage[:4], b"\x7fELF")
        self.assertEqual(appimage[8:11], b"AI\x02")  # AppImage type 2
        self.assertIn(b"hsqs", appimage)
        binary = self.binary.read_bytes()
        self.assertEqual(binary[:4], b"\x7fELF")
        self.assertEqual(subprocess.run([str(self.binary), "version"], capture_output=True, text=True, timeout=10).stdout.strip(), self.version)
        self.assertTrue(os.access(EMULATOR, os.X_OK))
        for os_name, suffix in (("windows", "exe"), ("linux", "deb"), ("linux-appimage", "AppImage")):
            frappe.local.response = frappe._dict()
            server_agent.installer(os_name)
            self.assertEqual(frappe.local.response["filename"], f"HiveFirm-Kasa-{self.version}.{suffix}")
            self.assertEqual(frappe.local.response["filecontent"], (PUBLIC / f"HiveFirm-Kasa-{self.version}.{suffix}").read_bytes())
        frappe.local.response = frappe._dict()

    def test_discovery_finds_emulator(self):
        """А2: the fixed address and SSDP; the emulator on another address and port is found and checked."""
        self.emulator(host="127.0.0.2")
        self.start_agent()
        self.assertEqual(self.call("/v1/discover").status_code, 401)  # not paired: no session
        self.pair()
        found = self.ok("/v1/discover")
        self.assertEqual(found["device"]["address"], self.emu)
        self.assertTrue(self.emu.startswith("127.0.0.2:"))
        self.assertEqual(found["device"]["serial"], self.serial)
        self.assertFalse(found["credentials_required"])
        checked = {c["address"]: c for c in found["checked"]}
        self.assertEqual(checked["192.168.8.2"]["source"], "fixed")
        self.assertNotEqual(checked["192.168.8.2"]["result"], "found")
        self.assertEqual((checked[self.emu]["source"], checked[self.emu]["result"]), ("ssdp", "found"))
        rows = self.wait_event("agent.discover", check=lambda rows: any(self.emu in text(r) for r in rows))
        search = data([r for r in rows if self.emu in text(r)][-1])
        self.assertEqual({c["address"] for c in search["checked"]}, {"192.168.8.2", self.emu})
        self.assertEqual(rows[-1].source, "agent")
        status = self.ok("/v1/status")
        self.assertEqual(status["device"]["serial"], self.serial)
        self.assertEqual(status["device"]["state"]["FskMode"], 1)
        # the device is gone: the page shows «не знайдено» and every address is in the journal
        self.processes[0].stop()
        lost = self.ok("/v1/discover")
        self.assertIsNone(lost["device"])
        self.assertEqual(lost["message"], MSG_NOT_FOUND)
        self.wait_event("agent.discover", level="warning", message=MSG_NOT_FOUND)

    def test_digest_default_then_prompt(self):
        """The factory values do not fit → the password is asked once; the right one is stored in the device."""
        self.emulator(password="s3cret-308")
        self.start_agent()
        self.pair()
        found = self.ok("/v1/discover")
        self.assertTrue(found["credentials_required"])
        self.assertEqual(found["message"], MSG_CREDENTIALS)
        tried = [r for r in self.emu_get("stats")["requests"] if r["uri"] == "/cgi/state" and r["user"]]
        self.assertTrue(tried and all(r["user"] == "1" and r["status"] == 401 for r in tried), tried)
        self.assertNotIn("service", {r["user"] for r in self.emu_get("stats")["requests"]})
        r = self.call("/v1/fiscal/tables")
        self.assertEqual((r.status_code, r.json()["message"]), (401, MSG_CREDENTIALS))
        r = self.call("/v1/device/credentials", {"operator": 1, "password": "wrong"})
        self.assertEqual(r.status_code, 403, r.text)
        self.assertEqual(self.call("/v1/device/credentials", {"operator": 100, "password": "x"}).status_code, 400)
        self.ok("/v1/device/credentials", {"operator": 1, "password": "s3cret-308"})
        device = self.registered()
        self.assertEqual(device.device_operator, 1)
        self.assertEqual(get_decrypted_password("Fiscal Device Setting", device.name, "device_password"), "s3cret-308")
        self.assertEqual(self.ok("/v1/fiscal/tables")["fiscal_number"], self.fiscal_number)
        # the restarted program uses the stored value without asking again
        self.agent_proc.stop()
        self.start_agent()
        again = self.ok("/v1/discover")
        self.assertFalse(again["credentials_required"])
        self.assertEqual(again["device"]["serial"], self.serial)

    def test_register_device_via_agent(self):
        """The program creates the MG fiscal device of its register and writes it into the register."""
        old = frappe.db.get_value("POS Register", self.register.name, "fiscal_device")
        device = self.ready_device()
        self.assertNotEqual(device.name, old)
        self.assertEqual(device.provider, "mg_helpmicro")
        self.assertEqual(device.title, f"MG MG N707TS {self.serial}")
        self.assertEqual((device.serial_number, device.fiscal_number), (self.serial, self.fiscal_number))
        self.assertEqual((device.device_address, device.device_operator, device.agent_id), (self.emu, 1, self.agent_id))
        self.assertEqual(device.organization, self.register.organization)
        self.wait_event("agent.register_device", source="agent")
        self.assertTrue(self.events("agent.register_device", source="server"))
        # a new discovery updates the same record, no duplicate
        self.ok("/v1/discover")
        self.wait_event("agent.register_device", check=lambda rows: len([r for r in rows if r.source == "server"]) >= 2)
        self.assertEqual(frappe.db.count("Fiscal Device Setting", {"serial_number": self.serial}), 1)

    def test_full_shift_cycle_on_emulator(self):
        """Shift, sale, refund, cash in/out, X and Z through the program; the receipt numbers are recorded."""
        self.emulator(clock_offset="-5m")
        self.start_agent()
        self.pair()
        self.ok("/v1/discover")
        setting = self.registered()
        shift, doc = self.receipt()
        device = resolve_device(setting.name)
        self.assertIsInstance(device, MGDevice)
        opened = self.ok("/v1/fiscal/open_shift", {"task": device.open_shift().as_dict()})
        self.assertTrue(opened["ok"])
        self.assertTrue(opened.get("clock_set"))
        self.assertLess(abs(self.emu_get("stats")["clock_offset_s"]), 60)
        task = self.prepare(doc)
        sold = self.ok("/v1/fiscal/sell", {"task": task})
        self.assertTrue(sold["ok"], sold)
        result = self.accept(doc, sold)
        doc.reload()
        self.assertEqual(doc.docstatus, 1, result)
        self.assertEqual(doc.fiscal_code, str(sold["DI"]))
        refund_payload = {"id": doc.receipt_uid, "document_number": "ПВ-" + doc.name, "cashier": self.cashier,
                          "goods": [{"code": "308", "barcode": "4820000003081", "name": "Повернення", "quantity": 1000,
                                     "price": 1500, "discount": 0, "vat_group": "Г"}],
                          "payments": {"cash": 1500}, "total": 1500, "Tax": task["Tax"], "Pay": task["Pay"]}
        operations = [("refund", device.refund(refund_payload)), ("service_in", device.service_in(20000)),
                      ("service_out", device.service_out(5000)), ("copy", device.copy_receipt()),
                      ("x_report", device.x_report()), ("close_shift", device.close_shift())]
        answers = {"sell": sold}
        for operation, client_task in operations:
            payload = {**client_task.as_dict(), "task_id": str(uuid4()), "serial_number": self.serial}
            answers[operation] = self.ok(f"/v1/fiscal/{operation}", {"task": payload})
            self.assertTrue(answers[operation]["ok"], (operation, answers[operation]))
        numbers = [answers[op]["no"] for op in ("sell", "refund", "service_in", "service_out")]
        self.assertEqual(numbers, sorted(set(numbers)))
        self.assertEqual(answers["close_shift"]["z"], 2)
        self.assertEqual(self.emu_get("stats")["reports"], [1, 0])
        self.ok("/v1/drawer/open")
        self.assertEqual(self.emu_get("stats")["drawer"], 1)
        rows = self.wait_event("agent.fiscal", check=lambda rows: len(rows) >= 7)
        recorded = {data(r)["operation"]: data(r).get("no") for r in rows}
        self.assertEqual([recorded[op] for op in ("sell", "refund", "service_in", "service_out")], numbers)
        self.assertEqual(data([r for r in rows if data(r)["operation"] == "close_shift"][0])["z"], 2)
        self.wait_event("agent.drawer")
        # a task for another device is refused
        r = self.call("/v1/fiscal/x_report", {"task": {**device.x_report().as_dict(), "serial_number": "OTHER"}})
        self.assertEqual(r.status_code, 409, r.text)
        # only the documented device calls: no arbitrary procedure through the page
        r = self.call("/v1/fiscal/x_report", {"task": {**device.x_report().as_dict(), "path": "/cgi/proc/resetram?1"}})
        self.assertEqual(r.status_code, 400, r.text)

    def test_paper_error_and_pending(self):
        """No paper before the receipt → text for the cashier and events; pending after → «Вставте папір»."""
        self.ready_device()
        shift, doc = self.receipt()
        task = self.prepare(doc)
        self.emu_mode(paper=True)
        status = self.ok("/v1/status")
        self.assertFalse(status["device"]["printable"])
        self.assertEqual(status["device"]["message"], MSG_PAPER)
        failed = self.ok("/v1/fiscal/sell", {"task": task})
        self.assertFalse(failed["ok"])
        self.assertEqual((failed["message"], failed["codes"]), (MSG_PAPER, ["x25"]))
        self.accept(doc, failed)
        doc.reload()
        self.assertEqual((doc.docstatus, doc.receipt_status), (0, "fiscal_error"))
        self.assertEqual(doc.provider_message, "Немає паперу в апараті: вставте папір і повторіть")
        error = self.wait_event("agent.fiscal_error")[-1]
        self.assertEqual((error.level, error.message), ("error", MSG_PAPER))
        self.assertEqual(data(error)["codes"], ["x25"])
        self.assertEqual(self.emu_get("stats")["receipts"], 0)
        self.emu_mode(pending=True)
        task = self.prepare(doc)
        printed = self.ok("/v1/fiscal/sell", {"task": task})
        self.assertTrue(printed["ok"], printed)
        self.assertEqual((printed["pending"], printed["message"]), (1, MSG_PENDING))
        self.accept(doc, printed)
        doc.reload()
        self.assertEqual(doc.docstatus, 1)
        self.assertEqual(doc.provider_message, PAPER)
        pending = self.wait_event("agent.fiscal", level="warning")[-1]
        self.assertEqual(pending.message, MSG_PENDING)
        self.assertEqual(data(pending)["pending"], 1)

    def test_no_duplicate_after_disconnect(self):
        """The connection drops after the receipt was sent → the repeat checks the last receipt, no duplicate."""
        self.ready_device()
        shift, doc = self.receipt()
        task = self.prepare(doc)
        self.emu_mode(drop=1)
        r = self.call("/v1/fiscal/sell", {"task": task})
        self.assertEqual(r.status_code, 504, r.text)
        self.assertEqual(r.json()["message"], MSG_LOST)
        self.assertEqual(self.emu_get("stats")["receipts"], 1)
        again = self.ok("/v1/fiscal/sell", {"task": task})
        self.assertTrue(again["ok"] and again["recovered"], again)
        self.assertEqual(self.emu_get("stats")["receipts"], 1)
        self.assertEqual(again["no"], self.emu_get("tape")[-1]["no"])
        self.accept(doc, again)
        doc.reload()
        self.assertEqual(doc.docstatus, 1)
        self.assertEqual(doc.fiscal_code, str(again["DI"]))
        # the page asks again (its answer was lost): the stored answer, no device call
        self.assertEqual(self.ok("/v1/fiscal/sell", {"task": task})["no"], again["no"])
        self.assertEqual(self.emu_get("stats")["receipts"], 1)
        self.wait_event("agent.duplicate_check", message="Чек уже пробито, повтор не відправлено")

    def test_cors_and_private_network(self):
        """A foreign Origin is refused; the site of the pairing is allowed with Private Network Access."""
        self.emulator()
        self.start_agent()
        evil = "https://evil.example"
        # before the pairing only status and pair answer a secure page; nothing else without a session
        self.assertEqual(self.call("/v1/status", method="GET", origin="http://evil.example", session=None).status_code, 403)
        r = self.call("/v1/discover", origin=evil, session=None)
        self.assertEqual((r.status_code, r.json()["message"]), (401, MSG_NOT_PAIRED))
        r = self.call("/v1/status", method="GET", origin=self.site.url, session=None)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["paired"])
        self.assertNotIn("site", r.json())
        self.pair()
        preflight = self.call("/v1/discover", method="OPTIONS", headers={"Access-Control-Request-Method": "POST",
                              "Access-Control-Request-Private-Network": "true", "Access-Control-Request-Headers": "x-beeone-session"})
        self.assertEqual(preflight.status_code, 204)
        self.assertEqual(preflight.headers["Access-Control-Allow-Origin"], self.site.url)
        self.assertEqual(preflight.headers["Access-Control-Allow-Private-Network"], "true")
        self.assertIn("X-HiveFirm-Session", preflight.headers["Access-Control-Allow-Headers"])
        allowed = self.call("/v1/status", method="GET")
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.headers["Access-Control-Allow-Origin"], self.site.url)
        self.assertTrue(allowed.json()["authorized"])
        for method, path in (("OPTIONS", "/v1/discover"), ("POST", "/v1/discover"), ("GET", "/v1/status"), ("POST", "/v1/pair")):
            r = self.call(path, {"token": "x"}, method=method, origin=evil)
            self.assertEqual(r.status_code, 403, (method, path))
            self.assertNotIn("Access-Control-Allow-Origin", r.headers)
        r = self.call("/v1/discover", session=None)
        self.assertEqual((r.status_code, r.json()["message"]), (401, MSG_NOT_PAIRED))
        r = self.call("/v1/discover", session="forged")
        self.assertEqual(r.status_code, 401)
        r = self.call("/v1/status", method="GET", headers={"Host": f"evil.example:{self.port}"})
        self.assertEqual(r.status_code, 403)  # DNS rebinding
        self.wait_event("agent.cors", check=lambda rows: any(evil in text(r) for r in rows))

    def test_log_forwarding_offline_buffer(self):
        """The server is unreachable → the events stay in the local journal; after reconnection all reach it."""
        self.emulator()
        self.start_agent()
        self.pair()
        self.ok("/v1/discover")
        self.registered()
        self.site.pump(lambda: not [e for e in self.local_journal() if e["seq"] > self.delivered_seq()], what="delivery")
        self.site.offline = True
        marker = max(e["seq"] for e in self.local_journal())
        self.ok("/v1/discover")
        self.ok("/v1/status")
        offline = self.ok("/v1/diagnostics")
        self.assertFalse(offline["delivered"])
        time.sleep(0.8)  # several attempts of the sender
        local = [e for e in self.local_journal() if e["seq"] > marker]
        self.assertGreaterEqual(len(local), 4)
        self.assertIn("agent.diagnostics", {e["event"] for e in local})
        self.assertFalse(frappe.db.exists("POS Event Log", {"pos_register": self.register.name, "seq": [">", marker], "source": "agent"}))
        self.agent_proc.stop()  # the buffer survives a restart of the program
        self.start_agent()
        self.site.offline = False
        expected = {e["seq"] for e in self.local_journal() if e["seq"] > marker}

        def delivered():
            seqs = set(frappe.get_all("POS Event Log", filters={"pos_register": self.register.name, "source": "agent", "seq": [">", marker]}, pluck="seq"))
            return expected <= seqs

        self.site.pump(delivered, what="all buffered events")
        diagnostics = data(self.events("agent.diagnostics")[-1])
        self.assertEqual(diagnostics["version"], self.version)
        self.assertTrue(diagnostics["journal"])
        self.assertIn("adapters", diagnostics)

    def delivered_seq(self):
        path = self.data_dir / "journal.cursor"
        return int(path.read_text()) if path.exists() else 0

    def test_secrets_not_logged(self):
        """Neither the operator password, the program key, the session key nor Authorization reach the journal."""
        password = "Pa55-secret-308"
        self.emulator(password=password)
        self.start_agent()
        self.pair()
        self.ok("/v1/discover")
        self.ok("/v1/device/credentials", {"operator": 1, "password": password})
        self.registered()
        self.ok("/v1/fiscal/tables")
        self.ok("/v1/diagnostics")
        self.site.pump(lambda: self.delivered_seq() >= max(e["seq"] for e in self.local_journal()), what="delivery")
        key = json.loads((self.data_dir / "config.json").read_text())["key"]
        self.assertTrue(key)
        local = "\n".join((self.data_dir / n).read_text() for n in ("journal.log",))
        server = json.dumps(frappe.get_all("POS Event Log", filters={"pos_register": self.register.name}, fields=["message", "data", "event"]), ensure_ascii=False)
        self.assertIn("agent.device_request", local)
        self.assertIn("agent.device_request", server)
        for text in (local, server):
            for secret in (password, key, self.session, "Digest ", "Authorization", "X-HiveFirm-Agent-Key"):
                self.assertNotIn(secret, text)

    def test_com_scanner_scan_event(self):
        """A COM scanner: a line up to CR/LF is a barcode, sent to the page as the event scan."""
        master, slave = pty.openpty()
        try:
            self.emulator()
            self.start_agent(serial_ports=os.ttyname(slave))
            self.pair()
            refused = WebSocket(self.port, "/v1/events", self.site.url)
            self.assertEqual(refused.status, 401)
            refused.close()
            ws = WebSocket(self.port, f"/v1/events?session={self.session}", self.site.url)
            self.assertEqual(ws.status, 101)
            self.assertEqual(ws.receive()["type"], "hello")
            self.wait_event("agent.scanner")
            os.write(master, b"4820000003081\r\n")
            while (event := ws.receive())["type"] != "scan":
                pass
            self.assertEqual((event["code"], event["port"]), ("4820000003081", os.ttyname(slave)))
            ws.close()
        finally:
            os.close(master)
            os.close(slave)
