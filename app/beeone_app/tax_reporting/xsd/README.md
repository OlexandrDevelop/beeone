# XSD of the regulated reports of ДПС

The schemas of the electronic reports (DECLAR) used by `tax_reporting/xml_export.py`. Kept byte for byte as published
(windows-1251); do not re-save them in another encoding.

- Source: the official package of ДПС «Система контролю звітності» **СКЗ (edzv) 1.34.0.0** of 30.12.2025,
  https://tax.gov.ua/data/files/627351.zip (taken 2026-11-27 through the Web Archive copy, tax.gov.ua refuses this host;
  SHA-256 of the zip starts with 5fc5704640880ef8), the folder `xsd` of the installer. Only the latest version of each
  form of the families used by BeeOne is kept: J01 (прибуток, єдиний податок), J02 (ПДВ), J03 (акциз), J05 / F05
  (ПДФО і ЄСВ), J09 (фінансова звітність), J30010 (повідомлення про прийняття працівника), F01033 / F01002 (ФОП), S01002 / S03001
  (Держстат), and `common_types.xsd`.
- `J0500111.xsd`, `J0510111.xsd`, `J0510411.xsd` and `F05…11`: see «T-2831 — official v11 of the main form, Д1 and 4ДФ»
  below (they were first taken from a third-party repository, now verified against the official ДПС package).
- The files that are also in that repository (J0200126 …) are identical to СКЗ.

A new version of a form: put the XSD of the new СКЗ here; `xml_export` picks the XSD by C_DOC / C_DOC_SUB / C_DOC_VER of
the form module.

## Added 2026-11-27 for the backlog of the missing reports (T-2568…T-2577)

Taken from the same СКЗ 1.34.0.0 folder `xsd` (the Держстат schemas `S….XSD` renamed to lower-case `.xsd`), the
latest version of each form without an end date in `spr_ver.xml`:

- local taxes: J0602008 (плата за землю), J0302108 + J0312108 / J0312208 (нерухоме майно, Д1 житлова / Д2 нежитлова),
  J0303604 (транспортний податок), J0302006 + J0320106…J0320606 (екологічний податок, Д1–Д6), J0800108 / J0800207
  (рентна плата квартальна / місячна) + J0810108, J0810508, J0303507 + J0313507 (туристичний збір);
- J0201406 (звіт про суми податкових пільг), J1312006 (20-ОПП);
- VAT: J1312304 (таблиця даних платника ПДВ), J1312603 / J1316201 (повідомлення про подання пояснень щодо зупинених
  ПН/РК — постачальник / отримувач), J0299826 (Д3 заява про повернення бюджетного відшкодування), J0299326 (Д4 пільги),
  J0215826 (Д6 заява про помилки продавця);
- transfer pricing / CFC: J0104707 + J0147107 (звіт про контрольовані операції + додаток), J1800103 (повідомлення про
  участь у МГК), J0108701 / J0108601 (звіт / скорочений звіт про КІК) + J0187101, J0187201, J0187301;
- Держстат: S0220104 (3-борг), S0400123 (1-підприємництво), S0401006 (2-підприємництво), S0600118 (1-торг), S0600321
  (3-торг), S0601318 / S0603210 (1-опт квартальна / місячна), S1000219 (2-інвестиції), S1001506 (2-ОЗ ІНВ), S0500913
  (9-ЗЕЗ), S1001017 (10-зез), S1904112 / S1904417 (4-мтп місячна / річна), S1300113 (1-ІКТ), S2601007 (1-послуги),
  S0435007 (1-ціни (послуги)), S0106007 (Ф6 сегменти), S0210117 (1-Б).

## T-2585 — official Д5 / Д6 v11

`J0510511.xsd`, `J0510611.xsd`, `F0510511.xsd`, `F0510611.xsd` are unmodified bytes from the official
SKZ **1.34.9.0** update (30.09.2026), https://tax.gov.ua/data/files/719211.zip, downloaded 2026-11-27 through
https://web.archive.org/web/20261127000000id_/https://tax.gov.ua/data/files/719211.zip (direct host returns HTTP 403).
ZIP SHA-256: `ee790c4bb51e9a2a81618da2c52f9953839a3fd3cb8ee6bf60aaba7f17f92d5b`.
Extract the ZIP, then its NSIS installer with 7-Zip; schemas are in `xsd/`.

| File | SHA-256 |
|---|---|
| J0510511.xsd | 8e624643d369d75d44d7b64c95a0771a0e2cd40be0c3d36e4744937bf7e18400 |
| J0510611.xsd | a37449eda57ca8a69d5740f521e820b7e652e7268323c321f61fb0595fab48f3 |
| F0510511.xsd | 3ef12724f1cc90edf020531aa0dcb3ee4c64606f6e374b0b335a8778fb085553 |
| F0510611.xsd | 512d87e79324486f2240d5c61f57d8300e05428ae54bb5565376772646d4f6ef |

## 2026-12-02 — Держстат forms without XML before (1-підприємництво 2025, 1-ціни (пром), 1-послуги 2026)

Unmodified bytes (the upper-case `.XSD` renamed to `.xsd`), the latest version of each form in `spr_ver.xml`:

