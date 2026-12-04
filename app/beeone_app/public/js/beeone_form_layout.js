// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Document head layout (T-2309, docs/05-платформа.md «Шапка документа»).
 *
 * The mechanism (one compact «Дата і час» cell, the details dialog opened from the command bar) is the beeone form
 * platform (beeone.form.PAIRS / beeone.form.DETAILS). HiveFirm only declares which fields go into the dialog.
 */
frappe.provide('beeone.form');

(function() {
    'use strict';

    const F = beeone.form;
    F.DETAILS = F.DETAILS || {};

    // «Ціни і валюта» as in 1C: currency and its rate, price type, discounts, VAT taxation and the document sums.
    // Every document that has such a field gets the button; a field the document does not have is ignored.
    F.DETAILS['*'] = {
        label: 'Prices and currency',
        icon: 'sheet',
        fields: [
            'currency', 'exchange_rate', 'exchange_multiplicity',
            'price_type', 'counterparty_price_type', 'discount_type',
            'vat_taxation', 'amount_includes_vat',
            'document_amount', 'vat_amount', 'discount_amount'
        ]
    };
})();
