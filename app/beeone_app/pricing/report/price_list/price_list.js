// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// The filters are those of price_list.json; the form fills the price types (docs/ціноутворення/прайс-лист.md
// «Види цін»): the sale price type of the user, else the main one of the settings, else the first price type.
frappe.query_reports["Price List"] = {
    onload(report) {
        if ((report.get_filter_value("price_types") || []).length) return;
        frappe
            .xcall("beeone_app.pricing.report.price_list.price_list.default_price_types")
            .then((types) => types && types.length && report.set_filter_value("price_types", types));
    },
};
