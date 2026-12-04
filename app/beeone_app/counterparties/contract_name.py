# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Algorithm A1 of the Counterparty Contract: the automatic name «Договір № {номер} від {дата}».

Source of truth: docs/контрагенти/договори-контрагентів.md, "Алгоритми › А1".
"""

import re

from frappe.utils import getdate

MAX_NAME_LENGTH = 150
COMMISSION_KINDS = ("with_commission_agent", "with_consignor")
_AUTO_PATTERN = re.compile(r"^Договір( комісії)?( № .+)? від \d{2}\.\d{2}\.\d{4}$")


def _format_date(date) -> str:
    return getdate(date).strftime("%d.%m.%Y")


def build_name(kind, number, date) -> str:
    """«Договір № {number} від {дд.мм.рррр}»; without a number «Договір від {дата}»; at most 150 characters."""
    title = "Договір комісії" if kind in COMMISSION_KINDS else "Договір"
    number = (number or "").strip()
    tail = f" від {_format_date(date)}"
    head = f"{title} № {number}" if number else title
    name = head + tail
    if len(name) > MAX_NAME_LENGTH:
        name = name[:MAX_NAME_LENGTH].rstrip()
    return name


def looks_automatic(name) -> bool:
    """True for a name of the A1 shape (used while the previous values are unknown, before the first save)."""
    return bool(_AUTO_PATTERN.match(name or ""))
