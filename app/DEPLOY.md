# Встановлення HiveFirm на Easypanel

Збірка робиться з гілки `main` цього репозиторію (`Dockerfile`, `docker-compose.yml` у корені) і платформи beeone (гілка `beeone-16`, публічний репозиторій). База — PostgreSQL 16.

## Перше встановлення

1. У Easypanel відкрийте проєкт → **Create** → **Compose**.
2. Джерело — **GitHub**: репозиторій `OlexandrDevelop/HiveFirm`, гілка `main`. Репозиторій приватний, тому в Easypanel має бути підключений GitHub-акаунт з доступом до нього.
3. **Build Path**: `/`; файл Compose: `docker-compose.yml`.
4. Вкладка **Environment**:
   ```
   SITE_NAME=hivefirm.example.com
   DB_ROOT_PASSWORD=<пароль PostgreSQL>
   ADMIN_PASSWORD=<пароль Administrator>
   ```
   Усі три змінні обов'язкові. `SITE_NAME` має збігатися з доменом. Необов'язково: `BEEONE_REF` (за замовчуванням `beeone-16`), `SITE_LANGUAGE` (`uk`), `SITE_COUNTRY`, `SITE_TIME_ZONE`, `SITE_CURRENCY`.
5. **Domains**: додайте домен для сервісу `frontend`, порт `8080`. Публічні порти в compose не відкриваються.
6. Натисніть **Deploy**. Перша збірка триває кілька хвилин. Контейнер `init` створює сайт, встановлює `hivefirm` і виходить з кодом 0; після цього стартують `backend`, `websocket`, `worker`, `scheduler` і `frontend`.
7. Відкрийте домен і увійдіть як `Administrator` з `ADMIN_PASSWORD`. Сайт порожній, мова — українська; демоданих немає.

## Оновлення

Після нових мерджів у `main` просто натисніть **Deploy**. Образ збирається заново з поточного `main` (і поточного `beeone-16`), `init` виконує `bench migrate`, дані сайту (томи `pg-data`, `sites`, `logs`) зберігаються. Повторний запуск `init` безпечний.

## Локальний запуск

```
docker compose -f docker-compose.yml -f compose.ports.yaml up -d --build
```
(змінні задайте у `.env`); сайт — `http://127.0.0.1:8080`.

Видалити все разом з даними: `docker compose down -v`.

## КЕП на сервері (сервіс підпису)

Сервіс `sign` (`services/sign`) підписує звіти, ПН / РК і чеки ПРРО ключем КЕП організації. Задайте в `.env` стеку
`HIVEFIRM_SIGN_TOKEN` (довгий випадковий рядок, наприклад `openssl rand -hex 24`) і той самий токен у конфігурації сайту:

    bench --site <site> set-config hivefirm_sign_token <token>

Сервіс доступний лише у внутрішній мережі стеку (`http://hivefirm-sign:8790`). Без токена він відмовляє на всі виклики.
