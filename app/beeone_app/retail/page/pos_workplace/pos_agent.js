// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// The client of the cash program for the cashier workplace (docs/роздріб/програма-каси.md «Зв'язок зі сторінкою РМК»,
// «Команди програми»; the program of ROZ-308 — agent/server/server.go). The program listens on 127.0.0.1:17917…17927:
// the page takes the first port that answers `status`, pairs with a one-time key of the server
// (beeone_app.retail.agent.pairing_token → POST /v1/pair) and sends every command with the session key of the answer
// (header X-HiveFirm-Session). The session key is kept in the browser: a new pairing is a new record «Програма каси».
// Every call is an event of the journal of the cash desk (agent.probe, agent.pair, agent.http); the event channel
// /v1/events gives the scans of COM scanners, the state of the device and the progress of printing.
(() => {
	frappe.provide("beeone_app");
	const FIRST_PORT = 17917;
	const LAST_PORT = 17927;
	const SESSION_KEY = "hf.pos_agent.session";
	const PORT_KEY = "hf.pos_agent.port";
	// ms: a probe of one port; a command; a fiscal operation (the device timeout of the program is 30 s per request,
	// a receipt reads Tax and Pay first and may check the tape after a lost answer)
	const TIMEOUT = { probe: 1500, status: 8000, pair: 30000, command: 45000, fiscal: 120000 };
	const NOT_RUNNING = "Програма каси не відповідає: перевірте, що її запущено";

	class AgentError extends Error {
		constructor(message, extra) {
			super(message);
			this.agent = true;
			Object.assign(this, extra || {});
		}
	}

	const store = {
		get(key) {
			try {
				return localStorage.getItem(key);
			} catch (e) {
				return null;
			}
		},
		set(key, value) {
			try {
				if (value == null) localStorage.removeItem(key);
				else localStorage.setItem(key, String(value));
			} catch (e) {
				/* the cash desk stays usable without the storage */
			}
		},
	};

	beeone_app.POSAgent = class {
		constructor() {
			this.context = {};
			this.port = Number(store.get(PORT_KEY)) || null;
			this.session = store.get(SESSION_KEY) || null;
			this.listeners = {};
			this.socket = null;
			this.connecting = null;
		}

		// ctx: { pos_register(), logger() } of the page
		configure(ctx) {
			this.context = ctx || {};
		}

		emit(event, data, level, duration_ms) {
			const logger = this.context.logger && this.context.logger();
			if (logger) logger.emit(event, data, level, duration_ms);
		}

		on(type, fn) {
			(this.listeners[type] = this.listeners[type] || []).push(fn);
		}

		trigger(type, data) {
			for (const fn of this.listeners[type] || []) {
				try {
					fn(data);
				} catch (e) {
					/* a listener never breaks the channel */
				}
			}
		}

		headers(json) {
			const out = {};
			if (json) out["Content-Type"] = "application/json";
			if (this.session) out["X-HiveFirm-Session"] = this.session;
			const version = frappe.boot && frappe.boot.versions && frappe.boot.versions.beeone_app;
			if (version) out["X-HiveFirm-Server-Version"] = String(version);
			return out;
		}

		// one HTTP request to the program: { status, body } or AgentError { unreachable } when nothing answered
		async request(port, path, body, timeout) {
			const ctrl = new AbortController();
			const timer = setTimeout(() => ctrl.abort(), timeout);
			try {
				const r = await fetch(`http://127.0.0.1:${port}/v1/${path}`, {
					method: body === undefined ? "GET" : "POST",
					headers: this.headers(body !== undefined),
					body: body === undefined ? undefined : JSON.stringify(body),
					signal: ctrl.signal,
					cache: "no-store",
					credentials: "omit",
				});
				let answer = {};
				try {
					answer = await r.json();
				} catch (e) {
					/* not JSON: not the program */
				}
				return { status: r.status, body: answer || {} };
			} catch (e) {
				throw new AgentError(__(NOT_RUNNING), { unreachable: true, timeout: ctrl.signal.aborted, port });
			} finally {
				clearTimeout(timer);
			}
		}

		// the port of the program: the remembered one first, then 17917…17927 at once, the first that answered `status`
		async find() {
			if (this.port) {
				const known = await this.probe(this.port);
				if (known && known.ok) return known;
			}
			const started = performance.now();
			const ports = [];
			for (let p = FIRST_PORT; p <= LAST_PORT; p++) ports.push(p);
			const answers = await Promise.all(ports.map((p) => this.probe(p)));
			const found = answers.find((a) => a && a.ok);
			const refused = answers.find((a) => a && !a.ok);
			const duration = Math.round(performance.now() - started);
			if (found) {
				this.emit("agent.probe", { port: found.port, result: "found", version: found.status.version, paired: found.status.paired,
					authorized: found.status.authorized }, "info", duration);
				return found;
			}
			this.set_port(null);
			if (refused) {
				this.emit("agent.probe", { port: refused.port, result: refused.error, message: refused.message }, "warning", duration);
				throw new AgentError(refused.message || __(NOT_RUNNING), { code: refused.error, answered: true });
			}
			this.emit("agent.probe", { ports: `${FIRST_PORT}-${LAST_PORT}`, result: "not_running" }, "warning", duration);
			throw new AgentError(__(NOT_RUNNING), { unreachable: true });
		}

		async probe(port) {
			let r;
			try {
				r = await this.request(port, "status", undefined, port === this.port ? TIMEOUT.status : TIMEOUT.probe);
			} catch (e) {
				return null;
			}
			const b = r.body;
			if (r.status === 200 && typeof b.version === "string" && "paired" in b) {
				this.set_port(port);
				return { ok: true, port, status: b };
			}
			// the program of another site («Сайт не має доступу до програми каси»)
			if (b && b.ok === false && b.error) return { ok: false, port, error: b.error, message: b.message };
			return null;
		}

		set_port(port) {
			if (!port) this.ready = null;
			this.port = port;
			store.set(PORT_KEY, port);
		}

		set_session(session) {
			if (!session) this.ready = null;
			this.session = session;
			store.set(SESSION_KEY, session);
		}

		// the program found and paired with this page: the answer of `status` with the session key (once; a lost program
		// or a refused key searches and pairs again)
		connect() {
			if (this.ready && this.port && this.session) return Promise.resolve(this.ready);
			if (!this.connecting) {
				this.connecting = this._connect().finally(() => (this.connecting = null));
			}
			return this.connecting;
		}

		async _connect() {
			const found = await this.find();
			let status = found.status;
			if (!status.authorized) {
				await this.pair();
				status = (await this.find()).status;
			}
			this.ready = status;
			this.listen();
			// the device answered, but none of the operator values fitted: asked once, the program registers the device then
			if (status.credentials_required && !this.asked && (await this.ask_credentials())) {
				status = (await this.find()).status;
				this.ready = status;
			}
			return status;
		}

		// a one-time key of the server (5 min, the cashier of this register) exchanged by the program for its own key
		async pair() {
			const pos_register = this.context.pos_register && this.context.pos_register();
			if (!pos_register) throw new AgentError(__("Сторінку не сполучено з програмою каси"), { code: "session", answered: true });
			const started = performance.now();
			let token;
			try {
				token = (await frappe.call({ method: "beeone_app.retail.agent.pairing_token", args: { pos_register }, type: "POST", silent: true })).message;
			} catch (e) {
				this.emit("agent.pair", { result: "token_refused" }, "error");
				throw new AgentError(__("Сполучення з програмою каси не вдалося: сервер не видав ключ сполучення"), { code: "pair", answered: true });
			}
			this.set_session(null);
			const r = await this.request(this.port, "pair", { token }, TIMEOUT.pair);
			const duration = Math.round(performance.now() - started);
			if (r.status !== 200 || !r.body.session) {
				this.emit("agent.pair", { port: this.port, result: r.body.error || r.status, message: r.body.message }, "error", duration);
				throw new AgentError(r.body.message || __("Сполучення з програмою каси не вдалося"), { code: r.body.error || "pair", answered: true });
			}
			this.set_session(r.body.session);
			this.emit("agent.pair", { port: this.port, result: "paired", agent_id: r.body.agent_id }, "info", duration);
			return r.body;
		}

		// a command of the program; a refused session key pairs again once, a lost program is searched at the next command
		async call(command, body, timeout) {
			await this.connect();
			let r = await this.send(command, body, timeout);
			if (r.status === 401 && r.body.error === "session") {
				this.set_session(null);
				await this.pair();
				r = await this.send(command, body, timeout);
			}
			if (r.status === 401 && r.body.error === "credentials_required" && (await this.ask_credentials(r.body.message))) {
				r = await this.send(command, body, timeout);
			}
			if (r.status !== 200 || (r.body.ok === false && r.body.error && r.body.error !== "device_error")) {
				throw new AgentError(r.body.message || __(NOT_RUNNING), { code: r.body.error, status: r.status, answered: true, codes: r.body.codes });
			}
			return r.body;
		}

		async send(command, body, timeout) {
			const started = performance.now();
			let r;
			try {
				r = await this.request(this.port, command, body === undefined ? {} : body, timeout || TIMEOUT.command);
			} catch (e) {
				// the program stopped or moved to another port: the next command searches again
				this.set_port(null);
				this.emit("agent.http", { command, result: e.timeout ? "timeout" : "unreachable", port: e.port }, "error",
					Math.round(performance.now() - started));
				throw e;
			}
			const b = r.body || {};
			const failed = r.status !== 200 || b.ok === false;
			this.emit("agent.http", { command, code: r.status, result: failed ? b.error || "error" : "ok", message: failed ? b.message : undefined,
				task_id: body && body.task ? body.task.task_id : undefined, no: b.no, pending: b.pending, recovered: b.recovered },
				failed ? (r.status === 401 && b.error === "session" ? "warning" : "error") : "info", Math.round(performance.now() - started));
			return r;
		}

		// the factory values of the operator did not fit: the cashier or the manager enters them once
		ask_credentials(message) {
			this.asked = true;
			return new Promise((resolve) => {
				let done = false;
				const d = new frappe.ui.Dialog({
					title: __("Оператор апарата"),
					fields: [
						{ fieldname: "operator", fieldtype: "Int", label: __("Номер оператора апарата"), default: 1, reqd: 1 },
						{ fieldname: "password", fieldtype: "Password", label: __("Пароль оператора апарата") },
					],
					primary_action_label: __("Зберегти"),
					primary_action: async (v) => {
						const st = await this.send("device/credentials", { operator: v.operator, password: v.password || "" }).catch(() => null);
						if (st && st.status === 200) {
							done = true;
							d.hide();
							resolve(true);
						} else d.set_message((st && st.body.message) || __(NOT_RUNNING));
					},
				});
				d.set_message(message || __("Введіть номер і пароль оператора апарата"));
				d.onhide = () => !done && resolve(false);
				d.show();
			});
		}

		// the event channel: scan (COM scanner), device, progress
		listen() {
			if (this.socket || !this.session || !this.port || typeof WebSocket === "undefined") return;
			let socket;
			try {
				socket = new WebSocket(`ws://127.0.0.1:${this.port}/v1/events?session=${encodeURIComponent(this.session)}`);
			} catch (e) {
				return;
			}
			this.socket = socket;
			socket.onmessage = (m) => {
				let event;
				try {
					event = JSON.parse(m.data);
				} catch (e) {
					return;
				}
				if (event && event.type) this.trigger(event.type, event);
			};
			socket.onclose = () => {
				if (this.socket === socket) this.socket = null;
			};
		}

		// ------------------------------------------------------------ commands of the program

		async status() {
			await this.connect();
			return (await this.find()).status;
		}

		discover() {
			return this.call("discover", {});
		}

		// the tables Tax and Pay of the device for prepare of a receipt
		tables() {
			return this.call("fiscal/tables", {}, TIMEOUT.fiscal);
		}

		// a client task of the server (ROZ-307): the envelope for accept / confirm_fiscal, also when the device refused it
		run(task) {
			if (!task || !task.operation) return Promise.reject(new AgentError(__("Неприпустиме завдання для апарата"), { answered: true }));
			return this.call(`fiscal/${task.operation}`, { task }, TIMEOUT.fiscal);
		}

		drawer() {
			return this.call("drawer/open", {});
		}

		diagnostics() {
			return this.call("diagnostics", {}, TIMEOUT.fiscal);
		}
	};

	beeone_app.pos_agent = new beeone_app.POSAgent();
})();
