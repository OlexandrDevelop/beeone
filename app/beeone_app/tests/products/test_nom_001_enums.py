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
    from beeone_app.products import enums
except (ImportError, ModuleNotFoundError):
    enums = None


ENUM_TITLES = {
    "item_type": "Тип номенклатури",
    "replenishment_method": "Спосіб поповнення",
    "write_off_method": "Спосіб списання",
    "barcode_type": "Тип штрихкоду",
    "vat_kind": "Вид ставки ПДВ",
    "serial_state": "Стан серійного номера",
}


class TestNom001Enums(HiveFirmTestCase):
    """Червоні тести для NOM-001: Перерахування підсистеми «номенклатура»: 6 переліків з ідентифікаторами і перекладом."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("beeone_app.products.enums is not implemented yet")
        return enums

    def _get_enums_dict(self) -> dict:
        mod = self._require_enums()
        if not hasattr(mod, "ENUMS"):
            raise NotImplementedError("ENUMS dictionary is not defined in beeone_app.products.enums")
        return getattr(mod, "ENUMS")

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(f"Function '{name}' is not defined in beeone_app.products.enums")
        return getattr(mod, name)

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "products"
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

    def _check_uk_translations(self, enum_name: str, expected_pairs: list[tuple[str, str]]):
        translations = self._load_uk_translations()
        if not translations:
            raise NotImplementedError(
                "Translations file beeone_app/products/translations/uk.csv is empty or missing"
            )
        # Перевірка назви самого переліку
        if enum_name in ENUM_TITLES:
            expected_title = ENUM_TITLES[enum_name]
            self.assertIn(
                enum_name,
                translations,
                f"Enum name '{enum_name}' translation not found in uk.csv",
            )
            self.assertEqual(
                self._normalize(translations[enum_name]),
                self._normalize(expected_title),
                f"Translation for enum name '{enum_name}' in uk.csv is '{translations[enum_name]}', expected '{expected_title}'",
            )
        # Перевірка кожного значення переліку
        for ident, label in expected_pairs:
            self.assertIn(
                ident,
                translations,
                f"Translation key '{ident}' not found in beeone_app/products/translations/uk.csv",
            )
            self.assertEqual(
                self._normalize(translations[ident]),
                self._normalize(label),
                f"Translation for '{ident}' in uk.csv is '{translations[ident]}', expected '{label}'",
            )

    def test_item_type(self):
        """test_item_type — ідентифікатори по порядку stock, service, work, operation, bundle; підписи «Запас», «Послуга», «Робота», «Операція», «Набір»; default = None."""
        enums_dict = self._get_enums_dict()
        self.assertIn("item_type", enums_dict, "item_type must be in ENUMS")

        expected_pairs = [
            ("stock", "Запас"),
            ("service", "Послуга"),
            ("work", "Робота"),
            ("operation", "Операція"),
            ("bundle", "Набір"),
        ]
        self.assertEqual(enums_dict["item_type"], expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(
            ids_fn("item_type"),
            ["stock", "service", "work", "operation", "bundle"],
        )

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(label_fn("item_type", ident), expected_label)

        default_fn = self._get_func("default")
        self.assertIsNone(default_fn("item_type"))

        self._check_uk_translations("item_type", expected_pairs)

    def test_replenishment_method(self):
        """test_replenishment_method — purchase «Закупівля», production «Виробництво», processing «Переробка»; default = purchase."""
        enums_dict = self._get_enums_dict()
        self.assertIn("replenishment_method", enums_dict, "replenishment_method must be in ENUMS")

        expected_pairs = [
            ("purchase", "Закупівля"),
            ("production", "Виробництво"),
            ("processing", "Переробка"),
        ]
        self.assertEqual(enums_dict["replenishment_method"], expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(
            ids_fn("replenishment_method"),
            ["purchase", "production", "processing"],
        )

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(label_fn("replenishment_method", ident), expected_label)

        default_fn = self._get_func("default")
        self.assertEqual(default_fn("replenishment_method"), "purchase")

        self._check_uk_translations("replenishment_method", expected_pairs)

    def test_replenishment_selectable_hides_processing(self):
        """test_replenishment_selectable_hides_processing — selectable_ids("replenishment_method") == ["purchase", "production"], а ids(...) містить 3 значення."""
        selectable_ids_fn = self._get_func("selectable_ids")
        ids_fn = self._get_func("ids")

        self.assertEqual(
            selectable_ids_fn("replenishment_method"),
            ["purchase", "production"],
        )
        self.assertEqual(
            ids_fn("replenishment_method"),
            ["purchase", "production", "processing"],
        )
        self.assertNotIn("processing", selectable_ids_fn("replenishment_method"))
        self.assertIn("processing", ids_fn("replenishment_method"))

        # Для інших переліків (наприклад, item_type) selectable_ids повертає всі ідентифікатори (bundle доступний завжди)
        self.assertEqual(selectable_ids_fn("item_type"), ids_fn("item_type"))

    def test_write_off_method(self):
        """test_write_off_method — average «За середньою вартістю», fifo «FIFO»; default = None."""
        enums_dict = self._get_enums_dict()
        self.assertIn("write_off_method", enums_dict, "write_off_method must be in ENUMS")

        expected_pairs = [
            ("average", "За середньою вартістю"),
            ("fifo", "FIFO"),
        ]
        self.assertEqual(enums_dict["write_off_method"], expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(ids_fn("write_off_method"), ["average", "fifo"])

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(label_fn("write_off_method", ident), expected_label)

        default_fn = self._get_func("default")
        self.assertIsNone(default_fn("write_off_method"))

        self._check_uk_translations("write_off_method", expected_pairs)

    def test_barcode_type(self):
        """test_barcode_type — 7 значень: ean13 «EAN-13», ean8 «EAN-8», upca «UPC-A», itf14 «ITF-14», internal «Внутрішній», weighed «Ваговий», other «Інший»."""
        enums_dict = self._get_enums_dict()
        self.assertIn("barcode_type", enums_dict, "barcode_type must be in ENUMS")

        expected_pairs = [
            ("ean13", "EAN-13"),
            ("ean8", "EAN-8"),
            ("upca", "UPC-A"),
            ("itf14", "ITF-14"),
            ("internal", "Внутрішній"),
            ("weighed", "Ваговий"),
            ("other", "Інший"),
        ]
        self.assertEqual(enums_dict["barcode_type"], expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(
            ids_fn("barcode_type"),
            ["ean13", "ean8", "upca", "itf14", "internal", "weighed", "other"],
        )

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(label_fn("barcode_type", ident), expected_label)

        default_fn = self._get_func("default")
        self.assertIsNone(default_fn("barcode_type"))

        self._check_uk_translations("barcode_type", expected_pairs)

    def test_vat_kind(self):
        """test_vat_kind — taxable «Оподатковується», exempt «Звільнено», not_object «Не об'єкт»; default = taxable."""
        enums_dict = self._get_enums_dict()
        self.assertIn("vat_kind", enums_dict, "vat_kind must be in ENUMS")

        expected_pairs = [
            ("taxable", "Оподатковується"),
            ("exempt", "Звільнено"),
            ("not_object", "Не об'єкт"),
        ]
        actual_pairs = enums_dict["vat_kind"]
        self.assertEqual(len(actual_pairs), len(expected_pairs))
        for (actual_id, actual_label), (exp_id, exp_label) in zip(actual_pairs, expected_pairs):
            self.assertEqual(actual_id, exp_id)
            self.assertEqual(self._normalize(actual_label), self._normalize(exp_label))

        ids_fn = self._get_func("ids")
        self.assertEqual(ids_fn("vat_kind"), ["taxable", "exempt", "not_object"])

        label_fn = self._get_func("label")
        self.assertEqual(label_fn("vat_kind", "taxable"), "Оподатковується")
        self.assertEqual(label_fn("vat_kind", "exempt"), "Звільнено")
        self.assertEqual(self._normalize(label_fn("vat_kind", "not_object")), "Не об'єкт")

        default_fn = self._get_func("default")
        self.assertEqual(default_fn("vat_kind"), "taxable")

        self._check_uk_translations("vat_kind", expected_pairs)

    def test_serial_state(self):
        """test_serial_state — in_stock «На складі», shipped «Відвантажено», written_off «Списано», unknown «Невідомо»."""
        enums_dict = self._get_enums_dict()
        self.assertIn("serial_state", enums_dict, "serial_state must be in ENUMS")

        expected_pairs = [
            ("in_stock", "На складі"),
            ("shipped", "Відвантажено"),
            ("written_off", "Списано"),
            ("unknown", "Невідомо"),
        ]
        self.assertEqual(enums_dict["serial_state"], expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(
            ids_fn("serial_state"),
            ["in_stock", "shipped", "written_off", "unknown"],
        )

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(label_fn("serial_state", ident), expected_label)

        default_fn = self._get_func("default")
        self.assertIsNone(default_fn("serial_state"))

        self._check_uk_translations("serial_state", expected_pairs)

    def test_options_string_for_select(self):
        """test_options_string_for_select — options("vat_kind") == "taxable\\nexempt\\nnot_object"."""
        options_fn = self._get_func("options")
        ids_fn = self._get_func("ids")
        enums_dict = self._get_enums_dict()

        self.assertEqual(options_fn("vat_kind"), "taxable\nexempt\nnot_object")
        self.assertEqual(options_fn("item_type"), "stock\nservice\nwork\noperation\nbundle")
        self.assertEqual(options_fn("replenishment_method"), "purchase\nproduction\nprocessing")
        self.assertEqual(options_fn("write_off_method"), "average\nfifo")
        self.assertEqual(
            options_fn("barcode_type"),
            "ean13\nean8\nupca\nitf14\ninternal\nweighed\nother",
        )
        self.assertEqual(
            options_fn("serial_state"),
            "in_stock\nshipped\nwritten_off\nunknown",
        )

        for name in enums_dict.keys():
            expected_options = "\n".join(ids_fn(name))
            self.assertEqual(
                options_fn(name),
                expected_options,
                f"options('{name}') must return identifiers separated by '\\n'",
            )

        with self.assertRaises(KeyError):
            options_fn("unknown_enumeration")

    def test_label_unknown_id_raises(self):
        """test_label_unknown_id_raises — label("item_type", "x") кидає KeyError."""
        label_fn = self._get_func("label")

        with self.assertRaises(KeyError):
            label_fn("item_type", "x")

        with self.assertRaises(KeyError):
            label_fn("replenishment_method", "invalid_id")

        with self.assertRaises(KeyError):
            label_fn("write_off_method", "unknown_method")

        with self.assertRaises(KeyError):
            label_fn("unknown_enumeration", "some_id")


if __name__ == "__main__":
    unittest.main()
