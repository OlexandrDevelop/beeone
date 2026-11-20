// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Клієнтська інтеграція обробників поведінки полів HiveFirm (FND-004).
 *
 * Для кожного DocType з обробниками (список у frappe.boot.hivefirm_forms):
 * - підключає frappe.ui.form.on для виклику server API field_changed;
 * - застосовує оновлені поля форми без зайвих подій;
 * - показує frappe.confirm для NeedConfirmation;
 * - на onload нового документа викликає new_doc_defaults.
 */

frappe.provide('hivefirm.forms');

(function() {
    'use strict';

    // Creation context (docs/бухоблік/план-рахунків.md): «Створити субрахунок» sets
    // {parent}, a list/tree group sets {group} via frappe.route_options. Frappe's
    // get_new_doc clears route_options before the form's onload, so it is copied
    // onto the new doc first.
    function captureCreateContext() {
        const opts = frappe.route_options || {};
        const ctx = Object.assign({}, opts.create_context);
        ['parent', 'group'].forEach(function(key) {
            if (opts[key] && !ctx[key]) ctx[key] = opts[key];
        });
        return ctx;
    }

    if (frappe.model && frappe.model.get_new_doc && !frappe.model.get_new_doc.__hivefirm_ctx) {
        const origGetNewDoc = frappe.model.get_new_doc;
        frappe.model.get_new_doc = function() {
            const ctx = captureCreateContext();
            const doc = origGetNewDoc.apply(this, arguments);
            if (doc && !doc.parent && Object.keys(ctx).length) {
                doc.__create_context = ctx;
            }
            return doc;
        };
        frappe.model.get_new_doc.__hivefirm_ctx = true;
    }

    function initHivefirmForms() {
        if (!frappe.boot) {
            return;
        }

        const handlerDoctypes = frappe.boot.hivefirm_forms || [];
        const choiceDoctypes = Object.keys(frappe.boot.hivefirm_choices || {})
            .concat(Object.keys(frappe.boot.hivefirm_multichoices || {}));
        const doctypes = Array.from(new Set([
            ...(Array.isArray(handlerDoctypes) ? handlerDoctypes : Object.keys(handlerDoctypes)),
            ...choiceDoctypes
        ]));

        doctypes.forEach(function(doctype) {
            setupFormHandlers(doctype, (frappe.boot.hivefirm_choices || {})[doctype] || []);
        });
    }

    function fetchChoiceFilters(frm, fieldname, rowName) {
        let filters = {};
        frappe.call({
            method: 'hivefirm.core.api.choice_filters',
            args: {
                doc: frm.doc,
                fieldname: fieldname,
                row_name: rowName || null
            },
            async: false,
            callback: function(r) {
                filters = (r && r.message) || {};
            }
        });
        return filters;
    }

    function setupChoiceQueries(frm, fields) {
        fields.forEach(function(fieldname) {
            if (fieldname.indexOf('.') === -1) {
                frm.set_query(fieldname, function() {
                    return { filters: fetchChoiceFilters(frm, fieldname, null) };
                });
                return;
            }
            const parts = fieldname.split('.', 2);
            frm.set_query(parts[1], parts[0], function(_doc, _cdt, cdn) {
                return { filters: fetchChoiceFilters(frm, fieldname, cdn) };
            });
        });
    }

    // A registered Small Text field becomes a MultiSelect control: the stored value stays a comma list.
    function setupMultiChoices(frm, fields) {
        fields.forEach(function(fieldname) {
            const df = (frm.meta.fields || []).find(function(f) { return f.fieldname === fieldname; });
            if (!df || df.fieldtype === 'MultiSelect') return;
            frappe.call({
                method: 'hivefirm.core.api.multichoice_options',
                args: { doctype: frm.doctype, fieldname: fieldname },
                async: false,
                callback: function(r) {
                    df.fieldtype = 'MultiSelect';
                    df.options = (r && r.message || []).join('\n');
                }
            });
        });
    }

    function setupFormHandlers(doctype, choiceFields) {
        const multiFields = (frappe.boot.hivefirm_multichoices || {})[doctype] || [];
        frappe.ui.form.on(doctype, {
            setup: function(frm) {
                setupChoiceQueries(frm, choiceFields);
                setupMultiChoices(frm, multiFields);
            },
            onload: function(frm) {
                if (frm.is_new() && !frm.doc.__defaults_applied) {
                    // Creation context captured by captureCreateContext before Frappe cleared route_options.
                    const createContext = frm.doc.__create_context || {};
                    frappe.call({
                        method: 'hivefirm.core.api.new_doc_defaults',
                        args: { doctype: frm.doc.doctype, context: createContext },
                        callback: function(r) {
                            if (r && r.message) {
                                // a document created on a basis already has its rows: the defaults do not erase them
                                const defaults = Object.assign({}, r.message);
                                Object.keys(defaults).forEach(function(key) {
                                    if (Array.isArray(defaults[key]) && (frm.doc[key] || []).length) delete defaults[key];
                                });
                                Object.assign(frm.doc, defaults);
                                frm.doc.__defaults_applied = true;
                                frm.refresh_fields();
                            }
                        }
                    });
                }
            }
        });
    }

    hivefirm.forms.triggerFieldChange = function(frm, fieldname, row, confirmedKeys) {
        if (!frm || !frm.doc) return;

        const docSnapshot = JSON.stringify(frm.doc);
        const rowName = row ? row.name : null;

        frappe.call({
            method: 'hivefirm.core.api.field_changed',
            args: {
                doc: frm.doc,
                fieldname: fieldname,
                row_name: rowName,
                confirmed: confirmedKeys || []
            },
            callback: function(r) {
                if (!r || !r.message) return;

                // Перевіряємо чи не змінився документ під час запиту
                if (JSON.stringify(frm.doc) !== docSnapshot) {
                    return;
                }

                const res = r.message;
                if (res.need_confirmation || res.confirmation) {
                    const conf = res.confirmation || res;
                    frappe.confirm(
                        conf.text || conf.message || __('Підтвердити дію?'),
                        function() {
                            // Підтверджено: повторний виклик з confirmed key
                            const nextConfirmed = (confirmedKeys || []).concat([conf.key || 'confirm']);
                            hivefirm.forms.triggerFieldChange(frm, fieldname, row, nextConfirmed);
                        },
                        function() {
                            // Скасовано користувачем
                        }
                    );
                    return;
                }

                if (res.doc) {
                    Object.assign(frm.doc, res.doc);
                    frm.refresh_fields();
                }
            }
        });
    };

    $(document).on('app_ready', function() {
        initHivefirmForms();
    });
})();
