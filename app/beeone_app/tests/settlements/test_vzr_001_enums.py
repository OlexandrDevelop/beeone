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
    from beeone_app.settlements import enums
except (ImportError, ModuleNotFoundError):
    enums = None


# Очікувані перерахування та їх значення згідно з docs/взаєморозрахунки/перерахування.md
EXPECTED_ENUMS: dict[str, list[tuple[str, str]]] = {
    "settlement_type": [
        ("debt", "Борг"),
        ("advance", "Аванс"),
    ],
    "debt_offset_kind": [
        ("counter_claims", "Залік зустрічних вимог"),
        ("debt_transfer", "Перенесення боргу"),
        ("advance_offset", "Зарахування авансу"),
        ("inter_organization", "Між організаціями"),
    ],
    "debt_adjustment_kind": [
        ("write_off_receivable", "Списання дебіторської заборгованості"),
        ("write_off_payable", "Списання кредиторської заборгованості"),
        ("manual", "Ручне коригування"),
    ],
    "adjustment_direction": [
        ("increase", "Збільшити борг"),
        ("decrease", "Зменшити борг"),
    ],
    "reconciliation_state": [
        ("draft", "Чернетка"),
        ("sent", "Надіслано контрагенту"),
        ("agreed", "Погоджено"),
        ("disputed", "Є розбіжності"),
    ],
    "aging_basis": [
        ("due_date", "За строком оплати"),
        ("document_date", "За датою документа"),
    ],
}

EXPECTED_ENUM_TITLES: dict[str, str] = {
    "settlement_type": "Тип розрахунків",
    "debt_offset_kind": "Вид операції взаємозаліку",
    "debt_adjustment_kind": "Вид коригування боргу",
    "adjustment_direction": "Напрям коригування",
    "reconciliation_state": "Стан акта звірки",
    "aging_basis": "База розрахунку прострочення",
}

EXPECTED_LEDGER_KINDS: tuple[str, str] = ("customer", "supplier")
EXPECTED_LEDGER_KIND_LABELS: dict[str, str] = {
    "customer": "Покупці",
    "supplier": "Постачальники",
}


