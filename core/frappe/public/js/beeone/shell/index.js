// Desktop shell of beeone: start, layout storage, favourites, history (docs/platform/SHELL.md).
import * as W from "./windows.js";
import * as P from "./panel.js";
import { desk } from "./desk.js";

frappe.provide("beeone.shell");

const SAVE_METHOD = "frappe.beeone.shell.save_layout";
const MAX_RECENT = 20;
const MAX_FAV = 40;
let save_timer = null;
let dirty = false;
// the parts of the layout changed here since the last save (frappe.beeone.shell.LAYOUT_PARTS): the server replaces only
// them, so a browser that moved a window does not overwrite the widgets another browser of the user added
const changed = new Set();

// a window of a page may be tracked before its title is known: then the label is the raw route (a slug).
// Use the name the app gave the command, else the (translated) title of the Page.
function recent_label(route, label) {
	const slug = route.join("/");
	if (label && label !== slug && label !== route[0]) return label;
	const page = window.locals && locals.Page && locals.Page[route[0]];
	return W.label_of(route) || (page && page.title && __(page.title)) || label || slug;
}

function state_to_layout() {
	const st = beeone.shell.state;
	return { v: 1, ...W.snapshot(), widgets: st.widgets || [], has_widgets: !!st.has_widgets, favorites: st.favorites || [], recent: st.recent || [], accent: st.accent || "cobalt" };
}

// the shared demo user (T-3096): every visitor works under one user, so the desk is kept in this browser, not on the server
const LOCAL_KEY = "beeone_shell_layout:demo";
function local_layout() {
	return !!(frappe.boot.beeone_demo && frappe.boot.beeone_demo.local_layout);
}
function read_local() {
	try {
		return JSON.parse(localStorage.getItem(LOCAL_KEY)) || null;
	} catch (e) {
		return null;
	}
}

function flush(keep) {
	if (!dirty) return;
	dirty = false;
	clearTimeout(save_timer);
	save_timer = null;
	const layout = JSON.stringify(state_to_layout());
	if (local_layout()) {
		changed.clear();
		try {
			localStorage.setItem(LOCAL_KEY, layout);
		} catch (e) {
			// the storage is full or off: the desk lives until the page is closed
		}
		return;
	}
	const sent = [...changed];
	changed.clear();
	const parts = JSON.stringify(sent);
	if (keep) {
		// the page is going away: fetch with keepalive finishes after it
		fetch("/api/method/" + SAVE_METHOD, {
			method: "POST",
			keepalive: true,
			headers: { "Content-Type": "application/x-www-form-urlencoded", "X-Frappe-CSRF-Token": frappe.csrf_token, Accept: "application/json" },
			body: "layout=" + encodeURIComponent(layout) + "&parts=" + encodeURIComponent(parts),
		}).catch(() => {});
		return;
	}
	frappe
		.xcall(SAVE_METHOD, { layout, parts })
		.then((saved) => adopt(saved))
		.catch(() => {
			sent.forEach((p) => changed.add(p));
			dirty = true;
		});
}

// take the parts of the saved layout another browser of the user changed (not the ones changed here and not saved yet)
function adopt(saved) {
	if (!saved) return;
	const st = beeone.shell.state;
	if (!changed.has("widgets") && JSON.stringify(saved.widgets || []) !== JSON.stringify(st.widgets || [])) {
		st.widgets = saved.widgets || [];
		st.has_widgets = !!(saved.has_widgets || st.widgets.length);
		desk.render();
		desk.refresh(true);
	}
	if (!changed.has("favorites")) st.favorites = saved.favorites || [];
	if (!changed.has("accent") && saved.accent && saved.accent !== st.accent) {
		st.accent = saved.accent;
		document.body.dataset.boAccent = st.accent;
	}
}

