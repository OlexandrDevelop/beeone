/* Service worker of the mobile interface /m (T-2791): the shell is cached, the data are network first with the last
   saved answer offline (the answer carries `offline_at` so that the screen shows «Дані на ...»). Changes (POST) are
   never cached or queued. */
const VERSION = "beeone-m-1";
const SHELL = ["/m", "/assets/frappe/mobile/m.css", "/assets/frappe/mobile/m.js", "/assets/frappe/mobile/icon-192.png"];
const DATA = "/api/method/frappe.beeone.mobile.api.";

self.addEventListener("install", (event) => {
	event.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
	event.waitUntil(
		caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
			.then(() => self.clients.claim())
	);
});

self.addEventListener("fetch", (event) => {
	const request = event.request;
	if (request.method !== "GET") return;
	const url = new URL(request.url);
	if (url.origin !== location.origin) return;
	if (url.pathname.startsWith(DATA)) {
		event.respondWith(networkFirstData(request));
	} else if (url.pathname === "/m" || url.pathname === "/m/") {
		event.respondWith(fetch(request).then((r) => { const copy = r.clone(); caches.open(VERSION).then((c) => c.put("/m", copy)); return r; })
			.catch(() => caches.match("/m")));
	} else if (url.pathname.startsWith("/assets/frappe/mobile/")) {
		event.respondWith(caches.match(request).then((hit) => {
			const fresh = fetch(request).then((r) => { const copy = r.clone(); caches.open(VERSION).then((c) => c.put(request, copy)); return r; });
			return hit || fresh;
		}));
	}
});

async function networkFirstData(request) {
	const cache = await caches.open(VERSION);
	try {
		const response = await fetch(request);
		if (response.ok) await cache.put(request, response.clone());
		return response;
	} catch (e) {
		const hit = await cache.match(request);
		if (!hit) return new Response(JSON.stringify({ offline: true }), { status: 503, headers: { "Content-Type": "application/json" } });
		const body = await hit.json();
		body.offline_at = hit.headers.get("date") || null;
		return new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
	}
}

self.addEventListener("push", (event) => {
	let data = {};
	try { data = event.data ? event.data.json() : {}; } catch (e) { data = { title: "BeeOne", body: event.data && event.data.text() }; }
	event.waitUntil(self.registration.showNotification(data.title || "BeeOne", {
		body: data.body || "", tag: data.tag, icon: "/assets/frappe/mobile/icon-192.png", badge: "/assets/frappe/mobile/icon-192.png",
		data: { url: data.url || "/m" },
	}));
});

self.addEventListener("notificationclick", (event) => {
	event.notification.close();
	const url = (event.notification.data && event.notification.data.url) || "/m";
	event.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then((all) => {
		for (const c of all) { if (c.url.includes("/m") && "focus" in c) { c.navigate(url); return c.focus(); } }
		return clients.openWindow(url);
	}));
});
