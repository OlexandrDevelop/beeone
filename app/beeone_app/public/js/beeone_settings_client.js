// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Значення констант BeeOne Settings на клієнті (KOM-109).
 *
 * beeone_app.settings.get(name) читає frappe.boot.beeone_settings; за подією
 * beeone_settings_changed (KOM-101) показує повідомлення й оновлює frappe.boot.
 */

frappe.provide('beeone_app.settings');

(function() {
    'use strict';

    beeone_app.settings.get = function(name) {
        const values = (frappe.boot && frappe.boot.beeone_settings) || {};
        return values[name];
    };

    beeone_app.settings.refresh = function() {
        return frappe.call({method: 'frappe.sessions.get'}).then(function(r) {
            const fresh = r && r.message && r.message.beeone_settings;
            if (fresh) frappe.boot.beeone_settings = fresh;
        });
    };

    frappe.realtime.on('beeone_settings_changed', function() {
        beeone_app.settings.refresh();
        frappe.show_alert({message: __('Налаштування змінено, оновіть форму'), indicator: 'orange'});
    });
})();
