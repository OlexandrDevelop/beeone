"""Context of the print form «Квитанція до ПКО» of Cash Receipt (GRO-117)."""

from beeone_app.money.print_format.cash_receipt_order.cash_receipt_order import cash_receipt_order_context


def cash_receipt_slip_context(doc):
    """Values of the tear-off slip: the same as the order, so both forms of the set agree.

    The language of the form is always uk; the slip prints alone or after cash_receipt_order.
    """
    return cash_receipt_order_context(doc)