| File | Form | Package | SHA-256 |
|---|---|---|---|
| S0400124.xsd | № 1-підприємництво (річна), from the report for 2025 (наказ Держстату від 20.06.2025 № 96) | СКЗ 1.34.9.0 (719211.zip) | e7dc5eeaa12679b4bef438470521e3653f904bf90ed4ec74b8bd412c666bf48f |
| S2601008.xsd | № 1-послуги (квартальна), from I quarter 2026 (наказ Держстату від 27.06.2025 № 107) | СКЗ 1.34.9.0 (719211.zip) | 80101519861655ae3adb5a0351058602bf33f718d0d79f32d6176b56f69f25f9 |
| S0401212.xsd | № 1-ціни (пром) (місячна), from 2025 (наказ Держстату від 28.03.2024 № 66) | СКЗ 1.34.0.0 (627351.zip) | d2e4ef7e73fcf01cf0226ed6e709caf94c7f04b3ca35c66822a016a4c923d918 |

1.34.9.0 is an update package without `common_types.xsd`: these schemas include the one of 1.34.0.0 kept here.

## T-2818 — the VAT return of an individual entrepreneur (F02)

Unmodified bytes from the same СКЗ **1.34.0.0** package (627351.zip, SHA-256 `5fc5704640880ef8933734aa01f327b8e7d1c4f4bc693077cedb90a0870befe1`,
downloaded 2026-12-11 through https://web.archive.org/web/20261127000000id_/https://tax.gov.ua/data/files/627351.zip),
folder `xsd` of the NSIS installer (7-Zip). The J0… files of the same forms kept here are byte-identical to that package.
`spr/spr_doc.xml` of the package lists no current Д1 of F02 (F02005 has no version from 01.10.2024), so there is none.

| File | Form | SHA-256 |
|---|---|---|
| F0200126.xsd | Декларація з ПДВ (фізична особа) | 8f2475eb3bcd34a0ed229395b34588dc9a0f0e75032da80b2a7ceb888ce79967 |
| F0215226.xsd | Д2 (фізична особа) | a3ed55636f50ad8448520cdfc6a1a9748c4cc03a6e954f0b4a1483e77a9be862 |
| F0217026.xsd | Уточнюючий розрахунок з ПДВ (фізична особа) | 903be17c386cd4491226840168ae8b324c945ab3f925231f801e671b34d4b49a |
| F0299826.xsd | Д3 заява про повернення бюджетного відшкодування (фізична особа) | c3049af7804f4938595744afb67663f85846cbe813fa5ec49b79e2da9df2b07b |

## T-2831 — official v11 of the main form, Д1 and 4ДФ

The files below were first taken from https://github.com/NadozirnySvyatoslav/l10n_ua. They are compared (`cmp`) with the
official update **СКЗ 1.34.9.0** (30.09.2026, `edzv-1.34.9.0-upd-setup.exe` inside https://tax.gov.ua/data/files/719211.zip,
ZIP SHA-256 `ee790c4bb51e9a2a81618da2c52f9953839a3fd3cb8ee6bf60aaba7f17f92d5b`, downloaded 2026-12-12 through
https://web.archive.org/web/20261127000000id_/https://tax.gov.ua/data/files/719211.zip; the NSIS installer was opened
with 7-Zip, folder `xsd`): the bytes are **identical**, so no file changed — they are the official ones.

| File | SHA-256 |
|---|---|
| J0500111.xsd | df02ee1e3d1a696036e3008322073d1ae43119596edd5105d48fc54d6c56d846 |
| J0510111.xsd | 567d002432ea80527f62c488861a7bfc6901fbd177e01f080fb0b83bbd3f3aec |
| J0510411.xsd | fd4c7305bfd1fe1e5f5848f84be17a9bbb93d677c2f287b44133f30b28adcf27 |
| F0500111.xsd | 37677889d04b25b57b872ec94f379121acdd0909d9e1fb94837e881aee6193e3 |
| F0510111.xsd | 480a2342d9a759471404766e8d2cc9a706b7e7bb34cc5fe610d50c7e36180c66 |
| F0510411.xsd | a610ba788cd461ff2f47336dbd919496cc0451bc07470080ddfb3ab83091c16d |

The v10 forms of a legal entity and of FOP (J05…10 / F05…10, from СКЗ 1.34.0.0) are MONTHLY (HZM, one column G3): FOP files
them monthly up to the II quarter 2026; the quarterly F05 (HZKV, three columns) exists from v11 only.

## T-2853 — the notice of hiring of an individual entrepreneur (F30)

Unmodified bytes from the same СКЗ **1.34.0.0** package (627351.zip), folder `xsd` of the installer. They differ from the
J3001004 / J3001005 kept here only in `C_DOC` (`F30`) and `HTIN` (`DGHTINF`, РНОКПП).

| File | Form | SHA-256 |
|---|---|---|
| F3001004.xsd | Повідомлення про прийняття працівника, 01.12.2024–30.04.2025 | a79e51eb3bc4fe5118162612ed19779fbe0f17337b62296bbc4782d7c71a9403 |
| F3001005.xsd | Повідомлення про прийняття працівника, from 01.05.2025 | e82636b3beb77eb7d0f736660ad3cf38cfe437796e763140721175e3b55ce6c9 |
