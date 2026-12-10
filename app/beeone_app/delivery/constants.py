# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Constants of the delivery section: states, the map of the Nova Poshta status codes, the limits of the implementation.

Source of truth: docs/доставка/експрес-накладна.md («Стани», «Відповідність статусів НП»), перерахування.md.
The limits are the constants `delivery_limits` of the implementation, not the logic (docs, «Відкриті питання»).
"""

OPTION = "use_delivery"
PROVIDER_NP = "nova_poshta"

SETTING = "Delivery Service Setting"
PROVIDER = "Delivery Provider"
CITY = "Delivery City"
WAREHOUSE = "Delivery Warehouse"
RECIPIENT = "Delivery Recipient"
WAYBILL = "Express Waybill"
REGISTRY = "Delivery Registry"
REGISTER = "Delivery Settlements"
SHIPMENT = "Sales Shipment"
ORDER = "Customer Order"

DRAFT, CREATED, IN_TRANSIT, ARRIVED, RECEIVED, REFUSED, RETURNED, CANCELLED = (
    "draft", "created", "in_transit", "arrived", "received", "refused", "returned", "cancelled",
)
# the order of the progress; the final states are not a step of it
RANK = {DRAFT: 0, CREATED: 1, IN_TRANSIT: 2, ARRIVED: 3, RECEIVED: 4}
ACTIVE_FOR_ORDER = (DRAFT, CREATED, IN_TRANSIT, ARRIVED, RECEIVED, REFUSED, RETURNED)
# the states a waybill takes part in the shipped quantity control (docs: not «Скасована», «Повернення», «Відмова»)
COUNTED = (DRAFT, CREATED, IN_TRANSIT, ARRIVED, RECEIVED)
POLLED = (CREATED, IN_TRANSIT, ARRIVED, REFUSED, RETURNED)
FINAL_POLL_DAYS = 30
EDITABLE_AFTER_CREATE = ("comment",)

# StatusCode of TrackingDocument/getStatusDocuments -> the state of the waybill; None = no change
STATUS_MAP = {
    "1": CREATED, "2": CANCELLED, "3": None, "4": IN_TRANSIT, "41": IN_TRANSIT, "5": IN_TRANSIT, "6": IN_TRANSIT,
    "7": ARRIVED, "8": ARRIVED, "9": RECEIVED, "10": RECEIVED, "11": RECEIVED, "12": IN_TRANSIT, "101": IN_TRANSIT,
    "102": REFUSED, "103": REFUSED, "104": None, "105": REFUSED, "106": RETURNED, "111": None, "112": None,
}
STATUS_REDIRECT = ("104", "112")

# the allowed moves of the state (docs «Переходи»); a move not listed is ignored as an outdated status
TRANSITIONS = {
    CREATED: (IN_TRANSIT, ARRIVED, RECEIVED, CANCELLED, REFUSED, RETURNED),
    IN_TRANSIT: (ARRIVED, RECEIVED, REFUSED, RETURNED),
    ARRIVED: (RECEIVED, REFUSED, RETURNED),
    REFUSED: (RETURNED, IN_TRANSIT, ARRIVED),
}

# delivery_limits (docs: the limits of NP are constants of the implementation)
LIMITS = {
    "cod_max": 100000,
    "parcel_seat_max_weight": 30,
    "document_max_weight": 1,
    "dimension_min": 1,
    "dimension_max": 200,
    "seat_min_weight": 0.1,
    "volumetric_divisor": 4000,
    "planned_days": 7,
    "registry_max": 100,
    "bulk_create_max": 100,
    "label_batch_max": 50,
    "statuses_batch": 100,
    "default_dimensions": (10, 10, 10),
    "stuck_days": 3,
    "storage_days": 5,
    "recheck_arrived_days": 5,
    "cities_page": 500,
    "requests_per_second": 5,
    "retry_delays": (2, 4, 8),
    "manual_refresh_minutes": 60,
}
RECONCILE_TOLERANCE = 0.05  # delivery_reconcile_tolerance
WAYBILL_NUMBER_RE = r"\b(?:20|59)\d{12}\b"

EMULATOR_PREFIX = "204500"
