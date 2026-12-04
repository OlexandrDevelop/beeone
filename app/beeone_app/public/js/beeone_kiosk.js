// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Cashier mode (ROZ-302): a user with «Робоче місце касира» sees only the cashier workplace, on the whole screen,
 * without the menu, the desktop, the search and the settings (docs/роздріб/робоче-місце-касира.md «Режим касира»).
 * The server refuses everything else (beeone_app.retail.kiosk.guard); here any other route returns to the workplace
 * and the attempt is an event `kiosk.blocked` of the journal of the cash desk.
 */
(function () {
	"use strict";

	const PAGE = "pos-workplace";
	const STYLE = `
body.hf-kiosk .navbar, body.hf-kiosk header.navbar, body.hf-kiosk .page-head, body.hf-kiosk .layout-side-section,
body.hf-kiosk .footer-powered, body.hf-kiosk .web-footer, body.hf-kiosk #bo-desk-bg, body.hf-kiosk .bo-taskbar,
body.hf-kiosk .bo-rail, body.hf-kiosk .bo-panel, body.hf-kiosk .sticky-top, body.hf-kiosk .body-sidebar-container,
body.hf-kiosk .body-sidebar, body.hf-kiosk .sidebar-column { display: none !important; }
body.hf-kiosk .main-section, body.hf-kiosk .body-content, body.hf-kiosk #body { margin-left: 0 !important; padding-left: 0 !important; width: 100% !important; }
body.hf-kiosk .page-container, body.hf-kiosk .page-body, body.hf-kiosk .container, body.hf-kiosk .layout-main,
body.hf-kiosk .layout-main-section-wrapper, body.hf-kiosk .layout-main-section { max-width: none !important; width: 100% !important;
	margin: 0 !important; padding: 0 !important; }
body.hf-kiosk { overflow: hidden; }
body.hf-kiosk .main-section { margin-top: 0 !important; }
`;

	function active() {
		return !!(window.frappe && frappe.boot && frappe.boot.beeone_pos_only);
	}

	let last_blocked = { route: null, at: 0 };

	function log_blocked(route) {
		// the render and the change of the router report the same route once
		if (last_blocked.route === route && Date.now() - last_blocked.at < 2000) return;
		last_blocked = { route, at: Date.now() };
		try {
			frappe.call({
				method: "beeone_app.retail.pos_log.write",
				args: { events: [{ event: "kiosk.blocked", level: "warning", message: "Доступно лише робоче місце касира", data: { route } }] },
				freeze: false,
				error_handlers: { "*": () => {} },
			});
		} catch (e) {
			/* the journal never breaks the cash desk */
		}
	}

	function guard_route() {
		const route = frappe.get_route() || [];
		if (route[0] === PAGE) return true;
		if (route[0]) log_blocked(route.join("/"));
		frappe.set_route(PAGE);
		return false;
	}

	// The address of any other page is replaced by the workplace before the router parses it: the parse of a list or a
	// form already asks the server for the doctype (frappe.model.with_doctype), which refuses it with «Немає доступу»
	// (ROZ-04-1). The guard is set when this script loads, before the first route of the desk (Application.startup).
	function guard_router() {
		if (!window.frappe || !frappe.router || frappe.router.hf_kiosk_guard) return;
		const route = frappe.router.route;
		frappe.router.route = function (...args) {
			if (active()) {
				const sub_path = this.get_sub_path() || "";
				const first = sub_path.split("/")[0];
				if (first !== PAGE) {
					if (first) log_blocked(sub_path);
					history.replaceState(null, "", this.make_url([PAGE]));
					frappe.route_options = null;
				}
			}
			return route.apply(this, args);
		};
		frappe.router.hf_kiosk_guard = true;
	}

	function enter() {
		if (!active() || document.body.classList.contains("hf-kiosk")) return;
		document.body.classList.add("hf-kiosk");
		const style = document.createElement("style");
		style.id = "hf-kiosk-style";
		style.textContent = STYLE;
		document.head.appendChild(style);
		guard_router();
		// a route rendered without the router (a view opened directly) is replaced by the workplace as well
		const render = frappe.router.render.bind(frappe.router);
		frappe.router.render = function (...args) {
			if (!guard_route()) return;
			return render(...args);
		};
		frappe.router.on("change", guard_route);
		guard_route();
	}

	window.beeone_app = window.beeone_app || {};
	beeone_app.kiosk = { active, enter, PAGE };

	if (active()) guard_router();
	$(document).on("app_ready", enter);
	if (window.frappe && frappe.boot && frappe.router) $(enter);
})();
