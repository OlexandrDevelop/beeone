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

## Оновлення

Deploy (нова версія BeeOne для всіх): `init` робить `migrate` кожного сайту окремо; невдалий сайт не зупиняє інших і записується в
`sites/.beeone_migrate.json` (видно в `GET /health` провізіонера, поле `migrate.failed`), журнал — `sites/<сайт>/logs/migrate.log`.
Перед Deploy — `./test.sh` у beeone-clients для доробок клієнтів хмари.
