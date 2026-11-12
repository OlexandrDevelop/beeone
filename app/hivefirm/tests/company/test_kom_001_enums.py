# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
from pathlib import Path
import re
import sys
import unittest

# Ensure HiveFirm repository root is in sys.path
_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass

try:
    from hivefirm.company import enums
except (ImportError, ModuleNotFoundError):
    enums = None


# Очікувані 15 переліків підсистеми «компанія» згідно з docs/компанія/перерахування.md
EXPECTED_ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Вид особи організації
    "legal_entity_kind": [
        ("legal_entity", "Юридична особа"),
        ("individual_entrepreneur", "ФОП"),
    ],
    # 2. Тип структурної одиниці
    "unit_type": [
        ("warehouse", "Склад"),
        ("retail_store", "Роздрібний магазин"),
        ("department", "Підрозділ"),
    ],
    # 3. Тип торгової точки
    "retail_point_kind": [
        ("automated", "Автоматизована"),
        ("non_automated", "Неавтоматизована"),
    ],
    # 4. Тип власника банківського рахунку
    "bank_account_owner_type": [
        ("organization", "Організація"),
        ("counterparty", "Контрагент"),
    ],
    # 5. Система оподаткування
    "tax_system": [
        ("general", "Загальна система"),
        ("simplified_1", "Єдиний податок, 1 група"),
        ("simplified_2", "Єдиний податок, 2 група"),
        ("simplified_3", "Єдиний податок, 3 група"),
        ("simplified_4", "Єдиний податок, 4 група"),
    ],
    # 6. Метод собівартості
    "cost_method": [
        ("average_month", "Середня за місяць"),
        ("fifo", "FIFO"),
    ],
    # 7. Рід
    "gender": [
        ("masculine", "Чоловічий"),
        ("feminine", "Жіночий"),
        ("neuter", "Середній"),
    ],
    # 8. Спосіб встановлення курсу валюти
    "rate_method": [
        ("manual", "Ручне введення"),
        ("nbu_download", "Завантаження з НБУ"),
        ("calculated", "Розрахунок від іншої валюти"),
    ],
    # 9. Джерело курсу
    "rate_source": [
        ("manual", "Введено вручну"),
        ("nbu", "Завантажено з НБУ"),
    ],
    # 10. Вид відповідальної особи
    "responsible_kind": [
        ("head", "Керівник"),
        ("chief_accountant", "Головний бухгалтер"),
        ("cashier", "Касир"),
        ("storekeeper", "Комірник"),
        ("vat_authorized", "Уповноважена особа ПДВ"),
    ],
    # 11. Види операцій введення залишків
    "opening_balance_kind": [
        ("inventory", "Запаси"),
        ("cash", "Гроші"),
        ("customer_settlements", "Розрахунки з покупцями"),
        ("supplier_settlements", "Розрахунки з постачальниками"),
        ("advance_holders", "Підзвітні особи"),
        ("payroll_settlements", "Розрахунки з персоналом"),
        ("commission_out", "Запаси на комісії, передані"),
        ("commission_in", "Запаси на комісії, прийняті"),
        ("fixed_assets", "Майно"),
    ],
    # 12. Період нумерації
    "numbering_reset": [
        ("never", "Не скидати"),
        ("yearly", "Щороку"),
        ("monthly", "Щомісяця"),
    ],
    # 13. Періодичність
    "periodicity": [
        ("day", "День"),
        ("week", "Тиждень"),
        ("month", "Місяць"),
        ("quarter", "Квартал"),
        ("year", "Рік"),
    ],
    # 14. Область застосування додаткового реквізиту
    "attribute_scope": [
        ("item", "Номенклатура"),
        ("item_variant", "Характеристика"),
        ("counterparty", "Контрагент"),
        ("contract", "Договір контрагента"),
        ("organization", "Організація"),
        ("document", "Документ"),
    ],
    # 15. Періодичність декларації з ПДВ
    "vat_return_periodicity": [
        ("month", "Місяць"),
        ("quarter", "Квартал"),
    ],
}

