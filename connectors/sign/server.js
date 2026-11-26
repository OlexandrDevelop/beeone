// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE
//
// The КЕП signing service of HiveFirm (ДСТУ 4145, jkurwa): docs/інтеграції/підпис-кеп.md.
//
// The key never stays here: every request brings the key container (Key-6.dat, .jks, .pfx), its password and the
// certificates, the service signs and forgets them. All the binary values are base64. The service listens on the internal
// network of the stack only; a request without the header `X-Sign-Token` equal to SIGN_TOKEN is refused.
//
//   GET  /health                      {ok, version}
//   POST /key-info  {key, password, certs}                → {certificates: [...]}
//   POST /sign      {key, password, certs, data, detached, tsp, role}            → {signed}
//   POST /envelope  {key, password, certs, data, filename, edrpou, recipient_cert, email, tsp, role, encode_win}
//                                                         → {container}   (sign → encrypt for ДПС → sign, transport header)
//   POST /unwrap    {data, key?, password?, certs?, tsp}  → {content, steps: [...]}  (a receipt, a signed answer)
//
// `tsp`: null (none), "signature" (CAdES-T: the signature time stamp, as ПРРО needs), "content", "all".

"use strict";

const http = require("http");
const encoding = require("encoding");
const gost89 = require("gost89");
const jk = require("jkurwa");
const query = require("./query");

const VERSION = "1.0.0";
const LIMIT = 8 * 1024 * 1024;
function algos() {
  // the name-keyed table of the hashes (the single `hash` of gost89 is the deprecated API of jkurwa)
  const algo = gost89.compat.algos();
  algo.hashes = algo.hashes || { Gost34311: algo.hash, Dstu4145le: algo.hash };
  return algo;
}
const { Certificate } = jk.models;

class BadRequest extends Error {}

function b64(value, name) {
  if (value === undefined || value === null || value === "") {
    throw new BadRequest(`${name} is required`);
  }
  return Buffer.from(String(value), "base64");
}

function list(value) {
  if (value === undefined || value === null) return [];
  return Array.isArray(value) ? value : [value];
}

function box(body, needKey = true) {
  const result = new jk.Box({ algo: algos(), query: query.query });
  if (body.key) {
    try {
      result.load({ keyBuffers: list(body.key).map((key) => b64(key, "key")), password: body.password || "" });
    } catch (error) {
      throw new BadRequest(`The key cannot be read: ${error.message}`);
    }
  } else if (needKey) {
    throw new BadRequest("key is required");
  }
  for (const cert of list(body.certs)) {
    result.load({ certPem: b64(cert, "certs") });
  }
  if (needKey && !result.keys.some((info) => info.priv)) {
    throw new BadRequest("Wrong key password or no key in the container");
  }
  if (needKey && !result.keys.some((info) => info.priv && info.cert)) {
    throw new BadRequest("No certificate for the key: pass certs");
  }
  return result;
}

