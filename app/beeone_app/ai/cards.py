"""Registry-card hints of the AI commands: synonyms, examples and hidden flags (T-3106), the priority of the pages of the simple mode «ФОП» (T-3117).

Data only; the core (hook ``beeone_ai_cards``) merges it into the capability registry.
Format of ``cards.json``: ``{card_id: {"synonyms": [...], "kind": "...", "hidden": true, "opens": "<DocType>", "examples": [...]}}``
where ``card_id`` is ``doc:<DocType>`` | ``report:<Report>`` | ``page:<page name>``.
"""

import json
import os

_FILE = os.path.join(os.path.dirname(__file__), "cards.json")

# T-3117: in the simple mode «ФОП» the pages of the mode answer the topics of the user; the objects of the extended mode
# for the same topic are not offered next to them (the core drops what a page ``supersedes`` when the phrase finds the page).
# page of the mode -> the cards of the extended mode on the same topic
FOP_PAGES = {
    "page:fop-income": [
        "report:Income Book", "report:Income Expense Book", "report:Income Expense Cash Report",
        "doc:Tax Book Entry", "doc:Bank Receipt", "doc:Cash Receipt",
    ],
    "page:fop-taxes": ["report:Budget Settlements Report", "doc:Budget Settlement", "report:Unified Tax Calculation", "doc:SSC Self Calculation",
                       "page:tax-system-change"],
    "page:fop-reports": ["page:regulated-reporting", "page:reporting-submission", "doc:Regulated Report", "report:Profit Tax Return",
                        "report:EP FOP Return", "report:VAT Return", "report:EP LLC Return", "report:Property Income Return"],
    "page:fop-invoice": ["doc:Sales Invoice for Payment", "doc:Service Act", "doc:Supplier Invoice for Payment"],
    "page:fop-bank": ["page:bank_exchange", "page:bank_statement", "doc:Bank Account", "doc:Bank Statement Line", "doc:Bank", "report:Bank Journal"],
    "page:fop-settings": ["page:accounting-settings"],
    "page:fop-notifications": ["doc:Notification Log", "doc:Notification Settings"],
}


def cards():
    with open(_FILE, encoding="utf-8") as f:
        data = json.load(f)
    from beeone_app.company.fop_mode import is_fop_mode

    if is_fop_mode():
        for page, others in FOP_PAGES.items():
            data.setdefault(page, {})["supersedes"] = list(others)
    return data


# T-3118: the examples of the empty chat in the simple mode «ФОП» are about the ФОП (hook beeone_ai_examples)
FOP_EXAMPLES = (
    "Скільки я заробив цього року?",
    "Виставити рахунок клієнту",
    "Які податки мені платити?",
    "Відкрий декларацію",
)


def examples():
    from frappe import _

    from beeone_app.company.fop_mode import is_fop_mode

    return [_(e) for e in FOP_EXAMPLES] if is_fop_mode() else None
