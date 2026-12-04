// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Блок «Додаткові реквізити» в картці об'єкта (KOM-149).
 *
 * Перелік видів дає beeone_app.company.api.get_object_attributes: набір «Загальні», інші набори,
 * категорія номенклатури. Блок показується після основних полів, секції — окремими групами.
 */

frappe.provide('beeone_app.attributes');

(function() {
    'use strict';

    beeone_app.attributes.render = function(frm) {
        if (frm.is_new() || !frm.fields_dict.attribute_values || !frm.page || !frm.wrapper) return;
        frappe.xcall('beeone_app.company.api.get_object_attributes', {doctype: frm.doctype, name: frm.doc.name})
            .then(function(kinds) {
                if (!kinds || !kinds.length) return;
                const sections = {};
                kinds.forEach(function(k) { (sections[k.section] = sections[k.section] || []).push(k); });
                const $body = $(frm.fields_dict.attribute_values.wrapper).empty();
                $('<h5>').text(__('Додаткові реквізити')).appendTo($body);
                Object.keys(sections).forEach(function(section) {
                    const $group = $('<div class="hf-attr-section">').appendTo($body);
                    $('<h6>').text(__(section)).appendTo($group);
                    sections[section].forEach(function(k) {
                        const values = k.values.map(function(v) { return v.value; }).filter(Boolean).join(', ');
                        const $row = $('<div class="hf-attr-row">').appendTo($group);
                        $('<span class="text-muted">').attr('title', k.hint || '').text(k.title + (k.required ? ' *' : '') + ': ').appendTo($row);
                        $('<span>').text(values).appendTo($row);
                    });
                });
            });
    };

    $(document).on('form-refresh', function(e, frm) {
        if (frm && frm.doc) beeone_app.attributes.render(frm);
    });
})();
