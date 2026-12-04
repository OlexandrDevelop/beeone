# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2728: обробка 1С до перейменування продукту лишається робочою — заголовок `X-HiveFirm-Key` / `X-HiveFirm-File` і
формат пакета `hivefirm-1c-dump` приймаються так само, як `X-BeeOne-Key` і `beeone-1c-dump`."""

import io
import json
import unittest
import zipfile
from unittest import mock

import frappe

from beeone_app.migration.utp import sync


def _packet(fmt):
	buf = io.BytesIO()
	with zipfile.ZipFile(buf, "w") as zf:
		zf.writestr("manifest.json", json.dumps({"format": fmt, "format_version": 1, "mode": "changes"}))
	return buf.getvalue()


class TestLegacyExchange(unittest.TestCase):
	def _receive(self, headers):
		rule = frappe._dict(name="r", enabled=1)
		request = mock.Mock(files=None, get_data=mock.Mock(return_value=b"zip"))
		with mock.patch.object(sync, "_rule", return_value=rule), \
				mock.patch.object(sync, "_key_ok", side_effect=lambda r, key: key == "secret"), \
				mock.patch.object(sync, "save_packet", return_value="P-1") as save, \
				mock.patch.object(sync.frappe, "get_request_header", side_effect=lambda name: headers.get(name)), \
				mock.patch.object(sync.frappe, "request", request, create=True), \
				mock.patch.object(sync.frappe.db, "commit"):
			frappe.local.response = frappe._dict()
			return sync.receive(), save

	def test_new_and_old_header_are_accepted(self):
		for headers in ({"X-BeeOne-Key": "secret", "X-BeeOne-File": "a.zip"}, {"X-HiveFirm-Key": "secret", "X-HiveFirm-File": "a.zip"}):
			result, save = self._receive(headers)
			self.assertEqual(result, {"ok": 1, "packet": "P-1"}, headers)
			self.assertEqual(save.call_args.args[1], "a.zip")

	def test_wrong_key_is_refused(self):
		result, save = self._receive({"X-HiveFirm-Key": "other"})
		self.assertEqual(result["ok"], 0)
		save.assert_not_called()

	def test_old_and_new_packet_format(self):
		for fmt in ("beeone-1c-dump", "hivefirm-1c-dump"):
			with zipfile.ZipFile(io.BytesIO(_packet(fmt))) as zf:
				self.assertEqual(sync._manifest(zf)["format"], fmt)
		with zipfile.ZipFile(io.BytesIO(_packet("other"))) as zf, self.assertRaises(frappe.ValidationError):
			sync._manifest(zf)


if __name__ == "__main__":
	unittest.main()
