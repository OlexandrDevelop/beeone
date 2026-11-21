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

    function redirectTypedName(doctype) {
        const opts = frappe.route_options;
        if (!opts || !opts.name_field || !doctype) return null;
        const meta = frappe.get_meta(doctype);
        if (!meta || !meta.title_field || !meta.autoname || meta.autoname.indexOf('field:') !== 0) return null;
        const coded = frappe.meta.get_field(doctype, meta.autoname.substr(6));
        if (!coded || !coded.read_only) return null;
        const typed = { field: meta.title_field, value: opts.name_field };
        delete opts.name_field;
        return typed;
    }

    if (frappe.model && frappe.model.get_new_doc && !frappe.model.get_new_doc.__hivefirm_ctx) {
        const origGetNewDoc = frappe.model.get_new_doc;
        frappe.model.get_new_doc = function() {
            const ctx = captureCreateContext();
            // The text typed in a link field goes to the title field (UI-012-2): the platform puts it in the field of
            // `autoname: field:<code>`, which the system fills itself (read only), so «Код» got the text and the
            // required name stayed empty.
            const typed = redirectTypedName(arguments[0]);
            const doc = origGetNewDoc.apply(this, arguments);
            if (typed && doc && !doc.parent) {
                doc[typed.field] = typed.value;
            }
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

    // «При зміні» of the fields (hivefirm_form_fields: 'qty' or 'items.qty'): each field of the header and each column of
    // a table calls hivefirm.forms.triggerFieldChange. Wired once per DocType; a column's handler is put on the row DocType.
    const wired = {};

    function wireFieldChanges(frm) {
        const keys = ((frappe.boot.hivefirm_form_fields || {})[frm.doctype]) || [];
        keys.forEach(function(key) {
            let target = frm.doctype;
            let field = key;
            let table = null;
            if (key.indexOf('.') !== -1) {
                const parts = key.split('.', 2);
                table = parts[0];
                field = parts[1];
                const df = (frm.meta.fields || []).find(function(f) { return f.fieldname === table; });
                if (!df || !df.options) return;
                target = df.options;
            }
            const id = frm.doctype + '|' + key;
            if (wired[id]) return;
            wired[id] = true;
            frappe.ui.form.on(target, field, function(frm_, cdt, cdn) {
                const f = frm_ && frm_.doctype ? frm_ : cur_frm;
                if (!f || f.doctype !== frm.doctype) return;
                if (table) {
                    hivefirm.forms.triggerFieldChange(f, key, locals[cdt] && locals[cdt][cdn]);
                } else {
                    hivefirm.forms.triggerFieldChange(f, key, null);
                }
            });
        });
    }

    // The answer of the server is merged into the form model: the rows stay the objects of locals (matched by name).
    function applyAnswer(frm, answer) {
        const skip = ['name', 'doctype', '__islocal', '__unsaved', 'docstatus', 'owner', 'creation', 'modified'];
        Object.keys(answer).forEach(function(k) {
            const v = answer[k];
            if (!Array.isArray(v)) {
                if (skip.indexOf(k) === -1 && frm.doc[k] !== v) frm.doc[k] = v;
                return;
            }
            const control = frm.fields_dict && frm.fields_dict[k];
            const rows = v.map(function(x) {
                const own = (x.name && (frm.doc[k] || []).find(function(y) { return y.name === x.name; }))
                    || (x.name && (locals[x.doctype] || {})[x.name]);
                if (own) return Object.assign(own, x);
                // a row the form does not have yet (the server filled the table): a row of the form model, as add_child makes it
                if (control && control.df && control.df.options) {
                    const row = frappe.model.add_child(frm.doc, control.df.options, k);
                    const values = Object.assign({}, x);
                    ['name', 'parent', 'parentfield', 'parenttype', 'doctype'].forEach(function(f) { delete values[f]; });
                    return Object.assign(row, values);
                }
                return x;
            });
            (frm.doc[k] || []).filter(function(row) { return rows.indexOf(row) < 0 && row.name && locals[row.doctype]; })
                .forEach(function(row) { frappe.model.clear_doc(row.doctype, row.name); });
            frm.doc[k] = rows;
        });
    }

    // A form opened «на підставі» already holds the rows and the header of the basis: the defaults of a new document fill
    // only the fields it leaves empty and never replace a table or a value (PRD-02-1).
    function applyDefaults(frm, defaults) {
        const hasRows = (frm.meta.fields || []).some(function(df) {
            return frappe.model.table_fields.indexOf(df.fieldtype) !== -1 && (frm.doc[df.fieldname] || []).length;
        });
        // __on_basis: the document was made by `beeone.basis` (a basis without rows holds its header too)
        if (!hasRows && !frm.doc.__on_basis) {
            Object.assign(frm.doc, defaults);
            return;
        }
        Object.keys(defaults).forEach(function(k) {
            const own = frm.doc[k];
            if (Array.isArray(defaults[k]) || (own !== undefined && own !== null && own !== '')) return;
            frm.doc[k] = defaults[k];
        });
    }

    // A form opened «на підставі» already holds the rows and the header of the basis: the defaults of a new document fill
    // only the fields it leaves empty and never replace a table or a value (PRD-02-1).
    function applyDefaults(frm, defaults) {
        const hasRows = (frm.meta.fields || []).some(function(df) {
            return frappe.model.table_fields.indexOf(df.fieldtype) !== -1 && (frm.doc[df.fieldname] || []).length;
        });
        // __on_basis: the document was made by `beeone.basis` (a basis without rows holds its header too)
        if (!hasRows && !frm.doc.__on_basis) {
            Object.assign(frm.doc, defaults);
            return;
        }
        Object.keys(defaults).forEach(function(k) {
            const own = frm.doc[k];
            if (Array.isArray(defaults[k]) || (own !== undefined && own !== null && own !== '')) return;
            frm.doc[k] = defaults[k];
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
                wireFieldChanges(frm);
                if (frm.is_new() && !frm.doc.__defaults_applied) {
                    // Creation context captured by captureCreateContext before Frappe cleared route_options.
                    const createContext = frm.doc.__create_context || {};
                    frappe.call({
                        method: 'hivefirm.core.api.new_doc_defaults',
                        args: { doctype: frm.doc.doctype, context: createContext },
                        callback: function(r) {
                            if (r && r.message) {
                                applyDefaults(frm, r.message);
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

        const ask = function(conf) {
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
        };

        frappe.call({
            method: 'hivefirm.core.api.field_changed',
            args: {
                doc: frm.doc,
                fieldname: fieldname,
                row_name: rowName,
                confirmed: confirmedKeys || []
            },
            // the question of the form comes as an exception NeedConfirmation (417) with the text and the key
            error_handlers: {
                NeedConfirmation: function(r) {
                    if (r && r.need_confirmation) ask(r.need_confirmation);
                }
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
                    applyAnswer(frm, res.doc);
                    frm.refresh_fields();
                    // "dirty" redraws the shell: totals under the table, the rows
                    if (frm.dirty) frm.dirty();
                }
            }
        });
    };

    $(document).on('app_ready', function() {
        initHivefirmForms();
    });
})();
