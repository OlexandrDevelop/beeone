// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE
(() => {
    frappe.provide("beeone_app");
    const MASK = "••••";
    function mask(value, key = "") {
        if (/pass|pswd|pin|token|secret|authorization|(^|_)key$/i.test(key)) return MASK;
        if (/^(pan|card_number)$/i.test(key)) return "**** " + String(value).replace(/\D/g, "").slice(-4);
        if (Array.isArray(value)) return value.map(x => mask(x));
        if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, mask(v, k)]));
        if (typeof value === "string") return value.replace(/\b(Bearer|Basic|Digest)\s+[^\n]*/gi, "$1 " + MASK)
            .replace(/\b(?:\d[ -]?){12,15}(\d{4})\b/g, "**** $1");
        return value;
    }
    beeone_app.POSLogClient = class {
        constructor(context) {
            this.context = context;
            this.session_id = crypto.randomUUID();
            this.seq = 0;
            // Each tab owns its buffer; pending buffers of closed tabs are replayed as separate sessions.
            this.key = "hf.pos.log." + this.session_id;
            this.queue = [];
            this.sending = false;
            this.listeners = [];
            this.heartbeat = setInterval(() => { try { localStorage.setItem(this.key + ".live", String(Date.now())); } catch (_) {} }, 3000);
            try { localStorage.setItem(this.key + ".live", String(Date.now())); } catch (_) {}
            this.listen(window, "online", () => { this.emit("session.online"); this.flush(); });
            this.listen(window, "offline", () => this.emit("session.offline"));
            this.listen(document, "visibilitychange", () => this.emit("session.visibility", { state: document.visibilityState }));
            this.listen(window, "error", e => this.emit("session.error", { message: e.message, stack: e.error && e.error.stack }, "error"));
            this.listen(window, "unhandledrejection", e => this.emit("session.error", { message: String(e.reason), stack: e.reason && e.reason.stack }, "error"));
            this.listen(window, "pagehide", () => this.close());
            this.timer = setInterval(() => { this.flush(); this.replay(); }, 2000);
            this.emit("session.open", { screen: [screen.width, screen.height], browser: navigator.userAgent });
            this.replay();
        }
        listen(target, name, fn) { target.addEventListener(name, fn); this.listeners.push([target, name, fn]); }
        persist() {
            if (this.persist_pending) return;
            this.persist_pending = true;
            Promise.resolve().then(() => {
                this.persist_pending = false;
                try { localStorage.setItem(this.key, JSON.stringify(this.queue)); } catch (_) { /* cash desk remains usable */ }
            });
        }
        emit(event, data = {}, level = "info", duration_ms = 0) {
            this.queue.push({ ...this.context(), session_id: this.session_id, seq: ++this.seq,
                client_time: new Date().toISOString(), source: "page", event, data: mask(data), level, duration_ms,
                client: navigator.userAgent });
            if (this.queue.length > 5000) {
                const count = this.queue.length - 4999;
                this.queue.splice(0, count);
                this.queue.push({ ...this.context(), session_id: this.session_id, seq: ++this.seq,
                    client_time: new Date().toISOString(), source: "page", event: "log.dropped", level: "warning", data: { count } });
            }
            this.persist();
            if (level === "error") this.urgent = true;
            if (level === "error" || this.queue.length >= 50) this.flush();
        }
        async send(events) {
            const response = await frappe.call({ method: "beeone_app.retail.pos_log.write", args: { events }, silent: true });
            return response && response.message && response.message.written === events.length;
        }
        async flush() {
            if (this.sending || navigator.onLine === false || !this.queue.length) return;
            this.sending = true;
            const batch = this.urgent ? this.queue.filter(e => e.level === "error").slice(0, 50) : this.queue.slice(0, 50);
            this.urgent = false;
            try {
                if (await this.send(batch)) {
                    const ids = new Set(batch.map(e => e.seq));
                    this.queue = this.queue.filter(e => !ids.has(e.seq));
                    this.persist();
                }
            } catch (_) { /* retry after connectivity returns */ }
            finally { this.sending = false; if (this.urgent) this.flush(); }
        }
        async replay() {
            // Never consume another live tab's queue. A marker is cleared on normal close;
            // stale sessions can be replayed after a reload once their heartbeat expires.
            if (this.replaying || navigator.onLine === false) return;
            this.replaying = true;
            try {
                const keys = Object.keys(localStorage).filter(k => k.startsWith("hf.pos.log.") && k !== this.key && !k.endsWith(".live"));
                for (const key of keys) {
                    if (Date.now() - Number(localStorage.getItem(key + ".live") || 0) < 10000) continue;
                    let pending = JSON.parse(localStorage.getItem(key) || "[]");
                    while (pending.length && navigator.onLine !== false) {
                        const batch = pending.slice(0, 50);
                        if (!await this.send(batch)) break;
                        pending = pending.slice(batch.length);
                        localStorage.setItem(key, JSON.stringify(pending));
                    }
                    if (!pending.length) { localStorage.removeItem(key); localStorage.removeItem(key + ".live"); }
                }
            } catch (_) { /* storage/network errors must not interrupt selling */ }
            finally { this.replaying = false; }
        }
        close() {
            this.emit("session.close");
            clearInterval(this.timer);
            clearInterval(this.heartbeat);
            this.listeners.forEach(([target, name, fn]) => target.removeEventListener(name, fn));
            try { localStorage.removeItem(this.key + ".live"); } catch (_) { /* optional storage */ }
            this.flush();
        }
    };
})();
