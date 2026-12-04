// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Клієнтська інтеграція обробників поведінки полів HiveFirm (FND-004).
 *
 * Для кожного DocType з обробниками (список у frappe.boot.beeone_forms):
 * - підключає frappe.ui.form.on для виклику server API field_changed;
 * - застосовує оновлені поля форми без зайвих подій;
 * - показує frappe.confirm для NeedConfirmation;
 * - на onload нового документа викликає new_doc_defaults.
 */

frappe.provide('beeone_app.forms');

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

    if (frappe.model && frappe.model.get_new_doc && !frappe.model.get_new_doc.__beeone_ctx) {
        const origGetNewDoc = frappe.model.get_new_doc;
        frappe.model.get_new_doc = function() {
            const ctx = captureCreateContext();
            const doc = origGetNewDoc.apply(this, arguments);
            if (doc && !doc.parent && Object.keys(ctx).length) {
                doc.__create_context = ctx;
            }
            return doc;
        };
        frappe.model.get_new_doc.__beeone_ctx = true;
    }

    function initHivefirmForms() {
        if (!frappe.boot) {
            return;
        }

        const handlerDoctypes = frappe.boot.beeone_forms || [];
        const choiceDoctypes = Object.keys(frappe.boot.beeone_choices || {})
            .concat(Object.keys(frappe.boot.beeone_multichoices || {}));
        const doctypes = Array.from(new Set([
            ...(Array.isArray(handlerDoctypes) ? handlerDoctypes : Object.keys(handlerDoctypes)),
            ...choiceDoctypes
        ]));

        doctypes.forEach(function(doctype) {
            setupFormHandlers(doctype, (frappe.boot.beeone_choices || {})[doctype] || []);
        });
    }

    function fetchChoiceFilters(frm, fieldname, rowName) {
        let filters = {};
        frappe.call({
            method: 'beeone_app.core.api.choice_filters',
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
                method: 'beeone_app.core.api.multichoice_options',
                args: { doctype: frm.doctype, fieldname: fieldname },
                async: false,
                callback: function(r) {
                    df.fieldtype = 'MultiSelect';
                    df.options = (r && r.message || []).join('\n');
                }
            });
        });
    }

    // «При зміні» of the fields (beeone_form_fields: 'qty' or 'items.qty'): each field of the header and each column of
    // a table calls beeone_app.forms.triggerFieldChange. Wired once per DocType; a column's handler is put on the row DocType.
    const wired = {};

    function wireFieldChanges(frm) {
        const keys = ((frappe.boot.beeone_form_fields || {})[frm.doctype]) || [];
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
                    beeone_app.forms.triggerFieldChange(f, key, locals[cdt] && locals[cdt][cdn]);
                } else {
                    beeone_app.forms.triggerFieldChange(f, key, null);
                }
            });
        });
    }

    // The answer of the server is merged into the form model: the rows stay the objects of locals (matched by name).
    // `keep`: fields the answer must not overwrite (the defaults of a new document that arrived after the request was sent).
    function applyAnswer(frm, answer, keep) {
        const skip = ['name', 'doctype', '__islocal', '__unsaved', 'docstatus', 'owner', 'creation', 'modified'].concat(keep || []);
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
        const multiFields = (frappe.boot.beeone_multichoices || {})[doctype] || [];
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
                        method: 'beeone_app.core.api.new_doc_defaults',
                        args: { doctype: frm.doc.doctype, context: createContext },
                        callback: function(r) {
                            if (r && r.message) {
                                applyDefaults(frm, r.message);
                                frm.doc.__defaults_applied = true;
                                // a «При зміні» already sent (a field the form set itself on load) answers with the doc
                                // without these defaults: its answer keeps the filled values (KOM-07)
                                frm._hf_defaults_seq = frm._hf_change_seq || 0;
                                frm._hf_defaults_keys = Object.keys(r.message).filter(function(k) {
                                    const v = r.message[k];
                                    return !Array.isArray(v) && v !== null && v !== undefined && v !== '';
                                });
                                frm.refresh_fields();
                            }
                        }
                    });
                }
            }
        });
    }

    beeone_app.forms.triggerFieldChange = function(frm, fieldname, row, confirmedKeys) {
        if (!frm || !frm.doc) return;

        frm._hf_change_seq = (frm._hf_change_seq || 0) + 1;
        const reqSeq = frm._hf_change_seq;
        const rowName = row ? row.name : null;

        const ask = function(conf) {
            frappe.confirm(
                conf.text || conf.message || __('Підтвердити дію?'),
                function() {
                    // Підтверджено: повторний виклик з confirmed key
                    const nextConfirmed = (confirmedKeys || []).concat([conf.key || 'confirm']);
                    beeone_app.forms.triggerFieldChange(frm, fieldname, row, nextConfirmed);
                },
                function() {
                    // Скасовано користувачем
                }
            );
        };

        frappe.call({
            method: 'beeone_app.core.api.form_field_changed',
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

                if (reqSeq < (frm._hf_applied_seq || 0)) {
                    return;
                }
                frm._hf_applied_seq = reqSeq;

                const res = r.message;
                if (res.need_confirmation || res.confirmation) {
                    const conf = res.confirmation || res;
                    ask(conf);
                    return;
                }

                if (res.doc) {
                    const stale = reqSeq <= (frm._hf_defaults_seq || 0) ? (frm._hf_defaults_keys || []).filter(function(k) {
                        return k !== fieldname && (res.doc[k] === null || res.doc[k] === undefined || res.doc[k] === '');
                    }) : [];
                    applyAnswer(frm, res.doc, stale);
                    frm.refresh_fields();
                    Object.keys(frm.fields_dict || {}).forEach(function(fn) {
                        if (frm.fields_dict[fn]?.grid?.refresh) {
                            frm.fields_dict[fn].grid.refresh();
                        }
                    });
                    // "dirty" redraws the shell: totals under the table, the rows
                    if (frm.dirty) frm.dirty();
                }
            }
        });
    };

    if (frappe.boot) {
        initHivefirmForms();
    }
    $(document).on('app_ready', function() {
        initHivefirmForms();
    });
})();
