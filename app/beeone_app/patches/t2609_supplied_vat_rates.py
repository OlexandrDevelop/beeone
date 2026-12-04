"""T-2609: the predefined VAT rates of docs/номенклатура/ставки-пдв.md («Предвизначені елементи») on an existing site.

Additive only: missing elements are inserted; existing rates, their names and references are kept (a rate that
collides with a user's element by value or name is skipped). Repeatable. A post_model_sync patch: the DocType is
already synced.
"""


def execute():
    from beeone_app.products.doctype.vat_rate.vat_rate import ensure_supplied_rates

    ensure_supplied_rates()
