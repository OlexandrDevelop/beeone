# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2537: «Відображати в бухобліку» перенесеного з 1С документа.

1С-документи НалоговаяНакладная і РегистрацияВходящегоНалоговогоДокумента не мають реквізиту
ОтражатьВБухгалтерскомУчете, але пишуть проводки: без реквізиту позначка 1, 0 — лише за явного false. Так і в `header`
(створення), і в `apply_ledger_flags` (виправлення вже перенесених). Те саме для ОтражатьВУправленческомУчете.
"""

from types import SimpleNamespace
from unittest import mock

import frappe

from beeone_app.migration.utp import documents, management
from beeone_app.tests.base import HiveFirmTestCase

TAX_INVOICE = {"_type": "Документ.НалоговаяНакладная", "Ссылка": {"ref": "ti-1"}, "Дата": "2025-03-04T10:00:00",
    "Номер": "000000001", "Проведен": True}
EXPLICIT_TRUE = {**TAX_INVOICE, "Ссылка": {"ref": "ti-2"}, "ОтражатьВБухгалтерскомУчете": True}
EXPLICIT_FALSE = {**TAX_INVOICE, "Ссылка": {"ref": "ti-3"}, "ОтражатьВБухгалтерскомУчете": False}


def _ctx(records=(), mapped=None):
    return SimpleNamespace(
        ref=lambda value, doctype: "X",
        pkg=SimpleNamespace(records=lambda onec_type: list(records) if onec_type == "Документ.НалоговаяНакладная" else []),
        map=SimpleNamespace(data=mapped or {}),
        count=mock.Mock(),
    )


class TestUtpLedgerFlagDefault(HiveFirmTestCase):
    def test_header_without_attribute_reflects_in_ledger(self):
        for r, expected in ((TAX_INVOICE, 1), (EXPLICIT_TRUE, 1), (EXPLICIT_FALSE, 0)):
            vals = documents.header(_ctx(), r, warehouse_field=None, department=False)
            self.assertEqual(vals["reflect_in_ledger"], expected, r["Ссылка"]["ref"])

    def test_apply_ledger_flags_without_attribute_sets_one(self):
        records = (TAX_INVOICE, EXPLICIT_TRUE, EXPLICIT_FALSE)
        mapped = {(r["_type"], r["Ссылка"]["ref"]): ("Tax Invoice", "TI-" + r["Ссылка"]["ref"]) for r in records}
        self.assertTrue(frappe.get_meta("Tax Invoice").has_field("reflect_in_ledger"))
        ctx = _ctx(records, mapped)
        with mock.patch.dict(documents.MAPPERS, {"Документ.НалоговаяНакладная": None}, clear=True), \
                mock.patch.object(frappe.db, "set_value") as set_value, mock.patch.object(frappe.db, "commit"):
            documents.apply_ledger_flags(ctx)
        flags = {c.args[1]: c.args[3] for c in set_value.call_args_list if c.args[2] == "reflect_in_ledger"}
        self.assertEqual(flags, {"TI-ti-1": 1, "TI-ti-2": 1, "TI-ti-3": 0})
        ctx.count.assert_called_once_with("ledger_flags", 3)

    def test_management_flag_without_attribute_is_one(self):
        self.assertEqual(management.flag(TAX_INVOICE), 1)
        self.assertEqual(management.flag({**TAX_INVOICE, "ОтражатьВУправленческомУчете": True}), 1)
        self.assertEqual(management.flag({**TAX_INVOICE, "ОтражатьВУправленческомУчете": False}), 0)