# Значення за замовчуванням згідно зі специфікацією KOM-001
EXPECTED_DEFAULTS: dict[str, str] = {
    "cost_method": "average_month",
    "periodicity": "month",
    "numbering_reset": "yearly",
    "vat_return_periodicity": "month",
    "rate_method": "manual",
    "rate_source": "manual",
    "legal_entity_kind": "legal_entity",
    "unit_type": "warehouse",
    "retail_point_kind": "automated",
    "bank_account_owner_type": "organization",
    "tax_system": "general",
    "gender": "masculine",
    "responsible_kind": "head",
    "opening_balance_kind": "inventory",
    "attribute_scope": "item",
}


class TestKom001Enums(HiveFirmTestCase):
    """Червоні тести для KOM-001: Перерахування підсистеми «компанія»: 15 перерахувань (Select) з українськими мітками."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("hivefirm.company.enums is not implemented yet")
        return enums

    def _get_enums_dict(self) -> dict:
        mod = self._require_enums()
        if not hasattr(mod, "ENUMS"):
            raise NotImplementedError("ENUMS dictionary is not defined in hivefirm.company.enums")
        return getattr(mod, "ENUMS")

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(f"Function '{name}' is not defined in hivefirm.company.enums")
        return getattr(mod, name)

    def _require_factory(self):
        try:
            from hivefirm.tests.factories import company
            if not hasattr(company, "make_enum_value"):
                raise NotImplementedError("make_enum_value is not defined in hivefirm.tests.factories.company")
            return getattr(company, "make_enum_value")
        except (ImportError, ModuleNotFoundError):
            raise NotImplementedError("hivefirm.tests.factories.company is not implemented yet")

    def _normalize(self, s: str) -> str:
        """Нормалізація лапок, апострофів та нерозривних пробілів для надійного порівняння."""
        if not isinstance(s, str):
            return str(s)
        return (
            s.replace("«", "")
            .replace("»", "")
            .replace("“", "")
            .replace("”", "")
            .replace("„", "")
            .replace("ʼ", "'")
            .replace("’", "'")
            .replace("`", "'")
            .replace("ʻ", "'")
            .replace("\u00a0", " ")
            .strip()
        )

    def _check_enum_definition(self, enum_name: str):
        """Допоміжний метод для перевірки визначення переліку: порядок, значення та українські мітки."""
        enums_dict = self._get_enums_dict()
        self.assertIn(enum_name, enums_dict, f"'{enum_name}' must be defined in ENUMS")

        expected_pairs = EXPECTED_ENUMS[enum_name]
        actual_pairs = enums_dict[enum_name]

        self.assertEqual(
            len(actual_pairs),
            len(expected_pairs),
            f"'{enum_name}' must have {len(expected_pairs)} values, got {len(actual_pairs)}",
        )

        for (actual_id, actual_label), (exp_id, exp_label) in zip(actual_pairs, expected_pairs):
            self.assertEqual(actual_id, exp_id, f"Identifier mismatch in '{enum_name}'")
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(exp_label),
                f"Label mismatch for '{exp_id}' in '{enum_name}'",
            )

        label_fn = self._get_func("label")
        for ident, exp_label in expected_pairs:
            self.assertEqual(
                self._normalize(label_fn(enum_name, ident)),
                self._normalize(exp_label),
                f"label('{enum_name}', '{ident}') must return '{exp_label}'",
            )

    # -------------------------------------------------------------------------
    # 1. test_enum_legal_entity_kind
    # -------------------------------------------------------------------------
    def test_enum_legal_entity_kind(self):
        """test_enum_legal_entity_kind — ENUMS["legal_entity_kind"] — значення у порядку legal_entity, individual_entrepreneur; українські мітки «Юридична особа», «ФОП»."""
        self._check_enum_definition("legal_entity_kind")

    # -------------------------------------------------------------------------
    # 2. test_enum_unit_type
    # -------------------------------------------------------------------------
    def test_enum_unit_type(self):
        """test_enum_unit_type — ENUMS["unit_type"] — значення у порядку warehouse, retail_store, department; українські мітки «Склад», «Роздрібний магазин», «Підрозділ»."""
        self._check_enum_definition("unit_type")

    # -------------------------------------------------------------------------
    # 3. test_enum_retail_point_kind
    # -------------------------------------------------------------------------
    def test_enum_retail_point_kind(self):
        """test_enum_retail_point_kind — ENUMS["retail_point_kind"] — значення у порядку automated, non_automated; українські мітки «Автоматизована», «Неавтоматизована»."""
        self._check_enum_definition("retail_point_kind")

    # -------------------------------------------------------------------------
    # 4. test_enum_bank_account_owner_type
    # -------------------------------------------------------------------------
    def test_enum_bank_account_owner_type(self):
        """test_enum_bank_account_owner_type — ENUMS["bank_account_owner_type"] — значення у порядку organization, counterparty; українські мітки «Організація», «Контрагент»."""
        self._check_enum_definition("bank_account_owner_type")

    # -------------------------------------------------------------------------
    # 5. test_enum_tax_system
    # -------------------------------------------------------------------------
    def test_enum_tax_system(self):
        """test_enum_tax_system — ENUMS["tax_system"] — значення у порядку general, simplified_1, simplified_2, simplified_3, simplified_4; українські мітки «Загальна система», «Єдиний податок, 1 група», «Єдиний податок, 2 група», «Єдиний податок, 3 група», «Єдиний податок, 4 група»."""
        self._check_enum_definition("tax_system")

    # -------------------------------------------------------------------------
    # 6. test_enum_cost_method
    # -------------------------------------------------------------------------
    def test_enum_cost_method(self):
        """test_enum_cost_method — ENUMS["cost_method"] — значення у порядку average_month, fifo; українські мітки «Середня за місяць», «FIFO»."""
        self._check_enum_definition("cost_method")

    # -------------------------------------------------------------------------
    # 7. test_enum_gender
    # -------------------------------------------------------------------------
    def test_enum_gender(self):
        """test_enum_gender — ENUMS["gender"] — значення у порядку masculine, feminine, neuter; українські мітки «Чоловічий», «Жіночий», «Середній»."""
        self._check_enum_definition("gender")

    # -------------------------------------------------------------------------
    # 8. test_enum_rate_method
    # -------------------------------------------------------------------------
    def test_enum_rate_method(self):
        """test_enum_rate_method — ENUMS["rate_method"] — значення у порядку manual, nbu_download, calculated; українські мітки «Ручне введення», «Завантаження з НБУ», «Розрахунок від іншої валюти»."""
        self._check_enum_definition("rate_method")

    # -------------------------------------------------------------------------
    # 9. test_enum_rate_source
    # -------------------------------------------------------------------------
    def test_enum_rate_source(self):
        """test_enum_rate_source — ENUMS["rate_source"] — значення у порядку manual, nbu; українські мітки «Введено вручну», «Завантажено з НБУ»."""
        self._check_enum_definition("rate_source")

    # -------------------------------------------------------------------------
    # 10. test_enum_responsible_kind
    # -------------------------------------------------------------------------
    def test_enum_responsible_kind(self):
        """test_enum_responsible_kind — ENUMS["responsible_kind"] — значення у порядку head, chief_accountant, cashier, storekeeper, vat_authorized; українські мітки «Керівник», «Головний бухгалтер», «Касир», «Комірник», «Уповноважена особа ПДВ»."""
        self._check_enum_definition("responsible_kind")

    # -------------------------------------------------------------------------
    # 11. test_enum_opening_balance_kind
    # -------------------------------------------------------------------------
    def test_enum_opening_balance_kind(self):
        """test_enum_opening_balance_kind — ENUMS["opening_balance_kind"] — значення у порядку inventory, cash, customer_settlements, supplier_settlements, advance_holders, payroll_settlements, commission_out, commission_in, fixed_assets; українські мітки «Запаси», «Гроші», «Розрахунки з покупцями», «Розрахунки з постачальниками», «Підзвітні особи», «Розрахунки з персоналом», «Запаси на комісії, передані», «Запаси на комісії, прийняті», «Майно»."""
        self._check_enum_definition("opening_balance_kind")

    # -------------------------------------------------------------------------
    # 12. test_enum_numbering_reset
    # -------------------------------------------------------------------------
    def test_enum_numbering_reset(self):
        """test_enum_numbering_reset — ENUMS["numbering_reset"] — значення у порядку never, yearly, monthly; українські мітки «Не скидати», «Щороку», «Щомісяця»."""
        self._check_enum_definition("numbering_reset")

    # -------------------------------------------------------------------------
    # 13. test_enum_periodicity
    # -------------------------------------------------------------------------
    def test_enum_periodicity(self):
        """test_enum_periodicity — ENUMS["periodicity"] — значення у порядку day, week, month, quarter, year; українські мітки «День», «Тиждень», «Місяць», «Квартал», «Рік»."""
        self._check_enum_definition("periodicity")

    # -------------------------------------------------------------------------
    # 14. test_enum_attribute_scope
    # -------------------------------------------------------------------------
    def test_enum_attribute_scope(self):
        """test_enum_attribute_scope — ENUMS["attribute_scope"] — значення у порядку item, item_variant, counterparty, contract, organization, document; українські мітки «Номенклатура», «Характеристика», «Контрагент», «Договір контрагента», «Організація», «Документ»."""
        self._check_enum_definition("attribute_scope")

    # -------------------------------------------------------------------------
    # 15. test_enum_vat_return_periodicity
    # -------------------------------------------------------------------------
    def test_enum_vat_return_periodicity(self):
        """test_enum_vat_return_periodicity — ENUMS["vat_return_periodicity"] — значення у порядку month, quarter; українські мітки «Місяць», «Квартал»."""
        self._check_enum_definition("vat_return_periodicity")

    # -------------------------------------------------------------------------
    # 16. test_options_string
    # -------------------------------------------------------------------------
    def test_options_string(self):
        """test_options_string — options("cost_method") == "average_month\\nfifo" — рядок для поля Select (ідентифікатори через новий рядок)."""
        options_fn = self._get_func("options")
        enums_dict = self._get_enums_dict()

        self.assertEqual(options_fn("cost_method"), "average_month\nfifo")
        self.assertEqual(options_fn("vat_return_periodicity"), "month\nquarter")
        self.assertEqual(options_fn("legal_entity_kind"), "legal_entity\nindividual_entrepreneur")
        self.assertEqual(options_fn("retail_point_kind"), "automated\nnon_automated")

        for name, pairs in enums_dict.items():
            expected_options = "\n".join(ident for ident, _ in pairs)
            self.assertEqual(
                options_fn(name),
                expected_options,
                f"options('{name}') must return identifiers separated by '\\n'",
            )

        with self.assertRaises(KeyError):
            options_fn("non_existent_enum")

    # -------------------------------------------------------------------------
    # 17. test_label_uk
    # -------------------------------------------------------------------------
    def test_label_uk(self):
        """test_label_uk — label("tax_system", "simplified_3") == "Єдиний податок, 3 група"; невідомий ідентифікатор — KeyError."""
        label_fn = self._get_func("label")

        self.assertEqual(
            self._normalize(label_fn("tax_system", "simplified_3")),
            self._normalize("Єдиний податок, 3 група"),
        )
        self.assertEqual(
            self._normalize(label_fn("legal_entity_kind", "individual_entrepreneur")),
            self._normalize("ФОП"),
        )
        self.assertEqual(
            self._normalize(label_fn("unit_type", "warehouse")),
            self._normalize("Склад"),
        )
        self.assertEqual(
            self._normalize(label_fn("opening_balance_kind", "fixed_assets")),
            self._normalize("Майно"),
        )

        with self.assertRaises(KeyError):
            label_fn("tax_system", "unknown_identifier")

        with self.assertRaises(KeyError):
            label_fn("unknown_enum", "simplified_3")

    # -------------------------------------------------------------------------
    # 18. test_default_values
    # -------------------------------------------------------------------------
    def test_default_values(self):
        """test_default_values — default("cost_method") == "average_month", default("periodicity") == "month", default("numbering_reset") == "yearly", default("vat_return_periodicity") == "month", default("rate_method") == "manual"."""
        default_fn = self._get_func("default")

        self.assertEqual(default_fn("cost_method"), "average_month")
        self.assertEqual(default_fn("periodicity"), "month")
        self.assertEqual(default_fn("numbering_reset"), "yearly")
        self.assertEqual(default_fn("vat_return_periodicity"), "month")
        self.assertEqual(default_fn("rate_method"), "manual")
        self.assertEqual(default_fn("rate_source"), "manual")

        # Перевірка всіх 15 значень за замовчуванням
        for name, expected_default in EXPECTED_DEFAULTS.items():
            self.assertEqual(
                default_fn(name),
                expected_default,
                f"default('{name}') must return '{expected_default}'",
            )

        with self.assertRaises(KeyError):
            default_fn("unknown_enum")

    # -------------------------------------------------------------------------
    # 19. test_ids_unique_within_enum
    # -------------------------------------------------------------------------
    def test_ids_unique_within_enum(self):
        """test_ids_unique_within_enum — у кожному перерахуванні ідентифікатори не повторюються; усі — snake_case латиницею."""
        enums_dict = self._get_enums_dict()
        snake_case_pattern = re.compile(r"^[a-z][a-z0-9_]*$")

        self.assertEqual(len(enums_dict), 15, "ENUMS must contain exactly 15 enumerations")

        for enum_name, pairs in enums_dict.items():
            ids = [ident for ident, _ in pairs]
            self.assertEqual(
                len(ids),
                len(set(ids)),
                f"Enumeration '{enum_name}' has duplicate identifiers: {ids}",
            )
            for ident in ids:
                self.assertTrue(
                    snake_case_pattern.match(ident),
                    f"Identifier '{ident}' in enumeration '{enum_name}' is not snake_case latin",
                )

    # -------------------------------------------------------------------------
    # 20. test_same_id_in_different_enums_allowed
    # -------------------------------------------------------------------------
    def test_same_id_in_different_enums_allowed(self):
        """test_same_id_in_different_enums_allowed — manual є і в rate_method, і в rate_source з різними мітками («Ручне введення» / «Введено вручну»); month є і в periodicity, і в vat_return_periodicity."""
        label_fn = self._get_func("label")

        # manual: rate_method vs rate_source
        lbl_rate_method = self._normalize(label_fn("rate_method", "manual"))
        lbl_rate_source = self._normalize(label_fn("rate_source", "manual"))
        self.assertEqual(lbl_rate_method, self._normalize("Ручне введення"))
        self.assertEqual(lbl_rate_source, self._normalize("Введено вручну"))
        self.assertNotEqual(lbl_rate_method, lbl_rate_source)

        # month: periodicity vs vat_return_periodicity
        self.assertEqual(
            self._normalize(label_fn("periodicity", "month")),
            self._normalize("Місяць"),
        )
        self.assertEqual(
            self._normalize(label_fn("vat_return_periodicity", "month")),
            self._normalize("Місяць"),
        )

        # quarter: periodicity vs vat_return_periodicity
        self.assertEqual(
            self._normalize(label_fn("periodicity", "quarter")),
            self._normalize("Квартал"),
        )
        self.assertEqual(
            self._normalize(label_fn("vat_return_periodicity", "quarter")),
            self._normalize("Квартал"),
        )

        # organization: bank_account_owner_type vs attribute_scope
        self.assertEqual(
            self._normalize(label_fn("bank_account_owner_type", "organization")),
            self._normalize("Організація"),
        )
        self.assertEqual(
            self._normalize(label_fn("attribute_scope", "organization")),
            self._normalize("Організація"),
        )

    # -------------------------------------------------------------------------
    # 21. test_translations_uk_csv
    # -------------------------------------------------------------------------
    def test_translations_uk_csv(self):
        """test_translations_uk_csv — файл translations/uk.csv містить кожну мітку з усіх 15 перерахувань (перевіряє frappe._ з мовою uk)."""
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "company"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError(
                "Translations file hivefirm/company/translations/uk.csv does not exist"
            )

        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for r in reader:
                if r and any(cell.strip() for cell in r):
                    rows.append([cell.strip() for cell in r])

        if not rows:
            raise NotImplementedError(
                "Translations file hivefirm/company/translations/uk.csv is empty"
            )

        translations: dict[str, str] = {}
        for r_idx, row in enumerate(rows, start=1):
            self.assertGreaterEqual(
                len(row),
                3,
                f"Row {r_idx} ({row}) in translations/uk.csv must have at least 3 columns (source, translation, context)",
            )
            key = row[0].strip()
            trans = row[1].strip()
            ctx = row[2].strip()

            self.assertEqual(
                ctx,
                "company",
                f"Row {r_idx} ({row}) in translations/uk.csv has context '{ctx}', expected 'company'",
            )
            translations[key] = trans

        # Перевірка наявності перекладів для кожного значення кожного з 15 переліків
        for enum_name, expected_pairs in EXPECTED_ENUMS.items():
            for ident, expected_label in expected_pairs:
                candidates = [
                    ident,
                    ident.replace("_", " ").title(),
                    ident.replace("_", " ").capitalize(),
                    ident.title(),
                ]
                found_trans = None
                for cand in candidates:
                    if cand in translations:
                        found_trans = translations[cand]
                        break

                self.assertIsNotNone(
                    found_trans,
                    f"Translation for '{ident}' (enum '{enum_name}') not found in uk.csv (checked candidates: {candidates})",
                )
                valid_labels = {self._normalize(expected_label)}
                if ident == "manual":
                    valid_labels = {
                        self._normalize("Ручне введення"),
                        self._normalize("Введено вручну"),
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
                        tr = frappe._(ident, context="company", lang="uk")
                        if tr and tr != ident:
                            valid_labels = {self._normalize(expected_label)}
                            if ident == "manual":
                                valid_labels = {
                                    self._normalize("Ручне введення"),
                                    self._normalize("Введено вручну"),
                                }
                            self.assertIn(
                                self._normalize(tr),
                                valid_labels,
                                f"frappe._('{ident}', context='company', lang='uk') returned '{tr}', expected one of '{valid_labels}'",
                            )
        except Exception:
            pass

    # -------------------------------------------------------------------------
    # 22. test_factory_make_enum_value
    # -------------------------------------------------------------------------
    def test_factory_make_enum_value(self):
        """test_factory_make_enum_value — make_enum_value("unit_type") повертає ідентифікатор першого значення (warehouse); make_enum_value("unit_type", "department") — department."""
        make_enum_value = self._require_factory()

        # Перше значення за замовчуванням
        self.assertEqual(make_enum_value("unit_type"), "warehouse")
        self.assertEqual(make_enum_value("legal_entity_kind"), "legal_entity")
        self.assertEqual(make_enum_value("cost_method"), "average_month")
        self.assertEqual(make_enum_value("responsible_kind"), "head")
        self.assertEqual(make_enum_value("periodicity"), "day")

        # Явно передане значення
        self.assertEqual(make_enum_value("unit_type", "department"), "department")
        self.assertEqual(make_enum_value("legal_entity_kind", "individual_entrepreneur"), "individual_entrepreneur")
        self.assertEqual(make_enum_value("cost_method", "fifo"), "fifo")
        self.assertEqual(make_enum_value("periodicity", "quarter"), "quarter")

        # Невідоме значення для переліку викликає ValueError або KeyError
        with self.assertRaises((ValueError, KeyError)):
            make_enum_value("unit_type", "invalid_unit_type")

        # Невідомий перелік викликає KeyError
        with self.assertRaises(KeyError):
            make_enum_value("unknown_enum_name")


if __name__ == "__main__":
    unittest.main()
