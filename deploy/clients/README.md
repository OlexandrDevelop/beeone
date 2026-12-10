# BeeOne Cloud — сайти клієнтів (T-2741)

Один стек BeeOne на всіх клієнтів: кожен клієнт — окремий сайт `<адреса>.beeone.tech` (сайт визначається за адресою
запиту, nginx `X-Frappe-Site-Name: $host`). Easypanel: Compose-сервіс `general/beeone_clients`, GitHub
`OlexandrDevelop/beeone`, гілка `main`, root path `/deploy/clients`.

## Як клієнт отримує сайт

1. beeone.tech → «Спробувати 14 днів безкоштовно» → вікно «Адреса вашої BeeOne»: адмінка
   (`beeone_admin.api.cloud.check`) перевіряє формат, службові імена й зайнятість; `start` бронює адресу на 30 хв і
   створює оформлення Creem з адресою в `metadata`.
2. Після оформлення Creem повертає на `beeone.tech/ready/`; сторінка питає адмінку `status`. Адмінка дізнається про
   оплату з webhook Creem (`beeone_admin.api.cloud.creem_webhook`, підпис `creem-signature`) або сама питає Creem про
   оформлення (`sync_checkout`).
3. Адмінка: клієнт, інсталяція з ключем, підписка пакета → **провізіонер** перейменовує готовий сайт пулу на адресу
   клієнта (`bench beeone setup-tenant`: власник, ключ, ліміт користувачів, посилання «задати пароль») → домен у
   Easypanel (`createDomain`, власний сертифікат Let's Encrypt) → лист із доступом. Від оплати до сайту — ~10 с.
4. Підписка закінчилась / не оплачена → сайт у режимі обслуговування (503); оплачено знову → відновлено.
   `delete_site` — архів у `sites/archive`, база видалена, домен знято.

## Служби

| Служба | Що робить |
|---|---|
| `provisioner` | Внутрішній API (`X-Provision-Token`), лише в мережі адмінки (`ADMIN_NETWORK`): `/sites`, `/sites/<n>/suspend|resume|delete`, `/health`. Тримає `POOL_SIZE` готових сайтів `pool-*` (≈4 хв на сайт). |
| `init` | При кожному Deploy: спільні налаштування, ресурси образу, `migrate` усіх сайтів. |
| `frontend` | nginx за адресою; Traefik бачить його як `general_beeone_clients_frontend`. |
| `db`, `redis-*` | Власні імена `beeone-clients-*`: провізіонер підключений і до мережі адмінки, де є свої `db`/`redis`. |

## Змінні (Easypanel → Environment)

`DB_ROOT_PASSWORD`, `PROVISION_TOKEN` (той самий — у «Налаштуваннях BeeOne Cloud» адмінки), `POOL_SIZE` (2–5),
`CLIENTS_DOMAIN` (`beeone.tech`), `ADMIN_NETWORK` (`general_beeone_admin_default`).

## Доробки клієнтів — незалежно для кожного (T-2742)

Доробки (приватний репозиторій beeone-clients, застосунок `beeone_<код>` на клієнта) лежать не в образі, а в томі
`client-apps`. Кожну оновлює провізіонер окремо, без перезбирання хмари:

- **встановити** — адмінка, картка «BeeOne Cloud Site» → поле «Доробки» → «Застосувати доробки»
  (`POST /sites/<n>/apps`: бере main з beeone-clients, ставить лише на цей сайт);
- **оновити** — «Оновити доробки» (гілка/коміт, `POST /apps/<app>/update`): нова версія поруч зі старою, атомарне
  перемикання, `migrate` лише сайтів цього застосунку, плавне перезавантаження служб (`run.sh`: gunicorn HUP — жоден
  запит не обривається; worker завершує поточну задачу й стартує на новому коді); інші клієнти не помічають нічого;
- **відкотити** — «Відкотити доробки» (`POST /apps/<app>/rollback`, попередня версія, зміни бази лишаються).

Метод доробки працює лише на сайтах, де вона встановлена. Перед оновленням — `./test.sh <app>` у beeone-clients.
Змінні: `CLIENTS_KEY_B64` (deploy key beeone-clients, base64). `CLIENT_APPS` для хмари не потрібен (лише для
окремих сайтів `deploy/`).

## Оновлення без простою (T-2745)

Deploy не обриває жодного запиту:
- два backend (`backend`, `backend2`); nginx шле запит на живий, а коли обидва перестворюються — тримає його в
  `hold.js` (njs) і, щойно backend відповів, повертає клієнта на ту саму адресу (307: метод і тіло зберігаються);
- `init` лише готує конфіг і ставить кожному сайту позначку `.beeone_migrating`; служба `migrate` (`migrate.sh`)
  оновлює бази по `MIGRATE_PARALLEL` (3) сайти разом, поки нові backend уже працюють; запити сайту з позначкою nginx
  тримає лише до кінця його власного оновлення (позначка старша 30 хв ігнорується);
- провізіонер при старті прибирає недороблені сайти пулу (обірвані Deploy).

Зміна `nginx.conf` / `nginx-main.conf` / `hold.js` → збільшити мітку `beeone.nginx-conf` у compose (інакше Deploy не
перестворить nginx).

## Кілька стеків (T-2745)

Один compose — кілька сервісів Easypanel поруч, кожен зі своїми `STACK_ALIAS` і `TRAEFIK_ALIAS`
(`general_<сервіс>_frontend`) і своєю гілкою BeeOne:

| Сервіс | Гілка | Кому | Оновлення |
|--------|-------|------|-----------|
| `beeone_clients` | main | нові клієнти (beeone.tech) | першим, до найновішого BeeOne |
| `beeone_clients_vip` | stable | великі клієнти з доробками | після перевірки: адмінка переводить `stable` на версію першого стеку |

Стеки описані в адмінці («BeeOne Cloud Stack»), сторінка «BeeOne Cloud» показує й оновлює кожен.

## Тарифи, оплата, бекапи, моніторинг (2026-12-09)

- Тарифи відрізняються лише лімітами (ФОП 1/1, Бізнес 3/5, Підприємство 5/25 — організацій/користувачів). Ліміти —
  у підписаних правах (`limits`) або в site config (`beeone_max_users`, `beeone_max_organizations`); понад ліміт новий
  або ввімкнений користувач / організація не зберігається (`frappe.beeone.plan_limits`).
- Клієнт міняє тариф і відкриває портал Creem (картка, рахунки, скасування) у «Підписка BeeOne» → «Тариф BeeOne Cloud»
  (`beeone_admin.api.cloud_account`).
- Невдала оплата (`past_due` / `unpaid`) — `grace_days` (7) днів сайт працює з попередженням власнику, далі блокується;
  `subscription.canceled` — блокування одразу; через `delete_after_days` (30) після блокування — сповіщення «можна
  видаляти» (видалення вручну).
- Бекапи: провізіонер щодня о `BACKUP_HOUR` (UTC) робить копію кожного сайту з файлами в том `backups`
  (`/home/frappe/backups/<сайт>/<дата>`), зберігає 7 днів + 4 неділі; стан — `GET /backups`, `/health`.
  Відновлення: `bench --site <сайт> restore <...database.sql.gz> --with-private-files <...private-files.tgz>`.
  Копії поки лише на цьому сервері.
- Моніторинг (адмінка, кожні 10 хв): провізіонери, сайти (ping), свіжість бекапів, вільний диск → Telegram
  (токен бота і chat id — «BeeOne Cloud Settings» → Моніторинг).

## Оновлення

Deploy (нова версія BeeOne для всіх): `init` робить `migrate` кожного сайту окремо; невдалий сайт не зупиняє інших і записується в
`sites/.beeone_migrate.json` (видно в `GET /health` провізіонера, поле `migrate.failed`), журнал — `sites/<сайт>/logs/migrate.log`.
Перед Deploy — `./test.sh` у beeone-clients для доробок клієнтів хмари.

## Демо-сайт demo.beeone.tech (T-2780)

Публічна демо-база на цьому стеку: вхід без логіну (спільний користувач «Демо»), демодані за три місяці, заборонені
небезпечні й зовнішні дії, щонічне скидання о 03:00 Києва. Опис режиму — `app/docs/адміністрування/демо-сайт.md`.

Підняти (одна команда в контейнері провізіонера; кілька хвилин — демодані):

```
docker exec <проєкт>-provisioner-1 /home/frappe/frappe-bench/env/bin/python /home/frappe/clients/provisioner.py demo
```

Команда бере готовий сайт пулу (або вже наявний `demo.<CLIENTS_DOMAIN>`), ставить `host_name` і виконує
`bench --site demo.beeone.tech beeone setup-demo`: прапорець `beeone_demo_mode`, `mute_emails`, ліміт файлу,
планувальник, користувач «Демо» з профілем і групою доступу «Демо», перший запуск пройдено, демодані `medium`.
Повторний запуск безпечний (оновлює права й перезаповнює демодані). Демо-сайт не потрапляє в щоденні бекапи
(позначка `.beeone_demo`).

Далі — домен у Easypanel (`demo.beeone.tech` → `general_<сервіс>_frontend`, сертифікат Let's Encrypt) і посилання на
лендінгу. Скинути вручну: `bench --site demo.beeone.tech beeone demo-reset`. Адміністратор входить паролем через
`https://demo.beeone.tech/login?demo=0`.
