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
    from beeone_app.vat import enums
except (ImportError, ModuleNotFoundError):
    enums = None


VAT_ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Вид податкової накладної (docs: ordinary, summary)
    "tax_invoice_kind": [
        ("ordinary", "Звичайна"),
        ("summary", "Зведена"),
    ],
    # 2. Вид операції податкової накладної (docs: shipment, prepayment, summary_month)
    "tax_invoice_operation": [
        ("shipment", "За відвантаженням"),
        ("prepayment", "За оплатою (аванс)"),
        ("summary_month", "Зведена за місяць"),
    ],
    # 3. Перша подія (docs: goods_shipment, service_document, payment, return)
    "first_event_kind": [
        ("goods_shipment", "Відвантаження товарів"),
        ("service_document", "Оформлення документа про послуги"),
        ("payment", "Оплата"),
        ("return", "Повернення"),
    ],
    # 4. Напрям (docs: issued, received)
    "vat_direction": [
        ("issued", "Видані (зобов'язання)"),
        ("received", "Отримані (кредит)"),
    ],
    # 5. Тип причини невидачі податкової накладної (docs: none, buyer_not_payer, below_threshold, retail_fiscal, other)
    "no_invoice_reason": [
        ("none", "Немає (ПН складається)"),
        ("buyer_not_payer", "Покупець — неплатник ПДВ / фізична особа"),
        ("below_threshold", "Покупець не вимагає ПН (розрахунок до 200 грн)"),
        ("retail_fiscal", "Роздрібний продаж через РРО/ПРРО"),
        ("other", "Інше"),
    ],
    # 6. Статус реєстрації в ЄРПН (docs: not_registered, signed, sent, registered, rejected, suspended; prompt: prepared, sent, registered, rejected)
    "erpn_status": [
        ("not_registered", "Не зареєстровано"),
        ("signed", "Підписано"),
        ("sent", "Надіслано"),
        ("registered", "Зареєстровано"),
        ("rejected", "Відхилено"),
        ("suspended", "Реєстрацію зупинено"),
    ],
    # 7. Причина коригування (docs: return, price_change, qty_change, cancellation, rate_correction, other)
    "adjustment_reason": [
        ("return", "Повернення товарів / послуг"),
        ("price_change", "Зміна ціни"),
        ("qty_change", "Зміна кількості"),
        ("cancellation", "Скасування операції"),
        ("rate_correction", "Зміна ставки / помилка"),
        ("other", "Інше"),
    ],
    # 8. Тип кредиту (docs: full, none, pro_rata)
    "credit_kind": [
        ("full", "Повний кредит"),
        ("none", "Без права на кредит"),
        ("pro_rata", "Пропорційно (змішане використання)"),
    ],
    # 9. Типи операцій ПДВ (prompt: taxable_20, taxable_7, taxable_14, export_0, exempt, non_taxable)
    "vat_operation_type": [
        ("taxable_20", "Оподатковується за ставкою 20 %"),
        ("taxable_7", "Оподатковується за ставкою 7 %"),
        ("taxable_14", "Оподатковується за ставкою 14 %"),
        ("export_0", "Нульова ставка: експорт"),
        ("exempt", "Звільнені від оподаткування"),
        ("non_taxable", "Не є об'єктом оподаткування"),
    ],
}

EXPECTED_DEFAULTS: dict[str, str] = {
    "tax_invoice_kind": "ordinary",
    "tax_invoice_operation": "shipment",
    "vat_direction": "issued",
    "no_invoice_reason": "none",
    "erpn_status": "not_registered",
    "credit_kind": "full",
}

ID_ALIASES: dict[str, str] = {
    "prepared": "not_registered",
    "draft": "not_registered",
    "quantity_change": "qty_change",
    "rate_change": "rate_correction",
    "goods_return": "return",
    # Aliases between vat_operation_class and vat_operation_type
    "taxable_main": "taxable_20",
    "taxable_other": "taxable_7",
    "zero_export": "export_0",
    "not_object": "non_taxable",
}

