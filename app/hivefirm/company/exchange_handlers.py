# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Exchange handlers of the company module (hook beeone_exchange_handlers)."""

from hivefirm.company.doctype.bank import classifier_import

EXCHANGE_HANDLERS = {"bank_classifier": "hivefirm.company.exchange_handlers.bank_classifier"}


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
