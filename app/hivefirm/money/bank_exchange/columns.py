# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The columns of a CSV/XLSX statement of a bank for «Банківська виписка» (docs/гроші/банківська-виписка.md).

`guess_mapping(headers)` maps the columns of the file to the row fields by their names as Ukrainian banks write them
(ПриватБанк, ПУМБ, Ощадбанк, Райффайзен, Монобанк, iFOBS, the 1C export to Excel): `{column: field}` as
`options.mapping` of the exchange rule. The amount is one column (`amount`, signed) or two (`debit`, `credit`).
"""

import re

# field -> the names of its column, from the most precise; a name matches the start of the normalized header
SYNONYMS = {
    "operation_date": ("дата операції", "дата проведення", "дата проводки", "дата операции", "дата проведения",
        "дата", "date"),
    "debit": ("дебет", "списано", "видаток", "витрата", "сума дебет", "debit", "сума списання"),
    "credit": ("кредит", "надійшло", "надходження", "прихід", "сума кредит", "credit", "сума зарахування"),
    "amount": ("сума операції", "сума в валюті рахунку", "сума у валюті рахунку", "сума", "сумма", "amount"),
    "counterparty_name": ("найменування кореспондента", "назва кореспондента", "кореспондент", "контрагент",
        "найменування контрагента", "назва контрагента", "отримувач / платник", "платник / отримувач", "корреспондент",
        "контрагент (назва)", "counterparty"),
    "counterparty_code": ("єдрпоу кореспондента", "код кореспондента", "єдрпоу контрагента", "код контрагента",
        "окпо корреспондента", "єдрпоу/дрфо кореспондента", "іпн/єдрпоу контрагента", "edrpou"),
    "counterparty_iban": ("рахунок кореспондента", "рахунок контрагента", "iban кореспондента", "iban контрагента",
        "счет корреспондента", "рахунок отримувача / платника"),
    "bank_document_number": ("номер документа", "№ документа", "номер док", "№ док", "документ", "номер", "№"),
    "payment_purpose": ("призначення платежу", "призначення", "назначение платежа", "назначение", "опис операції",
        "деталі операції", "purpose", "description"),
    "external_id": ("референс", "ідентифікатор операції", "id операції", "reference"),
    "own_iban": ("рахунок клієнта", "наш рахунок", "рахунок", "iban", "счет"),
}
ORDER = ("operation_date", "debit", "credit", "amount", "counterparty_code", "counterparty_iban", "counterparty_name",
    "bank_document_number", "payment_purpose", "external_id", "own_iban")
LABELS = {
    "operation_date": "Дата операції",
    "amount": "Сума (зі знаком)",
    "debit": "Дебет (списання)",
    "credit": "Кредит (надходження)",
    "counterparty_name": "Контрагент",
    "counterparty_code": "ЄДРПОУ / ІПН контрагента",
    "counterparty_iban": "Рахунок контрагента",
    "bank_document_number": "Номер документа",
    "payment_purpose": "Призначення платежу",
    "external_id": "Ідентифікатор операції",
    "own_iban": "Наш рахунок",
}


def _norm(text):
    return re.sub(r"[\s_]+", " ", str(text or "").replace("’", "'").strip().lower())


def guess_mapping(headers):
    """{column: field} for the columns the names of which are known; a field takes the first column that fits best."""
    headers = [h for h in headers if str(h or "").strip()]
    taken, mapping = set(), {}
    for field in ORDER:
        best = None
        for rank, synonym in enumerate(SYNONYMS[field]):
            for header in headers:
                if header in taken:
                    continue
                name = _norm(header)
                exact = name == synonym
                if exact or name.startswith(synonym):
                    score = (rank, 0 if exact else 1)
                    if best is None or score < best[0]:
                        best = (score, header)
            if best and best[0][0] == rank:
                break
        if best:
            mapping[best[1]] = field
            taken.add(best[1])
    targets = set(mapping.values())
    if "amount" in targets and ("debit" in targets or "credit" in targets):
        # a statement with the debit and the credit: «Сума» is the total of the row, the sign comes from the columns
        mapping = {column: field for column, field in mapping.items() if field != "amount"}
    return mapping


def is_complete(mapping):
    targets = set((mapping or {}).values())
    return "operation_date" in targets and bool(targets & {"amount", "debit", "credit"})
