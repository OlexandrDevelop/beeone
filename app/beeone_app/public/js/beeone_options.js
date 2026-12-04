// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Visibility of document fields by the functional options (KOM-05, docs/компанія/константи.md):
 * «Організація» — «Облік за кількома організаціями»; «Валюта», «Курс», «Кратність» — «Облік у валютах»;
 * the column «Характеристика» of the tables — «Характеристики номенклатури».
 * Applies to documents (submittable DocTypes); the options are read from frappe.boot.beeone_settings
 * (a change of an option shows in the forms after the page is loaded again).
 */

frappe.provide('beeone_app.options');

(function() {
    'use strict';

    const HEADER_FIELDS = [
        ['use_multiple_organizations', ['organization']],
        ['use_multi_currency', ['currency', 'exchange_rate', 'exchange_multiplicity']]
    ];
    const VARIANT_COLUMN = 'item_variant';

    beeone_app.options.apply = function(frm) {
        if (!frm || !frm.meta || !frm.meta.is_submittable || !beeone_app.settings) return;
        HEADER_FIELDS.forEach(function(entry) {
            if (beeone_app.settings.get(entry[0]) === undefined || beeone_app.settings.get(entry[0]) === null) return;
            const hide = beeone_app.settings.get(entry[0]) ? 0 : 1;
            entry[1].forEach(function(field) {
                if (frm.fields_dict[field] && !!frm.fields_dict[field].df.hidden !== !!hide) {
                    frm.set_df_property(field, 'hidden', hide);
                }
            });
        });
        const variants = beeone_app.settings.get('use_item_variants');
        if (variants === undefined || variants === null) return;
        (frm.meta.fields || []).forEach(function(df) {
            const grid = df.fieldtype === 'Table' && frm.fields_dict[df.fieldname] && frm.fields_dict[df.fieldname].grid;
            const column = grid && grid.get_docfield && grid.get_docfield(VARIANT_COLUMN);
            if (!column) return;
            const want = variants ? 1 : 0;
            if (!!column.in_list_view === !!want && !!column.hidden === !want) return;
            // the columns of the grid are chosen once and kept: the docfield changes, the choice is made again
            column.hidden = want ? 0 : 1;
            column.in_list_view = want;
            grid.update_docfield_property(VARIANT_COLUMN, 'hidden', want ? 0 : 1);
            grid.update_docfield_property(VARIANT_COLUMN, 'in_list_view', want);
            grid.visible_columns = null;
            grid.reset_grid();
        });
    };

    $(document).on('form-refresh', function(e, frm) {
        beeone_app.options.apply(frm);
    });
})();
