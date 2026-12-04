# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Exchange settings of a bank account (GRO-290), kept in `Exchange Rule.options` (JSON).
Source of truth: docs/гроші/обмін-з-банком.md, "Налаштування обміну рахунку".

Keys: bank_account, statement_format, auto_post, mapping, exchange_dir (plain) and
access_token, api_key (secret). A secret is stored encrypted by the platform (Password storage,
`set_encrypted_password`); options keep only the reference `SECRET_REF`, so the value never reaches
the form, `Version` or the journal.
"""

import json

import frappe
from frappe.utils.password import get_decrypted_password, set_encrypted_password

RULE = "Exchange Rule"
HANDLER = "bank_exchange"
SECRET_KEYS = ("access_token", "api_key")
SECRET_REF = "__encrypted__"


def _options(rule):
    """Options of a rule (name or document) as a dict."""
    raw = frappe.db.get_value(RULE, rule, "options") if isinstance(rule, str) else rule.get("options")
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _name(rule):
    return rule if isinstance(rule, str) else rule.name


def find_rule(bank_account):
    """Name of the enabled `bank_exchange` rule of the account (the latest by `modified`), or None."""
    if not bank_account:
        return None
    rows = frappe.get_all(
        RULE,
        filters={"enabled": 1, "handler": HANDLER},
        fields=["name", "options"],
        order_by="modified desc, name desc",
    )
    for row in rows:
        if _options(row).get("bank_account") == bank_account:
            return row["name"]
    return None


def get_settings(rule):
    """Settings of a rule without secrets."""
    return {k: v for k, v in _options(rule).items() if k not in SECRET_KEYS}


def get_secret(rule, key):
    """Decrypted secret of a rule. Server side only: never return it from a whitelisted method."""
    if key not in SECRET_KEYS:
        raise KeyError(f"'{key}' is not a secret of the bank exchange")
    if not _options(rule).get(key):
        return None
    return get_decrypted_password(RULE, _name(rule), fieldname=key, raise_exception=False)


def set_secret(rule, key, value):
    """Store a secret encrypted and put the reference into the options of the rule."""
    if key not in SECRET_KEYS:
        raise KeyError(f"'{key}' is not a secret of the bank exchange")
    name = _name(rule)
    set_encrypted_password(RULE, name, value, fieldname=key)
    options = _options(name)
    if options.get(key) != SECRET_REF:
        options[key] = SECRET_REF
        frappe.db.set_value(RULE, name, "options", json.dumps(options, ensure_ascii=False), update_modified=False)


def secrets_of(rule):
    """Values of all secrets of a rule, to pass to `secrets.mask`."""
    return [v for v in (get_secret(rule, key) for key in SECRET_KEYS) if v]
