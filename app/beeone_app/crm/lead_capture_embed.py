# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Ready code of a «Форма заявок» for any site (docs/crm/автоприйом-заявок.md): a `<script>` and a plain HTML form + POST."""

import json
from html import escape

import frappe

ENDPOINT = "/api/method/beeone_app.crm.lead_capture.submit"
HONEYPOT = "hp_url"
LABELS = {"name": "Ім'я", "phone": "Телефон", "email": "E-mail", "comment": "Коментар", "send": "Надіслати"}
UTM = ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content")


def endpoint_url():
    return frappe.utils.get_url().rstrip("/") + ENDPOINT


def _js(value):
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def script_code(token):
    return f"""<div id="beeone-lead-form"></div>
<script>
(function () {{
  var ENDPOINT = {_js(endpoint_url())}, TOKEN = {_js(token)};
  var host = document.getElementById("beeone-lead-form");
  if (!host) {{ return; }}
  var form = document.createElement("form");
  form.style.cssText = "max-width:360px;font:14px/1.4 sans-serif";
  var box = "display:block;width:100%;box-sizing:border-box;margin:0 0 8px;padding:8px;border:1px solid #bbb;border-radius:4px";
  function add(tag, name, placeholder, type, required) {{
    var el = document.createElement(tag);
    el.name = name; el.placeholder = placeholder; el.style.cssText = box;
    if (type) {{ el.type = type; }}
    if (required) {{ el.required = true; }}
    form.appendChild(el);
    return el;
  }}
  add("input", "name", {_js(LABELS["name"])}, "text", true);
  add("input", "phone", {_js(LABELS["phone"])}, "tel", false);
  add("input", "email", {_js(LABELS["email"])}, "email", false);
  add("textarea", "comment", {_js(LABELS["comment"])}, "", false);
  var trap = document.createElement("div");
  trap.setAttribute("aria-hidden", "true");
  trap.style.cssText = "position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden";
  var bait = document.createElement("input");
  bait.name = {_js(HONEYPOT)}; bait.tabIndex = -1; bait.autocomplete = "off";
  trap.appendChild(bait); form.appendChild(trap);
  var button = document.createElement("button");
  button.type = "submit"; button.textContent = {_js(LABELS["send"])};
  button.style.cssText = "padding:8px 18px;border:0;border-radius:4px;background:#f5a623;cursor:pointer";
  form.appendChild(button);
  var note = document.createElement("p");
  form.appendChild(note);
  host.appendChild(form);
  var utm = {{}};
  try {{
    var query = new URLSearchParams(location.search);
    {_js(list(UTM))}.forEach(function (key) {{
      if (query.get(key)) {{ sessionStorage.setItem("beeone_" + key, query.get(key)); }}
      utm[key] = sessionStorage.getItem("beeone_" + key) || "";
    }});
  }} catch (e) {{}}
  form.addEventListener("submit", function (event) {{
    event.preventDefault();
    var data = new FormData(form);
    data.append("token", TOKEN);
    data.append("page_url", location.href);
    data.append("referrer", document.referrer);
    Object.keys(utm).forEach(function (key) {{ data.append(key, utm[key]); }});
    button.disabled = true;
    fetch(ENDPOINT, {{ method: "POST", body: data }})
      .then(function (response) {{ return response.json(); }})
      .then(function (json) {{
        var answer = json.message || {{}};
        note.textContent = answer.message || answer.error || "";
        if (answer.ok) {{ form.reset(); }}
        button.disabled = false;
      }})
      .catch(function () {{ button.disabled = false; }});
  }});
}})();
</script>"""


def html_code(token):
    attr = lambda value: escape(value, quote=True)
    box = "display:block;width:100%;box-sizing:border-box;margin:0 0 8px;padding:8px"
    return f"""<form method="post" action="{attr(endpoint_url())}" style="max-width:360px;font:14px/1.4 sans-serif">
  <input type="hidden" name="token" value="{attr(token)}">
  <!-- адреса вашої сторінки «Дякуємо» (за бажанням; сайт має бути в «Дозволених доменах») -->
  <input type="hidden" name="redirect_to" value="">
  <div aria-hidden="true" style="position:absolute;left:-9999px"><input name="{HONEYPOT}" tabindex="-1" autocomplete="off"></div>
  <input name="name" placeholder="{attr(LABELS["name"])}" required style="{box}">
  <input name="phone" type="tel" placeholder="{attr(LABELS["phone"])}" style="{box}">
  <input name="email" type="email" placeholder="{attr(LABELS["email"])}" style="{box}">
  <textarea name="comment" placeholder="{attr(LABELS["comment"])}" style="{box}"></textarea>
  <button type="submit">{attr(LABELS["send"])}</button>
</form>"""
