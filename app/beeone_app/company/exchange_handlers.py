# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Exchange handlers of the company module (hook beeone_exchange_handlers)."""

from beeone_app.company.doctype.bank import classifier_import

EXCHANGE_HANDLERS = {
    "bank_classifier": "beeone_app.company.exchange_handlers.bank_classifier",
    "currency_rate_import": "beeone_app.company.exchange_handlers.currency_rate_import",
}


def bank_classifier(rule=None, file_url=None, **kwargs):
    """Loads the NBU bank classifier (KOM-040): from file_url or from the NBU open data."""
    result = classifier_import.load(file_url)
    return {
        "created": result["created"],
        "updated": result["updated"],
        "errors": [],
        "details": {
            "deactivated": result["deactivated"],
            "skipped_manual": result["skipped_manual"],
            "log": result["log"],
        },
    }


bank_classifier.directions = ["in"]
bank_classifier.headless = True
bank_classifier.target_fields = list(classifier_import.FIELDS)


def currency_rate_import(rule=None, kind="evening", **kwargs):
    """Scheduled download of the NBU rates (KOM-054); kind is 'evening' (till tomorrow) or 'morning' (till today)."""
    from beeone_app.company.doctype.currency_rate_import.scheduled_import import run_scheduled

    result = run_scheduled(kind) or {}
    return {
        "created": result.get("created", 0),
        "updated": result.get("updated", 0),
        "errors": [
            f"{item['date']} {item['currency']}: {item['message']}"
            for item in result.get("protocol", [])
            if item["status"] == "помилка"
        ],
        "details": {"skipped": result.get("skipped", 0)},
    }


currency_rate_import.directions = ["in"]
currency_rate_import.headless = True
