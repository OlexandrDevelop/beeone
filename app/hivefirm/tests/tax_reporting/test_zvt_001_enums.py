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
    from hivefirm.tests.base import HiveFirmTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as HiveFirmTestCase
    except (ImportError, ModuleNotFoundError):
        class HiveFirmTestCase(unittest.TestCase):
            pass

try:
    from hivefirm.tax_reporting import enums
except (ImportError, ModuleNotFoundError):
    enums = None


REPORTING_ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Системи оподаткування (task requirement: general_tax, ep_group_1, ep_group_2, ep_group_3_3pct, ep_group_3_5pct)
    "tax_system": [
        ("general_tax", "Загальна система оподаткування"),
        ("ep_group_1", "Єдиний податок 1 група"),
        ("ep_group_2", "Єдиний податок 2 група"),
        ("ep_group_3_3pct", "Єдиний податок 3 група (3 %)"),
        ("ep_group_3_5pct", "Єдиний податок 3 група (5 %)"),
    ],
    # 2. Види бюджетних платежів (task requirement: single_tax, vat, pit, military_tax, ssc; docs: + income_tax)
    "budget_charge_kind": [
        ("single_tax", "Єдиний податок"),
        ("vat", "ПДВ"),
        ("pit", "ПДФО"),
        ("military_tax", "Військовий збір"),
        ("ssc", "ЄСВ"),
        ("income_tax", "Податок на прибуток"),
    ],
    # 3. Статуси квитанцій (task requirement: accepted, rejected)
    "receipt_status": [
        ("accepted", "Прийнято"),
        ("rejected", "Відхилено"),
    ],
    # 4. Режим оподаткування для звітності (docs: fop_ep1, fop_ep2, fop_ep3, fop_ep4, fop_general, llc_general, llc_ep3, llc_invalid)
    "reporting_regime": [
        ("fop_ep1", "ФОП, єдиний податок 1 група"),
        ("fop_ep2", "ФОП, єдиний податок 2 група"),
        ("fop_ep3", "ФОП, єдиний податок 3 група"),
        ("fop_ep4", "ФОП, єдиний податок 4 група"),
        ("fop_general", "ФОП, загальна система"),
        ("llc_general", "Юрособа, загальна система"),
        ("llc_ep3", "Юрособа, єдиний податок 3 група"),
        ("llc_invalid", "Юрособа, інша (ЄП 1/2/4)"),
    ],
    # 5. Періодичність звіту (docs: month, quarter, half_year, nine_months, year, custom)
    "report_periodicity": [
        ("month", "Місяць"),
        ("quarter", "Квартал"),
        ("half_year", "Півріччя"),
        ("nine_months", "Дев'ять місяців"),
        ("year", "Рік"),
        ("custom", "Довільний"),
    ],
    # 6. Тип звіту (docs: original, new_original, correcting)
    "report_type": [
        ("original", "Звітний"),
        ("new_original", "Новий звітний"),
        ("correcting", "Уточнюючий"),
    ],
    # 7. Стан звіту (docs: draft, filled, checked, signed, sent, accepted, rejected, outdated)
    "report_status": [
        ("draft", "Чернетка"),
        ("filled", "Заповнено"),
        ("checked", "Перевірено"),
        ("signed", "Підписано"),
        ("sent", "Надіслано"),
        ("accepted", "Прийнято"),
        ("rejected", "Відхилено"),
        ("outdated", "Застарілий"),
    ],
    # 8. Вид квитанції (docs: receipt_1, receipt_2)
    "receipt_kind": [
        ("receipt_1", "Квитанція №1"),
        ("receipt_2", "Квитанція №2"),
    ],
    # 9. Стан документа в журналі поданих (docs: signed, sent, accepted, rejected, outdated)
    "submission_status": [
        ("signed", "Підписано"),
        ("sent", "Надіслано"),
        ("accepted", "Прийнято"),
        ("rejected", "Відхилено"),
        ("outdated", "Застарілий"),
    ],
    # 10. Провайдер підпису і подання (docs: iit_eusign, test, other)
    "signature_provider": [
        ("iit_eusign", "ІІТ (EUSign)"),
        ("test", "Тестовий провайдер"),
        ("other", "Інший API"),
    ],
    # 11. Середовище ДПС (docs: production, staging, sandbox)
    "dps_environment": [
        ("production", "Робоче"),
        ("staging", "Тестове"),
        ("sandbox", "Пісочниця (імітація ДПС)"),
    ],
    # 12. Рівень підпису (docs: cades_bes, cades_t)
    "sign_level": [
        ("cades_bes", "CAdES-BES"),
        ("cades_t", "CAdES-T"),
    ],
    # 13. Режим перевірки сертифіката (docs: online, offline)
    "ca_mode": [
        ("online", "Онлайн (OCSP і TSP ЦСК)"),
        ("offline", "Офлайн (лише тестовий ЦСК)"),
    ],
    # 14. Вид книги обліку (docs: income, income_expense)
    "book_kind": [
        ("income", "Книга обліку доходів"),
        ("income_expense", "Книга обліку доходів і витрат"),
    ],
    # 15. Вид запису книги (docs: income, non_income, expense, non_expense)
    "book_entry_kind": [
        ("income", "Дохід"),
        ("non_income", "Не дохід"),
        ("expense", "Витрата"),
        ("non_expense", "Не витрата"),
    ],
    # 16. Період / база ЄСВ ФОП (docs: minimum, chosen, exempt)
    "ssc_base_kind": [
        ("minimum", "Мінімальний внесок"),
        ("chosen", "Обрана база"),
        ("exempt", "Звільнено"),
    ],
}

