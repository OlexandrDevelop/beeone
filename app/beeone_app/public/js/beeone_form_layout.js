// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

/**
 * Document head layout (T-2309, docs/05-платформа.md «Шапка документа»).
 *
 * The mechanism (one compact «Дата і час» cell, the tab «Ціни і валюта» of the head) is the beeone form platform
 * (beeone.form.PAIRS / beeone.form.DETAILS / beeone.form.FLAGS). BeeOne only declares which fields go into the tab
 * (T-2935: the tab replaced the dialog) and which flags are chips of the head.
 */
frappe.provide('beeone.form');

(function() {
    'use strict';

    const F = beeone.form;
    F.DETAILS = F.DETAILS || {};

    // «Ціни і валюта» as in 1C: currency and its rate, price type, discounts, VAT taxation and the document sums.
    // Every document that has such a field gets the tab, after «Додатково»; a field the document does not have is ignored.
    F.DETAILS['*'] = {
        label: 'Prices and currency',
        fields: [
            'currency', 'exchange_rate', 'exchange_multiplicity',
            'price_type', 'counterparty_price_type', 'discount_type',
            'vat_taxation', 'amount_includes_vat',
            'document_amount', 'vat_amount', 'discount_amount'
        ]
    };

    // «Бух» / «Упр» (T-2754): the accounting flags of a document are two small chips at the right end of the group tabs
    // of the form; the full name is the tooltip. A client's custom field with the same name (Baumax Customer Order) gets
    // them too.
    F.FLAGS = [
        ['reflect_in_ledger', 'Reflect in accounting'],
        ['reflect_in_management', 'Reflect in management accounting']
    ];
})();