function dateText(value) {
  if (!value) return null;
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

function certInfo(cert) {
  const ipn = (cert.extension && cert.extension.ipn) || {};
  const subject = cert.subject || {};
  const issuer = cert.issuer || {};
  const usage = [];
  for (const op of ["sign", "encrypt"]) {
    try {
      if (cert.canUseFor(op)) usage.push(op);
    } catch (error) {
      // a certificate without the key usage extension
    }
  }
  return {
    subject: subject.commonName || subject.organizationName || "",
    organization: subject.organizationName || "",
    title: subject.title || "",
    edrpou: ipn.EDRPOU || null,
    drfo: ipn.DRFO || null,
    serial: cert.serial ? cert.serial.toString(16) : null,
    issuer: issuer.commonName || issuer.organizationName || "",
    valid_from: dateText(cert.valid && cert.valid.from),
    valid_to: dateText(cert.valid && cert.valid.to),
    usage,
    der: cert.as_asn1().toString("base64"),
  };
}

function signerInfo(cert) {
  // the signer of an unwrapped message comes as a plain dict of jkurwa
  const ipn = (cert.extension && cert.extension.ipn) || {};
  const subject = cert.subject || {};
  const issuer = cert.issuer || {};
  return {
    subject: subject.commonName || subject.organizationName || "",
    organization: subject.organizationName || "",
    edrpou: ipn.EDRPOU || null,
    drfo: ipn.DRFO || null,
    serial: cert.serial ? cert.serial.toString(16) : null,
    issuer: issuer.commonName || issuer.organizationName || "",
    valid_from: dateText(cert.valid && cert.valid.from),
    valid_to: dateText(cert.valid && cert.valid.to),
  };
}

async function keyInfo(body) {
  const keys = box(body).keys.filter((info) => info.cert);
  return { certificates: keys.map((info) => ({ ...certInfo(info.cert), has_key: Boolean(info.priv) })) };
}

function signStep(body, tax) {
  return {
    op: "sign",
    tax,
    detached: Boolean(body.detached),
    role: body.role || undefined,
    tsp: body.tsp || undefined,
    includeChain: false,
    // the signing time, unix seconds (the tests: a certificate valid in the past); now by default
    time: body.time || undefined,
  };
}

async function run(result, content, pipe, headers) {
  const output = await result.pipe(content, pipe, headers);
  if (!output || output.error) {
    throw new BadRequest(`The signing failed: ${(output && output.error) || "no output"}`);
  }
  return Buffer.from(output);
}

async function sign(body) {
  const result = box(body);
  const signed = await run(result, b64(body.data, "data"), [signStep(body, false)]);
  return { signed: signed.toString("base64") };
}

function stamp(date = new Date()) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(date.getDate())}${pad(date.getMonth() + 1)}${date.getFullYear()}${pad(date.getHours())}${pad(date.getMinutes())}${pad(date.getSeconds())}`;
}

async function envelope(body) {
  const result = box(body);
  const recipient = Certificate.from_asn1(b64(body.recipient_cert, "recipient_cert"));
  const own = result.keys.find((info) => info.priv && info.cert).cert;
  let content = b64(body.data, "data");
  const headers = {
    CERTYPE: "UA1",
    RCV_NAME: encoding.convert((recipient.subject && recipient.subject.organizationName) || "", "cp1251"),
    PRG_TYPE: "TRANSPORT GATE",
    PRG_VER: VERSION,
    SND_DATE: stamp(),
    FILENAME: body.filename || "report.xml",
    EDRPOU: body.edrpou || ((own.extension && own.extension.ipn) || {}).EDRPOU || "",
  };
  if (body.email) headers.RCV_EMAIL = body.email;
  if (body.encode_win) {
    headers.ENCODING = "WIN";
    content = encoding.convert(content, "cp1251");
  }
  const pipe = [
    signStep(body, true),
    { op: "encrypt", forCert: recipient.as_pem(), addCert: true, tax: true, role: body.role || undefined },
    signStep(body, true),
  ];
  const container = await run(result, content, pipe, headers);
  return { container: container.toString("base64") };
}

async function unwrap(body) {
  const result = box(body, false);
  const info = await result.unwrap(b64(body.data, "data"), undefined, { tsp: body.tsp || undefined });
  const steps = (info.pipe || []).map((step) => {
    const headers = (step.transport && step.headers) || {};
    if (headers.ENCODING === "WIN") {
      for (const key of Object.keys(headers)) {
        headers[key] = encoding.convert(headers[key], "utf8", "cp1251").toString();
      }
    }
    return {
      signed: Boolean(step.signed),
      encrypted: Boolean(step.enc),
      transport: Boolean(step.transport),
      headers,
      signer: step.signed && step.cert ? signerInfo(step.cert) : null,
      verified: Boolean(step.signed && step.cert && step.cert.verified),
      signature_time: step.tokenTime ? new Date(step.tokenTime).toISOString() : null,
      signing_time: step.signingTime ? new Date(step.signingTime).toISOString() : null,
      error: step.error ? String(step.error) : null,
    };
  });
  const content = info.content ? Buffer.from(info.content) : null;
  return { content: content ? content.toString("base64") : null, steps, error: info.error ? String(info.error) : null };
}

const ROUTES = { "/key-info": keyInfo, "/sign": sign, "/envelope": envelope, "/unwrap": unwrap };

function reply(res, status, payload) {
  const text = JSON.stringify(payload);
  res.writeHead(status, { "Content-Type": "application/json; charset=utf-8", "Content-Length": Buffer.byteLength(text) });
  res.end(text);
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on("data", (chunk) => {
      size += chunk.length;
      if (size > LIMIT) {
        reject(new BadRequest("The request is too large"));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on("end", () => resolve(Buffer.concat(chunks)));
    req.on("error", reject);
  });
}

function makeServer(token = process.env.SIGN_TOKEN || "") {
  return http.createServer(async (req, res) => {
    try {
      if (req.method === "GET" && req.url === "/health") {
        return reply(res, 200, { ok: true, version: VERSION });
      }
      if (!token || req.headers["x-sign-token"] !== token) {
        return reply(res, 401, { error: "unauthorized" });
      }
      const handler = req.method === "POST" && ROUTES[req.url];
      if (!handler) {
        return reply(res, 404, { error: "not found" });
      }
      let body;
      try {
        body = JSON.parse((await readBody(req)).toString("utf8") || "{}");
      } catch (error) {
        throw new BadRequest(error instanceof BadRequest ? error.message : "The body is not JSON");
      }
      return reply(res, 200, await handler(body));
    } catch (error) {
      // the messages never carry the key or the password
      const status = error instanceof BadRequest ? 400 : 500;
      return reply(res, status, { error: error.message || String(error) });
    }
  });
}

if (require.main === module) {
  if (!process.env.SIGN_TOKEN) {
    // every call but /health is refused until the token is set
    console.error("SIGN_TOKEN is not set: the service refuses every call");
  }
  const port = Number(process.env.PORT || 8790);
  makeServer().listen(port, () => console.log(`hivefirm-sign ${VERSION} on :${port}`));
}

module.exports = { makeServer, certInfo };
