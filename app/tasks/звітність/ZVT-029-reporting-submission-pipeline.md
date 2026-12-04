---
id: ZVT-029
title: Подання звітності — КЕП, шлюз ДПС і квитанції
kind: integration
docs: звітність/подання-звітності.md
sections: Команди та кроки алгоритму А1-А6; Права; Поведінка при помилці
depends: ZVT-021, ZVT-028, ZVT-003, ZVT-020
files: beeone_app/tax_reporting/integrations/eusign.py, beeone_app/tax_reporting/integrations/dps_gateway.py, beeone_app/tax_reporting/integrations/e_reporting.py
tests: beeone_app/tests/tax_reporting/test_zvt_029_submission_pipeline.py
---

# Подання звітності — КЕП, шлюз ДПС і квитанції

## Мета
Реалізувати визначений integration за `docs/звітність/подання-звітності.md`, не підмінюючи версійні податкові правила або офіційні схеми припущеннями.

## Що зробити
1. Єдиний конвеєр перевірка→XML ZVT-028→EUSign KEP→signed journal→DPS send→перевірені receipts. Розділити стан «підписано/надіслано/прийнято/відхилено»; журнал незмінних XML/хешів.
2. До підпису перевіряти чинність сертифіката, підписанта та код організації. Приватні ключі, паролі й секрети не записувати в application DB, traceback або audit.
3. Перед send порівнювати поточний source hash і підписаний xml_hash. При timeout НЕ надсилати повторно автоматично: спочатку fetch receipts/reconcile — інакше можливе подвійне подання.
4. Перевіряти автентичність квитанцій (підпис/ланцюжок/видавець/хеш) до будь-якого статусу; повтор квитанції ідентичного типу має бути idempotent; для ПН «зареєстровано» незворотний.
5. Завантаження вхідних ПН з ЄРПН — лише якщо підтверджена capability шлюзу; мапити тільки перевірені поля, дедуплікувати; без capability команда повертає «Недоступно». Config production/staging endpoints лише з налаштувань, не вигадувати поточний протокол без evidence.

## Тести
- [x] `test_signed_xml_hash_immutable` — Змінений документ після підпису → «Документ змінено після підписання».
- [x] `test_invalid_cert_and_secret_redaction` — Прострочений/чужий сертифікат або хибний пароль → no sign, жодних секретів у логах.
- [x] `test_transport_timeout_no_auto_resend` — Timeout після send: немає автоматичного другого POST; спочатку reconcile receipts.
- [x] `test_receipt_signature_hash_rejected` — Неправильний підпис/ланцюг ДПС або інший xml_hash → no status change.
- [x] `test_receipt1_not_final_registration` — Квитанція №1 не позначає ПН «зареєстровано»; лише прийнята квитанція №2.
- [x] `test_duplicate_receipt_idempotent` — Повтор valid receipt не дублює запис чи статус.
- [x] `test_erpn_incoming_requires_gateway_capability` — Unsupported fetch incoming ERPN → «Недоступно», без вигаданих incoming documents.
- [x] `test_document_failure_does_not_stop_batch` — Невдалий документ не блокує решту пакета; помилка прив'язана до свого рядка.

## Критерії готовності
- Відповідні позитивні, негативні, concurrent/rollback assertions виконані у вказаному test file з доказом commit/exit code/expected/actual.
- Незалежний рецензент звірив source docs, реєстри, immutability та права, зберіг execution evidence. Чекбокси самі по собі не доказ.
- Регуляторні версії/XSD/API/строки не вважаються перевіреними без окремого актуального зовнішнього підтвердження.

## Поза межами
Коректність офіційного доступу/підписання, юридичної сили КЕП і актуального DPS API — окремі production gates. PDV-014 інтегрує ПН з цим конвеєром.
