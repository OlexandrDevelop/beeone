"""A module of form handlers listed in the hook `beeone_form_modules` (test_t2748_print_options)."""

from beeone_app.core.forms import on_change


@on_change("Customer Order", "inventory.qty")
def on_change_qty(doc, row=None):
    pass
