// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Меню «Друк» документа (KOM-174).
 *
 * Перелік форм дає hivefirm.company.api.print_formats: невимкнені форми виду,
 * першою — форма за замовчуванням. Вибір форми відкриває перегляд render_print.
 * Команда «Друк комплекту» (KOM-175) віддає один PDF через print_batch.
 */

frappe.provide('hivefirm.print');

(function() {
    'use strict';

    const cache = {};

    hivefirm.print.formats = function(doctype) {
        if (!cache[doctype]) {
            cache[doctype] = frappe.xcall('hivefirm.company.api.print_formats', {doctype: doctype})
                .catch(function() { delete cache[doctype]; return null; });
        }
        return cache[doctype];
    };

    hivefirm.print.open = function(frm, print_format) {
        frappe.call({
            method: 'hivefirm.company.api.render_print',
            args: {doctype: frm.doctype, name: frm.doc.name, print_format: print_format},
            callback: function(r) {
                const win = window.open('', '_blank');
                if (!win) {
                    frappe.msgprint(__('Дозвольте спливаючі вікна для перегляду друку'));
                    return;
                }
                win.document.write(r.message);
                win.document.close();
            },
        });
    };

    hivefirm.print.batch = function(doctype, names) {
        const url = '/api/method/hivefirm.company.api.print_batch?doctype=' + encodeURIComponent(doctype) +
            '&names=' + encodeURIComponent(JSON.stringify(names));
        window.open(url);
    };

    $(document).on('form-refresh', function(event, frm) {
        if (!frm || frm.is_new() || !frm.doc || !frm.doc.name) return;
        hivefirm.print.formats(frm.doctype).then(function(result) {
            if (!result || !result.formats || !result.formats.length) return;
            // перша форма — за замовчуванням для вбудованого перегляду друку
            frm.meta.default_print_format = result.formats[0];
            result.formats.forEach(function(print_format) {
                frm.add_custom_button(print_format, function() {
                    hivefirm.print.open(frm, print_format);
                }, __('Друк'));
            });
            frm.add_custom_button(__('Друк комплекту'), function() {
                hivefirm.print.batch(frm.doctype, [frm.doc.name]);
            }, __('Друк'));
        });
    });

    // список: пункт «Друк комплекту» для виділених документів
    hivefirm.print.list_action = function(listview) {
        listview.page.add_action_item(__('Друк комплекту'), function() {
            const names = listview.get_checked_items(true);
            if (!names.length) {
                frappe.msgprint(__('Виберіть документи'));
                return;
            }
            hivefirm.print.batch(listview.doctype, names);
        });
    };
    frappe.router.on('change', function() {
        setTimeout(function() {
            const listview = window.cur_list;
            if (listview && listview.doctype && listview.page && !listview._hf_batch) {
                listview._hf_batch = true;
                hivefirm.print.list_action(listview);
            }
        }, 500);
    });
})();