Object.assign(beeone.shell, {
	active: false,
	sections: [],
	catalog: null,
	state: { widgets: [], has_widgets: false, favorites: [], recent: [], accent: "cobalt" },
	windows: W,
	desktop_routes: W.desktop_routes,
	taskbar: P.taskbar,
	desk,
	host: W.host,
	adopt_renamed: W.adopt_renamed,
	scroll_parent: W.scroll_parent,
	add_context_chip: P.add_context_chip,
	open_search: P.open_search,
	close_panel: P.close_panel,

	// open a route as a window: beeone.shell.open(["List", "Item"]) or beeone.shell.open("Form/Item/ITEM-1")
	open(route) {
		route = typeof route === "string" ? route.replace(/^\/?(desk\/)?/, "").split("/").filter(Boolean) : route;
		P.open_route(route);
	},

	// part: "widgets" | "favorites" | "accent" | "windows" (the windows and the recent ones)
	save_soon(part = "windows") {
		changed.add(part);
		dirty = true;
		if (save_timer) return;
		save_timer = setTimeout(() => {
			save_timer = null;
			flush(false);
		}, 1000);
	},

	announce(text) {
		const live = document.getElementById("bo-live");
		if (live) live.textContent = text;
	},

	// history: the last windows opened by the user
	track(win) {
		if (win.parked) return;
		const st = beeone.shell.state;
		const route = win.route.map(String);
		const key = route.join("/");
		st.recent = [{ route, label: recent_label(route, win.title) }, ...(st.recent || []).filter((r) => r.route.join("/") !== key)].slice(0, MAX_RECENT);
	},

	is_fav(route) {
		const key = Array.isArray(route) ? route.join("/") : String(route);
		return (beeone.shell.state.favorites || []).some((f) => f.route.join("/") === key);
	},

	// returns true when the route is a favourite after the call
	toggle_fav(entry) {
		const st = beeone.shell.state;
		const key = entry.route.join("/");
		const had = beeone.shell.is_fav(entry.route);
		st.favorites = (st.favorites || []).filter((f) => f.route.join("/") !== key);
		if (!had) st.favorites.unshift({ route: entry.route.map(String), label: entry.label || key });
		st.favorites = st.favorites.slice(0, MAX_FAV);
		beeone.shell.save_soon("favorites");
		return !had;
	},

	set_accent(accent) {
		beeone.shell.state.accent = accent === "teal" ? "teal" : "cobalt";
		document.body.dataset.boAccent = beeone.shell.state.accent;
		beeone.shell.save_soon("accent");
	},

	reset_layout() {
		frappe.xcall("frappe.beeone.shell.reset_layout").then((layout) => {
			if (local_layout()) localStorage.removeItem(LOCAL_KEY);
			const st = beeone.shell.state;
			st.widgets = layout.widgets;
			st.has_widgets = true;
			st.accent = "cobalt";
			document.body.dataset.boAccent = "cobalt";
			[...beeone.shell.windows.wins.keys()].forEach((k) => W.close(k, true));
			desk.render();
			desk.refresh(true);
		});
	},

	// can the user open this saved route? Doctypes by permission, reports and pages by the sections
	readable(route) {
		const head = route[0];
		if (head === "Form" || head === "List" || head === "Tree") return frappe.model.can_read(route[1]);
		const ok = (beeone.shell.sections || []).some((s) =>
			s.commands.some((c) => (c.type === "report" && head === "query-report" && c.target === route[1]) || (c.type === "page" && c.target === head) || (c.type === "route" && String(c.target).split("/")[0] === head))
		);
		return ok;
	},

	init() {
		const boot = frappe.boot.beeone_shell;
		if (!boot || !boot.enabled || beeone.shell.active) return;
		// `boot.setup_complete` is the authoritative site-level flag. The legacy
		// sysdefaults copy can remain 0 after automated/demo provisioning and
		// must not disable the desktop shell when the desk is already usable.
		if (frappe.boot.setup_complete === false) return;
		const sh = beeone.shell;
		sh.active = true;
		sh.sections = boot.sections;
		sh.catalog = boot.widgets;
		sh.tiles = boot.tiles || [];
		// the demo: the desk of this browser, else the start desk the server gave
		const layout = (local_layout() && read_local()) || boot.layout || {};
		sh.state = {
			widgets: layout.widgets || [],
			has_widgets: !!(layout.has_widgets || (layout.widgets || []).length),
			favorites: layout.favorites || [],
			recent: (layout.recent || []).map((r) => ({ ...r, label: recent_label(r.route, r.label) })),
			accent: layout.accent || "cobalt",
		};
		document.body.classList.add("bo-shell");
		document.body.dataset.boAccent = sh.state.accent;
		beeone.ui.inject_icons();
		P.build();
		P.init_taskbar();
		P.init_keys();
		P.paint_theme_icon();
		P.payment_notice();
		P.demo_banner();
		P.trial_banner();
		P.trial_paid_return();
		W.init_pointer();
		const small = () => document.body.classList.toggle("bo-compact", window.innerWidth < 900 || window.innerHeight < 560);
		small();
		desk.render();
		desk.on_visibility();
		desk.refresh(true);
		document.getElementById("bo-desk-bg").addEventListener("click", (e) => desk.on_click(e));
		window.addEventListener("pagehide", () => flush(true));
		document.addEventListener("visibilitychange", () => {
			if (document.visibilityState === "hidden") return flush(true);
			// back in this tab: the widgets and favourites another browser of the user saved meanwhile
			if (local_layout()) return;
			frappe.xcall("frappe.beeone.shell.get_saved_layout").then(adopt).catch(() => {});
		});
		// a desktop route (no window) clears the active window
		frappe.router.on("change", () => {
			if (!W.is_window_route(frappe.get_route())) W.blur();
			// a window route opens its window with the loader at once; the page comes when Frappe has it
			else W.pending(frappe.get_route());
		});
		// restore the saved windows: only the active one loads, the others wait parked
		const active = W.restore(layout, sh.readable);
		frappe.realtime && frappe.realtime.on("notification", refresh_bell);
		refresh_bell();
		// beeone: use get_sub_path() before router sets current_route (which is null at startup)
		const path = frappe.router.get_sub_path().split("/").filter(Boolean);
		const landing = path.length === 0 || (path[0] === "desk" && path.length === 1) || (path[0] === "app" && path.length === 1);
		// return active route for desk.js to set, or null if not landing
		return landing ? (active?.route || null) : null;
	},
});

// Boot data can be populated by Frappe's startup sequence after Application
// construction on cached desk pages. Retry once at startup; `active` keeps
// this idempotent and preserves the fast path above.
$(document).on("startup.beeone_shell", () => beeone.shell.init());

function refresh_bell() {
	frappe
		.xcall("frappe.client.get_count", { doctype: "Notification Log", filters: { for_user: frappe.session.user, read: 0 } })
		.then((count) => {
			const dot = document.querySelector("#bo-top .bo-dot-badge");
			if (dot) dot.hidden = !count;
		})
		.catch(() => {});
}
