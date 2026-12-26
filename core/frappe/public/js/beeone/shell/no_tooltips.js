// Tooltips of the application (user 2026-12-16: "a tooltip for every button, always in Ukrainian"; it replaces the
// "no tooltips" rule of 2026-11-23). One look for every button of the platform and of the apps:
// - the native tooltip of a `title` attribute is not used (it is slow, unstyled and shows English titles): the text
//   moves to `aria-label` (a screen reader reads it) for the page as it is and for every element added later;
// - Bootstrap tooltips (`$(...).tooltip()`) and the platform tooltip (`frappe.ui.Tooltip`) are not shown;
// - one floating tip (#bo-tip) shows the name of the button under the pointer (or the focused one): `data-bo-tip`,
//   else `aria-label`, else its visible text — passed through the translation once more, and shown only when it reads
//   in the language of the interface (a text with Latin words and no translation is not shown — see `is_local`).
import "./tip_filter.js";

(function () {
	const TARGETS =
		"button, [role=button], [role=tab], [role=menuitem], [role=switch], .btn, a.btn, a.dropdown-item, a[class*='bo-'], [data-bo-tip], summary, [aria-label], [data-original-title], [data-tooltip], .indicator-pill";
	const DELAY = 400;
	const FILTER = window.beeone_tip_filter;

	const strip = (el) => {
		const title = el.getAttribute("title");
		if (title === null) return;
		if (title && !el.hasAttribute("aria-label") && !el.hasAttribute("aria-labelledby")) el.setAttribute("aria-label", title);
		el.removeAttribute("title");
	};
	const sweep = (root) => {
		if (root.nodeType !== 1) return;
		if (root.hasAttribute("title")) strip(root);
		root.querySelectorAll("[title]").forEach(strip);
	};

	if ($.fn && $.fn.tooltip) {
		const noop = function () {
			return this;
		};
		noop.Constructor = $.fn.tooltip.Constructor;
		$.fn.tooltip = noop;
	}
	const silence_component = () => {
		const T = frappe.ui && frappe.ui.Tooltip;
		if (T && !T.prototype.bo_silenced) {
			T.prototype.schedule = function () {};
			T.prototype.show = function () {};
			T.prototype.bo_silenced = true;
		}
	};

	function label_of(el) {
		let text =
			el.getAttribute("data-bo-tip") ||
			el.getAttribute("aria-label") ||
			el.getAttribute("data-original-title") ||
			el.getAttribute("data-tooltip") ||
			"";
		if (!text) {
			const by = el.getAttribute("aria-labelledby");
			const ref = by && document.getElementById(by.split(" ")[0]);
			text = ref ? ref.textContent : el.innerText || el.textContent || "";
		}
		text = String(text).replace(/\s+/g, " ").trim();
		if (!text || text.length > 120) return "";
		const shown = FILTER.allowed(text, typeof __ === "function" ? __ : null);
		if (!shown) (window.beeone_tip_missing = window.beeone_tip_missing || new Set()).add(text);
		return shown;
	}

	let tip = null;
	let timer = null;
	let current = null;

	function el_tip() {
		if (!tip) {
			tip = document.createElement("div");
			tip.id = "bo-tip";
			tip.setAttribute("role", "tooltip");
			document.body.appendChild(tip);
		}
		return tip;
	}

	function place(target) {
		const t = el_tip();
		const r = target.getBoundingClientRect();
		const w = t.offsetWidth;
		const h = t.offsetHeight;
		let top = r.bottom + 8;
		if (top + h > window.innerHeight - 4) top = r.top - h - 8; // no room below: above the button
		let left = r.left + r.width / 2 - w / 2;
		left = Math.max(6, Math.min(left, window.innerWidth - w - 6));
		t.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px)`;
	}

	function show(target) {
		const text = label_of(target);
		if (!text || !document.body.contains(target)) return;
		const t = el_tip();
		t.textContent = text;
		t.classList.remove("is-on");
		place(target);
		t.classList.add("is-on");
		target.setAttribute("aria-describedby", "bo-tip");
	}

	function hide() {
		clearTimeout(timer);
		timer = null;
		if (current) current.removeAttribute("aria-describedby");
		current = null;
		if (tip) tip.classList.remove("is-on");
	}

	function arm(target) {
		if (target === current) return;
		hide();
		current = target;
		timer = setTimeout(() => current === target && show(target), DELAY);
	}

	const target_of = (node) => {
		let el = node && node.closest ? node.closest(TARGETS) : null;
		while (el && !label_of(el)) el = el.parentElement && el.parentElement.closest(TARGETS); // the nearest one with a tip to show
		return el && !el.closest("#bo-tip") ? el : null;
	};

	const start = () => {
		silence_component();
		sweep(document.body);
		new MutationObserver((records) => {
			for (const r of records) {
				if (r.type === "attributes") strip(r.target);
				else r.addedNodes.forEach(sweep);
			}
			if (current && !document.body.contains(current)) hide();
		}).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["title"] });

		// the pointer of a mouse or a pen; touch screens get no tips (a tap is the action itself)
		document.addEventListener("pointerover", (e) => {
			if (e.pointerType === "touch") return;
			const el = target_of(e.target);
			if (el) arm(el);
			else if (current && !current.contains(e.target)) hide();
		});
		document.addEventListener("pointerout", (e) => {
			if (current && (!e.relatedTarget || !current.contains(e.relatedTarget))) hide();
		});
		document.addEventListener("focusin", (e) => {
			// T-3119: a touch screen has no tips, and a window or dialog that takes the focus when it opens is not a button
			// (its tip repeated the title under the first-run dialog)
			if (window.matchMedia && window.matchMedia("(pointer: coarse)").matches) return;
			const el = target_of(e.target);
			if (el && el.matches(":focus-visible") && !el.matches(".bo-win, [role=dialog], [role=alertdialog], .modal")) arm(el);
		});
		["pointerdown", "keydown", "scroll", "wheel", "focusout"].forEach((k) => document.addEventListener(k, hide, true));
		window.addEventListener("blur", hide);
	};
	if (document.body) start();
	else document.addEventListener("DOMContentLoaded", start);
})();
