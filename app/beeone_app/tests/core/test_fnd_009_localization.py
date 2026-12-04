# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import datetime
from decimal import Decimal
import sys
import unittest

try:
    import frappe
    from frappe.tests import IntegrationTestCase
except (ImportError, ModuleNotFoundError):
    class IntegrationTestCase(unittest.TestCase):
        pass

try:
    from beeone_app.core import localization
except (ImportError, ModuleNotFoundError):
    localization = None


class TestFnd009Localization(IntegrationTestCase):
    """Червоні тести для FND-009: Українська локалізація: ЄДРПОУ, РНОКПП, IBAN, формати, сума прописом."""

    def _require_localization(self):
        if localization is None:
            raise NotImplementedError("beeone_app.core.localization is not implemented yet")
        return localization

    def _get_func(self, *names):
        loc = self._require_localization()
        for name in names:
            if hasattr(loc, name):
                return getattr(loc, name)
        raise NotImplementedError(
            f"None of function names {names} is implemented in beeone_app.core.localization"
        )

    def test_edrpou_valid(self):
        """test_edrpou_valid — перевірка валідного коду ЄДРПОУ ('00032129' дійсний)."""
        validate_edrpou = self._get_func("validate_edrpou", "check_edrpou")

        # Зі специфікації: "00032129" дійсний
        res = validate_edrpou("00032129")
        self.assertTrue(res == "00032129" or res is True)

        # Ще один валідний код ЄДРПОУ (32855961)
        res2 = validate_edrpou("32855961")
        self.assertTrue(res2 == "32855961" or res2 is True)

        # Перевірка через хук beeone_validators платформи (якщо frappe доступний)
        try:
            from frappe.beeone import localization as b_loc
            kinds = b_loc.code_kinds()
            self.assertIn("edrpou", kinds, "edrpou validator hook is not registered in beeone_validators")
            self.assertTrue(b_loc.validate_code("edrpou", "00032129"))
        except (ImportError, AttributeError):
            pass

    def test_edrpou_invalid_checksum(self):
        """test_edrpou_invalid_checksum — перевірка невалідного коду ЄДРПОУ ('00032128' помилка)."""
        validate_edrpou = self._get_func("validate_edrpou", "check_edrpou")
        exc_class = getattr(frappe, "ValidationError", Exception) if ("frappe" in sys.modules and frappe) else Exception

        # Зі специфікації: "00032128" — помилка контрольної суми
        with self.assertRaises(exc_class):
            validate_edrpou("00032128")

        # Неправильна довжина або не цифри
        for bad_code in ["1234567", "123456789", "0003212A", "", "        "]:
            with self.assertRaises(exc_class, msg=f"Should fail for {bad_code!r}"):
                validate_edrpou(bad_code)

        # Перевірка через хук beeone_validators платформи (якщо frappe доступний)
        try:
            from frappe.beeone import localization as b_loc
            with self.assertRaises(exc_class):
                b_loc.validate_code("edrpou", "00032128")
        except (ImportError, AttributeError):
            pass

    def test_rnokpp_valid(self):
        """test_rnokpp_valid — перевірка валідного РНОКПП (10 цифр, контрольна цифра)."""
        validate_rnokpp = self._get_func("validate_rnokpp", "check_rnokpp")

        # Валідний 10-значний РНОКПП (2922000015)
        valid_rnokpp = "2922000015"
        res = validate_rnokpp(valid_rnokpp)
        self.assertTrue(res == valid_rnokpp or res is True)

        # Перевірка через хук beeone_validators платформи (якщо frappe доступний)
        try:
            from frappe.beeone import localization as b_loc
            kinds = b_loc.code_kinds()
            self.assertIn("rnokpp", kinds, "rnokpp validator hook is not registered in beeone_validators")
            self.assertTrue(b_loc.validate_code("rnokpp", valid_rnokpp))
        except (ImportError, AttributeError):
            pass

    def test_rnokpp_invalid(self):
        """test_rnokpp_invalid — перевірка невалідного РНОКПП."""
        validate_rnokpp = self._get_func("validate_rnokpp", "check_rnokpp")
        exc_class = getattr(frappe, "ValidationError", Exception) if ("frappe" in sys.modules and frappe) else Exception

        # Невірна контрольна цифра
        for bad_checksum in ["2922000014", "2922000016"]:
            with self.assertRaises(exc_class, msg=f"Should fail for {bad_checksum!r}"):
                validate_rnokpp(bad_checksum)

        # Неправильна довжина або не цифри
        for bad_code in ["292200001", "29220000150", "292200001A", "", "          "]:
            with self.assertRaises(exc_class, msg=f"Should fail for {bad_code!r}"):
                validate_rnokpp(bad_code)

        # Перевірка через хук beeone_validators платформи (якщо frappe доступний)
        try:
            from frappe.beeone import localization as b_loc
            with self.assertRaises(exc_class):
                b_loc.validate_code("rnokpp", "2922000014")
        except (ImportError, AttributeError):
            pass

    def test_iban_valid(self):
        """test_iban_valid — перевірка валідного IBAN UA (29 символів, UA, mod-97)."""
        validate_iban = self._get_func("validate_iban", "check_iban")

        # Валідний український IBAN: UA + 27 цифр, mod-97 == 1
        valid_iban = "UA973000010000000001234567890"
        res = validate_iban(valid_iban)
        self.assertTrue(res == valid_iban or res is True or (isinstance(res, dict) and res.get("valid")))

        # Форматування з пробілами також має прийматися
        spaced_iban = "UA97 3000 0100 0000 0001 2345 6789 0"
        res_spaced = validate_iban(spaced_iban)
        self.assertTrue(
            res_spaced == valid_iban
            or res_spaced is True
            or (isinstance(res_spaced, dict) and res_spaced.get("valid"))
        )

        # Перевірка через хук beeone_validators платформи (якщо frappe доступний)
        try:
            from frappe.beeone import localization as b_loc
            kinds = b_loc.code_kinds()
            self.assertTrue(
                "iban" in kinds or "iban_ua" in kinds,
                "iban validator hook is not registered in beeone_validators",
            )
            hook_key = "iban" if "iban" in kinds else "iban_ua"
            self.assertTrue(b_loc.validate_code(hook_key, valid_iban))
        except (ImportError, AttributeError):
            pass

    def test_iban_invalid_checksum(self):
        """test_iban_invalid_checksum — перевірка помилок валідації IBAN UA."""
        validate_iban = self._get_func("validate_iban", "check_iban")
        exc_class = getattr(frappe, "ValidationError", Exception) if ("frappe" in sys.modules and frappe) else Exception

        # Невірна контрольна цифра (mod-97 != 1)
        bad_iban = "UA973000010000000001234567891"
        try:
            res = validate_iban(bad_iban)
            if isinstance(res, dict):
                self.assertFalse(res.get("valid"), "validate_iban returned valid=True for invalid checksum")
            else:
                self.fail("validate_iban did not raise or return invalid for wrong checksum")
        except exc_class:
            pass

        # Не починається з UA або неправильна довжина (UA має рівно 29 символів)
        for invalid_val in [
            "DE89370400440532013000",          # не UA
            "UA97300001000000000123456789",    # 28 символів
            "UA9730000100000000012345678901",  # 30 символів
            "UA97300001000000000123456789Z",   # не цифри після UA
            "",
        ]:
            try:
                res = validate_iban(invalid_val)
                if isinstance(res, dict):
                    self.assertFalse(res.get("valid"), f"validate_iban should be invalid for {invalid_val!r}")
                else:
                    self.fail(f"validate_iban should raise or return invalid for {invalid_val!r}")
            except exc_class:
                pass

    def test_format_date_uk_en(self):
        """test_format_date_uk_en — 2026-03-05 → 05.03.2026 для обох мов (uk та en)."""
        format_date = self._get_func("format_date")

        # Перевірка форматування дати: 2026-03-05 → 05.03.2026
        self.assertEqual(format_date("2026-03-05", lang="uk"), "05.03.2026")
        self.assertEqual(format_date("2026-03-05", lang="en"), "05.03.2026")
        self.assertEqual(format_date(datetime.date(2026, 3, 5), lang="uk"), "05.03.2026")
        self.assertEqual(format_date(datetime.date(2026, 3, 5), lang="en"), "05.03.2026")

        # Перевірка хука beeone_formats для uk та en
        try:
            from frappe.beeone import localization as b_loc
            uk_formats = b_loc.get_formats("uk")
            en_formats = b_loc.get_formats("en")
            self.assertEqual(uk_formats.get("date_pattern"), "dd.mm.yyyy")
            self.assertEqual(en_formats.get("date_pattern"), "dd.mm.yyyy")
        except (ImportError, AttributeError):
            pass

    def test_format_number(self):
        """test_format_number — 1234567.5 → 1 234 567,50."""
        format_number = self._get_func("format_number")

        def _clean_spaces(s: str) -> str:
            return s.replace("\u00a0", " ").replace("\u202f", " ")

        # 1234567.5 → 1 234 567,50
        res = format_number(1234567.5)
        self.assertEqual(_clean_spaces(res), "1 234 567,50")

        # Перевірка для різних типів: int, float, Decimal
        self.assertEqual(_clean_spaces(format_number(1000)), "1 000,00")
        self.assertEqual(_clean_spaces(format_number(0)), "0,00")
        self.assertEqual(_clean_spaces(format_number(Decimal("1234567.50"))), "1 234 567,50")

        # Перевірка хука beeone_formats для uk та en
        try:
            from frappe.beeone import localization as b_loc
            uk_formats = b_loc.get_formats("uk")
            en_formats = b_loc.get_formats("en")
            self.assertIn(uk_formats.get("number_pattern"), ("# ###,##", "#.###,##"))
            self.assertIn(en_formats.get("number_pattern"), ("# ###,##", "#.###,##"))
        except (ImportError, AttributeError):
            pass

    def test_words_uk_forms(self):
        """test_words_uk_forms — 1, 2, 5, 21, 1000, 1 000 000, 0,01 грн — правильні відмінки."""
        amount_in_words = self._get_func("amount_in_words", "money_in_words")

        def _norm(s: str) -> str:
            return s.replace("’", "'").replace("`", "'").strip().lower()

        # 1 грн — одна гривня (жіночий рід: «одна», не «один»)
        w_1 = amount_in_words(1, "UAH", lang="uk")
        self.assertTrue("одна гривня" in _norm(w_1), f"Expected 'одна гривня' in {w_1!r}")

        # 2 грн — дві гривні (жіночий рід: «дві», не «два»)
        w_2 = amount_in_words(2, "UAH", lang="uk")
        self.assertTrue("дві гривні" in _norm(w_2), f"Expected 'дві гривні' in {w_2!r}")

        # 5 грн — п'ять гривень
        w_5 = amount_in_words(5, "UAH", lang="uk")
        self.assertTrue("п'ять гривень" in _norm(w_5), f"Expected 'п'ять гривень' in {w_5!r}")

        # 21 грн — двадцять одна гривня
        w_21 = amount_in_words(21, "UAH", lang="uk")
        self.assertTrue("двадцять одна гривня" in _norm(w_21), f"Expected 'двадцять одна гривня' in {w_21!r}")

        # 1000 грн — одна тисяча гривень (жіночий рід: «одна тисяча»)
        w_1000 = amount_in_words(1000, "UAH", lang="uk")
        self.assertTrue(
            "одна тисяча" in _norm(w_1000) and "гривень" in _norm(w_1000),
            f"Expected 'одна тисяча ... гривень' in {w_1000!r}",
        )

        # 1 000 000 грн — один мільйон гривень (чоловічий рід: «один мільйон»)
        w_1m = amount_in_words(1000000, "UAH", lang="uk")
        self.assertTrue(
            "один мільйон" in _norm(w_1m) and "гривень" in _norm(w_1m),
            f"Expected 'один мільйон ... гривень' in {w_1m!r}",
        )

        # 0.01 грн — нуль гривень 01 копійка
        w_001 = amount_in_words(0.01, "UAH", lang="uk")
        self.assertTrue("копійка" in _norm(w_001), f"Expected 'копійка' in {w_001!r}")

        # Інші валюти вбудовані: USD, EUR
        w_usd = amount_in_words(1, "USD", lang="uk")
        self.assertTrue("долар" in _norm(w_usd), f"Expected 'долар' in {w_usd!r}")

        w_eur = amount_in_words(2, "EUR", lang="uk")
        self.assertTrue("євро" in _norm(w_eur), f"Expected 'євро' in {w_eur!r}")

        # Перевірка через хук amount_in_words платформи (якщо frappe доступний)
        try:
            from frappe.beeone import localization as b_loc
            res = b_loc.amount_in_words(1, "UAH", lang="uk")
            self.assertTrue("одна гривня" in _norm(res))
        except (ImportError, AttributeError):
            pass

    def test_words_en(self):
        """test_words_en — сума прописом англійською (One thousand two hundred hryvnias 50 kopiyok)."""
        amount_in_words = self._get_func("amount_in_words", "money_in_words")

        def _norm(s: str) -> str:
            return s.strip().lower()

        # Зі специфікації (docs/05-платформа.md п. 7):
        # 1200.50 UAH -> «One thousand two hundred hryvnias 50 kopiyok»
        w_1200_50 = amount_in_words(1200.50, "UAH", lang="en")
        norm_1200 = _norm(w_1200_50)
        self.assertIn("one thousand two hundred hryvnias", norm_1200)
        self.assertTrue(
            "50 kopiyok" in norm_1200 or "50 kopiykas" in norm_1200 or "50 kopecks" in norm_1200,
            f"Expected 50 kopiyok in {w_1200_50!r}",
        )

        # Перша літера має бути великою: «One ...»
        self.assertTrue(w_1200_50[0].isupper(), f"First letter must be capitalized: {w_1200_50!r}")

        # 1 UAH в en
        w_1 = amount_in_words(1.0, "UAH", lang="en")
        self.assertIn("one hryvnia", _norm(w_1))

        # Валюти USD та EUR в en
        w_usd = amount_in_words(100.50, "USD", lang="en")
        self.assertIn("one hundred dollars", _norm(w_usd))

        w_eur = amount_in_words(100.50, "EUR", lang="en")
        self.assertIn("one hundred euros", _norm(w_eur))

        # Перевірка через хук amount_in_words платформи (якщо frappe доступний)
        try:
            from frappe.beeone import localization as b_loc
            res = b_loc.amount_in_words(1200.50, "UAH", lang="en")
            self.assertIn("one thousand two hundred hryvnias", _norm(res))
        except (ImportError, AttributeError):
            pass