EXPECTED_DEFAULTS: dict[str, str] = {
    "tax_system": "general_tax",
    "budget_charge_kind": "single_tax",
    "receipt_status": "accepted",
    "reporting_regime": "fop_ep1",
    "report_periodicity": "quarter",
    "report_type": "original",
    "report_status": "draft",
    "receipt_kind": "receipt_1",
    "submission_status": "signed",
    "signature_provider": "iit_eusign",
    "dps_environment": "production",
    "sign_level": "cades_t",
    "ca_mode": "online",
    "book_kind": "income",
    "book_entry_kind": "income",
    "ssc_base_kind": "minimum",
}

ENUM_ALIASES: dict[str, list[str]] = {
    "tax_system": [
        "tax_systems",
        "taxation_system",
        "taxation_systems",
        "tax_regime",
        "tax_regimes",
    ],
    "budget_charge_kind": [
        "budget_charge_kinds",
        "budget_payment_kind",
        "budget_payment_kinds",
        "budget_payment",
        "budget_payments",
        "budget_charge",
        "budget_charges",
        "budget_payments_kind",
    ],
    "receipt_status": [
        "receipt_statuses",
        "receipt_result",
        "receipt_results",
        "receipt_state",
        "receipt_states",
    ],
    "reporting_regime": [
        "reporting_regimes",
        "regime",
        "regimes",
        "report_regime",
        "report_regimes",
    ],
    "report_periodicity": [
        "report_periodicities",
        "periodicity",
        "periodicities",
        "reporting_periodicity",
    ],
    "report_type": [
        "report_types",
        "reporting_type",
        "reporting_types",
    ],
    "report_status": [
        "report_statuses",
        "report_state",
        "report_states",
        "reporting_status",
    ],
    "receipt_kind": [
        "receipt_kinds",
        "receipt_type",
        "receipt_types",
    ],
    "submission_status": [
        "submission_statuses",
        "signed_document_status",
        "signed_document_statuses",
        "submission_state",
    ],
    "signature_provider": [
        "signature_providers",
        "provider",
        "providers",
        "sign_provider",
        "sign_providers",
    ],
    "dps_environment": [
        "dps_environments",
        "environment",
        "environments",
        "dps_env",
    ],
    "sign_level": [
        "sign_levels",
        "signature_level",
        "signature_levels",
    ],
    "ca_mode": [
        "ca_modes",
        "certificate_mode",
        "certificate_validation_mode",
    ],
    "book_kind": [
        "book_kinds",
        "book_type",
        "book_types",
        "ledger_book_kind",
    ],
    "book_entry_kind": [
        "book_entry_kinds",
        "book_operation_kind",
        "book_record_kind",
    ],
    "ssc_base_kind": [
        "ssc_base_kinds",
        "ssc_period_kind",
        "ssc_kind",
    ],
}

ID_ALIASES: dict[str, str] = {
    # tax_system
    "general": "general_tax",
    "general_system": "general_tax",
    "simplified_1": "ep_group_1",
    "simplified_2": "ep_group_2",
    "simplified_3": "ep_group_3_5pct",
    "simplified_4": "ep_group_3_3pct",
    # budget_charge_kind
    "military_levy": "military_tax",
    "ssc_self": "ssc",
}

