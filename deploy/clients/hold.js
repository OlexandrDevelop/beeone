// BeeOne Cloud (T-2745): a request that finds no backend (both are being recreated by a Deploy) or comes to a site that
// is being migrated (sites/<site>/.beeone_migrating, migrate.sh) is held here, not failed: as soon as the site is
// migrated and a backend answers, the client is sent to the same address again (307 keeps the method and the
// body, a browser and fetch/XHR follow it by themselves). After HOLD_MS the page «BeeOne оновлюється» refreshes itself.
import fs from "fs";

const BACKENDS = ["backend", "backend2"];
const HOLD_MS = 90000;
// a marker older than this is ignored (a migration that died must not hold a site for ever)
const MARKER_MAX_MS = 30 * 60000;

function migrating(host) {
    if (!/^[a-z0-9.-]+$/.test(host)) return false;
    try {
        const st = fs.statSync(`/sites/${host}/.beeone_migrating`);
        return Date.now() - st.mtimeMs < MARKER_MAX_MS;
    } catch (e) {
        return false;
    }
}

function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

async function backendUp(host) {
    for (let i = 0; i < BACKENDS.length; i++) {
        try {
            const res = await ngx.fetch(`http://${BACKENDS[i]}:8000/api/method/ping`, { headers: { Host: host }, timeout: 2000 });
            if (res.status < 500) return true;
        } catch (e) {
            // not up yet
        }
    }
    return false;
}

async function wait(r) {
    const host = r.headersIn.host || "";
    const deadline = Date.now() + HOLD_MS;
    while (Date.now() < deadline) {
        if (!migrating(host) && (await backendUp(host))) {
            r.headersOut["Cache-Control"] = "no-store";
            r.return(307, r.variables.request_uri);
            return;
        }
        await sleep(1000);
    }
    r.headersOut["Retry-After"] = "10";
    r.headersOut["Cache-Control"] = "no-store";
    if ((r.headersIn.accept || "").indexOf("text/html") >= 0) {
        r.headersOut["Content-Type"] = "text/html; charset=utf-8";
        r.return(503, '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="10">'
            + '<title>BeeOne оновлюється</title><body style="font-family:sans-serif;text-align:center;padding-top:20vh">'
            + "<h2>BeeOne оновлюється</h2><p>Це займе хвилину. Сторінка оновиться сама.</p></body>");
    } else {
        r.headersOut["Content-Type"] = "application/json";
        r.return(503, '{"exc_type":"ServiceUnavailable","message":"BeeOne оновлюється, повторіть за хвилину"}');
    }
}

export default { wait };
