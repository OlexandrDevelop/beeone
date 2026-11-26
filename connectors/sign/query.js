// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE
//
// HTTP for jkurwa (the time stamps, OCSP, CMP of the ЦСК): query(method, url, headers, payload, cb(body, status)).

"use strict";

const http = require("http");
const https = require("https");

const TIMEOUT_MS = 20000;

function query(method, toUrl, headers, payload, cb) {
  let parsed;
  try {
    parsed = new URL(toUrl);
  } catch (error) {
    cb(null, 599);
    return;
  }
  const module = parsed.protocol === "https:" ? https : http;
  const req = module.request(
    { method, hostname: parsed.hostname, port: parsed.port || undefined, path: parsed.pathname + parsed.search, headers, timeout: TIMEOUT_MS },
    (res) => {
      const chunks = [];
      res.on("data", (chunk) => chunks.push(chunk));
      res.on("end", () => cb(Buffer.concat(chunks), res.statusCode));
    }
  );
  req.on("timeout", () => req.destroy(new Error("timeout")));
  req.on("error", () => cb(null, 599));
  if (payload) req.write(payload);
  req.end();
}

module.exports = { query };