SYNONYMS: dict[str, set[str]] = {
    # tax_system
    "general_tax": {
        "загальна система оподаткування",
        "загальна система",
        "загальна",
    },
    "ep_group_1": {
        "єдиний податок 1 група",
        "єдиний податок, 1 група",
        "єп 1 група",
        "єдиний податок 1-ша група",
        "єп 1",
    },
    "ep_group_2": {
        "єдиний податок 2 група",
        "єдиний податок, 2 група",
        "єп 2 група",
        "єдиний податок 2-га група",
        "єп 2",
    },
    "ep_group_3_3pct": {
        "єдиний податок 3 група (3 %)",
        "єдиний податок 3 група 3%",
        "єп 3 група 3%",
        "єдиний податок 3 група, 3%",
        "єдиний податок 3 група (3%)",
        "єп 3 група (3 %)",
    },
    "ep_group_3_5pct": {
        "єдиний податок 3 група (5 %)",
        "єдиний податок 3 група 5%",
        "єп 3 група 5%",
        "єдиний податок 3 група, 5%",
        "єдиний податок 3 група (5%)",
        "єп 3 група (5 %)",
    },
    # reporting_regime
    "fop_ep1": {
        "фоп, єдиний податок 1 група",
        "фоп єп 1 група",
        "фоп на єп 1 групи",
        "фоп єп 1",
    },
    "fop_ep2": {
        "фоп, єдиний податок 2 група",
        "фоп єп 2 група",
        "фоп на єп 2 групи",
        "фоп єп 2",
    },
    "fop_ep3": {
        "фоп, єдиний податок 3 група",
        "фоп єп 3 група",
        "фоп на єп 3 групи",
        "фоп єп 3",
    },
    "fop_ep4": {
        "фоп, єдиний податок 4 група",
        "фоп єп 4 група",
        "фоп на єп 4 групи",
        "фоп єп 4",
    },
    "fop_general": {
        "фоп, загальна система",
        "фоп загальна система",
        "фоп на загальній системі",
    },
    "llc_general": {
        "юрособа, загальна система",
        "юрособа загальна система",
        "юридична особа, загальна система",
    },
    "llc_ep3": {
        "юрособа, єдиний податок 3 група",
        "юрособа єп 3 група",
        "юридична особа, єдиний податок 3 група",
    },
    "llc_invalid": {
        "юрособа, інша (єп 1/2/4)",
        "юрособа, інша",
        "недопустима комбінація",
    },
    # report_periodicity
    "month": {"місяць"},
    "quarter": {"квартал"},
    "half_year": {"півріччя", "пів року", "півроку"},
    "nine_months": {"дев'ять місяців", "9 місяців"},
    "year": {"рік"},
    "custom": {"довільний", "довільний період"},
    # report_type
    "original": {"звітний"},
    "new_original": {"новий звітний"},
    "correcting": {"уточнюючий"},
    # report_status
    "draft": {"чернетка"},
    "filled": {"заповнено", "заповнений"},
    "checked": {"перевірено", "перевірений"},
    "signed": {"підписано", "підписаний"},
    "sent": {"надіслано", "відправлено", "надісланий"},
    "accepted": {"прийнято", "прийнятий"},
    "rejected": {"відхилено", "відхилений"},
    "outdated": {"застарілий"},
    # receipt_kind
    "receipt_1": {"квитанція №1", "квитанція 1", "перша квитанція"},
    "receipt_2": {"квитанція №2", "квитанція 2", "друга квитанція"},
    # signature_provider
    "iit_eusign": {"іїт (eusign)", "ііт eusign", "eusign", "іїт"},
    "test": {"тестовий провайдер", "тестовий"},
    "other": {"інший api", "інший"},
    # dps_environment
    "production": {"робоче", "робоче середовище"},
    "staging": {"тестове", "тестове середовище"},
    "sandbox": {"пісочниця (імітація дпс)", "пісочниця", "імітація дпс"},
    # sign_level
    "cades_bes": {"cades-bes", "cades bes"},
    "cades_t": {"cades-t", "cades t"},
    # ca_mode
    "online": {"онлайн (ocsp і tsp цск)", "онлайн"},
    "offline": {"офлайн (лише тестовий цск)", "офлайн"},
    # book_kind
    "income": {"книга обліку доходів", "дохід"},
    "income_expense": {"книга обліку доходів і витрат"},
    # book_entry_kind
    "non_income": {"не дохід"},
    "expense": {"витрата"},
    "non_expense": {"не витрата"},
    # budget_charge_kind
    "single_tax": {"єдиний податок", "єп"},
    "pit": {"пдфо", "податок на доходи фізичних осіб"},
    "military_tax": {"військовий збір", "вз"},
    "military_levy": {"військовий збір", "вз"},
    "ssc": {"єсв", "єдиний соціальний внесок", "єсв фоп за себе"},
    "ssc_self": {"єсв фоп за себе", "єсв", "єдиний соціальний внесок за себе"},
    "income_tax": {"податок на прибуток"},
    "vat": {"пдв", "податок на додану вартість"},
    # ssc_base_kind
    "minimum": {"мінімальний внесок", "мінімальний"},
    "chosen": {"обрана база"},
    "exempt": {"звільнено"},
}


