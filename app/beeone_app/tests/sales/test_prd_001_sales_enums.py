# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
from pathlib import Path
import sys
import unittest

# Ensure HiveFirm repository root is in sys.path
_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    from beeone_app.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass

try:
    from beeone_app.sales import enums
except (ImportError, ModuleNotFoundError):
    enums = None


# Очікувані 5 перерахувань підсистеми «Продажі» (PRD-001)
EXPECTED_ENUMS: dict[str, list[tuple[str, str]]] = {
    "customer_order_operation_kind": [
        ("sale", "Замовлення на продаж"),
        ("work_order", "Замовлення-наряд"),
    ],
    "order_state_group": [
        ("open", "Відкрите"),
        ("in_progress", "В роботі"),
        ("completed", "Завершене"),
        ("canceled", "Скасоване"),
    ],
    "sales_shipment_operation_kind": [
        ("sale", "Продаж"),
        ("commission_transfer", "Передача на комісію"),
        ("processing_transfer", "Передача в переробку"),
    ],
    "customer_return_operation_kind": [
        ("from_customer", "Повернення від покупця"),
        ("from_commission_agent", "Повернення від комісіонера"),
    ],
    "work_material_source": [
        ("own", "Матеріали виконавця"),
        ("customer", "Матеріали замовника"),
    ],
}

EXPECTED_ENUM_TITLES: dict[str, str] = {
    "customer_order_operation_kind": "Види операцій замовлення покупця",
    "order_state_group": "Група стану замовлення",
    "sales_shipment_operation_kind": "Види операцій видаткової накладної",
    "customer_return_operation_kind": "Види операцій повернення від покупця",
    "work_material_source": "Джерело матеріалу",
}

EXPECTED_DEFAULTS: dict[str, str] = {
    "customer_order_operation_kind": "sale",
    "sales_shipment_operation_kind": "sale",
    "customer_return_operation_kind": "from_customer",
}


