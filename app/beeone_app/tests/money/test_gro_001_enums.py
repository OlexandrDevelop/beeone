# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

import csv
from pathlib import Path
import sys
import unittest

# Ensure BeeOne repository root is in sys.path
_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

try:
    from beeone_app.tests.base import BeeOneTestCase
except (ImportError, ModuleNotFoundError):
    try:
        from frappe.tests import IntegrationTestCase as BeeOneTestCase
    except (ImportError, ModuleNotFoundError):
        class BeeOneTestCase(unittest.TestCase):
            pass

try:
    from beeone_app.money import enums
except (ImportError, ModuleNotFoundError):
    enums = None


# Очікувані значення та українські підписи для 15 переліків підсистеми «гроші»
EXPECTED_ENUMS: dict[str, list[tuple[str, str]]] = {
    "cash_receipt_kind": [
        ("customer_payment", "Оплата від покупця"),
        ("supplier_refund", "Повернення від постачальника"),
        ("advance_holder_return", "Від підзвітної особи"),
        ("from_bank", "З банку"),
        ("other", "Інше"),
        ("other_settlements", "Інші розрахунки з контрагентами"),  # T-2284
    ],
    "cash_payment_kind": [
        ("supplier_payment", "Оплата постачальнику"),
        ("customer_refund", "Повернення покупцю"),
        ("advance_issue", "Видача під звіт"),
        ("payroll", "Виплата зарплати"),
        ("to_bank", "Здача в банк"),
        ("other", "Інше"),
        ("other_settlements", "Інші розрахунки з контрагентами"),  # T-2284
    ],
    "bank_receipt_kind": [
        ("customer_payment", "Оплата від покупця"),
        ("supplier_refund", "Повернення від постачальника"),
        ("from_acquirer", "Від еквайрера"),
        ("from_delivery_service", "Від служби доставки"),  # T-2788
        ("collection", "Інкасація"),
        ("loan_received", "Отримання кредиту"),
        ("currency_sale", "Продаж валюти"),
        ("pfu_reimbursement", "Відшкодування від ПФУ"),  # T-2596
        ("other", "Інше"),
        ("other_settlements", "Інші розрахунки з контрагентами"),  # T-2284
    ],
    "bank_payment_kind": [
        ("supplier_payment", "Оплата постачальнику"),
        ("customer_refund", "Повернення покупцю"),
        ("tax_payment", "Сплата податків"),
        ("payroll", "Виплата зарплати"),
        ("cash_withdrawal", "Зняття готівки"),
        ("currency_exchange", "Купівля або продаж валюти"),
        ("loan_repayment", "Погашення кредиту"),
        ("other", "Комісія банку, інше"),
        ("other_settlements", "Інші розрахунки з контрагентами"),  # T-2284
    ],
    "currency_deal_kind": [
        ("buy", "Купівля"),
        ("sell", "Продаж"),
    ],
    "card_operation_kind": [
        ("customer_payment", "Оплата від покупця"),
        ("customer_refund", "Повернення покупцю"),
    ],
    "payment_order_kind": [
        ("supplier_payment", "Оплата постачальнику"),
        ("customer_refund", "Повернення покупцю"),
        ("tax_payment", "Сплата податків"),
        ("payroll", "Виплата зарплати"),
        ("loan_repayment", "Погашення кредиту"),
        ("other", "Комісія банку, інше"),
    ],
    "payment_order_state": [
        ("prepared", "Підготовлено"),
        ("sent", "Передано в банк"),
        ("paid", "Оплачено"),
        ("rejected", "Відхилено банком"),
    ],
    "cash_kind": [
        ("cash", "Готівка"),
        ("bank", "Безготівкові"),
    ],
    "advance_expense_kind": [
        ("inventory", "Запаси"),
        ("expenses", "Витрати"),
        ("supplier_payments", "Оплати постачальникам"),
    ],
    "payment_request_state": [
        ("draft", "Чернетка"),
        ("pending", "На погодженні"),
        ("approved", "Погоджено"),
        ("rejected", "Відхилено"),
        ("paid", "Оплачено"),
    ],
    "payment_direction": [
        ("receipt", "Надходження"),
        ("payment", "Виплата"),
    ],
    "cash_flow_activity": [
        ("operating", "Операційна"),
        ("investing", "Інвестиційна"),
        ("financing", "Фінансова"),
    ],
    "bank_statement_format": [
        ("ibank2", "iBank2"),
        ("privat24", "Приват24"),
        ("monobank", "Монобанк API"),
        ("generic", "Загальний формат"),
    ],
    "statement_line_state": [
        ("new", "Нова"),
        ("matched", "Розпізнана"),
        ("posted", "Створено документ"),
        ("skipped", "Пропущена"),
    ],
}