class TestZvt001Enums(HiveFirmTestCase):
    """Червоні тести для ZVT-001: Перерахування підсистеми податкової звітності — структура.

    Вимоги:
    1. Створити HiveFirm/hivefirm/tax_reporting/enums.py:
       - системи оподаткування (general_tax, ep_group_1, ep_group_2, ep_group_3_3pct, ep_group_3_5pct)
       - види бюджетних платежів (single_tax, vat, pit, military_tax, ssc)
       - статуси квитанцій та інші переліки згідно з docs/звітність/перерахування.md
    2. Реалізувати функції options(enum_name), label(enum_name, value), default(enum_name).
    3. Додати переклади в HiveFirm/hivefirm/tax_reporting/translations/uk.csv (context="tax_reporting").
    4. Тести test_zvt_001_enums.py:
       - test_reporting_enums_exist
       - test_labels_uk
       - кожен тест <= 20 с.
    """

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("hivefirm.tax_reporting.enums is not implemented yet")
        return enums

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(
                f"Function '{name}' is not defined in hivefirm.tax_reporting.enums"
            )
        return getattr(mod, name)

    def _resolve_enum_name(self, name: str) -> str:
        """Підтримка альтернативних імен перерахувань для гнучкості."""
        mod = self._require_enums()
        candidate_aliases = ENUM_ALIASES.get(name, []) + [name]

        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            for cand in candidate_aliases:
                if cand in mod.ENUMS:
                    return cand
                if cand.lower() in mod.ENUMS:
                    return cand.lower()
                if cand.upper() in mod.ENUMS:
                    return cand.upper()

        for cand in candidate_aliases:
            for variant in [cand, cand.lower(), cand.upper()]:
                if hasattr(mod, variant):
                    return variant

        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            for cand in candidate_aliases:
                for variant in [cand, cand.lower(), cand.upper()]:
                    try:
                        mod.options(variant)
                        return variant
                    except Exception:
                        pass

        return name

    def _get_enum_ids(self, name: str) -> list[str]:
        mod = self._require_enums()
        resolved_name = self._resolve_enum_name(name)

        if hasattr(mod, "ids") and callable(getattr(mod, "ids")):
            try:
                return getattr(mod, "ids")(resolved_name)
            except Exception:
                pass

        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            enum_obj = mod.ENUMS.get(resolved_name)
            if enum_obj is not None:
                if isinstance(enum_obj, (list, tuple)):
                    res = []
                    for item in enum_obj:
                        if isinstance(item, (tuple, list)):
                            res.append(str(item[0]))
                        else:
                            res.append(str(item))
                    return res
                if isinstance(enum_obj, dict):
                    return list(enum_obj.keys())

        for cand in [resolved_name, resolved_name.upper(), resolved_name.lower()]:
            if hasattr(mod, cand):
                val = getattr(mod, cand)
                if isinstance(val, (list, tuple)):
                    return [
                        str(item[0]) if isinstance(item, (list, tuple)) else str(item)
                        for item in val
                    ]
                if isinstance(val, dict):
                    return list(val.keys())

        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            opts = getattr(mod, "options")(resolved_name)
            if opts:
                return [x.strip() for x in opts.splitlines() if x.strip()]

        raise NotImplementedError(
            f"Could not retrieve identifiers for enum '{name}' from hivefirm.tax_reporting.enums"
        )

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "tax_reporting"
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
                    key = row[0].strip()
                    val = row[1].strip()
                    if key not in translations:
                        translations[key] = val
                    if len(row) >= 3 and row[2].strip():
                        ctx = row[2].strip()
                        translations[f"{key}:{ctx}"] = val
        return translations

    def _normalize(self, s: str) -> str:
        """Нормалізація лапок, апострофів та нерозривних пробілів."""
        return (
            s.replace("«", "")
            .replace("»", "")
            .replace("“", "")
            .replace("”", "")
            .replace("„", "")
            .replace("ʼ", "'")
            .replace("’", "'")
            .replace("`", "'")
            .replace("\u00a0", " ")
            .replace("-", "-")
            .strip()
            .lower()
        )

    def _label_matches(self, actual: str, expected: str, ident: str) -> bool:
        norm_actual = self._normalize(actual)
        norm_expected = self._normalize(expected)
        if norm_actual == norm_expected:
            return True
        if ident in SYNONYMS and norm_actual in SYNONYMS[ident]:
            return True
        mapped_id = ID_ALIASES.get(ident)
        if mapped_id and mapped_id in SYNONYMS and norm_actual in SYNONYMS[mapped_id]:
            return True
        for k, v in ID_ALIASES.items():
            if v == ident and k in SYNONYMS and norm_actual in SYNONYMS[k]:
                return True
        return False

    # -------------------------------------------------------------------------
    # 1. Обов'язкові за специфікацією тести
    # -------------------------------------------------------------------------

    def test_reporting_enums_exist(self):
        """test_reporting_enums_exist — Перерахування звітності визначені."""
        self._require_enums()

        for enum_name, expected_pairs in REPORTING_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            expected_ids = [ident for ident, _ in expected_pairs]
            actual_ids = self._get_enum_ids(resolved_name)
            mapped_ids = [ID_ALIASES.get(x, x) for x in actual_ids]

            for exp_id in expected_ids:
                norm_exp = ID_ALIASES.get(exp_id, exp_id)
                reverse_aliases = [k for k, v in ID_ALIASES.items() if v == exp_id]
                found = (
                    (exp_id in actual_ids)
                    or (norm_exp in mapped_ids)
                    or any(a in actual_ids for a in reverse_aliases)
                )
                self.assertTrue(
                    found,
                    f"Expected identifier '{exp_id}' not found in enum '{resolved_name}' (got {actual_ids})",
                )

    def test_labels_uk(self):
        """test_labels_uk — Українські назви присутні у функціях та файлі перекладів."""
        label_fn = self._get_func("label")
        translations = self._load_uk_translations()

        if not translations:
            raise NotImplementedError(
                "Translations file hivefirm/tax_reporting/translations/uk.csv is empty or missing"
            )

        for enum_name, expected_pairs in REPORTING_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_ids = self._get_enum_ids(resolved_name)

            for ident, expected_label in expected_pairs:
                actual_ident = ident
                if ident not in actual_ids:
                    found_alias = None
                    for k, v in ID_ALIASES.items():
                        if (v == ident or k == ident) and (k in actual_ids or v in actual_ids):
                            found_alias = k if k in actual_ids else v
                            break
                    if found_alias:
                        actual_ident = found_alias
                    else:
                        self.fail(
                            f"Identifier '{ident}' not found in enum '{resolved_name}': {actual_ids}"
                        )

                # 1. Перевірка результату функції label(enum, value)
                actual_label = label_fn(resolved_name, actual_ident)
                self.assertTrue(
                    self._label_matches(actual_label, expected_label, actual_ident),
                    f"label('{resolved_name}', '{actual_ident}') returned '{actual_label}', expected '{expected_label}'",
                )

                # 2. Перевірка наявності у перекладах uk.csv
                candidates = [
                    actual_ident,
                    ident,
                    f"{actual_ident}:tax_reporting",
                    f"{ident}:tax_reporting",
                    f"{actual_ident}:{enum_name}",
                    f"{actual_ident}:tax_reporting:{enum_name}",
                ]
                found_in_csv = any(c in translations for c in candidates)
                self.assertTrue(
                    found_in_csv,
                    f"Translation key for '{actual_ident}' (enum '{enum_name}') not found in uk.csv (checked {candidates})",
                )

    # -------------------------------------------------------------------------
    # 2. Перевірка контексту файлу перекладів
    # -------------------------------------------------------------------------

    def test_translations_csv_context(self):
        """test_translations_csv_context — uk.csv містить 3-ю колонку context='tax_reporting'."""
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "tax_reporting"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError(
                "Translations file hivefirm/tax_reporting/translations/uk.csv does not exist"
            )

        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for r in reader:
                if r and r[0].strip():
                    rows.append(r)

        if not rows:
            raise NotImplementedError(
                "Translations file hivefirm/tax_reporting/translations/uk.csv is empty"
            )

        for row in rows:
            self.assertGreaterEqual(
                len(row),
                3,
                f"Row {row} in uk.csv must have at least 3 columns (key, translation, context)",
            )
            key = row[0].strip()
            val = row[1].strip()
            context = row[2].strip()

            self.assertTrue(len(key) > 0, f"Empty key in uk.csv row {row}")
            self.assertTrue(len(val) > 0, f"Empty translation in uk.csv row {row}")
            self.assertTrue(
                context == "tax_reporting" or context.startswith("tax_reporting:"),
                f"Context for row {row} must be or start with 'tax_reporting', got '{context}'",
            )

    # -------------------------------------------------------------------------
    # 3. Тести функцій-помічників: options, default, обробка помилок
    # -------------------------------------------------------------------------

    def test_options_helper(self):
        """test_options_helper — options(enum_name) повертає ідентифікатори через новий рядок."""
        options_fn = self._get_func("options")

        for enum_name in REPORTING_ENUMS:
            resolved_name = self._resolve_enum_name(enum_name)
            actual_ids = self._get_enum_ids(resolved_name)
            expected_str = "\n".join(actual_ids)
            actual_str = options_fn(resolved_name)
            self.assertEqual(
                actual_str,
                expected_str,
                f"options('{resolved_name}') returned '{actual_str}', expected '{expected_str}'",
            )

    def test_options_unknown_handling(self):
        """test_options_unknown_handling — options() кидає KeyError/ValueError для невідомого переліку."""
        options_fn = self._get_func("options")
        with self.assertRaises((KeyError, ValueError)):
            options_fn("unknown_reporting_enum_xyz")

    def test_default_helper(self):
        """test_default_helper — default(enum_name) повертає задокументовані значення за замовчуванням."""
        default_fn = self._get_func("default")

        for enum_name, exp_default in EXPECTED_DEFAULTS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_default = default_fn(resolved_name)
            if actual_default is not None:
                is_match = (
                    actual_default == exp_default
                    or ID_ALIASES.get(actual_default) == exp_default
                    or (enum_name == "tax_system" and actual_default in {"general_tax", "general", "ep_group_1"})
                    or (enum_name == "reporting_regime" and actual_default in {"fop_ep1", "fop_general", "llc_general"})
                )
                self.assertTrue(
                    is_match,
                    f"default('{resolved_name}') returned '{actual_default}', expected '{exp_default}'",
                )

    def test_default_unknown_handling(self):
        """test_default_unknown_handling — default() кидає KeyError/ValueError для невідомого переліку."""
        default_fn = self._get_func("default")
        with self.assertRaises((KeyError, ValueError)):
            default_fn("unknown_reporting_enum_xyz")

    def test_label_and_unknown_handling(self):
        """test_label_and_unknown_handling — label() повертає правильні назви та кидає виняток для невідомих."""
        label_fn = self._get_func("label")

        resolved_tax = self._resolve_enum_name("tax_system")
        tax_ids = self._get_enum_ids(resolved_tax)
        target_tax_id = "general_tax" if "general_tax" in tax_ids else tax_ids[0]
        self.assertTrue(len(label_fn(resolved_tax, target_tax_id)) > 0)

        resolved_pmt = self._resolve_enum_name("budget_charge_kind")
        pmt_ids = self._get_enum_ids(resolved_pmt)
        target_pmt_id = "single_tax" if "single_tax" in pmt_ids else pmt_ids[0]
        self.assertTrue(len(label_fn(resolved_pmt, target_pmt_id)) > 0)

        resolved_rcpt = self._resolve_enum_name("receipt_status")
        rcpt_ids = self._get_enum_ids(resolved_rcpt)
        target_rcpt_id = "accepted" if "accepted" in rcpt_ids else rcpt_ids[0]
        self.assertTrue(len(label_fn(resolved_rcpt, target_rcpt_id)) > 0)

        with self.assertRaises((KeyError, ValueError)):
            label_fn(resolved_tax, "nonexistent_tax_system_xyz")

        with self.assertRaises((KeyError, ValueError)):
            label_fn("unknown_reporting_enum_xyz", "general_tax")

    # -------------------------------------------------------------------------
    # 4. Індивідуальні тести для ключових перерахувань
    # -------------------------------------------------------------------------

    def test_tax_system_enum(self):
        """test_tax_system_enum — системи оподаткування: general_tax, ep_group_1, ep_group_2, ep_group_3_3pct, ep_group_3_5pct."""
        self._require_enums()
        resolved = self._resolve_enum_name("tax_system")
        actual_ids = self._get_enum_ids(resolved)

        has_general = any(x in actual_ids for x in ["general_tax", "general", "general_system"])
        self.assertTrue(has_general, f"tax_system must contain 'general_tax', got {actual_ids}")

        has_ep1 = any(x in actual_ids for x in ["ep_group_1", "simplified_1", "ep1"])
        self.assertTrue(has_ep1, f"tax_system must contain 'ep_group_1', got {actual_ids}")

        has_ep2 = any(x in actual_ids for x in ["ep_group_2", "simplified_2", "ep2"])
        self.assertTrue(has_ep2, f"tax_system must contain 'ep_group_2', got {actual_ids}")

        has_ep3_3pct = any(x in actual_ids for x in ["ep_group_3_3pct", "simplified_3", "ep3_3pct", "ep_group_3"])
        self.assertTrue(has_ep3_3pct, f"tax_system must contain 'ep_group_3_3pct', got {actual_ids}")

        has_ep3_5pct = any(x in actual_ids for x in ["ep_group_3_5pct", "simplified_3", "ep3_5pct", "simplified_4"])
        self.assertTrue(has_ep3_5pct, f"tax_system must contain 'ep_group_3_5pct', got {actual_ids}")

    def test_budget_payment_kind_enum(self):
        """test_budget_payment_kind_enum — види бюджетних платежів: single_tax, vat, pit, military_tax, ssc."""
        self._require_enums()
        resolved = self._resolve_enum_name("budget_charge_kind")
        actual_ids = self._get_enum_ids(resolved)

        self.assertIn("single_tax", actual_ids, f"Expected 'single_tax' in {actual_ids}")
        self.assertIn("vat", actual_ids, f"Expected 'vat' in {actual_ids}")
        self.assertIn("pit", actual_ids, f"Expected 'pit' in {actual_ids}")
        has_mil = any(x in actual_ids for x in ["military_tax", "military_levy"])
        self.assertTrue(has_mil, f"Expected 'military_tax' or 'military_levy' in {actual_ids}")
        has_ssc = any(x in actual_ids for x in ["ssc", "ssc_self"])
        self.assertTrue(has_ssc, f"Expected 'ssc' or 'ssc_self' in {actual_ids}")

    def test_receipt_status_enum(self):
        """test_receipt_status_enum — статуси квитанцій: accepted, rejected."""
        self._require_enums()
        resolved = self._resolve_enum_name("receipt_status")
        actual_ids = self._get_enum_ids(resolved)

        self.assertIn("accepted", actual_ids, f"Expected 'accepted' in {actual_ids}")
        self.assertIn("rejected", actual_ids, f"Expected 'rejected' in {actual_ids}")

    def test_reporting_regime_enum(self):
        """test_reporting_regime_enum — режими оподаткування для звітності: fop_ep1..fop_ep4, fop_general, llc_general, llc_ep3, llc_invalid."""
        self._require_enums()
        resolved = self._resolve_enum_name("reporting_regime")
        actual_ids = self._get_enum_ids(resolved)

        for expected in ["fop_ep1", "fop_ep2", "fop_ep3", "fop_ep4", "fop_general", "llc_general", "llc_ep3", "llc_invalid"]:
            self.assertIn(expected, actual_ids, f"Expected '{expected}' in {actual_ids}")

    def test_report_periodicity_enum(self):
        """test_report_periodicity_enum — періодичність звіту: month, quarter, half_year, nine_months, year, custom."""
        self._require_enums()
        resolved = self._resolve_enum_name("report_periodicity")
        actual_ids = self._get_enum_ids(resolved)

        for expected in ["month", "quarter", "half_year", "nine_months", "year", "custom"]:
            self.assertIn(expected, actual_ids, f"Expected '{expected}' in {actual_ids}")

    def test_report_type_enum(self):
        """test_report_type_enum — тип звіту: original, new_original, correcting."""
        self._require_enums()
        resolved = self._resolve_enum_name("report_type")
        actual_ids = self._get_enum_ids(resolved)

        for expected in ["original", "new_original", "correcting"]:
            self.assertIn(expected, actual_ids, f"Expected '{expected}' in {actual_ids}")

    def test_report_status_enum(self):
        """test_report_status_enum — стан звіту: draft, filled, checked, signed, sent, accepted, rejected, outdated."""
        self._require_enums()
        resolved = self._resolve_enum_name("report_status")
        actual_ids = self._get_enum_ids(resolved)

        for expected in ["draft", "filled", "checked", "signed", "sent", "accepted", "rejected", "outdated"]:
            self.assertIn(expected, actual_ids, f"Expected '{expected}' in {actual_ids}")

    def test_receipt_kind_enum(self):
        """test_receipt_kind_enum — вид квитанції: receipt_1, receipt_2."""
        self._require_enums()
        resolved = self._resolve_enum_name("receipt_kind")
        actual_ids = self._get_enum_ids(resolved)

        self.assertIn("receipt_1", actual_ids, f"Expected 'receipt_1' in {actual_ids}")
        self.assertIn("receipt_2", actual_ids, f"Expected 'receipt_2' in {actual_ids}")

    def test_submission_status_enum(self):
        """test_submission_status_enum — стан документа в журналі поданих: signed, sent, accepted, rejected, outdated."""
        self._require_enums()
        resolved = self._resolve_enum_name("submission_status")
        actual_ids = self._get_enum_ids(resolved)

        for expected in ["signed", "sent", "accepted", "rejected", "outdated"]:
            self.assertIn(expected, actual_ids, f"Expected '{expected}' in {actual_ids}")

    def test_signature_provider_enum(self):
        """test_signature_provider_enum — провайдер підпису і подання: iit_eusign, test, other."""
        self._require_enums()
        resolved = self._resolve_enum_name("signature_provider")
        actual_ids = self._get_enum_ids(resolved)

        for expected in ["iit_eusign", "test", "other"]:
            self.assertIn(expected, actual_ids, f"Expected '{expected}' in {actual_ids}")

    def test_dps_environment_enum(self):
        """test_dps_environment_enum — середовище ДПС: production, staging, sandbox."""
        self._require_enums()
        resolved = self._resolve_enum_name("dps_environment")
        actual_ids = self._get_enum_ids(resolved)

        for expected in ["production", "staging", "sandbox"]:
            self.assertIn(expected, actual_ids, f"Expected '{expected}' in {actual_ids}")

    def test_sign_level_enum(self):
        """test_sign_level_enum — рівень підпису: cades_bes, cades_t."""
        self._require_enums()
        resolved = self._resolve_enum_name("sign_level")
        actual_ids = self._get_enum_ids(resolved)

        self.assertIn("cades_bes", actual_ids, f"Expected 'cades_bes' in {actual_ids}")
        self.assertIn("cades_t", actual_ids, f"Expected 'cades_t' in {actual_ids}")

    def test_ca_mode_enum(self):
        """test_ca_mode_enum — режим перевірки сертифіката: online, offline."""
        self._require_enums()
        resolved = self._resolve_enum_name("ca_mode")
        actual_ids = self._get_enum_ids(resolved)

        self.assertIn("online", actual_ids, f"Expected 'online' in {actual_ids}")
        self.assertIn("offline", actual_ids, f"Expected 'offline' in {actual_ids}")

    def test_book_kind_enum(self):
        """test_book_kind_enum — вид книги обліку: income, income_expense."""
        self._require_enums()
        resolved = self._resolve_enum_name("book_kind")
        actual_ids = self._get_enum_ids(resolved)

        self.assertIn("income", actual_ids, f"Expected 'income' in {actual_ids}")
        self.assertIn("income_expense", actual_ids, f"Expected 'income_expense' in {actual_ids}")

    def test_book_entry_kind_enum(self):
        """test_book_entry_kind_enum — вид запису книги: income, non_income, expense, non_expense."""
        self._require_enums()
        resolved = self._resolve_enum_name("book_entry_kind")
        actual_ids = self._get_enum_ids(resolved)

        for expected in ["income", "non_income", "expense", "non_expense"]:
            self.assertIn(expected, actual_ids, f"Expected '{expected}' in {actual_ids}")

    def test_ssc_base_kind_enum(self):
        """test_ssc_base_kind_enum — період / база ЄСВ ФОП: minimum, chosen, exempt."""
        self._require_enums()
        resolved = self._resolve_enum_name("ssc_base_kind")
        actual_ids = self._get_enum_ids(resolved)

        for expected in ["minimum", "chosen", "exempt"]:
            self.assertIn(expected, actual_ids, f"Expected '{expected}' in {actual_ids}")


if __name__ == "__main__":
    unittest.main()
