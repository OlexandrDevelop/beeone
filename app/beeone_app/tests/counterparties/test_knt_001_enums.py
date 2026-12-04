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
    from beeone_app.counterparties import enums
except (ImportError, ModuleNotFoundError):
    enums = None


ENUM_TITLES = {
    "counterparty_kind": "Вид контрагента",
    "contract_kind": "Вид договору",
    "settlement_mode": "Ведення взаєморозрахунків",
    "contact_role": "Роль контактної особи",
    "segment_kind": "Вид сегмента",
    "segment_combine_mode": "Поєднання умов сегмента",
    "segment_comparison": "Порівняння умови сегмента",
    "contact_info_owner_type": "Тип власника контактної інформації",
    "contact_info_type": "Тип контактної інформації",
    "contact_info_kind": "Вид контактної інформації",
    "dossier_section": "Розділ досьє",
    "dossier_currency_mode": "Валюта показників досьє",
}


class TestKnt001Enums(HiveFirmTestCase):
    """Червоні тести для KNT-001: Перерахування підсистеми «контрагенти»: 12 переліків з ідентифікаторами і перекладом."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("beeone_app.counterparties.enums is not implemented yet")
        return enums

    def _get_enums_dict(self) -> dict:
        mod = self._require_enums()
        if not hasattr(mod, "ENUMS"):
            raise NotImplementedError("ENUMS dictionary is not defined in beeone_app.counterparties.enums")
        return getattr(mod, "ENUMS")

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(f"Function '{name}' is not defined in beeone_app.counterparties.enums")
        return getattr(mod, name)

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "counterparties"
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

    def _check_uk_translations(self, enum_name: str, expected_pairs: list[tuple[str, str]]):
        translations = self._load_uk_translations()
        if not translations:
            raise NotImplementedError(
                "Translations file beeone_app/counterparties/translations/uk.csv is empty or missing"
            )
        # Перевірка назви самого переліку
        if enum_name in ENUM_TITLES:
            expected_title = ENUM_TITLES[enum_name]
            self.assertIn(
                enum_name,
                translations,
                f"Enum name '{enum_name}' translation not found in uk.csv",
            )
            norm_actual = translations[enum_name].replace("«", "").replace("»", "").strip()
            norm_expected = expected_title.replace("«", "").replace("»", "").strip()
            self.assertEqual(
                norm_actual,
                norm_expected,
                f"Translation for enum name '{enum_name}' in uk.csv is '{translations[enum_name]}', expected '{expected_title}'",
            )
        # Перевірка кожного значення переліку
        for ident, label in expected_pairs:
            self.assertIn(
                ident,
                translations,
                f"Translation key '{ident}' not found in beeone_app/counterparties/translations/uk.csv",
            )
            norm_actual = translations[ident].replace("«", "").replace("»", "").strip()
            norm_expected = label.replace("«", "").replace("»", "").strip()
            self.assertEqual(
                norm_actual,
                norm_expected,
                f"Translation for '{ident}' in uk.csv is '{translations[ident]}', expected '{label}'",
            )

    def test_counterparty_kind(self):
        """test_counterparty_kind — ідентифікатори legal_entity, individual, sole_proprietor; підписи «Юридична особа», «Фізична особа», «Фізична особа — підприємець»; default = legal_entity."""
        enums_dict = self._get_enums_dict()
        self.assertIn("counterparty_kind", enums_dict, "counterparty_kind must be in ENUMS")

        expected_pairs = [
            ("legal_entity", "Юридична особа"),
            ("individual", "Фізична особа"),
            ("sole_proprietor", "Фізична особа — підприємець"),
        ]
        self.assertEqual(enums_dict["counterparty_kind"], expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(ids_fn("counterparty_kind"), ["legal_entity", "individual", "sole_proprietor"])

        label_fn = self._get_func("label")
        self.assertEqual(label_fn("counterparty_kind", "legal_entity"), "Юридична особа")
        self.assertEqual(label_fn("counterparty_kind", "individual"), "Фізична особа")
        self.assertEqual(label_fn("counterparty_kind", "sole_proprietor"), "Фізична особа — підприємець")

        default_fn = self._get_func("default")
        self.assertEqual(default_fn("counterparty_kind"), "legal_entity")

        self._check_uk_translations("counterparty_kind", expected_pairs)

    def test_contract_kind(self):
        """test_contract_kind — 5 значень with_customer, with_supplier, with_commission_agent, with_consignor, other; підписи «З покупцем», «З постачальником», «З комісіонером», «З комітентом», «Інше»."""
        enums_dict = self._get_enums_dict()
        self.assertIn("contract_kind", enums_dict, "contract_kind must be in ENUMS")

        expected_pairs = [
            ("with_customer", "З покупцем"),
            ("with_supplier", "З постачальником"),
            ("with_commission_agent", "З комісіонером"),
            ("with_consignor", "З комітентом"),
            ("other", "Інше"),
        ]
        self.assertEqual(enums_dict["contract_kind"], expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(
            ids_fn("contract_kind"),
            ["with_customer", "with_supplier", "with_commission_agent", "with_consignor", "other"],
        )

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(label_fn("contract_kind", ident), expected_label)

        default_fn = self._get_func("default")
        self.assertIsNone(default_fn("contract_kind"))

        self._check_uk_translations("contract_kind", expected_pairs)

    def test_settlement_mode(self):
        """test_settlement_mode — by_contract «За договором», by_documents «За розрахунковими документами»; default = by_contract."""
        enums_dict = self._get_enums_dict()
        self.assertIn("settlement_mode", enums_dict, "settlement_mode must be in ENUMS")

        expected_pairs = [
            ("by_contract", "За договором"),
            ("by_documents", "За розрахунковими документами"),
        ]
        self.assertEqual(enums_dict["settlement_mode"], expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(ids_fn("settlement_mode"), ["by_contract", "by_documents"])

        label_fn = self._get_func("label")
        self.assertEqual(label_fn("settlement_mode", "by_contract"), "За договором")
        self.assertEqual(label_fn("settlement_mode", "by_documents"), "За розрахунковими документами")

        default_fn = self._get_func("default")
        self.assertEqual(default_fn("settlement_mode"), "by_contract")

        self._check_uk_translations("settlement_mode", expected_pairs)

    def test_contact_role(self):
        """test_contact_role — 6 значень: director «Керівник», chief_accountant «Головний бухгалтер», purchasing_manager «Менеджер із закупівель», sales_manager «Менеджер з продажу», logistician «Логіст / склад», other «Інше»."""
        enums_dict = self._get_enums_dict()
        self.assertIn("contact_role", enums_dict, "contact_role must be in ENUMS")

        expected_pairs = [
            ("director", "Керівник"),
            ("chief_accountant", "Головний бухгалтер"),
            ("purchasing_manager", "Менеджер із закупівель"),
            ("sales_manager", "Менеджер з продажу"),
            ("logistician", "Логіст / склад"),
            ("other", "Інше"),
        ]
        self.assertEqual(enums_dict["contact_role"], expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(
            ids_fn("contact_role"),
            ["director", "chief_accountant", "purchasing_manager", "sales_manager", "logistician", "other"],
        )

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(label_fn("contact_role", ident), expected_label)

        default_fn = self._get_func("default")
        self.assertIsNone(default_fn("contact_role"))

        self._check_uk_translations("contact_role", expected_pairs)

    def test_segment_kind_and_combine_mode(self):
        """test_segment_kind_and_combine_mode — dynamic «Динамічний» (за замовчуванням), static «Статичний»; all «І» (за замовчуванням), any «АБО»."""
        enums_dict = self._get_enums_dict()
        self.assertIn("segment_kind", enums_dict, "segment_kind must be in ENUMS")
        self.assertIn("segment_combine_mode", enums_dict, "segment_combine_mode must be in ENUMS")

        kind_pairs = [
            ("dynamic", "Динамічний"),
            ("static", "Статичний"),
        ]
        self.assertEqual(enums_dict["segment_kind"], kind_pairs)

        combine_pairs = [
            ("all", "І"),
            ("any", "АБО"),
        ]
        self.assertEqual(enums_dict["segment_combine_mode"], combine_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(ids_fn("segment_kind"), ["dynamic", "static"])
        self.assertEqual(ids_fn("segment_combine_mode"), ["all", "any"])

        label_fn = self._get_func("label")
        self.assertEqual(label_fn("segment_kind", "dynamic"), "Динамічний")
        self.assertEqual(label_fn("segment_kind", "static"), "Статичний")
        self.assertEqual(label_fn("segment_combine_mode", "all"), "І")
        self.assertEqual(label_fn("segment_combine_mode", "any"), "АБО")

        default_fn = self._get_func("default")
        self.assertEqual(default_fn("segment_kind"), "dynamic")
        self.assertEqual(default_fn("segment_combine_mode"), "all")

        self._check_uk_translations("segment_kind", kind_pairs)
        self._check_uk_translations("segment_combine_mode", combine_pairs)

    def test_segment_comparison(self):
        """test_segment_comparison — 9 значень у порядку: eq, ne, in, not_in, in_group, not_in_group, contains, filled, not_filled; підписи «Дорівнює», «Не дорівнює», «В списку», «Не в списку», «В групі», «Не в групі», «Містить», «Заповнено», «Не заповнено»."""
        enums_dict = self._get_enums_dict()
        self.assertIn("segment_comparison", enums_dict, "segment_comparison must be in ENUMS")

        expected_pairs = [
            ("eq", "Дорівнює"),
            ("ne", "Не дорівнює"),
            ("in", "В списку"),
            ("not_in", "Не в списку"),
            ("in_group", "В групі"),
            ("not_in_group", "Не в групі"),
            ("contains", "Містить"),
            ("filled", "Заповнено"),
            ("not_filled", "Не заповнено"),
        ]
        self.assertEqual(enums_dict["segment_comparison"], expected_pairs)

        ids_fn = self._get_func("ids")
        expected_ids = ["eq", "ne", "in", "not_in", "in_group", "not_in_group", "contains", "filled", "not_filled"]
        self.assertEqual(ids_fn("segment_comparison"), expected_ids)

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(label_fn("segment_comparison", ident), expected_label)

        default_fn = self._get_func("default")
        self.assertIsNone(default_fn("segment_comparison"))

        self._check_uk_translations("segment_comparison", expected_pairs)

    def test_contact_info_owner_type(self):
        """test_contact_info_owner_type — 6 значень: counterparty, contact_person, organization, business_unit, individual, lead; підпис business_unit — «Структурна одиниця»."""
        enums_dict = self._get_enums_dict()
        self.assertIn("contact_info_owner_type", enums_dict, "contact_info_owner_type must be in ENUMS")

        expected_pairs = [
            ("counterparty", "Контрагент"),
            ("contact_person", "Контактна особа"),
            ("organization", "Організація"),
            ("business_unit", "Структурна одиниця"),
            ("individual", "Фізична особа"),
            ("lead", "Лід"),
        ]
        self.assertEqual(enums_dict["contact_info_owner_type"], expected_pairs)

        ids_fn = self._get_func("ids")
        expected_ids = ["counterparty", "contact_person", "organization", "business_unit", "individual", "lead"]
        self.assertEqual(ids_fn("contact_info_owner_type"), expected_ids)

        label_fn = self._get_func("label")
        self.assertEqual(label_fn("contact_info_owner_type", "business_unit"), "Структурна одиниця")
        for ident, expected_label in expected_pairs:
            self.assertEqual(label_fn("contact_info_owner_type", ident), expected_label)

        default_fn = self._get_func("default")
        self.assertIsNone(default_fn("contact_info_owner_type"))

        self._check_uk_translations("contact_info_owner_type", expected_pairs)

    def test_contact_info_type(self):
        """test_contact_info_type — address, phone, email, web, other; підписи «Адреса», «Телефон», «Електронна пошта», «Веб-сторінка», «Інше»."""
        enums_dict = self._get_enums_dict()
        self.assertIn("contact_info_type", enums_dict, "contact_info_type must be in ENUMS")

        expected_pairs = [
            ("address", "Адреса"),
            ("phone", "Телефон"),
            ("email", "Електронна пошта"),
            ("web", "Веб-сторінка"),
            ("other", "Інше"),
        ]
        self.assertEqual(enums_dict["contact_info_type"], expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(ids_fn("contact_info_type"), ["address", "phone", "email", "web", "other"])

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(label_fn("contact_info_type", ident), expected_label)

        default_fn = self._get_func("default")
        self.assertIsNone(default_fn("contact_info_type"))

        self._check_uk_translations("contact_info_type", expected_pairs)

    def test_contact_info_kind_values(self):
        """test_contact_info_kind_values — 10 значень, серед них legal_address «Юридична адреса», delivery_address «Адреса доставки», fax «Факс»."""
        enums_dict = self._get_enums_dict()
        self.assertIn("contact_info_kind", enums_dict, "contact_info_kind must be in ENUMS")

        expected_pairs = [
            ("legal_address", "Юридична адреса"),
            ("actual_address", "Фактична адреса"),
            ("postal_address", "Поштова адреса"),
            ("delivery_address", "Адреса доставки"),
            ("work_phone", "Телефон робочий"),
            ("mobile_phone", "Телефон мобільний"),
            ("fax", "Факс"),
            ("email", "Електронна пошта"),
            ("website", "Веб-сторінка"),
            ("other", "Інше"),
        ]
        self.assertEqual(enums_dict["contact_info_kind"], expected_pairs)

        ids_fn = self._get_func("ids")
        expected_ids = [
            "legal_address",
            "actual_address",
            "postal_address",
            "delivery_address",
            "work_phone",
            "mobile_phone",
            "fax",
            "email",
            "website",
            "other",
        ]
        self.assertEqual(ids_fn("contact_info_kind"), expected_ids)

        label_fn = self._get_func("label")
        self.assertEqual(label_fn("contact_info_kind", "legal_address"), "Юридична адреса")
        self.assertEqual(label_fn("contact_info_kind", "delivery_address"), "Адреса доставки")
        self.assertEqual(label_fn("contact_info_kind", "fax"), "Факс")
        for ident, expected_label in expected_pairs:
            self.assertEqual(label_fn("contact_info_kind", ident), expected_label)

        default_fn = self._get_func("default")
        self.assertIsNone(default_fn("contact_info_kind"))

        self._check_uk_translations("contact_info_kind", expected_pairs)

    def test_contact_info_kind_type_mapping(self):
        """test_contact_info_kind_type_mapping — CONTACT_INFO_KIND_TYPE["fax"] == "phone", ["delivery_address"] == "address", ["website"] == "web", ["email"] == "email"; ключі збігаються з ids("contact_info_kind")."""
        mod = self._require_enums()
        if not hasattr(mod, "CONTACT_INFO_KIND_TYPE"):
            raise NotImplementedError("CONTACT_INFO_KIND_TYPE is not defined in beeone_app.counterparties.enums")

        mapping = getattr(mod, "CONTACT_INFO_KIND_TYPE")
        self.assertIsInstance(mapping, dict, "CONTACT_INFO_KIND_TYPE must be a dictionary")

        ids_fn = self._get_func("ids")
        kind_ids = ids_fn("contact_info_kind")
        self.assertEqual(
            list(mapping.keys()),
            kind_ids,
            "Keys of CONTACT_INFO_KIND_TYPE must match ids('contact_info_kind') in order",
        )

        # Перевірка конкретних значень з опису задачі
        self.assertEqual(mapping["fax"], "phone")
        self.assertEqual(mapping["delivery_address"], "address")
        self.assertEqual(mapping["website"], "web")
        self.assertEqual(mapping["email"], "email")

        # Перевірка решти відповідностей
        self.assertEqual(mapping["legal_address"], "address")
        self.assertEqual(mapping["actual_address"], "address")
        self.assertEqual(mapping["postal_address"], "address")
        self.assertEqual(mapping["work_phone"], "phone")
        self.assertEqual(mapping["mobile_phone"], "phone")
        self.assertEqual(mapping["other"], "other")

        # Усі значення відображення мають бути дійсними contact_info_type
        type_ids = ids_fn("contact_info_type")
        for kind, target_type in mapping.items():
            self.assertIn(
                target_type,
                type_ids,
                f"Type '{target_type}' mapped from kind '{kind}' is not in ids('contact_info_type')",
            )

    def test_dossier_section(self):
        """test_dossier_section — 10 значень у порядку розділів досьє: general, settlements, sales, purchases, open_orders, payments, crm, contracts, contacts, segments."""
        enums_dict = self._get_enums_dict()
        self.assertIn("dossier_section", enums_dict, "dossier_section must be in ENUMS")

        expected_pairs = [
            ("general", "Загальні відомості"),
            ("settlements", "Взаєморозрахунки"),
            ("sales", "Продажі"),
            ("purchases", "Закупівлі"),
            ("open_orders", "Незавершені замовлення"),
            ("payments", "Оплати"),
            ("crm", "Взаємодія"),
            ("contracts", "Договори"),
            ("contacts", "Контактні особи"),
            ("segments", "Сегменти"),
        ]
        self.assertEqual(enums_dict["dossier_section"], expected_pairs)

        ids_fn = self._get_func("ids")
        expected_ids = [
            "general",
            "settlements",
            "sales",
            "purchases",
            "open_orders",
            "payments",
            "crm",
            "contracts",
            "contacts",
            "segments",
        ]
        self.assertEqual(ids_fn("dossier_section"), expected_ids)

        label_fn = self._get_func("label")
        for ident, expected_label in expected_pairs:
            self.assertEqual(label_fn("dossier_section", ident), expected_label)

        default_fn = self._get_func("default")
        self.assertIsNone(default_fn("dossier_section"))

        self._check_uk_translations("dossier_section", expected_pairs)

    def test_dossier_currency_mode(self):
        """test_dossier_currency_mode — accounting «Валюта обліку» (за замовчуванням), contract «Валюта договору»."""
        enums_dict = self._get_enums_dict()
        self.assertIn("dossier_currency_mode", enums_dict, "dossier_currency_mode must be in ENUMS")

        expected_pairs = [
            ("accounting", "Валюта обліку"),
            ("contract", "Валюта договору"),
        ]
        self.assertEqual(enums_dict["dossier_currency_mode"], expected_pairs)

        ids_fn = self._get_func("ids")
        self.assertEqual(ids_fn("dossier_currency_mode"), ["accounting", "contract"])

        label_fn = self._get_func("label")
        self.assertEqual(label_fn("dossier_currency_mode", "accounting"), "Валюта обліку")
        self.assertEqual(label_fn("dossier_currency_mode", "contract"), "Валюта договору")

        default_fn = self._get_func("default")
        self.assertEqual(default_fn("dossier_currency_mode"), "accounting")

        self._check_uk_translations("dossier_currency_mode", expected_pairs)

    def test_options_string_for_select(self):
        """test_options_string_for_select — options("settlement_mode") == "by_contract\\nby_documents"."""
        options_fn = self._get_func("options")
        ids_fn = self._get_func("ids")
        enums_dict = self._get_enums_dict()

        self.assertEqual(options_fn("settlement_mode"), "by_contract\nby_documents")
        self.assertEqual(options_fn("counterparty_kind"), "legal_entity\nindividual\nsole_proprietor")
        self.assertEqual(options_fn("segment_kind"), "dynamic\nstatic")
        self.assertEqual(options_fn("segment_combine_mode"), "all\nany")
        self.assertEqual(options_fn("dossier_currency_mode"), "accounting\ncontract")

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
        """test_label_unknown_id_raises — label("contract_kind", "x") кидає KeyError."""
        label_fn = self._get_func("label")

        with self.assertRaises(KeyError):
            label_fn("contract_kind", "x")

        with self.assertRaises(KeyError):
            label_fn("counterparty_kind", "unknown_kind_id")

        with self.assertRaises(KeyError):
            label_fn("unknown_enumeration", "some_id")
