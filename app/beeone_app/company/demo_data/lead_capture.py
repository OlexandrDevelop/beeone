"""T-2796: прийом заявок (T-2795) у демо — форми, ліди з UTM, повторна заявка, наявний клієнт, Meta через емулятор.

Ліди створює справжній код прийому (`beeone_app.crm.lead_capture` і `lead_capture_meta`), не прямі insert: так само
з'являються завдання відповідальним і записи журналу прийому. Жодних запитів до зовнішніх сервісів: Meta — лише емулятор.
Дати й тексти не залежать від дня генерації: прийом ставить поточний момент.
"""

import frappe

from beeone_app.counterparties import contact_info as ci
from beeone_app.crm import lead_capture as capture
from beeone_app.crm import lead_capture_meta as meta

SITE = "https://medovyi-dim.example.com"
META_SECRET = "demo-emulator-secret"  # емулятор підписує вебхук власним секретом; ключ Meta в демо не потрібен

# (назва форми, джерело, домени) — вхід «з сайту» (форма) і «Tilda-вебхук» (без Origin)
FORMS = (
    ("Форма на сайті «Медовий дім»", "Сайт", "medovyi-dim.example.com\n*.medovyi-dim.example.com"),
    ("Tilda: сторінка акції", "Реклама", ""),
)

# (форма, чи з Origin, поля запиту); номери вигадані й не збігаються з контактами демо
REQUESTS = (
    (0, True, {"name": "Олена Коваль", "company": "Крамниця «Свіжий мед»", "phone": "+380 50 311 22 01", "email": "olena@svizhyi-med.example.com",
        "comment": "Цікавить оптова ціна на акацієвий мед від 50 банок", "interest": "Акацієвий мед, опт",
        "utm_source": "google", "utm_medium": "cpc", "utm_campaign": "med-opt-ua", "utm_term": "мед оптом", "utm_content": "banner-a",
        "page_url": SITE + "/opt", "referrer": "https://www.google.com/"}),
    (0, True, {"name": "Андрій Мельник", "phone": "067 311 22 02", "comment": "Потрібні подарункові набори до свят",
        "utm_source": "facebook", "utm_medium": "paid", "utm_campaign": "gift-sets", "utm_content": "carousel", "page_url": SITE + "/gifts"}),
    (0, True, {"name": "Ірина Бондар", "company": "Кав'ярня «Бджілка»", "phone": "+380 63 311 22 03", "email": "irina@bdzhilka.example.com",
        "interest": "Мед для кав'ярні", "utm_source": "instagram", "utm_medium": "social", "utm_campaign": "stories-autumn", "page_url": SITE + "/horeca"}),
    (1, False, {"name": "Максим Литвин", "phone": "+380 93 311 22 04", "comment": "Заявка зі сторінки акції", "utm_source": "google",
        "utm_medium": "cpc", "utm_campaign": "promo-december", "utm_term": "купити мед"}),
    (1, False, {"name": "Світлана Руденко", "email": "svitlana@rudenko.example.com", "utm_source": "instagram", "utm_medium": "social",
        "utm_campaign": "promo-december", "utm_content": "reels"}),
)
# повторна заявка: той самий телефон, що й у першого ліда, в іншому записі (подія «Повторна заявка» на відкритому ліді)
REPEAT = (0, True, {"name": "Олена Коваль", "phone": "0503112201", "comment": "Повторно: уточнюю терміни доставки", "utm_source": "google", "utm_medium": "cpc"})
# заявка від наявного клієнта: телефон додається до контактів першого покупця демо
CLIENT = (0, True, {"name": "Представник покупця", "phone": "+380 44 311 22 99", "comment": "Хочемо збільшити обсяг замовлення",
    "utm_source": "facebook", "utm_medium": "paid", "utm_campaign": "retarget"})
CLIENT_PHONE = "380443112299"

META_LEADS = (
    ({"full_name": "Дарина Шевчук", "phone_number": "+380 66 311 22 05", "email": "daryna@shevchuk.example.com"}, "fb", "meta-lead-form-autumn"),
    ({"full_name": "Роман Гнатюк", "phone_number": "+380 97 311 22 06", "email": "roman@hnatiuk.example.com"}, "ig", "meta-reels-honey"),
)


def staff(g):
    """Працюючі відповідальні демо: прийом відхиляє заявку, коли форма без працюючого співробітника."""
    working = [e.name for e in g.demo.staff if frappe.db.get_value("Employee", e.name, "state") == "working"]
    return working or [e.name for e in g.demo.staff]


def source(title):
    name = frappe.db.get_value("Lead Source", {"title": title}, "name")
    return name or frappe.get_doc({"doctype": "Lead Source", "title": title}).insert(ignore_permissions=True).name


def forms(g, responsible):
    result = []
    for index, (title, source_title, domains) in enumerate(FORMS):
        values = {"title": title, "source": source(source_title), "allowed_domains": domains, "task_hours": 4 + index * 20}
        # перша форма роздає заявки по черзі, друга — одному відповідальному
        if index == 0 and len(responsible) > 1:
            values.update(distribution="round_robin", assignees=[{"employee": e} for e in responsible[:2]])
        else:
            values.update(distribution="single", responsible=responsible[0])
        result.append(g.insert("Lead Capture Form", **values))
    return result


def submit(form, with_origin, fields):
    """Заявка через той самий шлях, що й вебхук: журнал прийому пишеться разом із лідом."""
    channel = "form" if with_origin else "webhook"
    with capture.system_user():
        return capture.run_process(form, channel, dict(fields), origin=SITE if with_origin else "")


def known_client(g):
    """Телефон наявного контрагента (покупця демо) — заявка з цим номером стає лідом «наявний клієнт»."""
    owner = g.demo.customers[0].name
    frappe.get_doc({"doctype": "Contact Info", "owner_type": "counterparty", "owner": owner, "line_no": ci.next_line_no("counterparty", owner),
        "kind": "work_phone", "type": "phone", "presentation": "+380 (44) 311-22-99", "phone_country_code": "+380",
        "phone_area_code": "44", "phone_number": "3112299", "phone_digits": CLIENT_PHONE}).insert(ignore_permissions=True)
    ci.update_owner_fields("counterparty", owner)


def meta_connection(g, responsible):
    connection = g.insert("Meta Lead Ads Settings", title="Facebook / Instagram: реклама меду (емулятор)", mode="emulator",
        source=source("Реклама"), distribution="single", responsible=responsible[-1], task_hours=2, page_id="emu-page",
        app_secret=META_SECRET, verify_token="demo-verify", page_access_token="demo-emulator")
    return frappe.get_doc("Meta Lead Ads Settings", connection.name)


def generate(g):
    responsible = staff(g)
    created = forms(g, responsible)
    known_client(g)
    for index, with_origin, fields in (*REQUESTS, CLIENT, REPEAT):
        submit(created[index], with_origin, fields)
    connection = meta_connection(g, responsible)
    for fields, platform, campaign in META_LEADS:
        leadgen_id = meta.emulator_register(fields, platform, campaign)
        body = meta.delivery_body(leadgen_id, connection.page_id)
        answer = meta.handle_delivery(body, meta.sign(META_SECRET, body))
        if not answer.get("ok"):
            frappe.throw(f"Демо: емулятор Meta не прийняв заявку: {answer}")
