# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The regulated forms the user's 1С had and HiveFirm did not (user 2026-11-24: «всі звіти, які є в 1С, щоб так
зручно працювали»): every module is the generator of a Report Kind (`execute(filters)` → columns, the lines with
`line_code` and / or the rows of a table; `run_controls(filters)` → the checks), filled by «Заповнити все»
(tax_reporting.fill). The list of the 1С reports and where each one is in HiveFirm: catalog.py."""