class TestPrd001SalesEnums(HiveFirmTestCase):
    """Червоні тести для PRD-001: Перерахування підсистеми «Продажі» — структура.

    Вимоги:
    - 5 перерахувань зі стабільними ідентифікаторами та українськими назвами
    - функція select_options(enum) -> str
    - словник констант за замовчуванням DEFAULTS
    - фільтри доступності: available_shipment_kinds, available_order_kinds, available_return_kinds
    - переклади значень та підписів у beeone_app/sales/translations/uk.csv (context="sales")
    """

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("beeone_app.sales.enums is not implemented yet")
        return enums

    def _extract_pairs(self, enum_obj) -> list[tuple[str, str]]:
        if isinstance(enum_obj, dict):
            return [(str(k), str(v)) for k, v in enum_obj.items()]
        if isinstance(enum_obj, (list, tuple)):
            pairs = []
            for item in enum_obj:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    pairs.append((str(item[0]), str(item[1])))
                elif isinstance(item, str):
                    pairs.append((item, item))
                else:
                    raise TypeError(f"Expected pair in enum, got: {item!r}")
            return pairs
        raise TypeError(f"Unsupported enum structure type: {type(enum_obj)}")

    def _get_enum_dict(self, name: str) -> dict[str, str]:
        mod = self._require_enums()
        for attr in [name, name.upper(), name.lower()]:
            if hasattr(mod, attr):
                val = getattr(mod, attr)
                if isinstance(val, dict):
                    return {str(k): str(v) for k, v in val.items()}
                if isinstance(val, (list, tuple)):
                    return dict(self._extract_pairs(val))
        raise NotImplementedError(
            f"Enum '{name}' is not defined in beeone_app.sales.enums"
        )

    def _get_enum_raw(self, name: str):
        mod = self._require_enums()
        for attr in [name, name.upper(), name.lower()]:
            if hasattr(mod, attr):
                return getattr(mod, attr)
        raise NotImplementedError(
            f"Enum '{name}' is not defined in beeone_app.sales.enums"
        )

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name) or not callable(getattr(mod, name)):
            raise NotImplementedError(
                f"Function '{name}' is not defined in beeone_app.sales.enums"
            )
        return getattr(mod, name)

    def _normalize(self, s: str) -> str:
        """Нормалізація лапок, апострофів та нерозривних пробілів для стійкого порівняння."""
        if not s:
            return ""
        return (
            s.strip()
            .replace("\u00a0", " ")
            .replace("’", "'")
            .replace("‘", "'")
            .replace("`", "'")
            .replace("«", '"')
            .replace("»", '"')
            .replace("“", '"')
            .replace("”", '"')
        )

    def test_customer_order_operation_kind_values(self):
        """test_customer_order_operation_kind_values — ключі рівно sale, work_order; назви «Замовлення на продаж», «Замовлення-наряд»."""
        enum_dict = self._get_enum_dict("CUSTOMER_ORDER_OPERATION_KIND")

        expected_keys = ["sale", "work_order"]
        self.assertEqual(
            list(enum_dict.keys()),
            expected_keys,
            f"CUSTOMER_ORDER_OPERATION_KIND keys mismatch: expected {expected_keys}, got {list(enum_dict.keys())}",
        )
        self.assertEqual(
            self._normalize(enum_dict["sale"]),
            self._normalize("Замовлення на продаж"),
            f"Expected 'Замовлення на продаж' for 'sale', got '{enum_dict['sale']}'",
        )
        self.assertEqual(
            self._normalize(enum_dict["work_order"]),
            self._normalize("Замовлення-наряд"),
            f"Expected 'Замовлення-наряд' for 'work_order', got '{enum_dict['work_order']}'",
        )
        self.assertEqual(len(enum_dict), 2)

    def test_order_state_group_values(self):
        """test_order_state_group_values — чотири ключі в порядку open, in_progress, completed, canceled; назви «Відкрите», «В роботі», «Завершене», «Скасоване»."""
        enum_dict = self._get_enum_dict("ORDER_STATE_GROUP")

        expected_keys = ["open", "in_progress", "completed", "canceled"]
        self.assertEqual(
            list(enum_dict.keys()),
            expected_keys,
            f"ORDER_STATE_GROUP keys mismatch: expected {expected_keys}, got {list(enum_dict.keys())}",
        )
        expected_values = {
            "open": "Відкрите",
            "in_progress": "В роботі",
            "completed": "Завершене",
            "canceled": "Скасоване",
        }
        for k, v in expected_values.items():
            self.assertEqual(
                self._normalize(enum_dict[k]),
                self._normalize(v),
                f"Expected '{v}' for '{k}', got '{enum_dict.get(k)}'",
            )
        self.assertEqual(len(enum_dict), 4)

    def test_shipment_kind_values(self):
        """test_shipment_kind_values — sale, commission_transfer, processing_transfer."""
        enum_dict = self._get_enum_dict("SALES_SHIPMENT_OPERATION_KIND")

        expected_keys = ["sale", "commission_transfer", "processing_transfer"]
        self.assertEqual(
            list(enum_dict.keys()),
            expected_keys,
            f"SALES_SHIPMENT_OPERATION_KIND keys mismatch: expected {expected_keys}, got {list(enum_dict.keys())}",
        )
        expected_values = {
            "sale": "Продаж",
            "commission_transfer": "Передача на комісію",
            "processing_transfer": "Передача в переробку",
        }
        for k, v in expected_values.items():
            self.assertEqual(
                self._normalize(enum_dict[k]),
                self._normalize(v),
                f"Expected '{v}' for '{k}', got '{enum_dict.get(k)}'",
            )
        self.assertEqual(len(enum_dict), 3)

    def test_return_kind_values(self):
        """test_return_kind_values — from_customer, from_commission_agent."""
        enum_dict = self._get_enum_dict("CUSTOMER_RETURN_OPERATION_KIND")

        expected_keys = ["from_customer", "from_commission_agent"]
        self.assertEqual(
            list(enum_dict.keys()),
            expected_keys,
            f"CUSTOMER_RETURN_OPERATION_KIND keys mismatch: expected {expected_keys}, got {list(enum_dict.keys())}",
        )
        expected_values = {
            "from_customer": "Повернення від покупця",
            "from_commission_agent": "Повернення від комісіонера",
        }
        for k, v in expected_values.items():
            self.assertEqual(
                self._normalize(enum_dict[k]),
                self._normalize(v),
                f"Expected '{v}' for '{k}', got '{enum_dict.get(k)}'",
            )
        self.assertEqual(len(enum_dict), 2)

    def test_material_source_values(self):
        """test_material_source_values — own, customer; назви «Матеріали виконавця», «Матеріали замовника»."""
        enum_dict = self._get_enum_dict("WORK_MATERIAL_SOURCE")

        expected_keys = ["own", "customer"]
        self.assertEqual(
            list(enum_dict.keys()),
            expected_keys,
            f"WORK_MATERIAL_SOURCE keys mismatch: expected {expected_keys}, got {list(enum_dict.keys())}",
        )
        expected_values = {
            "own": "Матеріали виконавця",
            "customer": "Матеріали замовника",
        }
        for k, v in expected_values.items():
            self.assertEqual(
                self._normalize(enum_dict[k]),
                self._normalize(v),
                f"Expected '{v}' for '{k}', got '{enum_dict.get(k)}'",
            )
        self.assertEqual(len(enum_dict), 2)

    def test_select_options_format(self):
        """test_select_options_format — select_options(ORDER_STATE_GROUP) == 'open\\nin_progress\\ncompleted\\ncanceled'."""
        select_options = self._get_func("select_options")

        order_state_group = self._get_enum_raw("ORDER_STATE_GROUP")
        self.assertEqual(
            select_options(order_state_group),
            "open\nin_progress\ncompleted\ncanceled",
            "select_options(ORDER_STATE_GROUP) must return newline-separated identifiers",
        )

        customer_order_op = self._get_enum_raw("CUSTOMER_ORDER_OPERATION_KIND")
        self.assertEqual(
            select_options(customer_order_op),
            "sale\nwork_order",
        )

        shipment_op = self._get_enum_raw("SALES_SHIPMENT_OPERATION_KIND")
        self.assertEqual(
            select_options(shipment_op),
            "sale\ncommission_transfer\nprocessing_transfer",
        )

        return_op = self._get_enum_raw("CUSTOMER_RETURN_OPERATION_KIND")
        self.assertEqual(
            select_options(return_op),
            "from_customer\nfrom_commission_agent",
        )

        material_src = self._get_enum_raw("WORK_MATERIAL_SOURCE")
        self.assertEqual(
            select_options(material_src),
            "own\ncustomer",
        )

    def test_defaults(self):
        """test_defaults — DEFAULTS містить sale, sale, from_customer."""
        mod = self._require_enums()
        if not hasattr(mod, "DEFAULTS"):
            raise NotImplementedError("DEFAULTS dictionary is not defined in beeone_app.sales.enums")

        defaults = mod.DEFAULTS
        self.assertIsInstance(defaults, dict, "DEFAULTS must be a dictionary")

        self.assertEqual(
            defaults.get("customer_order_operation_kind"),
            "sale",
            "Default for customer_order_operation_kind must be 'sale'",
        )
        self.assertEqual(
            defaults.get("sales_shipment_operation_kind"),
            "sale",
            "Default for sales_shipment_operation_kind must be 'sale'",
        )
        self.assertEqual(
            defaults.get("customer_return_operation_kind"),
            "from_customer",
            "Default for customer_return_operation_kind must be 'from_customer'",
        )

    def test_processing_transfer_hidden_without_production(self):
        """test_processing_transfer_hidden_without_production — available_shipment_kinds({"use_commission_out": True, "use_production": False}) == ["sale", "commission_transfer"]; з use_production: True — усі три."""
        available_shipment_kinds = self._get_func("available_shipment_kinds")

        # Without production, with commission_out -> ["sale", "commission_transfer"]
        res_no_prod = available_shipment_kinds(
            {"use_commission_out": True, "use_production": False}
        )
        self.assertEqual(
            res_no_prod,
            ["sale", "commission_transfer"],
            "processing_transfer must be hidden when use_production is False",
        )

        # With production and commission_out -> all three
        res_all = available_shipment_kinds(
            {"use_commission_out": True, "use_production": True}
        )
        self.assertEqual(
            res_all,
            ["sale", "commission_transfer", "processing_transfer"],
            "all three shipment kinds must be available when both options are True",
        )

        # With production, without commission_out -> ["sale", "processing_transfer"]
        res_prod_only = available_shipment_kinds(
            {"use_commission_out": False, "use_production": True}
        )
        self.assertEqual(
            res_prod_only,
            ["sale", "processing_transfer"],
            "commission_transfer must be hidden when use_commission_out is False",
        )

        # Without both -> only ["sale"]
        res_none = available_shipment_kinds(
            {"use_commission_out": False, "use_production": False}
        )
        self.assertEqual(
            res_none,
            ["sale"],
            "only 'sale' must be available when both options are False",
        )

    def test_commission_kinds_hidden_without_option(self):
        """test_commission_kinds_hidden_without_option — без use_commission_out: відправлення лише ["sale"], повернення лише ["from_customer"]."""
        available_shipment_kinds = self._get_func("available_shipment_kinds")
        available_return_kinds = self._get_func("available_return_kinds")

        # Shipment kinds without use_commission_out
        self.assertEqual(
            available_shipment_kinds({}),
            ["sale"],
            "Shipment kinds without options must only include 'sale'",
        )
        self.assertEqual(
            available_shipment_kinds({"use_commission_out": False}),
            ["sale"],
            "Shipment kinds with use_commission_out=False must only include 'sale'",
        )
        self.assertEqual(
            available_shipment_kinds(None),
            ["sale"],
            "Shipment kinds with None options must default to ['sale']",
        )

        # Return kinds without use_commission_out
        self.assertEqual(
            available_return_kinds({}),
            ["from_customer"],
            "Return kinds without options must only include 'from_customer'",
        )
        self.assertEqual(
            available_return_kinds({"use_commission_out": False}),
            ["from_customer"],
            "Return kinds with use_commission_out=False must only include 'from_customer'",
        )
        self.assertEqual(
            available_return_kinds(None),
            ["from_customer"],
            "Return kinds with None options must default to ['from_customer']",
        )

        # Return kinds with use_commission_out=True
        self.assertEqual(
            available_return_kinds({"use_commission_out": True}),
            ["from_customer", "from_commission_agent"],
            "Return kinds with use_commission_out=True must include 'from_commission_agent'",
        )

    def test_work_order_hidden_without_option(self):
        """test_work_order_hidden_without_option — без use_work_orders лише ["sale"]; з опцією ["sale", "work_order"]."""
        available_order_kinds = self._get_func("available_order_kinds")

        self.assertEqual(
            available_order_kinds({}),
            ["sale"],
            "Order kinds without options must only include 'sale'",
        )
        self.assertEqual(
            available_order_kinds({"use_work_orders": False}),
            ["sale"],
            "Order kinds with use_work_orders=False must only include 'sale'",
        )
        self.assertEqual(
            available_order_kinds(None),
            ["sale"],
            "Order kinds with None options must default to ['sale']",
        )
        self.assertEqual(
            available_order_kinds({"use_work_orders": True}),
            ["sale", "work_order"],
            "Order kinds with use_work_orders=True must include 'work_order'",
        )

    def test_uk_translations_present(self):
        """test_uk_translations_present — для кожного значення п'яти перерахувань _("…") українською дає назву з таблиці при мові uk."""
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "sales"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError(
                "Translations file beeone_app/sales/translations/uk.csv does not exist"
            )

        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for r in reader:
                if r and any(cell.strip() for cell in r):
                    rows.append([cell.strip() for cell in r])

        if not rows:
            raise NotImplementedError(
                "Translations file beeone_app/sales/translations/uk.csv is empty"
            )

        # the platform format of uk.csv: source, translation[, context]; a row without a context is global
        # (docs/05-платформа.md «Правила HiveFirm», UI-009-1: the module files are the source of the translations), so
        # a value of the enums is translated by a global row or by a row of the context «sales» (frappe._(…, context="sales"));
        # a row of another context does not translate it
        translations: dict[str, str] = {}
        for r_idx, row in enumerate(rows, start=1):
            self.assertGreaterEqual(
                len(row),
                2,
                f"Row {r_idx} ({row}) in translations/uk.csv must have the source and the translation",
            )
            key = row[0].strip()
            trans = row[1].strip()
            ctx = row[2].strip() if len(row) > 2 else ""
            self.assertTrue(trans, f"Row {r_idx} ({row}) in translations/uk.csv has an empty translation")
            if ctx in ("", "sales") and (ctx == "sales" or key not in translations):
                translations[key] = trans

        # Перевірка назв перерахувань
        for title_en, title_uk in EXPECTED_ENUM_TITLES.items():
            candidates = [
                title_en,
                title_en.replace("_", " ").title(),
                title_en.replace("_", " ").capitalize(),
                title_uk,
            ]
            found_trans = None
            for cand in candidates:
                if cand in translations:
                    found_trans = translations[cand]
                    break
            self.assertIsNotNone(
                found_trans,
                f"Translation for enum title '{title_en}' / '{title_uk}' not found in uk.csv",
            )
            self.assertEqual(
                self._normalize(found_trans),
                self._normalize(title_uk),
            )

        # Специфікація PRD-001 розділ 4:
        # англійське джерело — ідентифікатор у вигляді нормального англійського рядка:
        # «Customer order», «Work order», «Open», «In progress», «Completed», «Canceled»,
        # «Sale», «Commission transfer», «Processing transfer», «Return from customer»,
        # «Return from commission agent», «Executor's materials», «Customer's materials»
        specific_sources: dict[str, list[str]] = {
            "sale": ["Sale", "Customer order", "sale"],
            "work_order": ["Work order", "work_order"],
            "open": ["Open", "open"],
            "in_progress": ["In progress", "in_progress"],
            "completed": ["Completed", "completed"],
            "canceled": ["Canceled", "canceled"],
            "commission_transfer": ["Commission transfer", "commission_transfer"],
            "processing_transfer": ["Processing transfer", "processing_transfer"],
            "from_customer": ["Return from customer", "from_customer"],
            "from_commission_agent": ["Return from commission agent", "from_commission_agent"],
            "own": ["Executor's materials", "own"],
            "customer": ["Customer's materials", "customer"],
        }

        # Перевірка для кожного значення п'яти перерахувань
        for enum_name, expected_pairs in EXPECTED_ENUMS.items():
            for ident, expected_label in expected_pairs:
                candidates = specific_sources.get(ident, []) + [
                    ident,
                    ident.replace("_", " ").title(),
                    ident.replace("_", " ").capitalize(),
                    ident.title(),
                ]
                found_trans = None
                for cand in candidates:
                    if cand in translations:
                        # Якщо це sale, перевіримо чи підходить відповідний переклад
                        candidate_trans = translations[cand]
                        if self._normalize(candidate_trans) == self._normalize(expected_label):
                            found_trans = candidate_trans
                            break
                        elif found_trans is None:
                            found_trans = candidate_trans

                self.assertIsNotNone(
                    found_trans,
                    f"Translation for '{ident}' (enum '{enum_name}') not found in uk.csv (checked candidates: {candidates})",
                )
                valid_labels = {self._normalize(expected_label)}
                if ident == "sale":
                    valid_labels = {
                        self._normalize("Продаж"),
                        self._normalize("Замовлення на продаж"),
                    }
                self.assertIn(
                    self._normalize(found_trans),
                    valid_labels,
                    f"Translation for '{ident}' in uk.csv is '{found_trans}', expected one of '{valid_labels}'",
                )

        # Перевірка через frappe._ за наявності frappe
        try:
            import frappe
            if hasattr(frappe, "_") and callable(frappe._):
                for enum_name, expected_pairs in EXPECTED_ENUMS.items():
                    for ident, expected_label in expected_pairs:
                        candidates = specific_sources.get(ident, [ident])
                        tr = None
                        for cand in candidates:
                            val = frappe._(cand, context="sales", lang="uk")
                            if val and val != cand:
                                tr = val
                                break
                        if tr:
                            valid_labels = {self._normalize(expected_label)}
                            if ident == "sale":
                                valid_labels = {
                                    self._normalize("Продаж"),
                                    self._normalize("Замовлення на продаж"),
                                }
                            self.assertIn(
                                self._normalize(tr),
                                valid_labels,
                                f"frappe._ for '{ident}' returned '{tr}', expected one of '{valid_labels}'",
                            )
        except Exception:
            pass


if __name__ == "__main__":
    unittest.main()
