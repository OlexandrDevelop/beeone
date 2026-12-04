# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
from pathlib import Path
import unittest

try:
    from beeone_app.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass

try:
    from beeone_app.inventory import enums
except (ImportError, ModuleNotFoundError):
    enums = None


ENUM_TITLES = {
    "stock_transfer_operation_kind": [
        "Види операцій переміщення запасів",
        "Види операцій переміщення",
        "Вид операції переміщення запасів",
        "Вид операції переміщення",
    ],
    "stock_write_off_operation_kind": [
        "Види операцій списання запасів",
        "Види операцій списання",
        "Вид операції списання запасів",
        "Вид операції списання",
    ],
    "stock_surplus_operation_kind": [
        "Види операцій оприбуткування запасів",
        "Види операцій оприбуткування",
        "Вид операції оприбуткування запасів",
        "Вид операції оприбуткування",
    ],
    "stock_owner": [
        "Приналежність запасів",
    ],
    "consignment_kind": [
        "Вид комісійних запасів",
    ],
    "consignment_state": [
        "Стан комісійних запасів",
    ],
}

EXPECTED_LABELS = {
    "stock_transfer_operation_kind": {
        "between_warehouses": "Між складами",
        "to_retail": "У роздрібний магазин",
        "to_department": "Передача в підрозділ",
    },
    "stock_write_off_operation_kind": {
        "shortage": "Нестача",
        "spoilage": "Псування",
        "to_expenses": "На витрати",
    },
    "stock_surplus_operation_kind": {
        "surplus": "Надлишки",
        "other": "Інше оприбуткування",
    },
    "stock_owner": {
        "own": "Власні",
        "consigned": "Прийняті на комісію",
    },
    "consignment_kind": {
        "transferred": "Передані комісіонеру",
        "accepted": "Прийняті від комітента",
    },
    "consignment_state": {
        "on_hand": "У наявності",
        "sold": "Продано, звіт не складено",
    },
}


