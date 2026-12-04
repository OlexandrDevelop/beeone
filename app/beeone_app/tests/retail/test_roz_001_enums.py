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
    from beeone_app.retail import enums
except (ImportError, ModuleNotFoundError):
    enums = None


ENUM_TITLES = {
    "fiscal_provider": "Провайдер фіскалізації",
    "fiscal_mode": "Режим мережі провайдера",
    "receipt_status": "Статус чека",
    "payment_kind": "Вид оплати",
    "shift_state": "Стан зміни",
    "cash_movement_kind": "Вид службової операції",
    "receipt_kind": "Вид операції чека",
}


class TestRoz001Enums(HiveFirmTestCase):
    """Червоні тести для ROZ-001: Перерахування роздрібу — провайдер, режим мережі, статус чека, вид оплати, стан зміни, вид службової операції, вид операції чека."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("beeone_app.retail.enums is not implemented yet")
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
            f"Constant '{const_name}' is not defined in beeone_app.retail.enums"
        )

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(
                f"Function '{name}' is not defined in beeone_app.retail.enums"
            )
        return getattr(mod, name)

    def _extract_pairs(self, enum_obj) -> list[tuple[str, str]]:
        if isinstance(enum_obj, (tuple, list)):
            pairs = []
            for item in enum_obj:
                if isinstance(item, (tuple, list)) and len(item) >= 2:
                    pairs.append((str(item[0]), str(item[1])))
                else:
                    raise TypeError(f"Expected pair (id, label) in enum, got: {item!r}")
            return pairs
        if isinstance(enum_obj, dict):
            return [(str(k), str(v)) for k, v in enum_obj.items()]
        raise TypeError(f"Unsupported enum structure type: {type(enum_obj)}")

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "retail"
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

    def _check_uk_translations(
        self, enum_name: str, expected_pairs: list[tuple[str, str]]
    ):
        translations = self._load_uk_translations()
        if not translations:
            raise NotImplementedError(
                "Translations file beeone_app/retail/translations/uk.csv is empty or missing"
            )
        # Перевірка назви переліку (якщо присутня у словнику)
        norm_enum = enum_name.lower()
        if norm_enum in ENUM_TITLES and norm_enum in translations:
            expected_title = ENUM_TITLES[norm_enum]
            self.assertEqual(
                self._normalize(translations[norm_enum]),
                self._normalize(expected_title),
                f"Translation for enum name '{norm_enum}' in uk.csv is '{translations[norm_enum]}', expected '{expected_title}'",
            )
        # Перевірка кожного значення переліку
        for ident, expected_label in expected_pairs:
            candidates = [
                ident,
                ident.lower(),
                ident.capitalize(),
                ident.title(),
                ident.replace("_", " ").capitalize(),
                ident.replace("_", " ").title(),
            ]
            found_key = None
            for cand in candidates:
                if cand in translations:
                    found_key = cand
                    break
            self.assertIsNotNone(
                found_key,
                f"Translation key for '{ident}' not found in beeone_app/retail/translations/uk.csv (checked {candidates})",
            )
            actual = translations[found_key]
            self.assertEqual(
                self._normalize(actual),
                self._normalize(expected_label),
                f"Translation for '{found_key}' in uk.csv is '{actual}', expected '{expected_label}'",
            )

    def test_fiscal_provider_values(self):
        """test_fiscal_provider_values — ids("FISCAL_PROVIDER"): checkbox, vchasno_kasa, dps_prro, mg_helpmicro, emulator; назви «Checkbox», «Вчасно.Каса», «ПРРО ДПС», «Апаратний РРО MG (Хелп Мікро)», «Емулятор»."""
        expected_pairs = [
            ("checkbox", "Checkbox"),
            ("vchasno_kasa", "Вчасно.Каса"),
            ("dps_prro", "ПРРО ДПС"),
            ("mg_helpmicro", "Апаратний РРО MG (Хелп Мікро)"),  # T-2527
            ("emulator", "Емулятор"),
        ]
        const_val = self._get_const("FISCAL_PROVIDER")
        pairs = self._extract_pairs(const_val)
        # mg_helpmicro (T-2527) was appended after emulator; docs fix the set of values, not their order
        self.assertEqual(sorted(pairs), sorted(expected_pairs))

        ids_fn = self._get_func("ids")
        self.assertEqual(sorted(ids_fn("FISCAL_PROVIDER")), sorted(ident for ident, _ in expected_pairs))

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(
                self._normalize(label_fn("FISCAL_PROVIDER", ident)),
                self._normalize(expected_label),
            )

        self._check_uk_translations("fiscal_provider", expected_pairs)

    def test_fiscal_mode_values(self):
        """test_fiscal_mode_values — online «Онлайн», offline «Офлайн»."""
        expected_pairs = [
            ("online", "Онлайн"),
            ("offline", "Офлайн"),
        ]
        const_val = self._get_const("FISCAL_MODE")
        pairs = self._extract_pairs(const_val)
        self.assertEqual(pairs, expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(ids_fn("FISCAL_MODE"), ["online", "offline"])

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(
                self._normalize(label_fn("FISCAL_MODE", ident)),
                self._normalize(expected_label),
            )

        self._check_uk_translations("fiscal_mode", expected_pairs)

    def test_receipt_status_values(self):
        """test_receipt_status_values — draft «Чернетка», awaiting_payment «Очікує оплати», fiscalized «Фіскалізовано», offline_pending «Очікує відправки», fiscal_error «Помилка фіскалізації», cancelled «Скасовано», returned «Повернено» (рівно 7, у цьому порядку)."""
        expected_pairs = [
            ("draft", "Чернетка"),
            ("awaiting_payment", "Очікує оплати"),
            ("fiscalized", "Фіскалізовано"),
            ("offline_pending", "Очікує відправки"),
            ("fiscal_error", "Помилка фіскалізації"),
            ("cancelled", "Скасовано"),
            ("returned", "Повернено"),
        ]
        const_val = self._get_const("RECEIPT_STATUS")
        pairs = self._extract_pairs(const_val)
        self.assertEqual(len(pairs), 7, "RECEIPT_STATUS must contain exactly 7 statuses")
        self.assertEqual(pairs, expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(
            ids_fn("RECEIPT_STATUS"),
            [
                "draft",
                "awaiting_payment",
                "fiscalized",
                "offline_pending",
                "fiscal_error",
                "cancelled",
                "returned",
            ],
        )

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(
                self._normalize(label_fn("RECEIPT_STATUS", ident)),
                self._normalize(expected_label),
            )

        self._check_uk_translations("receipt_status", expected_pairs)

    def test_payment_kind_values(self):
        """test_payment_kind_values — cash «Готівка», card «Картка», bonus «Бонуси / сертифікат»."""
        expected_pairs = [
            ("cash", "Готівка"),
            ("card", "Картка"),
            ("bonus", "Бонуси / сертифікат"),
        ]
        const_val = self._get_const("PAYMENT_KIND")
        pairs = self._extract_pairs(const_val)
        self.assertEqual(pairs, expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(ids_fn("PAYMENT_KIND"), ["cash", "card", "bonus"])

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(
                self._normalize(label_fn("PAYMENT_KIND", ident)),
                self._normalize(expected_label),
            )

        self._check_uk_translations("payment_kind", expected_pairs)

    def test_shift_state_values(self):
        """test_shift_state_values — open «Відкрита», closed «Закрита», closing «Закривається», close_error «Помилка закриття»."""
        expected_pairs = [
            ("open", "Відкрита"),
            ("closed", "Закрита"),
            ("closing", "Закривається"),
            ("close_error", "Помилка закриття"),
        ]
        const_val = self._get_const("SHIFT_STATE")
        pairs = self._extract_pairs(const_val)
        self.assertEqual(pairs, expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(
            ids_fn("SHIFT_STATE"),
            ["open", "closed", "closing", "close_error"],
        )

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(
                self._normalize(label_fn("SHIFT_STATE", ident)),
                self._normalize(expected_label),
            )

        self._check_uk_translations("shift_state", expected_pairs)

    def test_cash_movement_kind_values(self):
        """test_cash_movement_kind_values — service_in «Внесення», service_out «Видача (інкасація)»."""
        expected_pairs = [
            ("service_in", "Внесення"),
            ("service_out", "Видача (інкасація)"),
        ]
        const_val = self._get_const("CASH_MOVEMENT_KIND")
        pairs = self._extract_pairs(const_val)
        self.assertEqual(pairs, expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(
            ids_fn("CASH_MOVEMENT_KIND"),
            ["service_in", "service_out"],
        )

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(
                self._normalize(label_fn("CASH_MOVEMENT_KIND", ident)),
                self._normalize(expected_label),
            )

        self._check_uk_translations("cash_movement_kind", expected_pairs)

    def test_receipt_kind_values(self):
        """test_receipt_kind_values — sell «Продаж», return «Повернення»."""
        expected_pairs = [
            ("sell", "Продаж"),
            ("return", "Повернення"),
        ]
        const_val = self._get_const("RECEIPT_KIND")
        pairs = self._extract_pairs(const_val)
        self.assertEqual(pairs, expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(ids_fn("RECEIPT_KIND"), ["sell", "return"])

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(
                self._normalize(label_fn("RECEIPT_KIND", ident)),
                self._normalize(expected_label),
            )

        self._check_uk_translations("receipt_kind", expected_pairs)

    def test_options_string(self):
        """test_options_string — options("shift_state".upper()) == "open\nclosed\nclosing\nclose_error"."""
        options_fn = self._get_func("options")

        self.assertEqual(
            options_fn("shift_state".upper()),
            "open\nclosed\nclosing\nclose_error",
        )
        self.assertEqual(
            options_fn("SHIFT_STATE"),
            "open\nclosed\nclosing\nclose_error",
        )
        self.assertEqual(
            sorted(options_fn("FISCAL_PROVIDER").split("\n")),
            sorted(["checkbox", "vchasno_kasa", "dps_prro", "mg_helpmicro", "emulator"]),
        )
        self.assertEqual(
            options_fn("FISCAL_MODE"),
            "online\noffline",
        )
        self.assertEqual(
            options_fn("RECEIPT_STATUS"),
            "draft\nawaiting_payment\nfiscalized\noffline_pending\nfiscal_error\ncancelled\nreturned",
        )
        self.assertEqual(
            options_fn("PAYMENT_KIND"),
            "cash\ncard\nbonus",
        )
        self.assertEqual(
            options_fn("CASH_MOVEMENT_KIND"),
            "service_in\nservice_out",
        )
        self.assertEqual(
            options_fn("RECEIPT_KIND"),
            "sell\nreturn",
        )

        # Також перевіряємо нечутливість до регістру імені переліку
        self.assertEqual(
            options_fn("shift_state"),
            "open\nclosed\nclosing\nclose_error",
        )

    def test_label_helper(self):
        """test_label_helper — label("SHIFT_STATE", "closing") == "Закривається"."""
        label_fn = self._get_func("label")

        self.assertEqual(label_fn("SHIFT_STATE", "closing"), "Закривається")
        self.assertEqual(label_fn("shift_state", "closing"), "Закривається")
        self.assertEqual(label_fn("SHIFT_STATE", "open"), "Відкрита")
        self.assertEqual(label_fn("SHIFT_STATE", "closed"), "Закрита")
        self.assertEqual(label_fn("SHIFT_STATE", "close_error"), "Помилка закриття")

        self.assertEqual(label_fn("FISCAL_PROVIDER", "checkbox"), "Checkbox")
        self.assertEqual(label_fn("FISCAL_PROVIDER", "vchasno_kasa"), "Вчасно.Каса")
        self.assertEqual(label_fn("FISCAL_MODE", "online"), "Онлайн")
        self.assertEqual(label_fn("RECEIPT_STATUS", "fiscalized"), "Фіскалізовано")
        self.assertEqual(label_fn("PAYMENT_KIND", "cash"), "Готівка")
        self.assertEqual(label_fn("CASH_MOVEMENT_KIND", "service_in"), "Внесення")
        self.assertEqual(label_fn("RECEIPT_KIND", "sell"), "Продаж")

    def test_unknown_value_raises(self):
        """test_unknown_value_raises — label("SHIFT_STATE", "x") і options("NOPE") кидають ValueError."""
        label_fn = self._get_func("label")
        options_fn = self._get_func("options")
        ids_fn = self._get_func("ids")

        with self.assertRaises(ValueError):
            label_fn("SHIFT_STATE", "x")

        with self.assertRaises(ValueError):
            options_fn("NOPE")

        with self.assertRaises(ValueError):
            ids_fn("NOPE")

        with self.assertRaises(ValueError):
            label_fn("NOPE", "open")

        with self.assertRaises(ValueError):
            label_fn("SHIFT_STATE", "unknown_val")

        with self.assertRaises(ValueError):
            options_fn("")

        with self.assertRaises(ValueError):
            ids_fn("")


if __name__ == "__main__":
    unittest.main()
