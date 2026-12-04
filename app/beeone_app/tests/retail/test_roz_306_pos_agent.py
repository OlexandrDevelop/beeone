# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE
"""ROZ-306 contract, including the schema prerequisite transferred from ROZ-307.1.

Sources: програма-каси.md (installation, pairing, registration, record, rights),
фіскальні-пристрої.md (MG fields, operator range, encrypted password).
"""
import json
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import frappe
import requests
from frappe.utils.password import get_decrypted_password
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from beeone_app.retail import agent, enums
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_user
from beeone_app.tests.factories.retail import (
    make_fiscal_device_setting,
    make_pos_register,
    make_pos_shift,
)


class TestRoz306PosAgent(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        from beeone_app.company.settings import clear_settings_cache
        frappe.db.set_single_value("BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1})
        clear_settings_cache()
        self.cashier = make_user(roles=["Касир"]).name
        self.register = make_pos_register(cashiers=[{"user": self.cashier}])
        self.tokens = []
        self.old_request = getattr(frappe.local, "request", None)

    def tearDown(self):
        frappe.local.request = self.old_request
        frappe.set_user("Administrator")
        for token in self.tokens:
            frappe.cache().delete_value(agent._token_key(token))
        super().tearDown()

    def token(self):
        frappe.set_user(self.cashier)
        token = agent.pairing_token(self.register.name)
        self.tokens.append(token)
        return token

    def pair(self, token=None, agent_id=None):
        token = token or self.token()
        frappe.set_user("Guest")
        return agent.pair(token, agent_id or str(uuid4()), "1.0", "linux", "t2602-host")

    @contextmanager
    def headers(self, pair, key=None):
        previous = getattr(frappe.local, "request", None)
        frappe.local.request = Request(EnvironBuilder(headers={"X-HiveFirm-Agent-ID": pair["agent_id"], "X-HiveFirm-Agent-Key": key or pair["key"]}).get_environ())
        try:
            yield
        finally:
            frappe.local.request = previous

    def info(self, **values):
        return {"model": "N707TS", "serial": "S" + uuid4().hex[:12], "fiscal_number": "F" + uuid4().hex[:12], "address": "192.168.8.2", **values}

    def test_structure_and_rights(self):
        meta = frappe.get_meta("POS Agent")
        for field in ("agent_id", "pos_register", "paired_by", "key_hash", "version", "os", "host", "last_seen", "revoked"):
            self.assertIsNotNone(meta.get_field(field), field)
        self.assertTrue(meta.get_field("agent_id").unique)
        self.assertEqual({p.role for p in meta.permissions}, {"Адміністратор"})
        pair = self.pair()
        self.assertFalse(frappe.has_permission("POS Agent", "read", user=self.cashier))
        frappe.set_user("Administrator")
        doc = frappe.get_doc("POS Agent", pair["agent_id"])
        self.assertNotIn("key_hash", doc.as_dict())
        doc.version = "forged"
        with self.assertRaises(frappe.PermissionError):
            doc.save()
        admin = make_user(roles=["Адміністратор"]).name
        frappe.set_user(admin)
        doc.reload()
        doc = frappe.get_doc(doc.as_dict())
        doc.revoked = 1
        doc.save()
        self.assertTrue(frappe.db.exists("POS Event Log", {"event": "agent.revoke", "pos_register": self.register.name}))
        doc.revoked = 0
        with self.assertRaises(frappe.PermissionError):
            doc.save()
        with self.assertRaises(frappe.PermissionError):
            frappe.get_doc({"doctype": "POS Agent", "agent_id": str(uuid4()), "pos_register": self.register.name, "paired_by": self.cashier, "key_hash": "x" * 64}).insert()

    def test_pairing_token_single_use_and_expiry(self):
        token = self.token()
        self.pair(token)
        with self.assertRaises(frappe.PermissionError):
            self.pair(token)
        token = self.token()
        with patch.object(agent.time, "time", return_value=time.time() + 360), self.assertRaises(frappe.PermissionError):
            self.pair(token)
        frappe.set_user("Administrator")
        with self.assertRaises(frappe.PermissionError):
            agent.pairing_token(self.register.name)
        token = self.token()
        frappe.db.set_value("User", self.cashier, "enabled", 0)
        with self.assertRaises(frappe.PermissionError):
            self.pair(token)

    def test_pair_creates_agent_and_key(self):
        token = self.token()
        pair = self.pair(token)
        row = frappe.db.get_value("POS Agent", pair["agent_id"], ["key_hash", "pos_register", "paired_by", "version", "os", "host", "last_seen"], as_dict=True)
        self.assertEqual(row.key_hash, agent._hash(pair["key"]))
        self.assertNotIn(pair["key"], json.dumps(row, default=str))
        self.assertEqual(row.pos_register, self.register.name)
        self.assertEqual(row.paired_by, self.cashier)
        self.assertEqual((row.version, row.os, row.host), ("1.0", "linux", "t2602-host"))
        self.assertIsNotNone(row.last_seen)
        self.assertTrue(frappe.db.exists("POS Event Log", {"event": "agent.pair", "pos_register": self.register.name}))
        with self.assertRaises(frappe.PermissionError):
            self.pair(self.token(), pair["agent_id"])
        with self.headers(pair):
            self.assertEqual(agent.heartbeat("1.1"), {"version": agent.server_version()})
        self.assertEqual(frappe.session.user, "Guest")
        self.assertEqual(frappe.db.get_value("POS Agent", pair["agent_id"], "version"), "1.1")

    def test_agent_auth_revoked(self):
        pair = self.pair()
        # Keep denial commits from committing test fixtures; inspect the durable event
        # in the same transaction. A separate HTTP test covers actual rollback behavior.
        with patch.object(frappe.db, "commit") as commit:
            with self.headers(pair, "wrong"):
                with self.assertRaises(frappe.AuthenticationError):
                    agent.heartbeat("1")
                self.assertEqual(frappe.local.response.http_status_code, 401)
            self.assertTrue(commit.called)
            frappe.db.set_value("POS Agent", pair["agent_id"], "revoked", 1)
            with self.headers(pair), self.assertRaises(frappe.AuthenticationError):
                agent.register_device(self.info())
            with self.headers({"agent_id": str(uuid4()), "key": "unknown"}), self.assertRaises(frappe.AuthenticationError):
                agent.heartbeat("1")
            self.assertGreaterEqual(frappe.db.count("POS Event Log", {"event": "agent.auth", "pos_register": self.register.name}), 2)
            logs = frappe.get_all("POS Event Log", filters={"event": "agent.auth", "pos_register": self.register.name}, fields=["message", "data"])
            self.assertNotIn(pair["key"], json.dumps(logs))

    def test_register_device_creates_fiscal_device(self):
        pair, info = self.pair(), self.info(password="secret-306", operator=2)
        with self.headers(pair):
            result = agent.register_device(info)
            agent.update_device("192.168.8.3")
        doc = frappe.get_doc("Fiscal Device Setting", result["fiscal_device"])
        self.assertEqual((doc.provider, doc.serial_number, doc.fiscal_number), ("mg_helpmicro", info["serial"], info["fiscal_number"]))
        self.assertEqual(doc.title, f"MG {info['model']} {info['serial']}")
        self.assertEqual(doc.organization, self.register.organization)
        self.assertEqual((doc.device_address, doc.device_operator, doc.agent_id), ("192.168.8.3", 2, pair["agent_id"]))
        self.assertEqual(get_decrypted_password(doc.doctype, doc.name, "device_password"), "secret-306")
        self.assertNotEqual(doc.device_password, "secret-306")
        from beeone_app.retail.fiscal.secrets import public_dict, strip_secrets
        self.assertNotIn("device_password", public_dict(doc))
        self.assertNotIn("secret-306", strip_secrets("error secret-306", doc.name))
        doc.device_password = ""
        doc.save(ignore_permissions=True)
        self.assertEqual(get_decrypted_password(doc.doctype, doc.name, "device_password"), "secret-306")
        from beeone_app.retail.doctype.fiscal_device_setting.fiscal_device_setting_form import (
            copy_setting,
        )
        copied = frappe.copy_doc(doc)
        copy_setting(copied, doc)
        self.assertFalse(copied.device_password)
        self.assertFalse(copied.device_address)
        self.assertFalse(copied.agent_id)
        self.assertEqual(copied.device_operator, 2)
        self.assertEqual(frappe.db.get_value("POS Register", self.register.name, "fiscal_device"), doc.name)

    def test_register_device_existing_same_serial(self):
        pair, info = self.pair(), self.info()
        info.pop("fiscal_number")
        with self.headers(pair):
            first = agent.register_device(info)
            again = agent.register_device({**info, "address": "192.168.8.4"})
        self.assertEqual(first, again)
        self.assertEqual(frappe.db.count("Fiscal Device Setting", {"serial_number": info["serial"]}), 1)
        self.assertEqual(frappe.db.get_value("Fiscal Device Setting", first["fiscal_device"], "fiscal_number"), info["serial"])

    def test_registration_conflicts_and_shifts(self):
        pair, info = self.pair(), self.info()
        frappe.set_user("Administrator")
        make_pos_shift(pos_register=self.register.name, cashier=self.cashier)
        frappe.set_user("Guest")
        with self.headers(pair), self.assertRaises(frappe.PermissionError):
            agent.register_device(info)
        self.assertFalse(frappe.db.exists("Fiscal Device Setting", {"serial_number": info["serial"]}))
        self.assertEqual(frappe.db.get_value("POS Register", self.register.name, "fiscal_device"), self.register.fiscal_device)

    def test_agent_writes_log_for_own_register(self):
        from beeone_app.retail import pos_log

        pair = self.pair()
        self.assertIn(pos_log.write, frappe.guest_methods)
        with self.headers(pair):
            self.assertEqual(pos_log.write([{"event": "agent.discover", "source": "server", "data": {"agent_key": pair["key"]}}]), {"written": 1, "rejected": []})
            with self.assertRaises(frappe.PermissionError):
                pos_log.write([{"event": "agent.discover", "pos_register": "another"}])
        row = frappe.db.get_value("POS Event Log", {"event": "agent.discover", "pos_register": self.register.name}, ["source", "data"], as_dict=True)
        self.assertEqual(row.source, "agent")
        self.assertNotIn(pair["key"], str(row.data))

    def test_installer_by_os(self):
        # File distribution is tested with real files; installer production belongs to ROZ-308.
        root = Path("/tmp/beebox-t2602")
        root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="installers-", dir=root) as folder:
            for os, pattern in agent.INSTALLERS.items():
                path = Path(folder) / pattern.format(version=agent.server_version())
                path.write_bytes(b"installer " + os.encode())
                with patch.object(frappe, "get_app_path", return_value=str(path)):
                    agent.installer(os)
                self.assertEqual(frappe.local.response.filename, path.name)
                self.assertEqual(frappe.local.response.filecontent, path.read_bytes())
            with self.assertRaises(frappe.ValidationError):
                agent.installer("../../etc/passwd")
            with patch.object(frappe, "get_app_path", return_value=str(Path(folder) / "missing")), self.assertRaises(frappe.DoesNotExistError):
                agent.installer("windows")


    def test_http_denial_is_401_and_journal_survives_rollback(self):
        marker = str(uuid4())
        count = frappe.db.count("POS Event Log", {"event": "agent.auth", "message": agent.INVALID_KEY})
        response = requests.post(
            "http://127.0.0.1:8000/api/method/beeone_app.retail.agent.heartbeat",
            headers={"Host": frappe.local.site, "X-HiveFirm-Agent-ID": marker, "X-HiveFirm-Agent-Key": "never-log-this-key"},
            data={"version": "1"}, timeout=10,
        )
        self.assertEqual(response.status_code, 401, response.text)
        self.assertIn("AuthenticationError", response.text)
        self.assertNotIn("never-log-this-key", response.text)
        self.assertEqual(frappe.db.count("POS Event Log", {"event": "agent.auth", "message": agent.INVALID_KEY}), count + 1)

    def test_browser_journal_without_agent_headers(self):
        from beeone_app.retail import pos_log
        frappe.set_user(self.cashier)
        self.assertIsNone(agent.authenticated_agent())
        self.assertEqual(pos_log.write([{"event": "page.test", "pos_register": self.register.name}])["written"], 1)
        self.assertEqual(frappe.db.get_value("POS Event Log", {"event": "page.test", "pos_register": self.register.name}, "source"), "page")

    def test_state_exposes_server_agent_version(self):
        from beeone_app.retail.page.pos_workplace.pos_workplace import get_state
        frappe.set_user(self.cashier)
        self.assertEqual(get_state(self.register.name)["agent_version"], agent.server_version())

    def test_existing_serial_cannot_be_taken_from_another_register(self):
        pair, info = self.pair(), self.info()
        with self.headers(pair):
            first = agent.register_device(info)
        frappe.set_user("Administrator")
        other = make_pos_register(organization=self.register.organization, cashiers=[{"user": self.cashier}])
        frappe.set_user(self.cashier)
        token = agent.pairing_token(other.name)
        self.tokens.append(token)
        other_pair = self.pair(token)
        with self.headers(other_pair):
            with self.assertRaises(frappe.PermissionError):
                agent.register_device(info)
            with self.assertRaises(frappe.PermissionError):
                agent.update_device("192.168.8.9")
        self.assertEqual(frappe.db.count("Fiscal Device Setting", {"serial_number": info["serial"]}), 1)
        self.assertEqual(frappe.db.get_value("POS Register", self.register.name, "fiscal_device"), first["fiscal_device"])

    def test_mg_schema_operator_and_copy(self):
        meta = frappe.get_meta("Fiscal Device Setting")
        self.assertIn("mg_helpmicro", enums.ids("fiscal_provider"))
        self.assertEqual(meta.get_field("provider").options, enums.options("fiscal_provider"))
        self.assertEqual(meta.get_field("device_password").fieldtype, "Password")
        self.assertEqual(meta.get_field("device_password").permlevel, 1)
        self.assertTrue(meta.get_field("device_address").no_copy)
        for operator in (0, 100):
            doc = frappe.new_doc("Fiscal Device Setting")
            doc.provider, doc.device_operator = "mg_helpmicro", operator
            # Full real validation with a unique identity.
            doc.update({"title": str(uuid4()), "organization": self.register.organization, "fiscal_number": uuid4().hex[:20]})
            self.assertFrappeError(lambda doc=doc: doc.insert(ignore_permissions=True), "Номер оператора апарата має бути від 1 до 99")

    def test_populated_postgresql_migration_idempotent_conflicts_and_references(self):
        from beeone_app.patches.t2602_pos_agent import execute
        self.assertEqual(frappe.db.db_type, "postgres")
        pair = self.pair()
        frappe.set_user("Administrator")
        device = make_fiscal_device_setting(organization=self.register.organization, serial_number="DUP-306", provider_password="preserve-encrypted-306")
        # A legacy conflict is intentionally retained, never silently deduplicated.
        frappe.db.set_value("Fiscal Device Setting", self.register.fiscal_device, "serial_number", "DUP-306")
        shift = make_pos_shift(pos_register=self.register.name, cashier=self.cashier)
        names = [self.register.fiscal_device, device.name]
        before = frappe.get_all("Fiscal Device Setting", filters={"name": ["in", names]}, fields=["*"], order_by="name")
        key_hash = frappe.db.get_value("POS Agent", pair["agent_id"], "key_hash")
        execute()
        execute()
        after = frappe.get_all("Fiscal Device Setting", filters={"name": ["in", names]}, fields=["*"], order_by="name")
        self.assertEqual(before, after)
        self.assertEqual(get_decrypted_password("Fiscal Device Setting", device.name, "provider_password"), "preserve-encrypted-306")
        self.assertEqual(frappe.db.get_value("POS Register", self.register.name, "fiscal_device"), self.register.fiscal_device)
        self.assertEqual(frappe.db.get_value("POS Shift", shift.name, "pos_register"), self.register.name)
        self.assertEqual(frappe.db.get_value("POS Agent", pair["agent_id"], "key_hash"), key_hash)
