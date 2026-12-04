# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2731: обмін з 1С через веб без файла стану (docs/інтеграції/обмін-з-1С.md, «Як це працює»).

Обробка 1С бере стан обміну в BeeOne (`sent_state`, за ключем) і надсилає пакет (`receive`); прийнятий пакет одразу
оновлює стан: нові й змінені об'єкти — їхні версії, видалені — зникають. До першого пакета стан — з дзеркала.
"""

import io
import json
import os
import tempfile
import zipfile
from unittest.mock import patch

import frappe

from beeone_app.migration.utp import sync
from beeone_app.tests.base import BeeOneTestCase


def _packet(records, deleted=None):
	buf = io.BytesIO()
	with zipfile.ZipFile(buf, "w") as zf:
		root = "beeone-1c-changes-20261204T170000/"
		zf.writestr(root + "manifest.json", "﻿" + json.dumps({"format": "beeone-1c-dump", "mode": "changes"}))
		by_file = {}
		for folder, onec_type, ref, version in records:
			line = json.dumps({"_type": onec_type, "Ссылка": {"ref": ref}, "ВерсияДанных": version}, ensure_ascii=False)
			by_file.setdefault(f"{root}{folder}/{onec_type.split('.', 1)[1]}.jsonl", []).append(line)
		for name, lines in by_file.items():
			zf.writestr(name, "﻿" + "\r\n".join(lines) + "\r\n")
		zf.writestr(root + "changes.json", "﻿" + json.dumps({"deleted": deleted or {}}, ensure_ascii=False))
	return buf.getvalue()


class TestOneCWebState(BeeOneTestCase):
	def setUp(self):
		super().setUp()
		self.dir = tempfile.mkdtemp()
		path = os.path.join(self.dir, "onec-sent-state.tsv")
		self._patch = [patch.object(sync, "sent_state_path", lambda: path), patch.object(sync, "_mirror_state",
			lambda: {"Справочник.Контрагенты\tc-1": "v1", "Документ.РеализацияТоваровУслуг\td-1": "v1"})]
		for p in self._patch:
			p.start()
			self.addCleanup(p.stop)

	def test_state_starts_from_mirror_and_follows_packets(self):
		self.assertEqual(len(sync._read_sent_state()), 2)
		sync.remember_sent(_packet(
			[("catalogs", "Справочник.Контрагенты", "c-1", "v2"), ("documents", "Документ.РеализацияТоваровУслуг", "d-2", "v1")],
			deleted={"Документ.РеализацияТоваровУслуг": ["d-1"]}))
		state = sync._read_sent_state()
		self.assertEqual(state, {"Справочник.Контрагенты\tc-1": "v2", "Документ.РеализацияТоваровУслуг\td-2": "v1"})
		# the next packet starts from the saved state, not from the mirror
		sync.remember_sent(_packet([("documents", "Документ.РеализацияТоваровУслуг", "d-3", "v1")]))
		self.assertEqual(len(sync._read_sent_state()), 3)

	def test_sent_state_needs_the_key(self):
		with patch.object(sync, "_rule", lambda: frappe._dict(name="rule", enabled=1)), \
				patch.object(sync, "_key_ok", lambda rule, key: key == "good"), \
				patch.object(frappe, "get_request_header", lambda name, default=None: "bad" if name == "X-BeeOne-Key" else None):
			self.assertEqual(sync.sent_state(), {"ok": 0, "error": "forbidden"})
		frappe.response.pop("filecontent", None)
		with patch.object(sync, "_rule", lambda: frappe._dict(name="rule", enabled=1)), \
				patch.object(sync, "_key_ok", lambda rule, key: key == "good"), \
				patch.object(frappe, "get_request_header", lambda name, default=None: "good" if name == "X-BeeOne-Key" else None):
			sync.sent_state()
		lines = frappe.response.pop("filecontent").decode("utf-8").splitlines()
		frappe.response.pop("type", None)
		frappe.response.pop("filename", None)
		self.assertEqual(lines[0], "#beeone-state\t2")
		self.assertIn("Справочник.Контрагенты\tc-1\tv1", lines)

	def test_save_packet_updates_the_state(self):
		with patch.object(sync, "inbox_path", lambda: self.dir), patch.object(sync, "enqueue", lambda: None):
			sync.save_packet(_packet([("documents", "Документ.РеализацияТоваровУслуг", "d-9", "v5")]), "p.zip", "http")
		self.assertEqual(sync._read_sent_state().get("Документ.РеализацияТоваровУслуг\td-9"), "v5")


class TestOneCPacketParts(BeeOneTestCase):
	"""Обробка надсилає зміни частинами `…-0003-of-0012.zip`: сторінка показує «частина 3 з 12»; кожна прийнята частина
	одразу додається до стану (обрив на частині N — наступний запуск продовжує з неї)."""

	def test_part_from_file_name(self):
		self.assertEqual(sync.packet_part("beeone-1c-changes-20261204T170000-0003-of-0012.zip"), (3, 12))
		self.assertEqual(sync.packet_part("beeone-1c-changes-20261204T170000.zip"), (None, None))
		self.assertEqual(sync.packet_part(None), (None, None))

	def test_parts_add_up(self):
		path = os.path.join(tempfile.mkdtemp(), "onec-sent-state.tsv")
		with patch.object(sync, "sent_state_path", lambda: path), patch.object(sync, "_mirror_state", lambda: {}):
			sync.remember_sent(_packet([("catalogs", "Справочник.Контрагенты", "c-1", "v1")]))
			sync.remember_sent(_packet([("documents", "Документ.ЗаказПокупателя", "o-1", "v1")]))
			sync.remember_sent(_packet([("documents", "Документ.РеализацияТоваровУслуг", "s-1", "v1")],
				deleted={"Справочник.Контрагенты": ["c-0"]}))
			self.assertEqual(len(sync._read_sent_state()), 3)
