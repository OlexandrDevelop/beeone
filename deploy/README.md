# Встановлення BeeOne

Один образ BeeOne: ядро (`core/`) і облік (`app/`) цього репозиторію; база — PostgreSQL 16. Комплект розгортання — цей
каталог: `Dockerfile` (контекст збірки — корінь репозиторію), `docker-compose.yml`, `bootstrap.sh`, `nginx.conf`.

## Версія

Версія продукту одна — `__version__` у `app/beeone_app/__init__.py` (зараз **1.0.0**). Її показує вікно «Про програму»
(«BeeOne 1.0.0»), її несе образ (файл `/home/frappe/BEEONE_VERSION`, мітка `org.opencontainers.image.version` при збірці з
`BEEONE_VERSION`) і програма на ПК (`agent/build.sh` бере ту саму версію).

## Easypanel: перше встановлення

1. У Easypanel відкрийте проєкт → **Create** → **Compose**.
2. Джерело — **GitHub**: репозиторій `OlexandrDevelop/beeone`, гілка `main`.
3. **Build Path**: `/deploy`; файл Compose: `docker-compose.yml` (образ збирається з усього репозиторію — `context: ..`).
4. Вкладка **Environment**:
   ```
   SITE_NAME=beeone.example.com
   DB_ROOT_PASSWORD=<пароль PostgreSQL>
   ADMIN_PASSWORD=<пароль Administrator>
   ```
   Усі три змінні обов'язкові, `SITE_NAME` — домен сайту. Необов'язково: `BEEONE_VERSION` (мітка образу, наприклад
   `1.0.0`), `SITE_LANGUAGE` (`uk`), `SITE_COUNTRY`, `SITE_TIME_ZONE`, `SITE_CURRENCY`, `BEEONE_SIGN_TOKEN` (сервіс підпису).
5. **Domains**: домен для сервісу `frontend`, порт `8080`. Публічні порти compose не відкриває.
6. **Deploy**. Перша збірка — кілька хвилин. Контейнер `init` створює сайт, встановлює застосунок, виконує `migrate` і
   виходить з кодом 0; після нього стартують `backend`, `websocket`, `worker`, `scheduler`, `sign` і `frontend`.
7. Відкрийте домен і увійдіть як `Administrator` з `ADMIN_PASSWORD`. Сайт українською, без даних.

## Оновлення

**Deploy** після нових змін у `main`: образ збирається заново, `init` виконує `bench migrate`; дані (томи `pg-data`,
`sites`, `logs`) зберігаються, повторний запуск `init` безпечний. Сайт, встановлений до перейменування застосунку
(`hivefirm`), `init` переводить сам (`beeone_app.rename_site`) перед `migrate`.

## Доробки під клієнта

Код конкретного клієнта — у приватному репозиторії `OlexandrDevelop/beeone-clients` (застосунок `beeone_<код>` на
клієнта, хуки замість правок ядра; як писати й тестувати — README там). У змінних Easypanel:

- `CLIENT_APPS` — застосунки, які вбудувати в образ (`beeone_vimax …`); порожньо — образ без доробок;
- `CLIENTS_KEY_B64` — deploy key (read-only) репозиторію beeone-clients у base64 (build secret, в образ не потрапляє);
- `CLIENTS_REF` — гілка/тег beeone-clients (`main`);
- `SITE_APPS` — які з них `init` ставить на цей сайт (один раз, далі — `migrate` разом з усім).

Оновлення BeeOne для клієнта з доробками: спершу `./test.sh` у beeone-clients (доробки на новій версії BeeOne), потім Deploy.

## BeeOne Cloud — стеки й оновлення

Хмара клієнтів (`deploy/clients`, README там) — кілька стеків Easypanel: «Нові клієнти» (`beeone_clients`, main) і
«Великі клієнти» (`beeone_clients_vip`, гілка `stable`). Оновлення — з адмінки, сторінка «BeeOne Cloud»: спершу
«Нові клієнти» до найновішого BeeOne, потім «Великі клієнти» до перевіреної там версії. Оновлення не обриває запитів.

## Сервер без Easypanel

```
cd deploy
cp .env.example .env      # задайте SITE_NAME, DB_ROOT_PASSWORD, ADMIN_PASSWORD
docker compose -f docker-compose.yml -f compose.ports.yaml up -d --build
```
Сайт — `http://127.0.0.1:8080` (`HTTP_PORT` / `HTTP_HOST_IP` у `.env`). Видалити все з даними: `docker compose down -v`.

## КЕП на сервері (сервіс підпису)

Сервіс `sign` (`connectors/sign`) підписує звіти, ПН / РК і чеки ПРРО ключем КЕП організації. Задайте в `.env`
`BEEONE_SIGN_TOKEN` (довгий випадковий рядок, наприклад `openssl rand -hex 24`) і той самий токен у конфігурації сайту:

    bench --site <site> set-config beeone_sign_token <token>

Сервіс доступний лише у внутрішній мережі стеку (`http://beeone-sign:8790`). Без токена він відмовляє на всі виклики.
