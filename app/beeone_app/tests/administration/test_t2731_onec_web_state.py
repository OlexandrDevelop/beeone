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

	def test_disabled_exchange_is_told_apart(self):
		"""Обробка 1С показує різні підказки: обмін вимкнено (увімкнути на сторінці) і ключ не той (створити новий)."""
		with patch.object(sync, "_rule", lambda: frappe._dict(name="rule", enabled=0)):
			self.assertEqual(sync.sent_state(), {"ok": 0, "error": "disabled"})
			self.assertEqual(sync.receive(), {"ok": 0, "error": "disabled"})
		with patch.object(sync, "_rule", lambda: None):
			self.assertEqual(sync.sent_state(), {"ok": 0, "error": "disabled"})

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


class TestOneCRunProgress(BeeOneTestCase):
	"""Картка запуску на сторінці «Обмін з 1С»: отримано / завантажено частин і оцінка часу до кінця."""

	def _part(self, n, parts, status, received, took=None):
		from frappe.utils import add_to_date

		values = {"doctype": sync.PACKET, "file_name": f"beeone-1c-changes-20991231T000000-{n:04d}-of-{parts:04d}.zip",
			"file_path": "/tmp/none.zip", "source": "http", "status": status, "received_at": received}
		if took is not None:
			values.update(started_at=received, finished_at=add_to_date(received, seconds=took))
		frappe.get_doc(values).insert(ignore_permissions=True)

	def test_progress_and_estimate(self):
		from frappe.utils import add_to_date, get_datetime

		t0 = get_datetime("2099-12-31 10:00:00")
		self._part(1, 6, "done", t0, took=60)
		self._part(2, 6, "done", add_to_date(t0, seconds=30), took=120)
		self._part(3, 6, "running", add_to_date(t0, seconds=60))
		run = sync.run_progress(now=add_to_date(t0, minutes=3))
		self.assertEqual((run["parts"], run["received"], run["processed"], run["running"], run["done"]), (6, 3, 2, True, False))
		# 4 not loaded × 90 s = 360 s; 3 not received × 30 s + 90 s = 180 s → 360 s
		self.assertEqual(run["eta_seconds"], 360)

	def test_finished_run_is_shown_for_a_while(self):
		from frappe.utils import add_to_date, get_datetime

		t0 = get_datetime("2099-12-31 10:00:00")
		self._part(1, 2, "done", t0, took=10)
		self._part(2, 2, "failed", add_to_date(t0, seconds=5), took=10)
		run = sync.run_progress(now=add_to_date(t0, minutes=5))
		self.assertTrue(run["done"])
		self.assertEqual((run["failed"], run["eta_seconds"]), (1, None))
		self.assertIsNone(sync.run_progress(now=add_to_date(t0, hours=2)))


class TestOneCSameContent(BeeOneTestCase):
	"""1С перезаписує `ВерсияДанных` і без зміни даних (перепроведення, база з копії): документ з тим самим змістом, що
	в дзеркалі, — не зміна (не питання про закритий період); інший зміст — зміна."""

	def _pkg(self):
		mirror, delta = tempfile.mkdtemp(), tempfile.mkdtemp()
		os.makedirs(os.path.join(mirror, "documents"))
		with open(os.path.join(mirror, "documents", "ЗаказПокупателя.jsonl"), "w", encoding="utf-8") as fh:
			fh.write(json.dumps({"_type": "Документ.ЗаказПокупателя", "Ссылка": {"ref": "d-1"}, "Номер": "1",
				"Товары": [{"Количество": 2}], "ВерсияДанных": "v1"}, ensure_ascii=False) + "\n")
		return sync.OverlayPackage(mirror, delta, {})

	def test_same_content_is_not_a_change(self):
		ctx = frappe._dict(pkg=self._pkg())
		same = {"_type": "Документ.ЗаказПокупателя", "Ссылка": {"ref": "d-1"}, "ВерсияДанных": "v2", "Номер": "1",
			"Товары": [{"Количество": 2}]}
		other = dict(same, Товары=[{"Количество": 3}])
		new = dict(same, Ссылка={"ref": "d-2"})
		self.assertTrue(sync.Sync().unchanged(ctx, "Документ.ЗаказПокупателя", same))
		self.assertFalse(sync.Sync().unchanged(ctx, "Документ.ЗаказПокупателя", other))
		self.assertFalse(sync.Sync().unchanged(ctx, "Документ.ЗаказПокупателя", new))
		# «Застосувати» (force) завжди застосовує
		self.assertFalse(sync.Sync(force=True).unchanged(ctx, "Документ.ЗаказПокупателя", same))
		self.assertFalse(sync.Sync().unchanged(frappe._dict(pkg=None), "Документ.ЗаказПокупателя", same))

	def test_same_values_of_a_document(self):
		"""Документ не перепроводиться, якщо значення, які бере BeeOne, ті самі (змінилося те, чого BeeOne не переносить)."""
		doc = frappe._dict(meta=frappe._dict(has_field=lambda f: f in ("counterparty", "document_amount")),
			counterparty="C-1", document_amount=100.0, inventory=[frappe._dict(item="I-1", qty=2.0, price=10.0)])
		doc.get = lambda key, default=None: doc[key] if key in doc else default
		self.assertTrue(sync._same_values(doc, {"counterparty": "C-1", "document_amount": 100, "comment_1c": "x"},
			{"inventory": [{"item": "I-1", "qty": 2, "price": 10.001, "doctype": "Row"}]}))
		self.assertFalse(sync._same_values(doc, {"counterparty": "C-2"}, {}))
		self.assertFalse(sync._same_values(doc, {}, {"inventory": [{"item": "I-1", "qty": 3}]}))
		self.assertFalse(sync._same_values(doc, {}, {"inventory": []}))
