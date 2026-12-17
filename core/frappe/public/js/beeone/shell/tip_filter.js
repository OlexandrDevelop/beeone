// What a tooltip may show (T-2942): only text that reads in the interface language. A technical name (snake_case,
// kebab-case, camelCase, a route, a dotted path) and a Latin text without a translation are never shown.
(function (root) {
	// Latin words a Ukrainian tip may keep (names and abbreviations)
	const KEEP = /^(BeeOne|PDF|XML|CSV|XLSX?|Excel|QR|IBAN|API|URL|Telegram|AI|Ctrl|Shift|Alt|Esc|Enter|Tab|Home|End|ID|SQL|M\.E\.Doc|monobank|Gemini|Creem|Email|e-mail|JSON|HTML|BAS|1C|ERP|CRM|UAH|USD|EUR|PLN|GBP)$/i;

	// one token that looks like an identifier: price_type, sales-invoice, salesInvoice, tp.price.type, /app/item
	function is_identifier(text) {
		const t = String(text).trim();
		if (!t || /\s/.test(t) || KEEP.test(t)) return false;
		return /^[\/#]?[A-Za-z][A-Za-z0-9]*([_\-.\/][A-Za-z0-9]+)+$/.test(t) || /^[a-z]+([A-Z][a-z0-9]+)+$/.test(t);
	}

	// the text reads in the interface language: Cyrillic, or only kept Latin words and figures
	function is_local(text) {
		text = String(text);
		if (/[Ѐ-ӿ]/.test(text)) return true; // Cyrillic
		const words = text.match(/[A-Za-z][A-Za-z.\-]*/g);
		return !words || words.every((w) => KEEP.test(w));
	}

	// the text of a tip after the translation `tr` was applied, or "" when it must not be shown
	function allowed(text, tr) {
		text = String(text || "").replace(/\s+/g, " ").trim();
		if (!text) return "";
		const out = typeof tr === "function" ? tr(text) : text;
		if (is_identifier(out)) return "";
		return is_local(out) ? out : "";
	}

	const api = { is_identifier, is_local, allowed };
	root.beeone_tip_filter = api;
	if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
