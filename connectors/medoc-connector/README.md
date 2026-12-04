# HiveFirm Конектор (hivefirm-medoc.exe)

Маленька програма для Windows: сторінка HiveFirm «Медове стикування» передає через неї документи в M.E.Doc,
встановлений на тому ж комп'ютері (COM `MEDOC.ZApplication`, як обробка «Медова стиковка» для 1С).
Протокол і послідовність викликів — [docs/звітність/медове-стикування.md](../../docs/звітність/медове-стикування.md),
розділи «Протокол конектора (v1)», «v1.1», «v1.2» і «Встановлення конектора».

Версія 1.2.0 (протокол v1.2): перше читання з M.E.Doc. `POST /v1/incoming` — реєстр
`GetPrimaryDocs().GetPrimaryReestr(doc_type, move, від, до)`, обхід `First/EOF/Next`, усі поля кожного рядка (≤ 5000,
далі `truncated: true`); `POST /v1/read` — документ за `card_code` (`OpenDocumentByCode`) або `id`
(`OpenDocumentByExDocID`): тіло і таблиці `TAB1…TAB40` (пропуски як у калібруванні), `Close`, XML через
`GetDocSign(card_code, id|"", 1)` (помилка → `null`), `char_code` з `Doc.CharCode` (немає → `null`); вкладення первинних
документів у `/v1/push` (`attachments`: файли в `%TEMP%\HiveFirm\Medoc\<id>\`, `AddAppendix(шлях, id, 0)` після `Close`,
коди 1–6 — попередження, ім'я > 50 символів скорочується, разом > 20 МБ — `bad_request`). Значення VARIANT → JSON:
`VT_DATE` → `"РРРР-ММ-ДД"`/`"РРРР-ММ-ДДTГГ:ХХ:СС"`, цілі → число, `VT_R4/R8/CY/DECIMAL` → число, `VT_BOOL`, `VT_BSTR`,
`VT_NULL/EMPTY/ERROR` → `null` (`internal/comole/variant.go`, тестується на Linux). Тіло запиту — до 100 МБ.

Версія 1.1.0 (протокол v1.1): `kind` `report`/`primary` (первинні — `App.GetPrimaryDocs().OpenOrCreateDocument`),
`period_type` (2-й аргумент `OpenOrCreateByExDocID`), пакети звітів (`parent` → `App.GetPacketDoc().Add` після `Close`
додатка; коди 1–3 — попередження), `POST /v1/calibrate` (мітки в усі поля тіла й таблиць `TAB1…TAB40` → XML через
`GetDocSigning().GetDocSign(0, id, 1)`, документ завжди в кошик), `POST /v1/template`
(`GetPrimaryDocs().GetTemplate(7, blank)`), `features` у `/v1/info`.

## Збирання

Потрібен Go (cgo не потрібен), збирати можна на Linux:

```sh
./build.sh                 # dist/hivefirm-medoc.exe (64-bit) і dist/hivefirm-medoc-32.exe (32-bit)
VERSION=1.2.1 ./build.sh   # інша версія (типово 1.2.0) (main.version, її повертає /v1/info)
```

## Запуск

- Перший запуск завантаженого файлу копіює його в `%LOCALAPPDATA%\HiveFirm\Medoc\hivefirm-medoc.exe`,
  додає автозапуск `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` → `HiveFirmMedoc`, запускає копію
  і показує «HiveFirm Конектор встановлено і запущено». Права адміністратора не потрібні.
- Якщо конектор уже працює (порт 47321 відповідає як конектор) — друга копія тихо завершується.
  Нова версія поверх працюючої: файл замінюється, запрацює після «Вийти» в меню значка і повторного запуску (або після перезапуску Windows).
- Значок біля годинника: «Відкрити журнал», «Відкрити теку програми», «Вийти».
- `hivefirm-medoc.exe -console` — налагодження: без встановлення, журнал у консоль, з якої запущено.
- `hivefirm-medoc.exe -uninstall` — прибрати автозапуск (теку `%LOCALAPPDATA%\HiveFirm\Medoc` видалити вручну).

Файли в `%LOCALAPPDATA%\HiveFirm\Medoc`:

- `connector.log` — журнал (кожен запит, помилки COM з текстом M.E.Doc); понад ~5 МБ → `connector.log.1`.
- `config.json` — `{"allowed_origins": [...], "denied_origins": [...], "medoc_dir": ""}`.
  Відповідь у вікні «Дозволити сайту … передавати документи в M.E.Doc?» записується сюди; щоб передумати —
  прибрати сайт із `denied_origins` (або `allowed_origins`) і перезапустити конектор.
  `medoc_dir` — тека з `ezvit.exe`, якщо `/v1/launch` її не знаходить сам.

Перевірка, що конектор працює: `curl http://127.0.0.1:47321/v1/info` (без Origin дозволено лише цей запит).

## Тести

```sh
go vet ./... && go test ./...
GOOS=windows GOARCH=amd64 go vet ./... && GOOS=windows GOARCH=386 go vet ./...
```

Тести працюють на Linux з фальшивим M.E.Doc (`internal/medoctest`), який записує кожен виклик COM;
вони звіряють послідовність із протоколом (шапка `Edit/Append/Post/поля/Post`, таблиця без `Append` після
останнього рядка, `MoveToTrash` при помилці, `licence` на `DisableScripts`, `Sender.Send(1|0)`, попередження
для відсутніх полів; v1.1 — `PD.OpenOrCreateDocument`, `period_type`, `Packet.Add` після `Close`, мітки калібрування
число → рядок → дата, пропуски таблиць, `MoveToTrash` завжди, `GetTemplate`; v1.2 — обхід реєстру й обрізання на 5000,
читання тіла і таблиць з пропусками, `xml: null` при помилці підпису, `AddAppendix` після `Close` по порядку з
попередженнями і видаленням тимчасових файлів, перетворення VARIANT), CORS, вікно дозволу сайтів, коди помилок.
Справжній COM (`internal/comole`, лише Windows) так не перевіряється — тільки на ПК з M.E.Doc.

## Будова

| Пакет | Що робить |
|---|---|
| `main.go` | прапорці, встановлення, журнал, один екземпляр, запуск сервера і значка |
| `internal/server` | HTTP `127.0.0.1:47321`, CORS, перевірка Origin/Host, `config.json` |
| `internal/medoc` | інтерфейси COM-об'єктів, розбір значень, послідовність `/v1/push`, `/v1/status`, `/v1/fields`, `/v1/calibrate`, `/v1/template`, `/v1/incoming`, `/v1/read`, вкладення |
| `internal/sta` | один потік COM (STA): усі виклики M.E.Doc ідуть через нього по черзі |
| `internal/comole` | справжні виклики `IDispatch` (Windows); дати — `VT_DATE`, пропущений параметр — `VT_ERROR`/`DISP_E_PARAMNOTFOUND`; читання VARIANT → JSON |
| `internal/platform` | вікна повідомлень, автозапуск, пошук `ezvit.exe`, значок біля годинника (Windows) |
| `internal/medoctest` | фальшивий M.E.Doc для тестів |

Числа з JSON: ціле в межах int32 → `VT_I4`, інше → `VT_R8` (JavaScript не відрізняє `1` від `1.0`).
