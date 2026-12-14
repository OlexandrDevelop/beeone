# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Page «Виставити рахунок» (mode «ФОП»): the access and the entry points; the work is done by beeone_app.sales.fop_invoice."""

from beeone_app.sales.fop_invoice import (  # noqa: F401
    create_act,
    create_invoice,
    defaults,
    find_counterparties,
    get_state,
    send_invoice,
    share_link,
)
