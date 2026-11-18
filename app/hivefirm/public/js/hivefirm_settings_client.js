// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Значення констант HiveFirm Settings на клієнті (KOM-109).
 *
 * hivefirm.settings.get(name) читає frappe.boot.hivefirm_settings; за подією
 * hivefirm_settings_changed (KOM-101) показує повідомлення й оновлює frappe.boot.
 */

frappe.provide('hivefirm.settings');

(function() {
    'use strict';

    hivefirm.settings.get = function(name) {
        const values = (frappe.boot && frappe.boot.hivefirm_settings) || {};
        return values[name];
    };

    hivefirm.settings.refresh = function() {
        return frappe.call({method: 'frappe.sessions.get'}).then(function(r) {
            const fresh = r && r.message && r.message.hivefirm_settings;
            if (fresh) frappe.boot.hivefirm_settings = fresh;
        });
    };

    frappe.realtime.on('hivefirm_settings_changed', function() {
        hivefirm.settings.refresh();
        frappe.show_alert({message: __('Налаштування змінено, оновіть форму'), indicator: 'orange'});
    });
})();
