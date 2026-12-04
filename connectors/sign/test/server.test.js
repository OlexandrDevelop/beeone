// The signing service on the test keys of jkurwa (self-signed certificates): sign → unwrap gives the data and the signer,
// the transport container for ДПС is decrypted by the recipient key, the token and the key password are checked.

"use strict";

const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const path = require("path");
const { makeServer } = require("../server");

const DATA = path.join(__dirname, "fixtures");
const asset = (name) => fs.readFileSync(path.join(DATA, name)).toString("base64");
const TOKEN = "test-token";
// the test certificates are valid 2017–2023: the signing time must fall in it
const TIME = 1540236305;

let server, base;

test.before(async () => {
  server = makeServer(TOKEN);
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  base = `http://127.0.0.1:${server.address().port}`;
});

test.after(() => server.close());

async function call(route, body, token = TOKEN) {
  const res = await fetch(base + route, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Sign-Token": token },
    body: JSON.stringify(body),
  });
  return { status: res.status, body: await res.json() };
}

const signer = { key: asset("PRIV1.cer"), certs: [asset("SELF_SIGNED1.cer")] };
const xml = Buffer.from('<?xml version="1.0" encoding="windows-1251"?><DECLAR/>').toString("base64");

test("health needs no token, the rest does", async () => {
  const health = await fetch(base + "/health").then((res) => res.json());
  assert.equal(health.ok, true);
  const refused = await call("/sign", { ...signer, data: xml }, "wrong");
  assert.equal(refused.status, 401);
});

test("key-info lists the certificate of the key", async () => {
  const { status, body } = await call("/key-info", signer);
  assert.equal(status, 200, JSON.stringify(body));
  assert.equal(body.certificates.length, 1);
  assert.equal(body.certificates[0].has_key, true);
  assert.ok(body.certificates[0].der);
});

test("a signed message unwraps to the same data and names the signer", async () => {
  const signed = await call("/sign", { ...signer, data: xml, time: TIME });
  assert.equal(signed.status, 200, JSON.stringify(signed.body));
  const opened = await call("/unwrap", { data: signed.body.signed });
  assert.equal(opened.status, 200, JSON.stringify(opened.body));
  assert.equal(opened.body.content, xml);
  assert.ok(opened.body.steps.some((step) => step.signed && step.signer));
});

test("the transport container is opened by the key of the recipient", async () => {
  // the signing key and the encryption key of the sender, as a Key-6.dat holds them
  const sender = { key: [asset("PRIV1.cer"), asset("Key40A0.cer")], certs: [asset("SELF_SIGNED1.cer"), asset("SELF_SIGNED_ENC_40A0.cer")] };
  const sealed = await call("/envelope", {
    ...sender, data: xml, time: TIME, filename: "26590000000000J0200126100000000111220262659.xml", edrpou: "12345678",
    recipient_cert: asset("SELF_SIGNED_ENC_6929.cer"),
  });
  assert.equal(sealed.status, 200, JSON.stringify(sealed.body));
  const opened = await call("/unwrap", {
    data: sealed.body.container, key: asset("Key6929.cer"), certs: [asset("SELF_SIGNED_ENC_6929.cer"), asset("SELF_SIGNED_ENC_40A0.cer")],
  });
  assert.equal(opened.status, 200, JSON.stringify(opened.body));
  assert.equal(opened.body.content, xml);
  const transport = opened.body.steps.find((step) => step.transport);
  assert.equal(transport.headers.EDRPOU, "12345678");
  assert.ok(opened.body.steps.some((step) => step.encrypted));
});

test("a wrong password of the key container is a 400, not a crash", async () => {
  const { status, body } = await call("/key-info", { key: asset("STORE_A040.dat"), password: "wrong" });
  assert.equal(status, 400);
  assert.ok(body.error);
});