class TestSkl001Enums(HiveFirmTestCase):
    """Червоні тести для SKL-001: Перерахування складу — види операцій переміщення, списання, комісія."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("beeone_app.inventory.enums is not implemented yet")
        return enums

    def _get_const(self, const_name: str):
        mod = self._require_enums()
        if hasattr(mod, const_name):
            return getattr(mod, const_name)
        if hasattr(mod, const_name.lower()):
            return getattr(mod, const_name.lower())
        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            if const_name in mod.ENUMS:
                return mod.ENUMS[const_name]
            if const_name.lower() in mod.ENUMS:
                return mod.ENUMS[const_name.lower()]
        raise NotImplementedError(
            f"Constant '{const_name}' is not defined in beeone_app.inventory.enums"
        )

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(
                f"Function '{name}' is not defined in beeone_app.inventory.enums"
            )
        return getattr(mod, name)

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "inventory"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            return {}
        translations = {}
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def _normalize(self, s: str) -> str:
        """Нормалізація лапок та апострофів для стійкого порівняння."""
        return (
            s.replace("«", "")
            .replace("»", "")
            .replace("ʼ", "'")
            .replace("’", "'")
            .replace("`", "'")
            .strip()
        )

    def test_stock_transfer_operation_kind_values(self):
        """test_stock_transfer_operation_kind_values — рівно три значення: between_warehouses, to_retail, to_department; перше — за замовчуванням."""
        const = self._get_const("STOCK_TRANSFER_OPERATION_KIND")
        self.assertIsInstance(
            const, tuple, "STOCK_TRANSFER_OPERATION_KIND must be a tuple"
        )
        self.assertEqual(
            const,
            ("between_warehouses", "to_retail", "to_department"),
            "STOCK_TRANSFER_OPERATION_KIND must contain ('between_warehouses', 'to_retail', 'to_department')",
        )
        self.assertEqual(
            len(const),
            3,
            "STOCK_TRANSFER_OPERATION_KIND must contain exactly 3 values",
        )
        self.assertEqual(
            const[0],
            "between_warehouses",
            "First value must be 'between_warehouses' (default)",
        )

    def test_stock_write_off_operation_kind_values(self):
        """test_stock_write_off_operation_kind_values — shortage, spoilage, to_expenses."""
        const = self._get_const("STOCK_WRITE_OFF_OPERATION_KIND")
        self.assertIsInstance(
            const, tuple, "STOCK_WRITE_OFF_OPERATION_KIND must be a tuple"
        )
        self.assertEqual(
            const,
            ("shortage", "spoilage", "to_expenses"),
            "STOCK_WRITE_OFF_OPERATION_KIND must contain ('shortage', 'spoilage', 'to_expenses')",
        )
        self.assertEqual(
            len(const),
            3,
            "STOCK_WRITE_OFF_OPERATION_KIND must contain exactly 3 values",
        )

    def test_stock_surplus_operation_kind_values(self):
        """test_stock_surplus_operation_kind_values — surplus, other."""
        const = self._get_const("STOCK_SURPLUS_OPERATION_KIND")
        self.assertIsInstance(
            const, tuple, "STOCK_SURPLUS_OPERATION_KIND must be a tuple"
        )
        self.assertEqual(
            const,
            ("surplus", "other"),
            "STOCK_SURPLUS_OPERATION_KIND must contain ('surplus', 'other')",
        )
        self.assertEqual(
            len(const),
            2,
            "STOCK_SURPLUS_OPERATION_KIND must contain exactly 2 values",
        )

    def test_stock_owner_values(self):
        """test_stock_owner_values — own, consigned."""
        const = self._get_const("STOCK_OWNER")
        self.assertIsInstance(const, tuple, "STOCK_OWNER must be a tuple")
        self.assertEqual(
            const,
            ("own", "consigned"),
            "STOCK_OWNER must contain ('own', 'consigned')",
        )
        self.assertEqual(
            len(const), 2, "STOCK_OWNER must contain exactly 2 values"
        )

    def test_consignment_kind_values(self):
        """test_consignment_kind_values — transferred, accepted."""
        const = self._get_const("CONSIGNMENT_KIND")
        self.assertIsInstance(const, tuple, "CONSIGNMENT_KIND must be a tuple")
        self.assertEqual(
            const,
            ("transferred", "accepted"),
            "CONSIGNMENT_KIND must contain ('transferred', 'accepted')",
        )
        self.assertEqual(
            len(const), 2, "CONSIGNMENT_KIND must contain exactly 2 values"
        )

    def test_consignment_state_values(self):
        """test_consignment_state_values — on_hand, sold."""
        const = self._get_const("CONSIGNMENT_STATE")
        self.assertIsInstance(const, tuple, "CONSIGNMENT_STATE must be a tuple")
        self.assertEqual(
            const,
            ("on_hand", "sold"),
            "CONSIGNMENT_STATE must contain ('on_hand', 'sold')",
        )
        self.assertEqual(
            len(const), 2, "CONSIGNMENT_STATE must contain exactly 2 values"
        )

    def test_labels_in_ukrainian(self):
        """test_labels_in_ukrainian — label(STOCK_TRANSFER_OPERATION_KIND, 'to_department') == 'Передача в підрозділ';
        label(CONSIGNMENT_STATE, 'sold') == 'Продано, звіт не складено';
        label(STOCK_OWNER, 'consigned') == 'Прийняті на комісію'.
        Також перевіряє переклади в uk.csv для значень та назв переліків."""
        label_fn = self._get_func("label")

        stock_transfer = self._get_const("STOCK_TRANSFER_OPERATION_KIND")
        consignment_state = self._get_const("CONSIGNMENT_STATE")
        stock_owner = self._get_const("STOCK_OWNER")
        stock_write_off = self._get_const("STOCK_WRITE_OFF_OPERATION_KIND")
        stock_surplus = self._get_const("STOCK_SURPLUS_OPERATION_KIND")
        consignment_kind = self._get_const("CONSIGNMENT_KIND")

        # Точні перевірки з опису задачі
        self.assertEqual(
            self._normalize(label_fn(stock_transfer, "to_department")),
            self._normalize("Передача в підрозділ"),
        )
        self.assertEqual(
            self._normalize(label_fn(consignment_state, "sold")),
            self._normalize("Продано, звіт не складено"),
        )
        self.assertEqual(
            self._normalize(label_fn(stock_owner, "consigned")),
            self._normalize("Прийняті на комісію"),
        )

        # Перевірка решти значень через label(enum, value)
        for enum_const, enum_name, expected_dict in [
            (
                stock_transfer,
                "stock_transfer_operation_kind",
                EXPECTED_LABELS["stock_transfer_operation_kind"],
            ),
            (
                stock_write_off,
                "stock_write_off_operation_kind",
                EXPECTED_LABELS["stock_write_off_operation_kind"],
            ),
            (
                stock_surplus,
                "stock_surplus_operation_kind",
                EXPECTED_LABELS["stock_surplus_operation_kind"],
            ),
            (stock_owner, "stock_owner", EXPECTED_LABELS["stock_owner"]),
            (
                consignment_kind,
                "consignment_kind",
                EXPECTED_LABELS["consignment_kind"],
            ),
            (
                consignment_state,
                "consignment_state",
                EXPECTED_LABELS["consignment_state"],
            ),
        ]:
            for val, exp_label in expected_dict.items():
                lbl = label_fn(enum_const, val)
                self.assertEqual(
                    self._normalize(lbl),
                    self._normalize(exp_label),
                    f"label({enum_name}, '{val}') must return '{exp_label}', got '{lbl}'",
                )

        # Перевірка на невідоме значення викликає KeyError або ValueError
        with self.assertRaises((KeyError, ValueError)):
            label_fn(stock_owner, "invalid_value")

        # Перевірка наявності перекладів у beeone_app/inventory/translations/uk.csv
        translations = self._load_uk_translations()
        if not translations:
            raise NotImplementedError(
                "Translations file beeone_app/inventory/translations/uk.csv is empty or missing"
            )

        # Перевірка перекладу значень у uk.csv
        for enum_name, pairs in EXPECTED_LABELS.items():
            for ident, expected_label in pairs.items():
                self.assertIn(
                    ident,
                    translations,
                    f"Translation key '{ident}' not found in beeone_app/inventory/translations/uk.csv",
                )
                self.assertEqual(
                    self._normalize(translations[ident]),
                    self._normalize(expected_label),
                    f"Translation for '{ident}' in uk.csv is '{translations[ident]}', expected '{expected_label}'",
                )

        # Перевірка назв самих перерахувань у uk.csv
        for enum_name, valid_titles in ENUM_TITLES.items():
            self.assertIn(
                enum_name,
                translations,
                f"Enum name '{enum_name}' translation not found in uk.csv",
            )
            norm_actual = self._normalize(translations[enum_name])
            norm_valid = [self._normalize(t) for t in valid_titles]
            self.assertIn(
                norm_actual,
                norm_valid,
                f"Translation for enum '{enum_name}' in uk.csv is '{translations[enum_name]}', expected one of {valid_titles}",
            )

    def test_options_string_for_select(self):
        """test_options_string_for_select — options для STOCK_SURPLUS_OPERATION_KIND дорівнює 'surplus\\nother'."""
        options_fn = self._get_func("options")

        stock_surplus = self._get_const("STOCK_SURPLUS_OPERATION_KIND")
        stock_transfer = self._get_const("STOCK_TRANSFER_OPERATION_KIND")
        stock_write_off = self._get_const("STOCK_WRITE_OFF_OPERATION_KIND")
        stock_owner = self._get_const("STOCK_OWNER")
        consignment_kind = self._get_const("CONSIGNMENT_KIND")
        consignment_state = self._get_const("CONSIGNMENT_STATE")

        # Точна перевірка з опису задачі
        self.assertEqual(
            options_fn(stock_surplus),
            "surplus\nother",
            "options(STOCK_SURPLUS_OPERATION_KIND) must return 'surplus\\nother'",
        )

        # Перевірка інших перерахувань
        self.assertEqual(
            options_fn(stock_transfer),
            "between_warehouses\nto_retail\nto_department",
        )
        self.assertEqual(
            options_fn(stock_write_off),
            "shortage\nspoilage\nto_expenses",
        )
        self.assertEqual(
            options_fn(stock_owner),
            "own\nconsigned",
        )
        self.assertEqual(
            options_fn(consignment_kind),
            "transferred\naccepted",
        )
        self.assertEqual(
            options_fn(consignment_state),
            "on_hand\nsold",
        )

        with self.assertRaises((KeyError, ValueError, TypeError)):
            options_fn("unknown_enumeration")

    def test_count_row_result_surplus(self):
        """test_count_row_result_surplus — count_row_result(2.5) == 'surplus', відображення «Надлишок»."""
        count_fn = self._get_func("count_row_result")

        result = count_fn(2.5)
        self.assertEqual(result, "surplus", "count_row_result(2.5) must be 'surplus'")
        self.assertEqual(count_fn(1), "surplus")
        self.assertEqual(count_fn(0.001), "surplus")
        self.assertEqual(count_fn(100), "surplus")

        # Перевірка відображення «Надлишок»: через label() або uk.csv
        display_checked = False
        try:
            label_fn = self._get_func("label")
            for enum_arg in [
                getattr(enums, "COUNT_ROW_RESULT", None),
                "count_row_result",
                "COUNT_ROW_RESULT",
            ]:
                if enum_arg is not None:
                    try:
                        lbl = label_fn(enum_arg, "surplus")
                        if self._normalize(lbl) == self._normalize("Надлишок"):
                            display_checked = True
                            break
                    except (KeyError, ValueError, TypeError):
                        pass
        except (AttributeError, NotImplementedError):
            pass

        translations = self._load_uk_translations()
        if not translations:
            raise NotImplementedError(
                "Translations file beeone_app/inventory/translations/uk.csv is empty or missing"
            )
        has_translation = any(
            self._normalize(val) == self._normalize("Надлишок")
            for val in translations.values()
        )
        self.assertTrue(
            display_checked or has_translation,
            "Ukrainian display 'Надлишок' must be provided in uk.csv or via label()",
        )

    def test_count_row_result_shortage(self):
        """test_count_row_result_shortage — count_row_result(-1) == 'shortage', відображення «Нестача»."""
        count_fn = self._get_func("count_row_result")

        result = count_fn(-1)
        self.assertEqual(result, "shortage", "count_row_result(-1) must be 'shortage'")
        self.assertEqual(count_fn(-0.5), "shortage")
        self.assertEqual(count_fn(-100), "shortage")
        self.assertEqual(count_fn(-0.001), "shortage")

        # Перевірка відображення «Нестача»: через label() або uk.csv
        display_checked = False
        try:
            label_fn = self._get_func("label")
            for enum_arg in [
                getattr(enums, "COUNT_ROW_RESULT", None),
                getattr(enums, "STOCK_WRITE_OFF_OPERATION_KIND", None),
                "count_row_result",
                "COUNT_ROW_RESULT",
                "stock_write_off_operation_kind",
            ]:
                if enum_arg is not None:
                    try:
                        lbl = label_fn(enum_arg, "shortage")
                        if self._normalize(lbl) == self._normalize("Нестача"):
                            display_checked = True
                            break
                    except (KeyError, ValueError, TypeError):
                        pass
        except (AttributeError, NotImplementedError):
            pass

        translations = self._load_uk_translations()
        if not translations:
            raise NotImplementedError(
                "Translations file beeone_app/inventory/translations/uk.csv is empty or missing"
            )
        has_translation = (
            translations.get("shortage") == "Нестача"
            or any(
                self._normalize(val) == self._normalize("Нестача")
                for val in translations.values()
            )
        )
        self.assertTrue(
            display_checked or has_translation,
            "Ukrainian display 'Нестача' must be provided in uk.csv or via label()",
        )

    def test_count_row_result_match(self):
        """test_count_row_result_match — count_row_result(0) == 'match', відображення «Збігається»."""
        count_fn = self._get_func("count_row_result")

        result = count_fn(0)
        self.assertEqual(result, "match", "count_row_result(0) must be 'match'")
        self.assertEqual(count_fn(0.0), "match")
        self.assertEqual(count_fn(-0.0), "match")

        # Перевірка відображення «Збігається»: через label() або uk.csv
        display_checked = False
        try:
            label_fn = self._get_func("label")
            for enum_arg in [
                getattr(enums, "COUNT_ROW_RESULT", None),
                "count_row_result",
                "COUNT_ROW_RESULT",
            ]:
                if enum_arg is not None:
                    try:
                        lbl = label_fn(enum_arg, "match")
                        if self._normalize(lbl) == self._normalize("Збігається"):
                            display_checked = True
                            break
                    except (KeyError, ValueError, TypeError):
                        pass
        except (AttributeError, NotImplementedError):
            pass

        translations = self._load_uk_translations()
        if not translations:
            raise NotImplementedError(
                "Translations file beeone_app/inventory/translations/uk.csv is empty or missing"
            )
        has_translation = (
            translations.get("match") == "Збігається"
            or any(
                self._normalize(val) == self._normalize("Збігається")
                for val in translations.values()
            )
        )
        self.assertTrue(
            display_checked or has_translation,
            "Ukrainian display 'Збігається' must be provided in uk.csv or via label()",
        )


if __name__ == "__main__":
    unittest.main()