SYNONYMS: dict[str, set[str]] = {
    # tax_invoice_kind
    "ordinary": {"звичайна", "стандартна"},
    "summary": {"зведена", "сводная"},
    "typical_calc": {"типовий розрахунок"},
    # tax_invoice_operation
    "shipment": {"за відвантаженням", "по відвантаженню", "відвантаження", "відвантаження товарів"},
    "prepayment": {"за оплатою (аванс)", "за оплатою", "по оплаті", "аванс", "оплата"},
    "summary_month": {"зведена за місяць", "зведена", "сводная"},
    # first_event_kind
    "goods_shipment": {"відвантаження товарів", "відвантаження", "поставка товарів"},
    "service_document": {
        "оформлення документа про послуги",
        "оформлення документа по послугам",
        "документ про послуги",
        "послуги",
        "акт виконаних робіт",
        "акт послуг",
    },
    "payment": {"оплата", "надходження коштів"},
    "return": {
        "повернення",
        "повернення товарів",
        "повернення товарів / послуг",
        "повернення товарів або послуг",
        "повернення товарів/послуг",
    },
    # vat_direction
    "issued": {"видані (зобов'язання)", "видані зобов'язання", "видані", "податкові зобов'язання", "зобов'язання"},
    "received": {"отримані (кредит)", "отримані кредит", "отримані", "податковий кредит", "кредит"},
    # no_invoice_reason
    "none": {"немає (пн складається)", "немає", "пн складається", "нема"},
    "buyer_not_payer": {
        "покупець — неплатник пдв / фізична особа",
        "покупець - неплатник пдв / фізична особа",
        "покупець неплатник пдв / фізична особа",
        "покупець неплатник пдв",
        "покупець неплатник",
        "неплатник пдв",
        "неплатник",
    },
    "below_threshold": {
        "покупець не вимагає пн (розрахунок до 200 грн)",
        "покупець не вимагає пн",
        "розрахунок до 200 грн",
        "до 200 грн",
    },
    "retail_fiscal": {
        "роздрібний продаж через рро/прро",
        "роздрібний продаж через рро",
        "чек рро/прро",
        "роздрібний продаж",
    },
    "other": {"інше", "інша причина", "проче"},
    # erpn_status
    "not_registered": {"не зареєстровано", "не зареєстрована", "підготовлено"},
    "prepared": {"підготовлено", "не зареєстровано", "чернетка"},
    "signed": {"підписано", "підписана"},
    "sent": {"надіслано", "надіслана", "відправлено"},
    "registered": {"зареєстровано", "зареєстрована"},
    "rejected": {"відхилено", "відхилена"},
    "suspended": {"реєстрацію зупинено", "зупинено", "призупинено", "приостановлена"},
    # adjustment_reason
    "price_change": {"зміна ціни"},
    "qty_change": {"зміна кількості"},
    "cancellation": {"скасування операції", "анулювання", "скасування"},
    "rate_correction": {"зміна ставки / помилка", "зміна ставки", "виправлення ставки", "помилка ставки"},
    # credit_kind
    "full": {"повний кредит", "повний"},
    "none": {"без права на кредит", "без права"},
    "pro_rata": {"пропорційно (змішане використання)", "пропорційно", "змішане використання"},
    # vat_operation_type / vat_operation_class
    "taxable_20": {
        "оподатковується за ставкою 20 %",
        "оподатковується 20 %",
        "ставка 20 %",
        "20 %",
        "оподатковується за основною ставкою",
        "оподатковується 20%",
        "ставка 20%",
        "20%",
    },
    "taxable_7": {
        "оподатковується за ставкою 7 %",
        "оподатковується 7 %",
        "ставка 7 %",
        "7 %",
        "оподатковується за іншою ставкою",
        "оподатковується 7%",
        "ставка 7%",
        "7%",
    },
    "taxable_14": {
        "оподатковується за ставкою 14 %",
        "оподатковується 14 %",
        "ставка 14 %",
        "14 %",
        "оподатковується за іншою ставкою",
        "оподатковується 14%",
        "ставка 14%",
        "14%",
    },
    "export_0": {
        "нульова ставка: експорт",
        "нульова ставка експорт",
        "експорт 0 %",
        "експорт 0%",
        "0 % експорт",
        "0% експорт",
        "експорт",
    },
    "zero_export": {
        "нульова ставка: експорт",
        "нульова ставка експорт",
        "експорт 0 %",
        "експорт 0%",
    },
    "zero_other": {
        "нульова ставка: інше",
        "нульова ставка інше",
        "інше 0 %",
        "0 % інше",
    },
    "taxable_main": {
        "оподатковується за основною ставкою",
        "основна ставка 20 %",
        "основна ставка",
        "оподатковується 20 %",
    },
    "taxable_other": {
        "оподатковується за іншою ставкою",
        "інша ставка",
        "оподатковується 7 %",
        "оподатковується 14 %",
    },
    "exempt": {
        "звільнені від оподаткування",
        "звільнено від оподаткування",
        "звільнено від пдв",
        "без пдв",
    },
    "non_taxable": {
        "не є об'єктом оподаткування",
        "не є обʼєктом оподаткування",
        "не об'єкт оподаткування",
        "не об'єкт",
        "не обʼєкт",
    },
    "not_object": {
        "не є об'єктом оподаткування",
        "не є обʼєктом оподаткування",
        "не об'єкт оподаткування",
        "не об'єкт",
        "не обʼєкт",
    },
}


