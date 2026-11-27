# XSD of the regulated reports of ДПС

The schemas of the electronic reports (DECLAR) used by `tax_reporting/xml_export.py`. Kept byte for byte as published
(windows-1251); do not re-save them in another encoding.

- Source: the official package of ДПС «Система контролю звітності» **СКЗ (edzv) 1.34.0.0** of 30.12.2025,
  https://tax.gov.ua/data/files/627351.zip (taken 2026-11-27 through the Web Archive copy, tax.gov.ua refuses this host;
  SHA-256 of the zip starts with 5fc5704640880ef8), the folder `xsd` of the installer. Only the latest version of each
  form of the families used by HiveFirm is kept: J01 (прибуток, єдиний податок), J02 (ПДВ), J03 (акциз), J05 / F05
  (ПДФО і ЄСВ), J09 (фінансова звітність), J30010 (повідомлення про прийняття працівника), F01033 / F01002 (ФОП), S01002 / S03001
  (Держстат), and `common_types.xsd`.
- `J0500111.xsd`, `J0510111.xsd`, `J0510411.xsd` and `F05…11` are newer than СКЗ 1.34.0.0: taken from
  https://github.com/NadozirnySvyatoslav/l10n_ua (`l10n_ua_tax_4df`), compare with the next СКЗ before production.
- The files that are also in that repository (J0200126 …) are identical to СКЗ.

A new version of a form: put the XSD of the new СКЗ here; `xml_export` picks the XSD by C_DOC / C_DOC_SUB / C_DOC_VER of
the form module.
