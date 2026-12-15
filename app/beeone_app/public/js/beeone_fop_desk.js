// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

/**
 * Simple mode of the sole proprietor (T-2904): the desktop «Мій ФОП» fills the screen (the class bo-fop-desk of the body
 * switches on beeone_fop_desk.css) and the pages of the mode open on the whole screen, not as a window over the desktop.
 * The shell has no flag «full screen» of a page, so a new window of such a page is maximized with the shell's own
 * toggle_max (one maximized window makes the whole desk maximized, as the user's button does); core is not changed.
 */
(function () {
	"use strict";

	const PAGES = ["fop-invoice", "fop-income", "fop-taxes", "fop-reports", "fop-bank"];

	const active = () => !!(window.frappe && frappe.boot && frappe.boot.beeone_fop_mode);

	function maximize(el) {
		const key = el.dataset && el.dataset.key;
		const shell = window.beeone && beeone.shell && beeone.shell.windows;
		if (!key || !shell || !PAGES.includes(key)) return;
		const win = shell.wins && shell.wins.map.get(key);
		if (win && win.state === "normal") shell.toggle_max(key);
	}

	function start() {
		if (!active()) return;
		document.body.classList.add("bo-fop-desk");
		new MutationObserver((records) => {
			records.forEach((r) =>
				r.addedNodes.forEach((n) => {
					if (n.nodeType === 1 && n.classList.contains("bo-win")) maximize(n);
				})
			);
		}).observe(document.body, { childList: true, subtree: true });
	}

	if (document.body) start();
	else document.addEventListener("DOMContentLoaded", start);
})();
