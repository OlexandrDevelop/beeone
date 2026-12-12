"""Закриття завершених місяців демоперіоду (T-2848): управлінське (Month Closing), потім бухгалтерське (Ledger Period Closing).

Місяці йдуть від початку обліку по порядку: «Спершу закрийте {місяць}» — помилка К0. Крок «Амортизація майна» управлінського
закриття сам створює й проводить нарахування амортизації (Дт 9х Кт 13х). Поточний місяць не закривається: він відкритий.
Дату заборони закриття не ставить (`lock_after=0`), щоб відвідувач демо міг далі вводити документи.

Скасування (нічне скидання) — у зворотному порядку: `DOCUMENTS` скасовуються першими, найновіший місяць раніше за попередні.
"""

import frappe
from frappe.utils import add_months, get_first_day

# бухгалтерське закриття скасовується раніше за управлінське, документи закритих місяців — після обох
DOCUMENTS = ["Ledger Period Closing", "Month Closing"]
CLOSED = ("done", "warning")


def generate(g):
    d = g.demo
    month, current = get_first_day(g.begin), get_first_day(d.today)
    while month < current:
        management = g.post("Month Closing", **g.header(), period_month=month, lock_after=0, transfer_to_ledger=0)
        ledger = g.post("Ledger Period Closing", **g.header(), period=month)
        report(management, ledger)
        month = add_months(month, 1)


def report(management, ledger):
    """Стан кожного закриття в журналі генерації: «Помилка» не приховується, а лишається видимою в розборі."""
    management.reload()
    ledger.reload()
    print(f"Демо: закриття {management.period_month}: управлінське — {management.closing_state}, "
        f"бухгалтерське — {ledger.closing_state}", flush=True)
    if ledger.closing_state not in CLOSED:
        for step in ledger.get("steps") or []:
            if step.state not in CLOSED:
                print(f"  крок {step.step}: {step.state}: {step.get('message')}", flush=True)
