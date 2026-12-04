# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
API списків контрагентів: групи доступу (KNT-005).
"""

import frappe


@frappe.whitelist()
def access_group_list_data():
    """Рядки списку груп доступу: найменування, коментар, кількість контрагентів.

    Кількість — контрагенти-елементи (не групи) без позначки на видалення.
    Сортування за найменуванням.
    """
    groups = frappe.get_all(
        "Counterparty Access Group",
        fields=["name", "access_group_name", "comment"],
        order_by="access_group_name asc",
    )
    counts = {
        row.access_group: row.cnt
        for row in frappe.db.sql(
            """
            SELECT access_group, COUNT(*) AS cnt
            FROM `tabCounterparty`
            WHERE IFNULL(access_group, '') != ''
              AND IFNULL(is_group, 0) = 0
              AND IFNULL(deletion_mark, 0) = 0
            GROUP BY access_group
            """,
            as_dict=True,
        )
    }
    return [
        {
            "name": g.name,
            "access_group_name": g.access_group_name,
            "comment": g.comment,
            "counterparties_count": counts.get(g.name, 0),
        }
        for g in sorted(groups, key=lambda g: g.access_group_name or "")
    ]


@frappe.whitelist()
def counterparties_of_group(access_group):
    """Відбір списку контрагентів для команди «Контрагенти групи»."""
    return {"access_group": access_group}


# --- Контактні особи: списки (KNT-034) ---
# Джерело істини: docs/контрагенти/контактні-особи.md, «Форми».

CONTACT_PERSON = "Contact Person"
CONTACT_PERSON_COLUMNS = (
    ("contact_name", "ПІБ"),
    ("counterparty", "Контрагент"),
    ("position", "Посада"),
    ("contact_role", "Роль"),
    ("main_phone", "Телефон"),
    ("main_email", "E-mail"),
    ("is_main", "Основна"),
)
CONTACT_PERSON_PICK_COLUMNS = (
    ("contact_name", "ПІБ"),
    ("position", "Посада"),
    ("main_phone", "Телефон"),
)


def _column_defs(columns, skip=()):
    return [
        {"fieldname": field, "label": frappe._(label)}
        for field, label in columns
        if field not in skip
    ]


@frappe.whitelist()
def contact_person_columns(embedded=False):
    """Колонки списку; на вкладці контрагента (embedded) без «Контрагент»."""
    skip = ("counterparty",) if frappe.parse_json(embedded) else ()
    return _column_defs(CONTACT_PERSON_COLUMNS, skip)


@frappe.whitelist()
def contact_person_pick_columns():
    return _column_defs(CONTACT_PERSON_PICK_COLUMNS)


@frappe.whitelist()
def contact_person_list(counterparty=None, contact_role=None, only_main=False):
    """Рядки списку контактних осіб; сортування за ПІБ; позначені на видалення приховані."""
    filters = {"deletion_mark": 0}
    if counterparty:
        filters["counterparty"] = counterparty
    if contact_role:
        filters["contact_role"] = contact_role
    if frappe.parse_json(only_main):
        filters["is_main"] = 1
    rows = frappe.get_all(
        CONTACT_PERSON,
        filters=filters,
        fields=["name"] + [field for field, _label in CONTACT_PERSON_COLUMNS],
        limit_page_length=0,
    )
    for row in rows:
        row["is_main"] = bool(row.is_main)
    return sorted(rows, key=lambda r: (r.contact_name or "").casefold())


def _search_names(txt):
    """Особи, у яких ПІБ, посада, телефон або e-mail містять текст пошуку."""
    txt = (txt or "").strip()
    if not txt:
        return None
    like = f"%{txt}%"
    names = set(
        frappe.db.sql_list(
            f"""
            SELECT name FROM `tab{CONTACT_PERSON}`
            WHERE contact_name LIKE %s OR position LIKE %s
               OR main_phone LIKE %s OR main_email LIKE %s
            """,
            (like, like, like, like),
        )
    )
    digits = "".join(ch for ch in txt if ch.isdigit())
    clauses, params = ["presentation LIKE %s"], [like]
    if digits:
        clauses.append("phone_digits LIKE %s")
        params.append(f"%{digits}%")
    names.update(
        frappe.db.sql_list(
            f"""
            SELECT owner FROM `tabContact Info`
            WHERE owner_type = 'contact_person' AND ({' OR '.join(clauses)})
            """,
            params,
        )
    )
    return names


@frappe.whitelist()
def contact_person_pick_list(counterparty=None, txt=None):
    """Форма вибору: ПІБ, посада, телефон; відбір за контрагентом документа; швидкий пошук."""
    names = _search_names(txt)
    if names is not None and not names:
        return []
    rows = contact_person_list(counterparty=counterparty)
    if names is not None:
        rows = [r for r in rows if r.name in names]
    return [
        {"name": r.name, "contact_name": r.contact_name, "position": r.position, "main_phone": r.main_phone}
        for r in rows
    ]


# --- Договори контрагентів: списки (KNT-029) ---
# Джерело істини: docs/контрагенти/договори-контрагентів.md, «Форми».

CONTRACT = "Counterparty Contract"
CONTRACT_COLUMNS = (
    ("contract_name", "Найменування"),
    ("counterparty", "Контрагент"),
    ("organization", "Організація"),
    ("contract_kind", "Вид договору"),
    ("settlement_currency", "Валюта"),
    ("valid_until", "Дійсний до"),
)
CONTRACT_PICK_COLUMNS = (
    ("contract_name", "Найменування"),
    ("organization", "Організація"),
    ("settlement_currency", "Валюта"),
    ("valid_until", "Дійсний до"),
)


@frappe.whitelist()
def contract_list_columns(embedded=False):
    """Колонки списку; на вкладці контрагента (embedded) без «Контрагент»."""
    skip = ("counterparty",) if frappe.parse_json(embedded) else ()
    return _column_defs(CONTRACT_COLUMNS, skip)


@frappe.whitelist()
def pick_columns():
    return _column_defs(CONTRACT_PICK_COLUMNS)


@frappe.whitelist()
def contract_list(counterparty=None, organization=None, contract_kind=None, show_closed=False):
    """Рядки списку договорів, нові за датою договору вгорі.

    Без `show_closed` прострочені (`valid_until` < сьогодні) і позначені на видалення приховані.
    """
    filters = {}
    if counterparty:
        filters["counterparty"] = counterparty
    if organization:
        filters["organization"] = organization
    if contract_kind:
        filters["contract_kind"] = contract_kind
    show_closed = frappe.parse_json(show_closed)
    if not show_closed:
        filters["deletion_mark"] = 0
    rows = frappe.get_all(
        CONTRACT,
        filters=filters,
        fields=["name", "contract_date", "deletion_mark"] + [f for f, _l in CONTRACT_COLUMNS],
        order_by="contract_date desc, creation desc",
        limit_page_length=0,
    )
    if not show_closed:
        today = frappe.utils.getdate()
        rows = [r for r in rows if not r.valid_until or frappe.utils.getdate(r.valid_until) >= today]
    mains = {
        main
        for main in frappe.get_all(
            "Counterparty",
            filters={"name": ["in", list({r.counterparty for r in rows})]},
            pluck="main_contract",
        )
        if main
    } if rows else set()
    for row in rows:
        row["is_main"] = row.name in mains
    return rows


@frappe.whitelist()
def pick_list(counterparty=None, organization=None, txt=None):
    """Форма вибору: відбір за контрагентом і організацією документа; швидкий пошук за найменуванням і номером.

    Закінчені договори повертаються з `closed` (у формі вибору показуються сірим).
    """
    filters = {"deletion_mark": 0}
    if counterparty:
        filters["counterparty"] = counterparty
    if organization:
        filters["organization"] = organization
    or_filters = None
    txt = (txt or "").strip()
    if txt:
        like = f"%{txt}%"
        or_filters = [["contract_name", "like", like], ["contract_number", "like", like]]
    rows = frappe.get_all(
        CONTRACT,
        filters=filters,
        or_filters=or_filters,
        fields=["name", "contract_number", "contract_date"] + [f for f, _l in CONTRACT_PICK_COLUMNS],
        order_by="contract_date desc, creation desc",
        limit_page_length=0,
    )
    today = frappe.utils.getdate()
    for row in rows:
        row["closed"] = bool(row.valid_until and frappe.utils.getdate(row.valid_until) < today)
    return rows


# --- Контактна інформація: пошук контрагентів (KNT-039) ---


@frappe.whitelist()
def search_counterparties(text):
    """Швидкий пошук контрагентів: назва, код, ЄДРПОУ, ІПН, телефон, e-mail.

    Для списку й форми вибору (KNT-050); повертає імена (коди) контрагентів.
    """
    from beeone_app.counterparties import contact_info_search as search

    text = (text or "").strip()
    if not text:
        return []
    from beeone_app.counterparties.access import visible_counterparties_condition

    like = f"%{text}%"
    # RLS: the raw SQL does not go through User Permissions (groups of access, KNT-053)
    visible = visible_counterparties_condition()
    names = set(
        frappe.db.sql_list(
            f"""
            SELECT name FROM `tabCounterparty`
            WHERE IFNULL(deletion_mark, 0) = 0
              AND (counterparty_name LIKE %s OR full_name LIKE %s OR code LIKE %s
                   OR edrpou LIKE %s OR itn LIKE %s)
              {"AND " + visible if visible else ""}
            """,  # noqa: S608
            (like, like, like, like, like),
        )
    )
    found = search.find_by_phone(text, "counterparty") + search.find_by_email(text, "counterparty")
    names.update(owner for _owner_type, owner in found)
    if not names:
        return []
    rows = frappe.get_all(
        "Counterparty",
        filters={"name": ["in", list(names)], "deletion_mark": 0},
        fields=["name", "access_group"],
        order_by="counterparty_name asc",
        limit_page_length=0,
    )
    from beeone_app.counterparties.access import allowed_access_groups

    allowed = allowed_access_groups()
    return [r.name for r in rows if allowed is None or not r.access_group or r.access_group in allowed]


@frappe.whitelist()
def refresh_segment_api(segment):
    """Command "Оновити склад" (KNT-046): the right is the right to edit the segment."""
    from beeone_app.counterparties.segments import refresh_segment

    doc = frappe.get_doc("Counterparty Segment", segment)
    doc.check_permission("write")
    return refresh_segment(doc)


# --- Сегменти: списки, форма елемента, форма вибору (KNT-049) ---
# Джерело істини: docs/контрагенти/сегменти-контрагентів.md, «Форми», «Права».

SEGMENT = "Counterparty Segment"
SEGMENT_COLUMNS = (
    ("segment_name", "Найменування"),
    ("segment_kind", "Вид"),
    ("members_count", "Кількість контрагентів"),
    ("last_refresh", "Склад оновлено"),
    ("author", "Автор"),
)
SEGMENT_PICK_COLUMNS = (
    ("segment_name", "Найменування"),
    ("members_count", "Кількість контрагентів"),
)
SEGMENT_TABS = (
    ("conditions", "Умови"),
    ("members", "Склад"),
    ("additional", "Додатково"),
)
SEGMENT_COMMANDS = (
    ("refresh", "Оновити склад"),
    ("pick", "Підбір"),
    ("clear", "Очистити"),
    ("mailing", "Розсилка по сегменту"),
)


@frappe.whitelist()
def segment_list_columns():
    return _column_defs(SEGMENT_COLUMNS)


def list_columns():
    """Колонки форми списку сегментів (п'ять)."""
    return segment_list_columns()


@frappe.whitelist()
def segment_pick_columns():
    return _column_defs(SEGMENT_PICK_COLUMNS)


@frappe.whitelist()
def segment_list(segment_kind=None, author=None, txt=None):
    """Рядки списку сегментів; відбори «Вид», «Автор»; сортування за найменуванням; позначені приховані.

    Сегмент видимий усім з правом читання (звужується лише склад, не сам сегмент).
    """
    filters = {"deletion_mark": 0}
    if segment_kind:
        filters["segment_kind"] = segment_kind
    if author:
        filters["author"] = author
    or_filters = {"segment_name": ["like", f"%{txt.strip()}%"]} if txt and txt.strip() else None
    rows = frappe.get_list(
        SEGMENT,
        filters=filters,
        or_filters=or_filters,
        fields=["name"] + [field for field, _label in SEGMENT_COLUMNS],
        limit_page_length=0,
    )
    return sorted(rows, key=lambda r: (r.segment_name or "").casefold())


@frappe.whitelist()
def segment_pick_list(txt=None):
    """Форма вибору: «Найменування», «Кількість контрагентів»; швидкий пошук за найменуванням."""
    return [
        {"name": r.name, "segment_name": r.segment_name, "members_count": r.members_count}
        for r in segment_list(txt=txt)
    ]


def form_layout(segment_kind):
    """Вкладки форми елемента: «Умови» лише для динамічного."""
    return [
        {"fieldname": field, "label": frappe._(label)}
        for field, label in SEGMENT_TABS
        if field != "conditions" or segment_kind == "dynamic"
    ]


def available_commands(segment_kind):
    """Команди форми елемента; «Очистити» і «Підбір» лише для статичного, «Оновити склад» лише для динамічного."""
    static_only = {"clear", "pick"}
    dynamic_only = {"refresh"}
    return [
        {"command": command, "label": frappe._(label)}
        for command, label in SEGMENT_COMMANDS
        if (command not in static_only or segment_kind == "static")
        and (command not in dynamic_only or segment_kind == "dynamic")
    ]


@frappe.whitelist()
def segment_form_layout(segment_kind):
    return form_layout(segment_kind)


@frappe.whitelist()
def segment_available_commands(segment_kind):
    return available_commands(segment_kind)


@frappe.whitelist()
def clear_segment_api(segment):
    """Команда «Очистити»: лише статичний сегмент; право — право редагування сегмента."""
    doc = frappe.get_doc(SEGMENT, segment)
    doc.check_permission("write")
    if doc.segment_kind != "static":
        frappe.throw("Очищення доступне лише для статичного сегмента")
    doc.set("members", [])
    doc.save()
    return {"total": 0}


@frappe.whitelist()
def segment_members(segment):
    """Склад сегмента, звужений видимістю контрагентів користувача (KNT-053)."""
    from beeone_app.counterparties.segments import segment_members_view

    frappe.get_doc(SEGMENT, segment).check_permission("read")
    return segment_members_view(segment)


@frappe.whitelist()
def segment_from_filters_api(filters=None, kind="dynamic"):
    """Commands "Зберегти відбір як (статичний) сегмент" of the counterparty list (KNT-048); saves nothing."""
    from beeone_app.counterparties.segments import segment_from_filters

    frappe.has_permission("Counterparty Segment", "create", throw=True)
    return segment_from_filters(filters or {}, kind)


# --- Контрагенти: форма списку (KNT-050) ---
# Джерело істини: docs/контрагенти/контрагенти.md, «Форми».

COUNTERPARTY_COLUMNS = (
    ("counterparty_name", "Найменування"),
    ("code", "Код"),
    ("edrpou", "ЄДРПОУ/РНОКПП"),
    ("itn", "ІПН"),
    ("main_phone", "Телефон"),
    ("responsible", "Відповідальний"),
    ("access_group", "Група доступу"),
)
COUNTERPARTY_COMMANDS = (
    ("create", "Створити"),
    ("create_group", "Створити групу"),
    ("dossier", "Досьє"),
    ("create_based_on", "Створити на підставі"),
    ("mark_for_deletion", "Позначити на видалення"),
)
# Відбори за ознаками форми списку: «Покупці», «Постачальники», «Інше».
COUNTERPARTY_FLAGS = ("is_customer", "is_supplier", "is_other_party")


@frappe.whitelist()
def counterparty_list_columns():
    """Колонки форми списку контрагентів (сім)."""
    return _column_defs(COUNTERPARTY_COLUMNS)


@frappe.whitelist()
def list_commands():
    """Команди форми списку контрагентів."""
    return [{"command": command, "label": frappe._(label)} for command, label in COUNTERPARTY_COMMANDS]


@frappe.whitelist()
def counterparty_list(
    parent=None, flags=None, responsible=None, segment=None, access_group=None, show_marked=False
):
    """Рядки списку контрагентів: групи першими, далі за найменуванням.

    `parent` — відкрита група (її підгрупи й елементи); без неї й без відборів — корінь дерева,
    з відбором — плоский список усіх підходящих рядків. `flags` — ознаки («Покупці», «Постачальники»,
    «Інше»); рядок має мати хоч одну з обраних. Позначені на видалення приховані без `show_marked`.
    Видимість звужується групами доступу користувача (KNT-053).
    """
    from beeone_app.counterparties.access import visible_counterparties_condition

    flags = [f for f in (frappe.parse_json(flags) or []) if f in COUNTERPARTY_FLAGS]
    conditions, params = [], []
    if not frappe.parse_json(show_marked):
        conditions.append("IFNULL(c.deletion_mark, 0) = 0")
    if parent:
        conditions.append("c.parent_counterparty = %s")
        params.append(parent)
    elif not (flags or responsible or segment or access_group):
        conditions.append("IFNULL(c.parent_counterparty, '') = ''")
    if flags:
        conditions.append("(" + " OR ".join(f"IFNULL(c.{f}, 0) = 1" for f in flags) + ")")
    if responsible:
        conditions.append("c.responsible = %s")
        params.append(responsible)
    if access_group:
        conditions.append("c.access_group = %s")
        params.append(access_group)
    if segment:
        conditions.append(
            "c.name IN (SELECT m.counterparty FROM `tabCounterparty Segment Member` m"
            " WHERE m.parent = %s AND m.parenttype = 'Counterparty Segment')"
        )
        params.append(segment)
    visible = visible_counterparties_condition(column="c.access_group")
    if visible:
        conditions.append(visible)
    fields = ", ".join(f"c.{field}" for field, _label in COUNTERPARTY_COLUMNS)
    where = " AND ".join(conditions) or "1 = 1"
    rows = frappe.db.sql(
        f"""
        SELECT c.name, c.is_group, c.deletion_mark, {fields}
        FROM `tabCounterparty` c
        WHERE {where}
        """,  # noqa: S608
        params,
        as_dict=True,
    )
    for row in rows:
        row["is_group"] = bool(row.is_group)
        row["deletion_mark"] = bool(row.deletion_mark)
    return sorted(rows, key=lambda r: (not r.is_group, (r.counterparty_name or "").casefold()))


@frappe.whitelist()
def counterparty_pick_list(text=None, purpose=None, all_counterparties=False, limit=20):
    """Форма вибору: «Найменування», `edrpou`, `main_phone`; м'який відбір за ознакою (KNT-050)."""
    from beeone_app.counterparties.search import pick_counterparties

    return pick_counterparties(text, purpose, all_counterparties, limit)
