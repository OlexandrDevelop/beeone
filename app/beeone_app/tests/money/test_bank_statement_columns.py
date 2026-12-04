# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Банківська виписка» (docs/гроші/банківська-виписка.md, «Завантаження виписки», п. 4): the columns of a statement
of a bank are mapped by their names; the debit and the credit give the signed amount."""

import unittest

from beeone_app.money.bank_exchange import columns
from beeone_app.money.bank_exchange.parsers import generic


class TestGuessMapping(unittest.TestCase):
    def test_debit_credit_statement(self):
        headers = ["Дата операції", "Рахунок", "Дебет", "Кредит", "Кореспондент", "ЄДРПОУ кореспондента",
            "Рахунок кореспондента", "Номер документа", "Призначення платежу"]
        mapping = columns.guess_mapping(headers)
        self.assertEqual(
            mapping,
            {
                "Дата операції": "operation_date",
                "Дебет": "debit",
                "Кредит": "credit",
                "ЄДРПОУ кореспондента": "counterparty_code",
                "Рахунок кореспондента": "counterparty_iban",
                "Кореспондент": "counterparty_name",
                "Номер документа": "bank_document_number",
                "Призначення платежу": "payment_purpose",
                "Рахунок": "own_iban",
            },
        )
        self.assertTrue(columns.is_complete(mapping))

    def test_signed_amount_and_more_precise_date(self):
        mapping = columns.guess_mapping(["Дата документа", "Дата проведення", "Сума", "Призначення"])
        self.assertEqual(mapping["Дата проведення"], "operation_date")
        self.assertEqual(mapping["Сума"], "amount")
        self.assertNotIn("Дата документа", mapping)

    def test_total_column_dropped_with_debit_and_credit(self):
        mapping = columns.guess_mapping(["Дата", "Сума", "Дебет", "Кредит"])
        self.assertNotIn("amount", mapping.values())

    def test_unknown_columns(self):
        mapping = columns.guess_mapping(["A", "B", "C"])
        self.assertEqual(mapping, {})
        self.assertFalse(columns.is_complete(mapping))


class TestGenericSplitAmount(unittest.TestCase):
    def test_credit_minus_debit_and_title_lines(self):
        text = (
            "Виписка по рахунку UA233052990000026004005036379\n\n"
            "Дата операції;Рахунок;Дебет;Кредит;Призначення платежу\n"
            "01.12.2026;UA233052990000026004005036379;;1 200,50;Оплата\n"
            "01.12.2026;UA233052990000026004005036379;300,00;;Зв'язок\n"
            ";;;;Разом\n"
        )
        mapping = {"Дата операції": "operation_date", "Дебет": "debit", "Кредит": "credit",
            "Призначення платежу": "payment_purpose", "Рахунок": "own_iban"}
        statement = generic.parse_content(text.encode("utf-8"), "s.csv", mapping, "UA233052990000026004005036379")
        self.assertEqual([r["amount"] for r in statement.rows], [1200.5, -300.0])
        self.assertEqual(statement.file_iban, "UA233052990000026004005036379")


if __name__ == "__main__":
    unittest.main()
