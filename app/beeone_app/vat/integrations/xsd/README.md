# XSD of the tax invoice (ПН) and the adjustment calculation (РК)

Official DPS schemas used by `beeone_app/vat/integrations/erpn_body.py` to build and validate the XML for ЄРПН.
The files are kept byte for byte as published (windows-1251); do not re-save them in another encoding.

| File | Form | C_DOC / C_DOC_SUB / C_DOC_VER | Legal basis (from `xs:documentation`) |
|---|---|---|---|
| `J1201016.xsd` | Податкова накладна, юридична особа | J12 / 010 / 16 | Наказ МФУ від 31.12.2015 № 1307 у редакції наказу МФУ від 09.08.2024 № 400 |
| `F1201016.xsd` | Податкова накладна, фізична особа-підприємець | F12 / 010 / 16 | the same; differs from J1201016 only by `C_DOC fixed="F12"` |
| `J1201216.xsd` | Додаток 2: розрахунок коригування кількісних і вартісних показників, юридична особа | J12 / 012 / 16 | the same order |
| `F1201216.xsd` | the same, фізична особа-підприємець | F12 / 012 / 16 | the same; differs from J1201216 only by `C_DOC fixed="F12"` |
| `common_types.xsd` | Загальні типи даних (included by all four) | — | DPS common types, СКЗ 1.34.0.0 |

## Where the files came from (downloaded 2026-11-26)

tax.gov.ua (the СКЗ package with the XSD) answers 403 to this host, so the schemas were taken from public mirrors
and cross-checked:

- `J1201016.xsd`, `common_types.xsd` — https://github.com/NadozirnySvyatoslav/l10n_ua,
  `l10n_ua_account_vat/tests/schemas/` (commit f4852a7 / 5b229e9, vendored there from the DPS package
  «СКЗ 1.34.0.0», 2025-12-30, https://tax.gov.ua/data/files/627351.zip). The same `common_types.xsd` is in three
  other directories of that repository with the same content.
- `J1201216.xsd`, `F1201016.xsd`, `F1201216.xsd` — the XSD templates of the BAS / 1С «КУП 2.5» regulated reports
  (`Reports/РегламентированныйОтчетНалоговаяНакладная/Templates/<form>/Ext/Template.bin` and
  `Reports/РегламентированныйОтчетПриложение2КНалоговойНакладной/Templates/<form>/Ext/Template.bin`) in
  https://github.com/GarryFOP/KUP25_XML. `J1201216.xsd` is identical in two more copies of the same configuration
  (https://github.com/sanchozu/SmallBusiness20 and https://github.com/Alex16111977/BASERP25_INDUSTRIALBUD), and the
  1С copy of `J1201016.xsd` equals the l10n_ua one except for the line ends (LF instead of CRLF).

SHA-256:

```
a0154f78946ca964a3fba6849dda114986d037cbf8540fc997273d19089e2c59  J1201016.xsd
118d63b8b9247651837ce11e8793431e3911794070f99b3eccb6b963a4a3c2d3  F1201016.xsd
d4a95cd8713e75841f891fdeaaa64da96cf49eb4fba1768445ea3e0d2e539d6f  J1201216.xsd
8df687983eb4ae0818e163fa9d6cf8f4cddef50e955795e249a9ed4b4783eba7  F1201216.xsd
f53226747bda74c793f2fd9e9b55d55e5073219f866b2cd29c10e60ba340fef1  common_types.xsd
```

## Why version 16 is the current one in 2026

- The DPS register of electronic forms (data.gov.ua dataset «Реєстр форм електронних документів», file
  `reestr_form_2026-06-29_deklar.csv`, as captured in l10n_ua `docs/forms-watch/reestr_baseline.csv`) lists
  `J1201016` (appendices `J1201116`, `J1201216`) and `F1201016` (`F1201116`, `F1201216`) as the tax invoice forms
  under Наказ № 1307 with the changes of Наказ № 400 of 2024-08-09. The only other J12 tax-invoice forms there are
  `J1211001` / `J1211201` (export security regime, HTYPR 22), not used by HiveFirm.
- The later DPS update СКЗ 1.34.9.0 (2026-09-30) adds no J12 forms (its list of added forms in the same
  l10n_ua `docs/forms-watch/state.json`).
- Наказ № 400 changes are in force since 2024-10-01 with no later changes of the form
  (https://buhplatforma.com.ua/article/7210-podatkova-nakladna-priklad-zapovnennya, checked 2026-11-26).

Before production, compare the files with the current СКЗ package on tax.gov.ua (from a host that can reach it); a
new version is a new file plus a new `SchemaProfile` in `erpn_body.REGISTRY`, the old profile gets `valid_to`.
