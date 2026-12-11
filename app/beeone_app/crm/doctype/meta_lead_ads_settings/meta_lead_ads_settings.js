// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// T-2795: the test lead of the emulator goes through the same signed webhook as a real lead of Meta.
// T-2812: «Підключити Facebook» — the login of Meta and the choice of the page run in the admin of BeeOne, which brings
// the browser back here with `meta_page` (or `meta_error`); no key or token is typed on the site.
const METHODS = "beeone_app.crm.doctype.meta_lead_ads_settings.meta_lead_ads_settings.";
const META_ERRORS = {
	cancelled: __("The login of Facebook was cancelled"),
	login: __("Facebook did not confirm the login, try again"),
	no_pages: __("No Facebook page was found or chosen: the user must manage the page"),
	subscribe: __("Facebook did not subscribe the page to the leads, try again"),
};

frappe.ui.form.on("Meta Lead Ads Settings", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		if (finish_return(frm)) {
			return;
		}
		const central = (frm.doc.__onload || {}).central_available;
		if (frm.doc.mode === "central" && frm.doc.page_id) {
			frm.set_intro(
				__("Connected: {0} (since {1})", [
					frappe.utils.escape_html(frm.doc.page_name || frm.doc.page_id),
					frappe.datetime.str_to_user(frm.doc.connected_on),
				]),
				"green"
			);
			frm.add_custom_button(__("Disconnect"), () => {
				frappe.confirm(__("Leads of this page will stop coming to BeeOne. Disconnect?"), () =>
					frappe.call({ method: METHODS + "disconnect", args: { name: frm.doc.name }, freeze: true, callback: () => frm.reload_doc() })
				);
			});
		} else if (central && frm.doc.mode !== "live") {
			if (frm.doc.mode === "central") {
				frm.set_intro(__("Not connected: press «Connect Facebook»"), "orange");
			}
			frm.add_custom_button(__("Connect Facebook"), () => {
				frappe.call({
					method: METHODS + "connect_start",
					args: { name: frm.doc.name },
					freeze: true,
					callback: (r) => {
						if (r.message && r.message.url) {
							window.location.href = r.message.url;
						}
					},
				});
			}).addClass("btn-primary");
		}
		if (frm.doc.mode === "emulator" || frm.doc.mode === "central") {
			frm.add_custom_button(__("Send Test Lead"), () => {
				frappe.call({
					method: METHODS + "send_test_lead",
					args: { name: frm.doc.name },
					callback: (r) => {
						const first = ((r.message || {}).results || [])[0] || {};
						frappe.msgprint(first.lead ? __("Lead {0}: {1}", [first.lead, first.result]) : __("Not taken: {0}", [first.reason || first.result || ""]));
					},
				});
			});
		}
	},
});

function finish_return(frm) {
	// the admin of BeeOne brought the browser back: the address is cleaned so a reload does not repeat it
	const params = new URLSearchParams(window.location.search);
	const options = frappe.route_options || {};
	const page = params.get("meta_page") || options.meta_page;
	const error = params.get("meta_error") || options.meta_error;
	if (!page && !error) {
		return false;
	}
	delete options.meta_page;
	delete options.meta_error;
	window.history.replaceState(window.history.state, "", window.location.pathname);
	if (error) {
		frappe.msgprint({ message: META_ERRORS[error] || error, indicator: "red", title: __("Connect Facebook") });
		return false;
	}
	frappe.call({
		method: METHODS + "connect_finish",
		args: { name: frm.doc.name, page_id: page },
		freeze: true,
		callback: () => {
			frappe.show_alert({ message: __("Facebook page connected"), indicator: "green" });
			frm.reload_doc();
		},
	});
	return true;
}