class TestGro001Enums(BeeOneTestCase):
    """Червоні тести для GRO-001: Перерахування підсистеми «гроші» — структура (15 переліків значень Select з перекладами)."""

    def _require_enums(self):
        if enums is None:
            raise NotImplementedError("beeone_app.money.enums is not implemented yet")
        return enums

    def _extract_pairs(self, enum_obj) -> list[tuple[str, str]]:
        if isinstance(enum_obj, (tuple, list)):
            pairs = []
            for item in enum_obj:
                if isinstance(item, (tuple, list)) and len(item) >= 2:
                    pairs.append((str(item[0]), str(item[1])))
                elif isinstance(item, str):
                    pairs.append((item, item))
                else:
                    raise TypeError(f"Expected pair (id, label) in enum, got: {item!r}")
            return pairs
        if isinstance(enum_obj, dict):
            return [(str(k), str(v)) for k, v in enum_obj.items()]
        raise TypeError(f"Unsupported enum structure type: {type(enum_obj)}")

    def _get_enum_pairs(self, name: str) -> list[tuple[str, str]]:
        mod = self._require_enums()

        # 1. Look in ENUMS dictionary
        if hasattr(mod, "ENUMS") and isinstance(mod.ENUMS, dict):
            if name in mod.ENUMS:
                return self._extract_pairs(mod.ENUMS[name])
            if name.lower() in mod.ENUMS:
                return self._extract_pairs(mod.ENUMS[name.lower()])
            if name.upper() in mod.ENUMS:
                return self._extract_pairs(mod.ENUMS[name.upper()])

        # 2. Look in module attributes
        for attr in [name, name.upper(), name.lower()]:
            if hasattr(mod, attr):
                val = getattr(mod, attr)
                if isinstance(val, (list, tuple, dict)):
                    return self._extract_pairs(val)

        # 3. Look in accessor functions
        for fn_name in ["get_enum", "get_enum_pairs", "get_options_pairs"]:
            if hasattr(mod, fn_name) and callable(getattr(mod, fn_name)):
                try:
                    val = getattr(mod, fn_name)(name)
                    if val:
                        return self._extract_pairs(val)
                except Exception:
                    pass

        raise NotImplementedError(
            f"Enum '{name}' is not defined in beeone_app.money.enums"
        )

    def _get_func(self, name: str):
        mod = self._require_enums()
        if not hasattr(mod, name) or not callable(getattr(mod, name)):
            raise NotImplementedError(
                f"Function '{name}' is not defined in beeone_app.money.enums"
            )
        return getattr(mod, name)

    def _call_label(self, enum_name: str, value: str) -> str:
        label_fn = self._get_func("label")
        try:
            return label_fn(enum_name, value)
        except Exception:
            enum_pairs = self._get_enum_pairs(enum_name)
            return label_fn(enum_pairs, value)

    def _normalize(self, s: str) -> str:
        """Нормалізація лапок, апострофів та нерозривних пробілів для стійкого порівняння."""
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

    def _load_uk_translations_rows(self) -> list[list[str]]:
        csv_path = (
            Path(__file__).resolve().parent.parent.parent
            / "money"
            / "translations"
            / "uk.csv"
        )
        if not csv_path.is_file():
            raise NotImplementedError(
                "Translations file beeone_app/money/translations/uk.csv does not exist"
            )
        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for r in reader:
                if r and any(cell.strip() for cell in r):
                    rows.append([cell.strip() for cell in r])
        if not rows:
            raise NotImplementedError(
                "Translations file beeone_app/money/translations/uk.csv is empty"
            )
        return rows

    # -------------------------------------------------------------------------
    # 1. test_cash_receipt_kind_values
    # -------------------------------------------------------------------------
    def test_cash_receipt_kind_values(self):
        """cash_receipt_kind має рівно 6 значень: customer_payment, supplier_refund, advance_holder_return, from_bank, other, other_settlements; підписи згідно з docs/гроші/перерахування.md."""
        expected = EXPECTED_ENUMS["cash_receipt_kind"]
        pairs = self._get_enum_pairs("cash_receipt_kind")

        self.assertEqual(len(pairs), 6, "cash_receipt_kind must have exactly 6 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        # docs list other_settlements (T-2284) after «Інше»; the form keeps «Інше» last
        self.assertEqual(sorted(actual_ids), sorted(expected_ids))

        for ident, expected_label in expected:
            actual_label = self._call_label("cash_receipt_kind", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in cash_receipt_kind is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 2. test_cash_payment_kind_values
    # -------------------------------------------------------------------------
    def test_cash_payment_kind_values(self):
        """cash_payment_kind має 7 значень: supplier_payment, customer_refund, advance_issue, payroll, to_bank, other, other_settlements; підпис to_bank — «Здача в банк», advance_issue — «Видача під звіт»."""
        expected = EXPECTED_ENUMS["cash_payment_kind"]
        pairs = self._get_enum_pairs("cash_payment_kind")

        self.assertEqual(len(pairs), 7, "cash_payment_kind must have exactly 7 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        # docs list other_settlements (T-2284) after «Інше»; the form keeps «Інше» last
        self.assertEqual(sorted(actual_ids), sorted(expected_ids))

        # Перевірка специфічних підписів з вимог
        self.assertEqual(
            self._normalize(self._call_label("cash_payment_kind", "to_bank")),
            self._normalize("Здача в банк"),
        )
        self.assertEqual(
            self._normalize(self._call_label("cash_payment_kind", "advance_issue")),
            self._normalize("Видача під звіт"),
        )

        for ident, expected_label in expected:
            actual_label = self._call_label("cash_payment_kind", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in cash_payment_kind is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 3. test_bank_receipt_kind_values
    # -------------------------------------------------------------------------
    def test_bank_receipt_kind_values(self):
        """bank_receipt_kind має 10 значень: customer_payment, supplier_refund, from_acquirer, from_delivery_service (T-2788), collection, loan_received, currency_sale, pfu_reimbursement, other, other_settlements; підпис from_acquirer — «Від еквайрера», loan_received — «Отримання кредиту»."""
        expected = EXPECTED_ENUMS["bank_receipt_kind"]
        pairs = self._get_enum_pairs("bank_receipt_kind")

        self.assertEqual(len(pairs), 10, "bank_receipt_kind must have exactly 10 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        # docs list other_settlements (T-2284) after «Інше»; the form keeps «Інше» last
        self.assertEqual(sorted(actual_ids), sorted(expected_ids))

        self.assertEqual(
            self._normalize(self._call_label("bank_receipt_kind", "from_acquirer")),
            self._normalize("Від еквайрера"),
        )
        self.assertEqual(
            self._normalize(self._call_label("bank_receipt_kind", "loan_received")),
            self._normalize("Отримання кредиту"),
        )

        for ident, expected_label in expected:
            actual_label = self._call_label("bank_receipt_kind", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in bank_receipt_kind is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 4. test_bank_payment_kind_values
    # -------------------------------------------------------------------------
    def test_bank_payment_kind_values(self):
        """bank_payment_kind має 9 значень: supplier_payment, customer_refund, tax_payment, payroll, cash_withdrawal, currency_exchange, loan_repayment, other, other_settlements; підпис other — «Комісія банку, інше»."""
        expected = EXPECTED_ENUMS["bank_payment_kind"]
        pairs = self._get_enum_pairs("bank_payment_kind")

        self.assertEqual(len(pairs), 9, "bank_payment_kind must have exactly 9 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        # docs list other_settlements (T-2284) after «Інше»; the form keeps «Інше» last
        self.assertEqual(sorted(actual_ids), sorted(expected_ids))

        self.assertEqual(
            self._normalize(self._call_label("bank_payment_kind", "other")),
            self._normalize("Комісія банку, інше"),
        )

        for ident, expected_label in expected:
            actual_label = self._call_label("bank_payment_kind", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in bank_payment_kind is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 5. test_currency_deal_kind_values
    # -------------------------------------------------------------------------
    def test_currency_deal_kind_values(self):
        """currency_deal_kind має buy «Купівля», sell «Продаж»."""
        expected = EXPECTED_ENUMS["currency_deal_kind"]
        pairs = self._get_enum_pairs("currency_deal_kind")

        self.assertEqual(len(pairs), 2, "currency_deal_kind must have exactly 2 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        self.assertEqual(actual_ids, expected_ids)

        for ident, expected_label in expected:
            actual_label = self._call_label("currency_deal_kind", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in currency_deal_kind is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 6. test_card_operation_kind_values
    # -------------------------------------------------------------------------
    def test_card_operation_kind_values(self):
        """card_operation_kind має customer_payment «Оплата від покупця», customer_refund «Повернення покупцю»."""
        expected = EXPECTED_ENUMS["card_operation_kind"]
        pairs = self._get_enum_pairs("card_operation_kind")

        self.assertEqual(len(pairs), 2, "card_operation_kind must have exactly 2 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        self.assertEqual(actual_ids, expected_ids)

        for ident, expected_label in expected:
            actual_label = self._call_label("card_operation_kind", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in card_operation_kind is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 7. test_payment_order_kind_is_subset_of_bank_payment_kind
    # -------------------------------------------------------------------------
    def test_payment_order_kind_is_subset_of_bank_payment_kind(self):
        """payment_order_kind = supplier_payment, customer_refund, tax_payment, payroll, loan_repayment, other; cash_withdrawal і currency_exchange відсутні; підписи збігаються з bank_payment_kind."""
        order_pairs = self._get_enum_pairs("payment_order_kind")
        bank_pairs = self._get_enum_pairs("bank_payment_kind")
        bank_dict = dict(bank_pairs)

        actual_ids = [ident for ident, _ in order_pairs]
        expected_ids = [
            "supplier_payment",
            "customer_refund",
            "tax_payment",
            "payroll",
            "loan_repayment",
            "other",
        ]
        self.assertEqual(actual_ids, expected_ids)

        # Відсутність готівкових та валютних операцій
        self.assertNotIn("cash_withdrawal", actual_ids)
        self.assertNotIn("currency_exchange", actual_ids)

        # Підписи збігаються з bank_payment_kind
        for ident, order_lbl in order_pairs:
            self.assertIn(ident, bank_dict)
            self.assertEqual(
                self._normalize(order_lbl),
                self._normalize(bank_dict[ident]),
                f"Label for '{ident}' in payment_order_kind must match bank_payment_kind",
            )

    # -------------------------------------------------------------------------
    # 8. test_payment_order_state_values
    # -------------------------------------------------------------------------
    def test_payment_order_state_values(self):
        """payment_order_state має prepared, sent, paid, rejected; підпис sent — «Передано в банк», rejected — «Відхилено банком»."""
        expected = EXPECTED_ENUMS["payment_order_state"]
        pairs = self._get_enum_pairs("payment_order_state")

        self.assertEqual(len(pairs), 4, "payment_order_state must have exactly 4 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        self.assertEqual(actual_ids, expected_ids)

        self.assertEqual(
            self._normalize(self._call_label("payment_order_state", "sent")),
            self._normalize("Передано в банк"),
        )
        self.assertEqual(
            self._normalize(self._call_label("payment_order_state", "rejected")),
            self._normalize("Відхилено банком"),
        )

        for ident, expected_label in expected:
            actual_label = self._call_label("payment_order_state", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in payment_order_state is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 9. test_payment_priority_options_and_default
    # -------------------------------------------------------------------------
    def test_payment_priority_options_and_default(self):
        """значення «1»…«6»; default_priority('tax_payment') == '3', default_priority('payroll') == '2', default_priority('supplier_payment') == '5', default_priority('other') == '5'."""
        default_priority_fn = self._get_func("default_priority")

        self.assertEqual(str(default_priority_fn("tax_payment")), "3")
        self.assertEqual(str(default_priority_fn("payroll")), "2")
        self.assertEqual(str(default_priority_fn("supplier_payment")), "5")
        self.assertEqual(str(default_priority_fn("other")), "5")
        self.assertEqual(str(default_priority_fn("customer_refund")), "5")

        options_fn = self._get_func("options")
        priority_options = options_fn("payment_priority")
        self.assertIn("1", priority_options)
        self.assertIn("6", priority_options)
        opts_list = [line.strip() for line in priority_options.split("\n") if line.strip()]
        self.assertEqual(opts_list, ["1", "2", "3", "4", "5", "6"])

    # -------------------------------------------------------------------------
    # 10. test_cash_kind_values
    # -------------------------------------------------------------------------
    def test_cash_kind_values(self):
        """cash_kind має cash «Готівка», bank «Безготівкові»."""
        expected = EXPECTED_ENUMS["cash_kind"]
        pairs = self._get_enum_pairs("cash_kind")

        self.assertEqual(len(pairs), 2, "cash_kind must have exactly 2 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        self.assertEqual(actual_ids, expected_ids)

        for ident, expected_label in expected:
            actual_label = self._call_label("cash_kind", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in cash_kind is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 11. test_advance_expense_kind_values
    # -------------------------------------------------------------------------
    def test_advance_expense_kind_values(self):
        """advance_expense_kind має inventory «Запаси», expenses «Витрати», supplier_payments «Оплати постачальникам»."""
        expected = EXPECTED_ENUMS["advance_expense_kind"]
        pairs = self._get_enum_pairs("advance_expense_kind")

        self.assertEqual(len(pairs), 3, "advance_expense_kind must have exactly 3 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        self.assertEqual(actual_ids, expected_ids)

        for ident, expected_label in expected:
            actual_label = self._call_label("advance_expense_kind", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in advance_expense_kind is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 12. test_payment_request_state_values
    # -------------------------------------------------------------------------
    def test_payment_request_state_values(self):
        """payment_request_state має draft, pending, approved, rejected, paid; підпис pending — «На погодженні», approved — «Погоджено»."""
        expected = EXPECTED_ENUMS["payment_request_state"]
        pairs = self._get_enum_pairs("payment_request_state")

        self.assertEqual(len(pairs), 5, "payment_request_state must have exactly 5 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        self.assertEqual(actual_ids, expected_ids)

        self.assertEqual(
            self._normalize(self._call_label("payment_request_state", "pending")),
            self._normalize("На погодженні"),
        )
        self.assertEqual(
            self._normalize(self._call_label("payment_request_state", "approved")),
            self._normalize("Погоджено"),
        )

        for ident, expected_label in expected:
            actual_label = self._call_label("payment_request_state", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in payment_request_state is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 13. test_payment_direction_values
    # -------------------------------------------------------------------------
    def test_payment_direction_values(self):
        """payment_direction має receipt «Надходження», payment «Виплата»."""
        expected = EXPECTED_ENUMS["payment_direction"]
        pairs = self._get_enum_pairs("payment_direction")

        self.assertEqual(len(pairs), 2, "payment_direction must have exactly 2 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        self.assertEqual(actual_ids, expected_ids)

        for ident, expected_label in expected:
            actual_label = self._call_label("payment_direction", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in payment_direction is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 14. test_cash_flow_activity_values
    # -------------------------------------------------------------------------
    def test_cash_flow_activity_values(self):
        """cash_flow_activity має operating «Операційна», investing «Інвестиційна», financing «Фінансова»."""
        expected = EXPECTED_ENUMS["cash_flow_activity"]
        pairs = self._get_enum_pairs("cash_flow_activity")

        self.assertEqual(len(pairs), 3, "cash_flow_activity must have exactly 3 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        self.assertEqual(actual_ids, expected_ids)

        for ident, expected_label in expected:
            actual_label = self._call_label("cash_flow_activity", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in cash_flow_activity is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 15. test_bank_statement_format_values
    # -------------------------------------------------------------------------
    def test_bank_statement_format_values(self):
        """bank_statement_format має ibank2 «iBank2», privat24 «Приват24», monobank «Монобанк API», generic «Загальний формат»."""
        expected = EXPECTED_ENUMS["bank_statement_format"]
        pairs = self._get_enum_pairs("bank_statement_format")

        self.assertEqual(len(pairs), 4, "bank_statement_format must have exactly 4 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        self.assertEqual(actual_ids, expected_ids)

        for ident, expected_label in expected:
            actual_label = self._call_label("bank_statement_format", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in bank_statement_format is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 16. test_statement_line_state_values
    # -------------------------------------------------------------------------
    def test_statement_line_state_values(self):
        """statement_line_state має new «Нова», matched «Розпізнана», posted «Створено документ», skipped «Пропущена»."""
        expected = EXPECTED_ENUMS["statement_line_state"]
        pairs = self._get_enum_pairs("statement_line_state")

        self.assertEqual(len(pairs), 4, "statement_line_state must have exactly 4 values")
        actual_ids = [ident for ident, _ in pairs]
        expected_ids = [ident for ident, _ in expected]
        self.assertEqual(actual_ids, expected_ids)

        for ident, expected_label in expected:
            actual_label = self._call_label("statement_line_state", ident)
            self.assertEqual(
                self._normalize(actual_label),
                self._normalize(expected_label),
                f"Label for '{ident}' in statement_line_state is '{actual_label}', expected '{expected_label}'",
            )

    # -------------------------------------------------------------------------
    # 17. test_options_string_for_select
    # -------------------------------------------------------------------------
    def test_options_string_for_select(self):
        """options('cash_kind') == 'cash\\nbank'; для кожного переліку з ENUMS перший рядок options не порожній."""
        options_fn = self._get_func("options")

        self.assertEqual(options_fn("cash_kind"), "cash\nbank")

        mod = self._require_enums()
        enums_dict = getattr(mod, "ENUMS", EXPECTED_ENUMS)
        for enum_name in enums_dict:
            opt_str = options_fn(enum_name)
            self.assertTrue(
                isinstance(opt_str, str) and len(opt_str.strip()) > 0,
                f"options('{enum_name}') returned empty string",
            )
            first_line = opt_str.split("\n")[0]
            self.assertTrue(
                len(first_line.strip()) > 0,
                f"options('{enum_name}') starts with an empty line (leading blank line not allowed)",
            )

    # -------------------------------------------------------------------------
    # 18. test_is_valid
    # -------------------------------------------------------------------------
    def test_is_valid(self):
        """is_valid('cash_kind', 'cash') істина; is_valid('cash_kind', 'card') хибна; is_valid('payment_priority', '7') хибна."""
        is_valid_fn = self._get_func("is_valid")

        self.assertTrue(is_valid_fn("cash_kind", "cash"))
        self.assertFalse(is_valid_fn("cash_kind", "card"))
        self.assertFalse(is_valid_fn("payment_priority", "7"))
        self.assertTrue(is_valid_fn("payment_priority", "3"))
        self.assertTrue(is_valid_fn("cash_receipt_kind", "customer_payment"))
        self.assertFalse(is_valid_fn("cash_receipt_kind", "invalid_operation"))

    # -------------------------------------------------------------------------
    # 19. test_registry_has_15_enums
    # -------------------------------------------------------------------------
    def test_registry_has_15_enums(self):
        """len(ENUMS) == 15 або 16 (з payment_priority) і всі ключі — ідентифікатори переліків із розділу «Що зробити»."""
        mod = self._require_enums()
        if not hasattr(mod, "ENUMS") or not isinstance(mod.ENUMS, dict):
            raise NotImplementedError("Registry 'ENUMS' is not defined as dict in beeone_app.money.enums")

        allowed_keys = set(EXPECTED_ENUMS.keys()) | {"payment_priority"}
        self.assertIn(
            len(mod.ENUMS),
            (15, 16),
            f"Expected 15 (or 16 with payment_priority) enums in ENUMS, found {len(mod.ENUMS)}: {list(mod.ENUMS.keys())}",
        )
        for key in mod.ENUMS:
            self.assertIn(
                key,
                allowed_keys,
                f"Unexpected enum '{key}' found in ENUMS registry",
            )
        # Усі базові 15 переліків повинні бути зареєстровані
        for base_key in EXPECTED_ENUMS:
            self.assertIn(
                base_key,
                mod.ENUMS,
                f"Required enum '{base_key}' missing from ENUMS registry",
            )

    # -------------------------------------------------------------------------
    # 20. test_uk_translations_present
    # -------------------------------------------------------------------------
    def test_uk_translations_present(self):
        """кожен підпис кожного переліку є в uk.csv модуля (ключ — англійська назва значення); Customer Payment → «Оплата від покупця»; рядки без контексту або з контекстом DocType (0ab259d4: тег модуля Frappe не застосовує)."""
        rows = self._load_uk_translations_rows()

        translations: dict[str, str] = {}
        for r_idx, row in enumerate(rows, start=1):
            self.assertGreaterEqual(
                len(row),
                2,
                f"Row {r_idx} ({row}) in translations/uk.csv must have at least 2 columns (source, translation)",
            )
            key = row[0].strip()
            trans = row[1].strip()
            ctx = row[2].strip() if len(row) > 2 else ""

            if ctx == "Cash Flow Item" and key == "payment":
                self.assertEqual(trans, "Витрата")
                continue
            if ctx == "money":
                # a module tag is never looked up by Frappe (0ab259d4)
                continue
            # a plain row or a DocType context ("paid:Payment Order")
            translations.setdefault(key, trans)

        # Обов'язкова перевірка за специфікацією: Customer Payment → «Оплата від покупця»
        self.assertTrue(
            "Customer Payment" in translations or "customer_payment" in translations,
            "Key 'Customer Payment' (or 'customer_payment') not found in beeone_app/money/translations/uk.csv",
        )
        customer_payment_trans = translations.get("Customer Payment") or translations.get("customer_payment")
        self.assertEqual(
            self._normalize(customer_payment_trans),
            self._normalize("Оплата від покупця"),
        )

        # Перевірка наявності перекладів для кожного значення кожного переліку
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
                if ident == "other":
                    valid_labels = {self._normalize("Інше"), self._normalize("Комісія банку, інше")}
                elif ident == "rejected":
                    valid_labels = {self._normalize("Відхилено"), self._normalize("Відхилено банком")}

                self.assertIn(
                    self._normalize(found_trans),
                    valid_labels,
                    f"Translation for '{ident}' in uk.csv is '{found_trans}', expected one of '{valid_labels}'",
                )


if __name__ == "__main__":
    unittest.main()
