# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Page «Відправки»: the access and the entry points; the work is done by beeone_app.delivery.workplace (docs/доставка/робоче-місце-відправки.md)."""

from beeone_app.delivery.workplace import (  # noqa: F401
    bulk_create,
    build_registry,
    cancel_in_provider,
    copy_waybills,
    create_customer_returns,
    get_state,
    label_url,
    mark_no_delivery,
    refresh_statuses,
)
