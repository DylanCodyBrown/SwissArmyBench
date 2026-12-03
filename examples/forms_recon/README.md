# forms_recon

A month's reconciliations as one Excel workbook, made with no Swiss Army Bench: `workbook.py` reads the
month's latest run of each reconciliation from a project's sandbox (`.sab/sandbox/sandbox.duckdb`) through
`adapter.py` and lays it out with `sab_excel.py`, the project scaffold's two files beside it.

    python workbook.py 2026-10            writes workbooks/forms_recon_2026_10.xlsx

It was the owner's first app proof of concept (a local sandbox API, a canvas and widgets); the app parts went
on 2026-12-03, when Swiss Army Bench became for data analysis and modeling only. The workbook stays: any
project may deliver one (Plans/excel.plan.md). tests/test_workbook_deliverable.py runs it on made-up data.
