// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

/**
 * Меню «Друк» документа (KOM-174).
 *
 * Перелік форм дає beeone_app.company.api.print_formats: невимкнені форми виду,
 * першою — форма за замовчуванням. Вибір форми відкриває перегляд render_print.
 * Команда «Друк комплекту» (KOM-175) віддає один PDF через print_batch.
 */

frappe.provide('beeone_app.print');

(function() {
    'use strict';

    const cache = {};

    beeone_app.print.formats = function(doctype) {
        if (!cache[doctype]) {
            cache[doctype] = frappe.xcall('beeone_app.company.api.print_formats', {doctype: doctype})
                .catch(function() { delete cache[doctype]; return null; });
        }
        return cache[doctype];
    };

    beeone_app.print.open = function(frm, print_format) {
        // Open during the click, before the asynchronous request, to avoid popup blocking.
        const win = window.open('', '_blank');
        if (!win) {
            frappe.msgprint(__('Дозвольте спливаючі вікна для перегляду друку'));
            return;
        }
        frappe.xcall('beeone_app.company.api.render_print', {
            doctype: frm.doctype, name: frm.doc.name, print_format: print_format,
        }).then(function(html) {
            if (win.closed) return;
            win.document.write('<!doctype html><html><head><meta charset="utf-8"></head><body>' + html + '</body></html>');
            win.document.close();
            win.document.title = __(print_format) + ' — ' + frm.doc.name;
            const style = win.document.createElement('style');
            style.textContent = '.hf-print-actions { padding: 12px; text-align: right; } @media print { .hf-print-actions { display: none; } }';
            win.document.head.appendChild(style);
            const toolbar = win.document.createElement('div');
            toolbar.className = 'hf-print-actions';
            const button = win.document.createElement('button');
            button.textContent = __('Друк');
            button.addEventListener('click', function() { win.print(); });
            toolbar.appendChild(button);
            win.document.body.prepend(toolbar);
        }).catch(function() {
            win.close();
        });
    };

    beeone_app.print.batch = function(doctype, names) {
        const url = '/api/method/beeone_app.company.api.print_batch?doctype=' + encodeURIComponent(doctype) +
            '&names=' + encodeURIComponent(JSON.stringify(names));
        window.open(url);
    };

    $(document).on('form-refresh', function(event, frm) {
        if (!frm || frm.is_new() || !frm.doc || !frm.doc.name) return;
        frm.get_print_menu_formats = async function() {
            const result = await beeone_app.print.formats(frm.doctype);
            return result?.formats || [];
        };
        beeone_app.print.formats(frm.doctype).then(function(result) {
            if (!result || !result.formats || !result.formats.length) return;
            // перша форма — за замовчуванням для вбудованого перегляду друку
            frm.meta.default_print_format = result.formats[0];
            // the name of the form as in docs (its translation); the choice opens the print preview of the shell,
            // as the menu of the print icon does
            result.formats.forEach(function(print_format) {
                frm.add_custom_button(__(print_format), function() {
                    if (frm.print_doc) frm.print_doc(print_format);
                    else beeone_app.print.open(frm, print_format);
                }, __('Друк'));
            });
            frm.add_custom_button(__('Друк комплекту'), function() {
                beeone_app.print.batch(frm.doctype, [frm.doc.name]);
            }, __('Друк'));
        });
    });

    // список: пункт «Друк комплекту» для виділених документів
    beeone_app.print.list_action = function(listview) {
        listview.page.add_action_item(__('Друк комплекту'), function() {
            const names = listview.get_checked_items(true);
            if (!names.length) {
                frappe.msgprint(__('Виберіть документи'));
                return;
            }
            beeone_app.print.batch(listview.doctype, names);
        });
    };
    frappe.router.on('change', function() {
        setTimeout(function() {
            const listview = window.cur_list;
            if (listview && listview.doctype && listview.page && !listview._hf_batch) {
                listview._hf_batch = true;
                beeone_app.print.list_action(listview);
            }
        }, 500);
    });
})();
