# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2534: a customer order always writes its management movements, as in 1C.

Source of truth: docs/бухоблік/проводки-документів.md, А1б п. 5. The order has no accounting flags; the loader ignores
`ОтражатьВУправленческомУчете` of a 1C order and posts it with all its movements; the one-time command
`order_movements.run` reposts the posted orders left without movements (dry only counts) and changes nothing when run
again.
"""

from types import SimpleNamespace
from unittest import mock

import frappe
from frappe.beeone.registers import meta as reg_meta

from beeone_app.core import movements_check
from beeone_app.migration.utp import management, order_movements
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.sales import make_customer_order

ORDER_1C = "Документ.ЗаказПокупателя"
DOCTYPE = "Customer Order"
ORDERS = "Customer Orders Register"


class _Map:
    """utp_map of the loader without its table: (1C type, guid) -> (doctype, name)."""

    def __init__(self):
        self.data = {}

    def get(self, v, doctype=None):
        hit = self.data.get((v["type"], v["ref"]))
        return hit[1] if hit else None

    def set(self, v, doctype, docname):
        self.data[(v["type"], v["ref"])] = (doctype, docname)


def _record(ref, **values):
    return {"_type": ORDER_1C, "Ссылка": {"ref": ref}, "Номер": "БМ0000" + ref[-3:], "Дата": "2026-06-15T10:00:00",
        "Проведен": True, **values}


def _rows(doc) -> dict:
    """{register: rows of the document}, only registers with rows."""
    out = {}
    for register in reg_meta.movement_registers(doc.doctype):
        n = management.count(register, doc)
        if n:
            out[register] = n
    return out


def _without_movements() -> list:
    return movements_check.posted_without_movements([DOCTYPE]).get(DOCTYPE, [])


class TestCustomerOrderMovements(HiveFirmTestCase):
    def _values(self):
        """Values of a customer order as a mapper gives them (header and table rows)."""
        doc = make_customer_order()
        values = doc.as_dict(no_default_fields=True)
        values["inventory"] = [row.as_dict(no_default_fields=True) for row in doc.inventory]
        for key in ("doctype", "docstatus", "naming_series"):
            values.pop(key, None)
        frappe.delete_doc(doc.doctype, doc.name, force=True)
        return values

    def test_order_has_no_flags_and_1c_flag_is_ignored(self):
        self.assertFalse(management.has_flag(DOCTYPE))
        r = _record("guid-t2534-000", ОтражатьВУправленческомУчете=False)
        self.assertEqual(management.flag(r), 1)
        self.assertFalse(management.off(r))
        # other documents of the BM series still go without management accounting
        receipt = {**r, "_type": "Документ.ПоступлениеТоваровУслуг"}
        self.assertTrue(management.off(receipt))

        receipt["Ссылка"] = {"ref": "guid-t2534-009"}
        pkg = SimpleNamespace(records=lambda onec_type: [x for x in (r, receipt) if x["_type"] == onec_type])
        data = {(ORDER_1C, "guid-t2534-000"): (DOCTYPE, "X"), (receipt["_type"], "guid-t2534-009"): ("Purchase Receipt", "Y")}
        ctx = SimpleNamespace(pkg=pkg, map=SimpleNamespace(data=data))
        self.assertEqual(management.off_documents(ctx), {("Purchase Receipt", "Y")})

    def test_loader_posts_order_with_movements(self):
        from beeone_app.migration.utp import documents

        ctx = SimpleNamespace(map=_Map())
        r = _record("guid-t2534-001", ОтражатьВУправленческомУчете=False)
        name = documents.save(ctx, r, DOCTYPE, self._values(), submit=True)
        doc = frappe.get_doc(DOCTYPE, name)
        self.assertEqual(doc.docstatus, 1)
        self.assertTrue(_rows(doc).get(ORDERS), _rows(doc))
        self.assertNotIn(name, _without_movements())

        r = _record("guid-t2534-002", ОтражатьВУправленческомУчете=True)
        other = frappe.get_doc(DOCTYPE, documents.save(ctx, r, DOCTYPE, self._values(), submit=True))
        self.assertEqual(_rows(other), _rows(doc))

    def test_command_restores_stripped_movements(self):
        doc = make_customer_order()
        doc.submit()
        before = _rows(doc)
        self.assertTrue(before.get(ORDERS), before)
        kept = make_customer_order()
        kept.submit()
        kept_rows = _rows(kept)
        # as the loader left the orders of the BM series: posted, the movements stripped
        self.assertEqual(management.strip(doc), sum(before.values()))
        self.assertEqual(_rows(doc), {})
        self.assertIn(doc.name, _without_movements())

        # the command commits its work; the test keeps it in its own transaction
        with mock.patch.object(frappe.db, "commit"):
            dry = order_movements.run(dry=True)
            self.assertGreaterEqual(dry["found"], 1)
            self.assertEqual(dry["errors"], [])
            for register, n in before.items():
                self.assertGreaterEqual(dry["rows"].get(register, 0), n, register)
            self.assertEqual(_rows(doc), {})
            self.assertIn(doc.name, _without_movements())

            done = order_movements.run(dry=False)
            self.assertEqual(done["errors"], [])
            self.assertEqual((done["found"], done["reposted"], done["rows"]), (dry["found"], dry["reposted"], dry["rows"]))
            self.assertEqual(_rows(doc), before)
            self.assertNotIn(doc.name, _without_movements())

            again = order_movements.run(dry=False)
            self.assertEqual((again["found"], again["reposted"], again["rows"]), (0, 0, {}))

        self.assertEqual(_rows(doc), before)
        self.assertEqual(_rows(kept), kept_rows)