class TestPdv001Enums(HiveFirmTestCase):
    """Червоні тести для PDV-001: Перерахування обліку ПДВ — структура."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("beeone_app.vat.enums is not implemented yet")
        return enums

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name):
            raise NotImplementedError(
                f"Function '{name}' is not defined in beeone_app.vat.enums"
            )
        return getattr(mod, name)

    def _resolve_enum_name(self, name: str) -> str:
        """Підтримка альтернативних імен перерахувань для гнучкості."""
        mod = self._require_enums()
        alias_map = {
            "tax_invoice_kind": ["tax_invoice_kinds", "invoice_kind", "invoice_kinds"],
            "tax_invoice_operation": ["tax_invoice_operations", "invoice_operation", "invoice_operations"],
            "first_event_kind": ["first_event_kinds", "first_event", "first_events"],
            "vat_direction": ["vat_directions", "direction", "directions"],
            "no_invoice_reason": ["no_invoice_reasons"],
            "erpn_status": ["erpn_statuses", "erpn_state", "erpn_states"],
            "adjustment_reason": ["adjustment_reasons"],
            "credit_kind": ["credit_kinds"],
            "vat_operation_type": ["vat_operation_types", "vat_operation_class", "vat_operation_classes", "vat_operations", "vat_operation"],
        }

        # Check ENUMS dict
        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            if name in mod.ENUMS:
                return name
            if name.lower() in mod.ENUMS:
                return name.lower()
            if name.upper() in mod.ENUMS:
                return name.upper()
            for cand in alias_map.get(name, []):
                if cand in mod.ENUMS:
                    return cand
                if cand.lower() in mod.ENUMS:
                    return cand.lower()

        # Check attributes
        candidates = [name, name.lower(), name.upper()] + alias_map.get(name, [])
        for cand in candidates:
            if hasattr(mod, cand):
                return cand

        # Check options(candidate)
        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            for cand in candidates:
                try:
                    res = mod.options(cand)
                    if res:
                        return cand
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
                    return [str(item[0]) if isinstance(item, (list, tuple)) else str(item) for item in val]
                if isinstance(val, dict):
                    return list(val.keys())

        if hasattr(mod, "options") and callable(getattr(mod, "options")):
            try:
                opts = getattr(mod, "options")(resolved_name)
                if opts:
                    return [x.strip() for x in opts.splitlines() if x.strip()]
            except Exception:
                pass

        raise NotImplementedError(
            f"Could not retrieve identifiers for enum '{name}' from beeone_app.vat.enums"
        )

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "vat"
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

    def _doctypes_of_enum(self, ids) -> set:
        """The DocTypes of the module with a Select field whose options are the values of the enum."""
        import json

        wanted = set(ids)
        out = set()
        for p in (Path(__file__).resolve().parent.parent.parent / "vat" / "doctype").glob("*/*.json"):
            meta = json.loads(p.read_text(encoding="utf-8"))
            for f in meta.get("fields") or []:
                options = {o for o in (f.get("options") or "").split("\n") if o}
                if f.get("fieldtype") == "Select" and options and options <= wanted | {""} and options & wanted == options:
                    out.add(meta.get("name"))
        return out

    def _csv_rows(self) -> dict[str, list]:
        """key -> [(context, translation)] of every row of vat/translations/uk.csv."""
        csv_path = Path(__file__).resolve().parent.parent.parent / "vat" / "translations" / "uk.csv"
        out: dict[str, list] = {}
        with open(csv_path, "r", encoding="utf-8") as f:
            for row in csv.reader(f):
                if len(row) >= 2 and row[0].strip():
                    out.setdefault(row[0].strip(), []).append((row[2].strip() if len(row) > 2 else "", row[1].strip()))
        return out

    def _normalize(self, s: str) -> str:
        """Нормалізація лапок, апострофів, дефісів та нерозривних пробілів."""
        return (
            s.replace("«", "")
            .replace("»", "")
            .replace("“", "")
            .replace("”", "")
            .replace("„", "")
            .replace("ʼ", "'")
            .replace("’", "'")
            .replace("`", "'")
            .replace("—", "-")
            .replace("–", "-")
            .replace("\u00a0", " ")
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
        return False

    # -------------------------------------------------------------------------
    # Обов'язкові за специфікацією PDV-001 тести
    # -------------------------------------------------------------------------

    def test_vat_enums_exist(self):
        """test_vat_enums_exist — Перерахування ПДВ визначені."""
        self._require_enums()

        required_enums = [
            "tax_invoice_kind",
            "tax_invoice_operation",
            "first_event_kind",
            "vat_direction",
            "no_invoice_reason",
            "erpn_status",
            "adjustment_reason",
            "credit_kind",
            "vat_operation_type",
        ]

        for enum_name in required_enums:
            actual_ids = self._get_enum_ids(enum_name)
            self.assertTrue(
                len(actual_ids) > 0,
                f"Enum '{enum_name}' has no identifiers defined",
            )

            if enum_name == "erpn_status":
                # Допускаємо канонічні not_registered/signed/sent/registered/rejected/suspended
                # або prepared/sent/registered/rejected з тексту задачі
                mapped_ids = [ID_ALIASES.get(x, x) for x in actual_ids]
                for required_id in ["sent", "registered", "rejected"]:
                    self.assertIn(
                        required_id,
                        mapped_ids,
                        f"Expected ERPN status '{required_id}' not found in {actual_ids}",
                    )
                self.assertTrue(
                    "not_registered" in mapped_ids or "prepared" in actual_ids,
                    f"Expected either 'not_registered' or 'prepared' in erpn_status, got {actual_ids}",
                )

            elif enum_name == "vat_operation_type":
                # Допускаємо taxable_20.. або vat_operation_class (taxable_main, ...)
                mapped_ids = [ID_ALIASES.get(x, x) for x in actual_ids]
                for required_id in ["taxable_20", "exempt"]:
                    self.assertIn(
                        required_id,
                        mapped_ids,
                        f"Expected VAT operation '{required_id}' not found in {actual_ids}",
                    )

            elif enum_name == "tax_invoice_kind":
                self.assertIn("ordinary", actual_ids)
                self.assertIn("summary", actual_ids)

            elif enum_name == "vat_direction":
                self.assertIn("issued", actual_ids)
                self.assertIn("received", actual_ids)

            elif enum_name == "credit_kind":
                self.assertIn("full", actual_ids)
                self.assertIn("none", actual_ids)
                self.assertIn("pro_rata", actual_ids)

    def test_labels_uk(self):
        """test_labels_uk — Українські назви перерахувань присутні у функціях та translations."""
        label_fn = self._get_func("label")
        translations = self._load_uk_translations()

        if not translations:
            raise NotImplementedError(
                "Translations file beeone_app/vat/translations/uk.csv is empty or missing"
            )

        for enum_name, expected_pairs in VAT_ENUMS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_ids = self._get_enum_ids(enum_name)
            mapped_actual_ids = {ID_ALIASES.get(x, x): x for x in actual_ids}

            for exp_id, exp_lbl in expected_pairs:
                matched_id = None
                if exp_id in actual_ids:
                    matched_id = exp_id
                elif exp_id in mapped_actual_ids:
                    matched_id = mapped_actual_ids[exp_id]

                if matched_id is not None:
                    actual_lbl = label_fn(resolved_name, matched_id)
                    self.assertTrue(
                        self._label_matches(actual_lbl, exp_lbl, exp_id),
                        f"Label mismatch for enum '{enum_name}', id '{matched_id}': "
                        f"got '{actual_lbl}', expected '{exp_lbl}'",
                    )

                    # Перевіряємо наявність перекладу в uk.csv
                    has_trans = (
                        exp_id in translations
                        or matched_id in translations
                        or f"{exp_id}:vat" in translations
                        or f"{matched_id}:vat" in translations
                    )
                    self.assertTrue(
                        has_trans,
                        f"Translation missing in uk.csv for id '{matched_id}' (enum '{enum_name}')",
                    )
                    # a wrong translation of the value in the form of any doctype (its row with a context) is caught
                    users = self._doctypes_of_enum(actual_ids)
                    for ctx, value in self._csv_rows().get(matched_id, []):
                        if ctx not in users:
                            continue  # the same word of another enum, in the form of another doctype
                        self.assertTrue(
                            self._label_matches(value, exp_lbl, exp_id),
                            f"Translation of '{matched_id}' in context '{ctx or '—'}' is '{value}', expected '{exp_lbl}'",
                        )

    # -------------------------------------------------------------------------
    # Детальні тести допоміжних функцій та контрактів
    # -------------------------------------------------------------------------

    def test_options_helper(self):
        """Перевірка options(enum_name): повертає ідентифікатори через новий рядок."""
        options_fn = self._get_func("options")

        for enum_name in VAT_ENUMS.keys():
            resolved_name = self._resolve_enum_name(enum_name)
            opts_str = options_fn(resolved_name)
            self.assertIsInstance(opts_str, str)
            opts = [x.strip() for x in opts_str.split("\n") if x.strip()]
            actual_ids = self._get_enum_ids(enum_name)
            self.assertEqual(
                opts,
                actual_ids,
                f"options('{resolved_name}') returned {opts}, expected {actual_ids}",
            )

        # Перевірка невідомого переліку
        with self.assertRaises((KeyError, ValueError)):
            options_fn("unknown_vat_enum_xyz")

    def test_default_helper(self):
        """Перевірка default(enum_name): повертає очікуване типове значення."""
        default_fn = self._get_func("default")

        for enum_name, exp_default in EXPECTED_DEFAULTS.items():
            resolved_name = self._resolve_enum_name(enum_name)
            actual_default = default_fn(resolved_name)
            actual_ids = self._get_enum_ids(enum_name)

            self.assertIn(
                actual_default,
                actual_ids,
                f"default('{resolved_name}') returned '{actual_default}' which is not in {actual_ids}",
            )

            # Допускаємо аліаси дефолту (наприклад, prepared замість not_registered)
            mapped_actual = ID_ALIASES.get(actual_default, actual_default)
            mapped_expected = ID_ALIASES.get(exp_default, exp_default)
            self.assertEqual(
                mapped_actual,
                mapped_expected,
                f"Default mismatch for '{resolved_name}': got '{actual_default}', expected '{exp_default}'",
            )

        # Перевірка невідомого переліку
        with self.assertRaises((KeyError, ValueError)):
            default_fn("unknown_vat_enum_xyz")

    def test_label_and_unknown_handling(self):
        """Перевірка обробки помилок у label(): невідоме значення або невідомий перелік."""
        label_fn = self._get_func("label")

        # Невідоме значення валідного переліку
        with self.assertRaises((KeyError, ValueError)):
            label_fn("tax_invoice_kind", "invalid_val_123")

        # Невідомий перелік
        with self.assertRaises((KeyError, ValueError)):
            label_fn("unknown_vat_enum_xyz", "ordinary")

    def test_no_duplicate_identifiers(self):
        """Перевірка відсутності дублювання ідентифікаторів у межах кожного переліку."""
        self._require_enums()

        for enum_name in VAT_ENUMS.keys():
            actual_ids = self._get_enum_ids(enum_name)
            self.assertEqual(
                len(actual_ids),
                len(set(actual_ids)),
                f"Duplicate identifiers detected in enum '{enum_name}': {actual_ids}",
            )

    def test_translations_csv_context(self):
        """uk.csv: a row may have no context (a valid BeeOne translation, T-2551); a row with a context has the context of
        the subsystem «vat» (a row of another subsystem in this file would translate its words wrongly)."""
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "vat"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError(f"File {csv_path} does not exist")

        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            rows = [r for r in reader if r and any(cell.strip() for cell in r)]

        if not rows:
            raise NotImplementedError(f"Translations file {csv_path} is empty")

        # the contexts of the subsystem: «vat», «vat:…» and the DocTypes of the module (the form of a doctype)
        import json

        doctype_dir = Path(__file__).resolve().parent.parent.parent / "vat" / "doctype"
        doctypes = {json.loads(p.read_text(encoding="utf-8")).get("name") for p in doctype_dir.glob("*/*.json")}
        for idx, row in enumerate(rows, start=1):
            self.assertGreaterEqual(len(row), 2, f"Row {idx} in uk.csv has no translation: {row}")
            context = row[2].strip() if len(row) > 2 else ""
            self.assertTrue(
                not context or context == "vat" or context.startswith("vat:") or context in doctypes,
                f"Row {idx} in uk.csv has invalid context '{context}', expected none, 'vat' or a DocType of the module",
            )

    # -------------------------------------------------------------------------
    # Окремі тести кожного переліку підсистеми ПДВ
    # -------------------------------------------------------------------------

    def test_tax_invoice_kind_enum(self):
        """Перевірка переліку tax_invoice_kind: ordinary, summary (дефолт ordinary)."""
        actual_ids = self._get_enum_ids("tax_invoice_kind")
        self.assertIn("ordinary", actual_ids)
        self.assertIn("summary", actual_ids)

        default_fn = self._get_func("default")
        self.assertEqual(default_fn("tax_invoice_kind"), "ordinary")

    def test_tax_invoice_operation_enum(self):
        """Перевірка переліку tax_invoice_operation: shipment, prepayment, summary_month."""
        actual_ids = self._get_enum_ids("tax_invoice_operation")
        for exp in ["shipment", "prepayment", "summary_month"]:
            self.assertIn(exp, actual_ids)

        default_fn = self._get_func("default")
        self.assertEqual(default_fn("tax_invoice_operation"), "shipment")

    def test_first_event_kind_enum(self):
        """Перевірка переліку first_event_kind: goods_shipment, service_document, payment, return."""
        actual_ids = self._get_enum_ids("first_event_kind")
        for exp in ["goods_shipment", "service_document", "payment", "return"]:
            self.assertIn(exp, actual_ids)

    def test_vat_direction_enum(self):
        """Перевірка переліку vat_direction: issued, received (дефолт issued)."""
        actual_ids = self._get_enum_ids("vat_direction")
        self.assertEqual(set(actual_ids), {"issued", "received"})

        default_fn = self._get_func("default")
        self.assertEqual(default_fn("vat_direction"), "issued")

    def test_no_invoice_reason_enum(self):
        """Перевірка переліку no_invoice_reason: none, buyer_not_payer, below_threshold, retail_fiscal, other."""
        actual_ids = self._get_enum_ids("no_invoice_reason")
        for exp in ["none", "buyer_not_payer", "below_threshold", "retail_fiscal", "other"]:
            self.assertIn(exp, actual_ids)

        default_fn = self._get_func("default")
        self.assertEqual(default_fn("no_invoice_reason"), "none")

    def test_erpn_status_enum(self):
        """Перевірка переліку erpn_status: sent, registered, rejected, not_registered/prepared, signed, suspended."""
        actual_ids = self._get_enum_ids("erpn_status")
        mapped_ids = [ID_ALIASES.get(x, x) for x in actual_ids]
        for exp in ["sent", "registered", "rejected"]:
            self.assertIn(exp, mapped_ids)

        self.assertTrue(
            "not_registered" in mapped_ids or "prepared" in actual_ids,
            f"Expected not_registered or prepared in erpn_status, got {actual_ids}",
        )

    def test_adjustment_reason_enum(self):
        """Перевірка переліку adjustment_reason: return, price_change, qty_change, cancellation, rate_correction, other."""
        actual_ids = self._get_enum_ids("adjustment_reason")
        mapped_ids = [ID_ALIASES.get(x, x) for x in actual_ids]
        for exp in ["return", "price_change", "qty_change", "cancellation", "rate_correction", "other"]:
            self.assertIn(
                exp,
                mapped_ids,
                f"Adjustment reason '{exp}' not found in {actual_ids}",
            )

    def test_credit_kind_enum(self):
        """Перевірка переліку credit_kind: full, none, pro_rata (дефолт full)."""
        actual_ids = self._get_enum_ids("credit_kind")
        for exp in ["full", "none", "pro_rata"]:
            self.assertIn(exp, actual_ids)

        default_fn = self._get_func("default")
        self.assertEqual(default_fn("credit_kind"), "full")

    def test_vat_operation_type_enum(self):
        """Перевірка переліку операцій ПДВ (taxable_20..non_taxable або vat_operation_class)."""
        actual_ids = self._get_enum_ids("vat_operation_type")
        mapped_ids = [ID_ALIASES.get(x, x) for x in actual_ids]

        # Перевіряємо наявність основних категорій: ставка 20%, ставка 7/14%, експорт, пільга/без ПДВ, не об'єкт
        for exp in ["taxable_20", "exempt", "non_taxable"]:
            self.assertIn(
                exp,
                mapped_ids,
                f"VAT operation '{exp}' not found in {actual_ids}",
            )


if __name__ == "__main__":
    unittest.main()
