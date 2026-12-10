# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Nova Poshta API v2.0 behind the contract `DeliveryProvider` (docs/доставка/служба-доставки.md, експрес-накладна.md).

The only place that knows the JSON of the service. All requests go through `Transport.call`, which refuses to work on a test
or demo site and masks the API key in every text it raises. In the tests the transport is replaced by a fake one that
records the calls: no test ever reaches api.novaposhta.ua.
"""

import re
import time

import frappe
from frappe.utils import cint, flt, getdate

from beeone_app.delivery import constants as k
from beeone_app.delivery.providers import (
    ERR_LABEL,
    ERR_NETWORK,
    DeliveryProvider,
    ProviderError,
    assert_network_allowed,
    human_error,
    register,
)

API_URL = "https://api.novaposhta.ua/v2.0/json/"
PRINT_URL = "https://my.novaposhta.ua/orders/{kind}/orders[]/{refs}/type/pdf{suffix}/apiKey/{key}"
REGISTRY_PRINT_URL = "https://my.novaposhta.ua/scanSheet/printScanSheet/refs[]/{ref}/type/pdf/apiKey/{key}"
PAYER = {"sender": "Sender", "recipient": "Recipient", "third_party": "ThirdPerson"}
PAYMENT = {"cash": "Cash", "non_cash": "NonCash"}
CARGO = {"parcel": "Parcel", "documents": "Documents", "cargo": "Cargo", "tires_wheels": "TiresWheels", "pallet": "Pallet"}


def mask(text, key):
    text = str(text or "")
    return text.replace(key, "***") if key else text


class Transport:
    """One request = one POST of {apiKey, modelName, calledMethod, methodProperties}; retries 429/5xx with 2, 4, 8 s."""

    def __init__(self, api_key):
        self.api_key = api_key
        self._last = 0.0

    def post(self, payload):
        import requests

        response = requests.post(API_URL, json=payload, timeout=30)
        return response.status_code, response.json() if response.content else {}

    def call(self, model, method, properties=None, retry=False):
        assert_network_allowed()
        payload = {"apiKey": self.api_key, "modelName": model, "calledMethod": method, "methodProperties": properties or {}}
        delays = k.LIMITS["retry_delays"] if retry else ()
        for attempt in range(len(delays) + 1):
            self._throttle()
            try:
                status, body = self.post(payload)
            except Exception as exc:
                if attempt < len(delays):
                    time.sleep(delays[attempt])
                    continue
                raise ProviderError(ERR_NETWORK, retryable=True) from None
            if status == 429 or status >= 500:
                if attempt < len(delays):
                    time.sleep(delays[attempt])
                    continue
                raise ProviderError(ERR_NETWORK, str(status), retryable=True)
            if body.get("success"):
                return body
            errors = body.get("errors") or []
            codes = body.get("errorCodes") or []
            text = mask("; ".join(str(e) for e in errors) or "unknown", self.api_key)
            raise ProviderError(human_error(codes[0] if codes else None, text), codes[0] if codes else None)
        raise ProviderError(ERR_NETWORK, retryable=True)

    def _throttle(self):
        gap = 1 / k.LIMITS["requests_per_second"]
        wait = self._last + gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()


def _ref(doctype, name):
    return frappe.db.get_value(doctype, name, "ref") if name else None


def _recipient(waybill):
    row = frappe.db.get_value(k.RECIPIENT, waybill.recipient, ["provider_recipient_ref", "provider_contact_ref"]) if waybill.recipient else None
    return row or (None, None)


def _date(value):
    return getdate(value).strftime("%d.%m.%Y")


class NovaPoshtaProvider(DeliveryProvider):
    code = k.PROVIDER_NP
    transport_class = Transport

    def __init__(self, setting):
        super().__init__(setting)
        key = setting.get_password("api_key", raise_exception=False) if hasattr(setting, "get_password") else None
        self.key = key or ""
        self.transport = self.transport_class(self.key)

    def _call(self, model, method, properties=None, retry=False):
        return self.transport.call(model, method, properties, retry)

    # --- credentials and directories
    def check_credentials(self):
        senders = self._call("Counterparty", "getCounterparties", {"CounterpartyProperty": "Sender", "Page": 1})["data"]
        result = {"senders": [{"ref": s["Ref"], "title": s.get("Description")} for s in senders], "contacts": []}
        if senders:
            contacts = self._call("Counterparty", "getCounterpartyContactPersons", {"Ref": senders[0]["Ref"]})["data"]
            result["contacts"] = [
                {"ref": c["Ref"], "name": c.get("Description"), "phone": re.sub(r"\D", "", c.get("Phones") or "")} for c in contacts
            ]
        return result

    def _pages(self, model, method, properties):
        page, limit = 1, k.LIMITS["cities_page"]
        while True:
            data = self._call(model, method, {**properties, "Page": page, "Limit": limit}, retry=True)["data"]
            if not data:
                return
            yield data
            if len(data) < limit:
                return
            page += 1

    def load_cities(self):
        for data in self._pages("Address", "getCities", {}):
            yield [
                {
                    "ref": c["Ref"], "title": c["Description"], "settlement_type": (c.get("SettlementTypeDescription") or "").lower(),
                    "area": c.get("AreaDescription") or "", "region": c.get("RegionDescription") or "", "has_warehouses": True,
                }
                for c in data
            ]

    def load_warehouses(self, city_ref=None):
        types = {t["Ref"]: t["Description"] for t in self._call("Address", "getWarehouseTypes")["data"]}
        properties = {"CityRef": city_ref} if city_ref else {}
        for data in self._pages("Address", "getWarehouses", properties):
            yield [
                {
                    "ref": w["Ref"], "city_ref": w["CityRef"], "number": cint(w.get("Number")), "kind_title": types.get(w.get("TypeOfWarehouse"), ""),
                    "title": w.get("Description"), "address": w.get("ShortAddress"), "phone": w.get("Phone"),
                    "max_weight": flt(w.get("TotalMaxWeightAllowed")), "max_seat_weight": flt(w.get("PlaceMaxWeightAllowed")),
                    "latitude": flt(w.get("Latitude")), "longitude": flt(w.get("Longitude")), "status": w.get("WarehouseStatus"),
                    "schedule": str(w.get("Schedule") or ""),
                }
                for w in data
            ]

    def search_settlements(self, query, limit=20):
        data = self._call("Address", "searchSettlements", {"CityName": query, "Limit": limit})["data"]
        rows = data[0].get("Addresses", []) if data else []
        return [{"ref": r.get("DeliveryCity") or r.get("Ref"), "title": r.get("MainDescription"), "area": r.get("Area")} for r in rows]

    # --- recipient, price
    def ensure_recipient(self, recipient):
        legal = bool(recipient.get("edrpou"))
        props = {
            "CounterpartyType": "Organization" if legal else "PrivatePerson", "CounterpartyProperty": "Recipient",
            "FirstName": recipient.get("first_name"), "LastName": recipient.get("last_name"),
            "MiddleName": recipient.get("middle_name") or "", "Phone": recipient.get("phone"),
        }
        if legal:
            props["EDRPOU"] = recipient["edrpou"]
        data = self._call("Counterparty", "save", props)["data"][0]
        contact = (data.get("ContactPerson") or {}).get("data") or [{}]
        return {"ref": data["Ref"], "contact_ref": contact[0].get("Ref")}

    def estimate(self, waybill):
        props = {
            "CitySender": _ref(k.CITY, self.setting.sender_city), "CityRecipient": _ref(k.CITY, waybill.recipient_city),
            "Weight": waybill.weight, "ServiceType": "WarehouseWarehouse", "Cost": waybill.declared_cost,
            "CargoType": CARGO[waybill.cargo_type], "SeatsAmount": waybill.seats_amount,
        }
        price = self._call("InternetDocument", "getDocumentPrice", props)["data"][0]
        date = self._call("InternetDocument", "getDocumentDeliveryDate", {
            "DateTime": _date(waybill.planned_date), "ServiceType": "WarehouseWarehouse",
            "CitySender": props["CitySender"], "CityRecipient": props["CityRecipient"]})["data"][0]
        return {"cost": flt(price.get("Cost")), "delivery_date": (date.get("DeliveryDate") or {}).get("date", "")[:10] or None}

    def _document_props(self, waybill):
        setting = self.setting
        props = {
            "PayerType": PAYER[waybill.payer], "PaymentMethod": PAYMENT[waybill.payment_method], "DateTime": _date(waybill.planned_date),
            "CargoType": CARGO[waybill.cargo_type], "Weight": waybill.weight, "ServiceType": "WarehouseWarehouse",
            "SeatsAmount": waybill.seats_amount, "Description": waybill.description, "Cost": waybill.declared_cost,
            "CitySender": _ref(k.CITY, setting.sender_city), "Sender": setting.sender_ref, "SenderAddress": _ref(k.WAREHOUSE, setting.sender_warehouse),
            "ContactSender": setting.sender_contact_ref, "SendersPhone": setting.sender_phone,
            "CityRecipient": _ref(k.CITY, waybill.recipient_city), "Recipient": _recipient(waybill)[0], "RecipientAddress": _ref(k.WAREHOUSE, waybill.recipient_warehouse),
            "ContactRecipient": _recipient(waybill)[1], "RecipientsPhone": waybill.recipient_phone,
            "OptionsSeat": [
                {"volumetricWidth": s.width, "volumetricLength": s.length, "volumetricHeight": s.height, "weight": s.weight}
                for s in waybill.seats
            ],
        }
        if waybill.cod_enabled and waybill.cod_form == "money_transfer":
            props["BackwardDeliveryData"] = [{
                "PayerType": PAYER[waybill.cod_payer or "recipient"], "CargoType": "Money", "RedeliveryString": str(waybill.cod_amount),
            }]
        elif waybill.cod_enabled:
            props["AfterpaymentOnGoodsCost"] = waybill.cod_amount
        return props

    def create(self, waybill):
        data = self._call("InternetDocument", "save", self._document_props(waybill))["data"][0]
        return {
            "ref": data["Ref"], "number": data["IntDocNumber"], "estimated_cost": flt(data.get("CostOnSite")),
            "scheduled_delivery_date": (data.get("EstimatedDeliveryDate") or "")[:10] and _iso(data.get("EstimatedDeliveryDate")),
        }

    def find_existing(self, waybill):
        day = getdate(waybill.planned_date)
        rows = self._call("InternetDocument", "getDocumentList", {
            "DateTimeFrom": _date(frappe.utils.add_days(day, -1)), "DateTimeTo": _date(frappe.utils.add_days(day, 1)), "GetFullList": 1})["data"]
        for row in rows:
            if row.get("Description") == waybill.description and re.sub(r"\D", "", row.get("RecipientsPhone") or "") == waybill.recipient_phone:
                return {"ref": row["Ref"], "number": row["IntDocNumber"]}
        return None

    def update(self, waybill):
        props = {**self._document_props(waybill), "Ref": waybill.provider_ref}
        self._call("InternetDocument", "update", props)

    def can_change(self, waybill):
        data = self._call("InternetDocument", "CheckPossibilityChangeEW", {"IntDocNumber": waybill.number})["data"]
        return bool(data and str(data[0].get("CanChangeEW", "")).lower() in ("1", "true"))

    def delete(self, waybill):
        if not self.can_change(waybill):
            raise ProviderError("Скасувати можна лише до передачі відправлення")
        self._call("InternetDocument", "delete", {"DocumentRefs": waybill.provider_ref})

    # --- statuses
    def statuses(self, documents):
        docs = [{"DocumentNumber": d["number"], "Phone": d.get("phone") or self.setting.sender_phone} for d in documents]
        data = self._call("TrackingDocument", "getStatusDocuments", {"Documents": docs}, retry=True)["data"]
        return [
            {
                "number": row.get("Number"), "code": str(row.get("StatusCode")), "text": row.get("Status"),
                "scheduled_delivery_date": _iso(row.get("ScheduledDeliveryDate")), "recipient_datetime": row.get("RecipientDateTime") or None,
                "document_cost": flt(row.get("DocumentCost")), "redelivery_sum": flt(row.get("RedeliverySum")),
                "return_date": _iso(row.get("DateReturnCargo")),
            }
            for row in data
        ]

    # --- labels (the key is added on the server only)
    def label_url(self, waybills, fmt):
        refs = ",".join(w.provider_ref for w in waybills)
        if fmt == "100x100":
            return PRINT_URL.format(kind="printMarking100x100", refs=refs, suffix="/zebra", key=self.key)
        return PRINT_URL.format(kind="printDocument", refs=refs, suffix="", key=self.key)

    def fetch_label(self, waybills, fmt):
        assert_network_allowed()
        import requests

        try:
            response = requests.get(self.label_url(waybills, fmt), timeout=60)
        except Exception:
            raise ProviderError(ERR_LABEL, retryable=True) from None
        if response.status_code != 200 or not response.content.startswith(b"%PDF"):
            raise ProviderError(ERR_LABEL)
        return response.content

    # --- registries
    def registry_add(self, refs, registry_ref=None, date=None):
        props = {"DocumentRefs": list(refs), "Date": _date(date or frappe.utils.nowdate())}
        if registry_ref:
            props["Ref"] = registry_ref
        data = self._call("ScanSheet", "insertDocuments", props)["data"][0]
        return {"ref": data["Ref"], "number": data.get("Number")}

    def registry_remove(self, registry_ref, refs):
        self._call("ScanSheet", "removeDocuments", {"DocumentRefs": list(refs), "Ref": registry_ref})

    def registry_delete(self, registry_ref):
        self._call("ScanSheet", "deleteScanSheet", {"ScanSheetRefs": [registry_ref]})

    def registry_url(self, registry_ref):
        return REGISTRY_PRINT_URL.format(ref=registry_ref, key=self.key)

    def can_return(self, waybill):
        data = self._call("AdditionalService", "CheckPossibilityCreateReturn", {"Number": waybill.number})["data"]
        return bool(data and str(data[0].get("CanCreateReturn", "")).lower() in ("1", "true"))

    def create_return(self, waybill):
        data = self._call("AdditionalService", "save", {
            "OrderType": "orderCargoReturn", "IntDocNumber": waybill.number, "PaymentMethod": PAYMENT[waybill.payment_method],
            "Note": "", "ReturnAddressRef": self._ref(k.WAREHOUSE, setting.sender_warehouse)})["data"][0]
        return {"number": data.get("Number")}


def _iso(value):
    """The date of an answer («дд.мм.рррр» or an ISO one) as YYYY-MM-DD."""
    if not value:
        return None
    text = str(value)[:10]
    if re.match(r"^\d{2}\.\d{2}\.\d{4}$", text):
        day, month, year = text.split(".")
        return f"{year}-{month}-{day}"
    return text if re.match(r"^\d{4}-\d{2}-\d{2}$", text) else None


register("live", k.PROVIDER_NP, NovaPoshtaProvider)