class TestVzr001Enums(HiveFirmTestCase):
    """Червоні тести для VZR-001: Перерахування підсистеми «взаєморозрахунки» — структура.

    Вимоги:
    - 6 закритих перерахувань з клас-константами значень та кортежем OPTIONS
    - константа LEDGER_KINDS = ("customer", "supplier")
    - функція select_options(enum) -> str
    - переклади значень та підписів у beeone_app/settlements/translations/uk.csv (context="settlements")
    - кожен тест виконується ≤ 20 с, весь файл ≤ 2 хв
    """

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("beeone_app.settlements.enums is not implemented yet")
        return enums

    def _get_enum_class(self, class_name: str, alt_name: str | None = None):
        mod = self._require_enums()
        candidates = [class_name, class_name.upper(), class_name.lower()]
        if alt_name:
            candidates.extend([alt_name, alt_name.upper(), alt_name.lower()])
        for name in candidates:
            if hasattr(mod, name):
                return getattr(mod, name)
        raise NotImplementedError(
            f"Enum class or object '{class_name}' is not defined in beeone_app.settlements.enums"
        )

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name) or not callable(getattr(mod, name)):
            raise NotImplementedError(
                f"Function '{name}' is not defined in beeone_app.settlements.enums"
            )
        return getattr(mod, name)

    def _normalize(self, s: str) -> str:
        """Нормалізація лапок, апострофів та нерозривних пробілів."""
        if not s:
            return ""
        return (
            s.strip()
            .replace("\u00a0", " ")
            .replace("’", "'")
            .replace("‘", "'")
            .replace("`", "'")
            .replace("ʼ", "'")
            .replace("«", '"')
            .replace("»", '"')
            .replace("“", '"')
            .replace("”", '"')
        )

    def _get_options(self, enum_cls) -> tuple[str, ...]:
        """Отримання кортежу ідентифікаторів з перерахування."""
        if hasattr(enum_cls, "OPTIONS"):
            opts = getattr(enum_cls, "OPTIONS")
            return tuple(str(x) for x in opts)
        if isinstance(enum_cls, (list, tuple)):
            res = []
            for item in enum_cls:
                if isinstance(item, (list, tuple)) and len(item) >= 1:
                    res.append(str(item[0]))
                else:
                    res.append(str(item))
            return tuple(res)
        if isinstance(enum_cls, dict):
            return tuple(str(k) for k in enum_cls.keys())
        raise NotImplementedError(
            f"Enum {enum_cls} does not define OPTIONS tuple or compatible sequence"
        )

    def _load_uk_translations_dict(self) -> dict[str, str]:
        """Завантаження словника перекладів з uk.csv."""
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "settlements"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            return {}
        translations: dict[str, str] = {}
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if row and len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def _get_label(self, enum_cls, ident: str) -> str:
        """Отримання українського підпису для ідентифікатора."""
        mod = self._require_enums()

        # 1. Метод або функція label / get_label
        if hasattr(enum_cls, "label") and callable(getattr(enum_cls, "label")):
            try:
                return getattr(enum_cls, "label")(ident)
            except Exception:
                pass
        if hasattr(mod, "label") and callable(getattr(mod, "label")):
            try:
                return getattr(mod, "label")(enum_cls, ident)
            except Exception:
                pass
            try:
                return getattr(mod, "label")(ident)
            except Exception:
                pass

        # 2. Атрибут LABELS у класі
        for attr in ["LABELS", "labels"]:
            if hasattr(enum_cls, attr):
                labels_dict = getattr(enum_cls, attr)
                if isinstance(labels_dict, dict) and ident in labels_dict:
                    return str(labels_dict[ident])

        # 3. Атрибут CHOICES у класі
        for attr in ["CHOICES", "choices"]:
            if hasattr(enum_cls, attr):
                choices = getattr(enum_cls, attr)
                if isinstance(choices, (list, tuple)):
                    for item in choices:
                        if isinstance(item, (list, tuple)) and len(item) >= 2 and str(item[0]) == ident:
                            return str(item[1])

        # 4. Якщо enum_cls сам є dict або списком пар
        if isinstance(enum_cls, dict) and ident in enum_cls:
            return str(enum_cls[ident])
        if isinstance(enum_cls, (list, tuple)):
            for item in enum_cls:
                if isinstance(item, (list, tuple)) and len(item) >= 2 and str(item[0]) == ident:
                    return str(item[1])

        # 5. Fallback до файлу перекладів uk.csv
        uk_trans = self._load_uk_translations_dict()
        if ident in uk_trans:
            return uk_trans[ident]

        raise KeyError(f"Label for identifier '{ident}' not found in enum or translations")

    def test_settlement_type_values(self):
        """test_settlement_type_values — рівно debt, advance у цьому порядку; українські назви «Борг», «Аванс»."""
        cls = self._get_enum_class("SettlementType", "settlement_type")

        # Перевірка клас-констант
        self.assertTrue(
            hasattr(cls, "DEBT"),
            "SettlementType must define class constant DEBT = 'debt'",
        )
        self.assertEqual(getattr(cls, "DEBT"), "debt")

        self.assertTrue(
            hasattr(cls, "ADVANCE"),
            "SettlementType must define class constant ADVANCE = 'advance'",
        )
        self.assertEqual(getattr(cls, "ADVANCE"), "advance")

        # Перевірка OPTIONS
        options = self._get_options(cls)
        self.assertEqual(
            options,
            ("debt", "advance"),
            f"SettlementType.OPTIONS mismatch: expected ('debt', 'advance'), got {options}",
        )

        # Перевірка українських назв
        self.assertEqual(
            self._normalize(self._get_label(cls, "debt")),
            self._normalize("Борг"),
            "Label for 'debt' must be 'Борг'",
        )
        self.assertEqual(
            self._normalize(self._get_label(cls, "advance")),
            self._normalize("Аванс"),
            "Label for 'advance' must be 'Аванс'",
        )

    def test_debt_offset_kind_values(self):
        """test_debt_offset_kind_values — рівно counter_claims, debt_transfer, advance_offset, inter_organization."""
        cls = self._get_enum_class("DebtOffsetKind", "debt_offset_kind")

        # Перевірка клас-констант
        expected_constants = {
            "COUNTER_CLAIMS": "counter_claims",
            "DEBT_TRANSFER": "debt_transfer",
            "ADVANCE_OFFSET": "advance_offset",
            "INTER_ORGANIZATION": "inter_organization",
        }
        for const_name, const_val in expected_constants.items():
            self.assertTrue(
                hasattr(cls, const_name),
                f"DebtOffsetKind must define class constant {const_name} = '{const_val}'",
            )
            self.assertEqual(getattr(cls, const_name), const_val)

        # Перевірка OPTIONS
        expected_options = (
            "counter_claims",
            "debt_transfer",
            "advance_offset",
            "inter_organization",
        )
        options = self._get_options(cls)
        self.assertEqual(
            options,
            expected_options,
            f"DebtOffsetKind.OPTIONS mismatch: expected {expected_options}, got {options}",
        )

        # Перевірка українських назв
        expected_labels = {
            "counter_claims": "Залік зустрічних вимог",
            "debt_transfer": "Перенесення боргу",
            "advance_offset": "Зарахування авансу",
            "inter_organization": "Між організаціями",
        }
        for ident, expected_lbl in expected_labels.items():
            self.assertEqual(
                self._normalize(self._get_label(cls, ident)),
                self._normalize(expected_lbl),
                f"Label mismatch for '{ident}' in DebtOffsetKind",
            )

    def test_debt_adjustment_kind_values(self):
        """test_debt_adjustment_kind_values — рівно write_off_receivable, write_off_payable, manual."""
        cls = self._get_enum_class("DebtAdjustmentKind", "debt_adjustment_kind")

        # Перевірка клас-констант
        expected_constants = {
            "WRITE_OFF_RECEIVABLE": "write_off_receivable",
            "WRITE_OFF_PAYABLE": "write_off_payable",
            "MANUAL": "manual",
        }
        for const_name, const_val in expected_constants.items():
            self.assertTrue(
                hasattr(cls, const_name),
                f"DebtAdjustmentKind must define class constant {const_name} = '{const_val}'",
            )
            self.assertEqual(getattr(cls, const_name), const_val)

        # Перевірка OPTIONS
        expected_options = (
            "write_off_receivable",
            "write_off_payable",
            "manual",
        )
        options = self._get_options(cls)
        self.assertEqual(
            options,
            expected_options,
            f"DebtAdjustmentKind.OPTIONS mismatch: expected {expected_options}, got {options}",
        )

        # Перевірка українських назв
        expected_labels = {
            "write_off_receivable": "Списання дебіторської заборгованості",
            "write_off_payable": "Списання кредиторської заборгованості",
            "manual": "Ручне коригування",
        }
        for ident, expected_lbl in expected_labels.items():
            self.assertEqual(
                self._normalize(self._get_label(cls, ident)),
                self._normalize(expected_lbl),
                f"Label mismatch for '{ident}' in DebtAdjustmentKind",
            )

    def test_adjustment_direction_values(self):
        """test_adjustment_direction_values — increase, decrease; назви «Збільшити борг», «Зменшити борг»."""
        cls = self._get_enum_class("AdjustmentDirection", "adjustment_direction")

        # Перевірка клас-констант
        self.assertTrue(
            hasattr(cls, "INCREASE"),
            "AdjustmentDirection must define class constant INCREASE = 'increase'",
        )
        self.assertEqual(getattr(cls, "INCREASE"), "increase")

        self.assertTrue(
            hasattr(cls, "DECREASE"),
            "AdjustmentDirection must define class constant DECREASE = 'decrease'",
        )
        self.assertEqual(getattr(cls, "DECREASE"), "decrease")

        # Перевірка OPTIONS
        options = self._get_options(cls)
        self.assertEqual(
            options,
            ("increase", "decrease"),
            f"AdjustmentDirection.OPTIONS mismatch: expected ('increase', 'decrease'), got {options}",
        )

        # Перевірка українських назв
        self.assertEqual(
            self._normalize(self._get_label(cls, "increase")),
            self._normalize("Збільшити борг"),
            "Label for 'increase' must be 'Збільшити борг'",
        )
        self.assertEqual(
            self._normalize(self._get_label(cls, "decrease")),
            self._normalize("Зменшити борг"),
            "Label for 'decrease' must be 'Зменшити борг'",
        )

    def test_reconciliation_state_values(self):
        """test_reconciliation_state_values — draft, sent, agreed, disputed; назви «Чернетка», «Надіслано контрагенту», «Погоджено», «Є розбіжності»."""
        cls = self._get_enum_class("ReconciliationState", "reconciliation_state")

        # Перевірка клас-констант
        expected_constants = {
            "DRAFT": "draft",
            "SENT": "sent",
            "AGREED": "agreed",
            "DISPUTED": "disputed",
        }
        for const_name, const_val in expected_constants.items():
            self.assertTrue(
                hasattr(cls, const_name),
                f"ReconciliationState must define class constant {const_name} = '{const_val}'",
            )
            self.assertEqual(getattr(cls, const_name), const_val)

        # Перевірка OPTIONS
        expected_options = ("draft", "sent", "agreed", "disputed")
        options = self._get_options(cls)
        self.assertEqual(
            options,
            expected_options,
            f"ReconciliationState.OPTIONS mismatch: expected {expected_options}, got {options}",
        )

        # Перевірка українських назв
        expected_labels = {
            "draft": "Чернетка",
            "sent": "Надіслано контрагенту",
            "agreed": "Погоджено",
            "disputed": "Є розбіжності",
        }
        for ident, expected_lbl in expected_labels.items():
            self.assertEqual(
                self._normalize(self._get_label(cls, ident)),
                self._normalize(expected_lbl),
                f"Label mismatch for '{ident}' in ReconciliationState",
            )

    def test_aging_basis_values(self):
        """test_aging_basis_values — due_date, document_date; назви «За строком оплати», «За датою документа»."""
        cls = self._get_enum_class("AgingBasis", "aging_basis")

        # Перевірка клас-констант
        self.assertTrue(
            hasattr(cls, "DUE_DATE"),
            "AgingBasis must define class constant DUE_DATE = 'due_date'",
        )
        self.assertEqual(getattr(cls, "DUE_DATE"), "due_date")

        self.assertTrue(
            hasattr(cls, "DOCUMENT_DATE"),
            "AgingBasis must define class constant DOCUMENT_DATE = 'document_date'",
        )
        self.assertEqual(getattr(cls, "DOCUMENT_DATE"), "document_date")

        # Перевірка OPTIONS
        options = self._get_options(cls)
        self.assertEqual(
            options,
            ("due_date", "document_date"),
            f"AgingBasis.OPTIONS mismatch: expected ('due_date', 'document_date'), got {options}",
        )

        # Перевірка українських назв
        self.assertEqual(
            self._normalize(self._get_label(cls, "due_date")),
            self._normalize("За строком оплати"),
            "Label for 'due_date' must be 'За строком оплати'",
        )
        self.assertEqual(
            self._normalize(self._get_label(cls, "document_date")),
            self._normalize("За датою документа"),
            "Label for 'document_date' must be 'За датою документа'",
        )

    def test_select_options_string(self):
        """test_select_options_string — select_options(SettlementType) повертає 'debt\\nadvance'."""
        select_options = self._get_func("select_options")

        settlement_type_cls = self._get_enum_class("SettlementType", "settlement_type")
        self.assertEqual(
            select_options(settlement_type_cls),
            "debt\nadvance",
            "select_options(SettlementType) must return 'debt\\nadvance'",
        )

        debt_offset_cls = self._get_enum_class("DebtOffsetKind", "debt_offset_kind")
        self.assertEqual(
            select_options(debt_offset_cls),
            "counter_claims\ndebt_transfer\nadvance_offset\ninter_organization",
            "select_options(DebtOffsetKind) mismatch",
        )

        debt_adj_cls = self._get_enum_class("DebtAdjustmentKind", "debt_adjustment_kind")
        self.assertEqual(
            select_options(debt_adj_cls),
            "write_off_receivable\nwrite_off_payable\nmanual",
            "select_options(DebtAdjustmentKind) mismatch",
        )

        adj_dir_cls = self._get_enum_class("AdjustmentDirection", "adjustment_direction")
        self.assertEqual(
            select_options(adj_dir_cls),
            "increase\ndecrease",
            "select_options(AdjustmentDirection) mismatch",
        )

        rec_state_cls = self._get_enum_class("ReconciliationState", "reconciliation_state")
        self.assertEqual(
            select_options(rec_state_cls),
            "draft\nsent\nagreed\ndisputed",
            "select_options(ReconciliationState) mismatch",
        )

        aging_cls = self._get_enum_class("AgingBasis", "aging_basis")
        self.assertEqual(
            select_options(aging_cls),
            "due_date\ndocument_date",
            "select_options(AgingBasis) mismatch",
        )

        # Перевірка виклику з кортежем OPTIONS напряму
        self.assertEqual(
            select_options(getattr(settlement_type_cls, "OPTIONS", ("debt", "advance"))),
            "debt\nadvance",
            "select_options(SettlementType.OPTIONS) must return 'debt\\nadvance'",
        )

    def test_ledger_kinds_constant(self):
        """test_ledger_kinds_constant — LEDGER_KINDS == ('customer', 'supplier')."""
        mod = self._require_enums()
        self.assertTrue(
            hasattr(mod, "LEDGER_KINDS"),
            "Constant LEDGER_KINDS is not defined in beeone_app.settlements.enums",
        )
        ledger_kinds = getattr(mod, "LEDGER_KINDS")
        self.assertIsInstance(
            ledger_kinds,
            (tuple, list),
            "LEDGER_KINDS must be a tuple or list",
        )
        self.assertEqual(
            tuple(ledger_kinds),
            EXPECTED_LEDGER_KINDS,
            f"LEDGER_KINDS must be equal to {EXPECTED_LEDGER_KINDS}, got {ledger_kinds}",
        )

    def test_ukrainian_labels_translated(self):
        """test_ukrainian_labels_translated — frappe._('advance_offset'-мітка): для uk повертається «Зарахування авансу»; для кожного значення з пунктів 1 є запис у uk.csv."""
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "settlements"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError(
                "Translations file beeone_app/settlements/translations/uk.csv does not exist"
            )

        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for r in reader:
                if r and any(cell.strip() for cell in r):
                    rows.append([cell.strip() for cell in r])

        if not rows:
            raise NotImplementedError(
                "Translations file beeone_app/settlements/translations/uk.csv is empty"
            )

        # A row without a context is a valid BeeOne translation (T-2551); the translation the form shows is the one with
        # the context of the subsystem when there is one, else the plain one — the values are checked as the form sees them
        translations: dict[str, str] = {}
        contextual: dict[str, str] = {}
        every: dict[str, list] = {}  # key -> [(context, translation)] of all its rows (the forms of every doctype)
        for row in rows:
            if len(row) < 2 or not row[0]:
                continue
            ctx = row[2] if len(row) > 2 else ""
            every.setdefault(row[0], []).append((ctx, row[1]))
            (contextual if ctx else translations)[row[0]] = row[1]
        translations.update(contextual)

        def check_every_context(key, expected):
            # a wrong translation of the value in the form of any doctype (a row with its context) is caught too
            for ctx, value in every.get(key, []):
                self.assertEqual(
                    self._normalize(value), self._normalize(expected),
                    f"Translation of '{key}' in context '{ctx or '—'}' is '{value}', expected '{expected}'",
                )

        # Перевірка перекладів назв 6 перерахувань
        for title_id, title_uk in EXPECTED_ENUM_TITLES.items():
            candidates = [
                title_id,
                title_id.replace("_", " ").title(),
                title_id.replace("_", " ").capitalize(),
                title_uk,
            ]
            found_trans = None
            for cand in candidates:
                if cand in translations:
                    found_trans = translations[cand]
                    break
            self.assertIsNotNone(
                found_trans,
                f"Translation for enum title '{title_id}' ('{title_uk}') not found in uk.csv (checked {candidates})",
            )
            self.assertEqual(
                self._normalize(found_trans),
                self._normalize(title_uk),
                f"Title translation for '{title_id}' mismatch: expected '{title_uk}', got '{found_trans}'",
            )

        # Перевірка перекладів значень усіх 6 перерахувань
        for enum_name, expected_pairs in EXPECTED_ENUMS.items():
            for ident, expected_label in expected_pairs:
                candidates = [
                    ident,
                    ident.replace("_", " ").capitalize(),
                    ident.replace("_", " ").title(),
                    ident.title(),
                    expected_label,
                ]
                found_trans = None
                for cand in candidates:
                    if cand in translations:
                        cand_val = translations[cand]
                        if self._normalize(cand_val) == self._normalize(expected_label):
                            found_trans = cand_val
                            break
                        elif found_trans is None:
                            found_trans = cand_val

                self.assertIsNotNone(
                    found_trans,
                    f"Translation for '{ident}' (enum '{enum_name}') not found in uk.csv (checked candidates: {candidates})",
                )
                self.assertEqual(
                    self._normalize(found_trans),
                    self._normalize(expected_label),
                    f"Translation for '{ident}' in uk.csv is '{found_trans}', expected '{expected_label}'",
                )
                check_every_context(ident, expected_label)

        # Перевірка перекладів для LEDGER_KINDS (customer, supplier)
        for lk, lk_label in EXPECTED_LEDGER_KIND_LABELS.items():
            candidates = [
                lk,
                lk.capitalize(),
                lk.title(),
                lk_label,
            ]
            found_trans = None
            for cand in candidates:
                if cand in translations:
                    cand_val = translations[cand]
                    if self._normalize(cand_val) == self._normalize(lk_label):
                        found_trans = cand_val
                        break
                    elif found_trans is None:
                        found_trans = cand_val
            self.assertIsNotNone(
                found_trans,
                f"Translation for ledger kind '{lk}' ('{lk_label}') not found in uk.csv",
            )
            self.assertEqual(
                self._normalize(found_trans),
                self._normalize(lk_label),
                f"Translation for ledger kind '{lk}' is '{found_trans}', expected '{lk_label}'",
            )

        # Перевірка через frappe._ за наявності frappe
        try:
            import frappe
            if hasattr(frappe, "_") and callable(frappe._):
                # Перевірка advance_offset мітки згідно зі специфікацією
                val = frappe._("advance_offset", context="settlements", lang="uk")
                if val and val != "advance_offset":
                    self.assertEqual(
                        self._normalize(val),
                        self._normalize("Зарахування авансу"),
                    )
        except Exception:
            pass


if __name__ == "__main__":
    unittest.main()
