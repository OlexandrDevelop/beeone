// Tooltips of the application (user 2026-12-16: "a tooltip for every button, always in Ukrainian"; it replaces the
// "no tooltips" rule of 2026-11-23). One look for every button of the platform and of the apps:
// - the native tooltip of a `title` attribute is not used (it is slow, unstyled and shows English titles): the text
//   moves to `aria-label` (a screen reader reads it) for the page as it is and for every element added later;
// - Bootstrap tooltips (`$(...).tooltip()`) and the platform tooltip (`frappe.ui.Tooltip`) are not shown;
// - one floating tip (#bo-tip) shows the name of the button under the pointer (or the focused one): `data-bo-tip`,
//   else `aria-label`, else its visible text — passed through the translation once more, and shown only when it reads
//   in the language of the interface (a text with Latin words and no translation is not shown — see `is_local`).
(function () {
	const TARGETS =
		"button, [role=button], [role=tab], [role=menuitem], [role=switch], .btn, a.btn, a.dropdown-item, a[class*='bo-'], [data-bo-tip], summary";
	const DELAY = 400;
	// Latin words a Ukrainian tip may keep (names and abbreviations)
	const KEEP = /^(BeeOne|PDF|XML|CSV|XLSX?|Excel|QR|IBAN|API|URL|Telegram|AI|Ctrl|Shift|Alt|Esc|Enter|Tab|Home|End|ID|SQL|M\.E\.Doc|monobank|Gemini|Creem|Email|e-mail|JSON|HTML|BAS|1C|ERP|CRM|UAH|USD|EUR|PLN|GBP)$/i;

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

	// the text reads in the interface language: Cyrillic, or only kept Latin words and figures
	function is_local(text) {
		if (/[\u0400-\u04FF]/.test(text)) return true; // Cyrillic
		const words = text.match(/[A-Za-z][A-Za-z.\-]*/g);
		return !words || words.every((w) => KEEP.test(w));
	}

	function label_of(el) {
		let text = el.getAttribute("data-bo-tip") || el.getAttribute("aria-label") || "";
		if (!text) {
			const by = el.getAttribute("aria-labelledby");
			const ref = by && document.getElementById(by.split(" ")[0]);
			text = ref ? ref.textContent : el.innerText || el.textContent || "";
		}
		text = String(text).replace(/\s+/g, " ").trim();
		if (!text || text.length > 120) return "";
		const tr = typeof __ === "function" ? __(text) : text;
		if (!is_local(tr)) {
			(window.beeone_tip_missing = window.beeone_tip_missing || new Set()).add(text);
			return "";
		}
		return tr;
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
		const el = node && node.closest ? node.closest(TARGETS) : null;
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
			const el = target_of(e.target);
			if (el && el.matches(":focus-visible")) arm(el);
		});
		["pointerdown", "keydown", "scroll", "wheel", "focusout"].forEach((k) => document.addEventListener(k, hide, true));
		window.addEventListener("blur", hide);
	};
	if (document.body) start();
	else document.addEventListener("DOMContentLoaded", start);
})();
