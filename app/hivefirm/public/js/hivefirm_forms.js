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

    function initHivefirmForms() {
        if (!frappe.boot || !frappe.boot.hivefirm_forms) {
            return;
        }

        const doctypes = Array.isArray(frappe.boot.hivefirm_forms)
            ? frappe.boot.hivefirm_forms
            : Object.keys(frappe.boot.hivefirm_forms);

        doctypes.forEach(function(doctype) {
            setupFormHandlers(doctype);
        });
    }

    function setupFormHandlers(doctype) {
        frappe.ui.form.on(doctype, {
            onload: function(frm) {
                if (frm.is_new() && !frm.doc.__defaults_applied) {
                    frappe.call({
                        method: 'hivefirm.core.api.new_doc_defaults',
                        args: { doctype: frm.doc.doctype },
                        callback: function(r) {
                            if (r && r.message) {
                                Object.assign(frm.doc, r.message);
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
