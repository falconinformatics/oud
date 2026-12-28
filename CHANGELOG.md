# Changelog

All notable changes to OUD. The library, the command line and the desktop app share one version.

## 0.1.5 - not released yet

First release on PyPI, as `oud`. It needs Python 3.10 or newer.

### Renamed from SQUID to OUD

* Use `import oud`, and the commands `oud` and `oud-app`. The old names are gone.
* Clean files saved by SQUID still load.
* Odoo external IDs now start with `oud_` instead of `squid_`, and the partner currency column is `x_oud_currency`. If you already imported SQUID files into Odoo, importing OUD files would create those records a second time, so replace `squid_` with `oud_` in the existing external IDs first.

### Stage 1: Clean

* Reads Excel (`.xlsx`, `.xlsm`, `.xls`), CSV and SQLite files, one or several at a time.
* Recognises customers, vendors, items, products and charts of accounts, with column names from SAP, Oracle, Odoo, Infor M3 and Dynamics.
* Standardises values, merges repeated records that describe the same thing, flags possible duplicates, and holds back records it cannot trust with the reason.
* Ties every numeric column back to the source file, and logs every changed cell.

### Stage 2: Convert

* Writes import files for Dynamics 365 F&O, Business Central, Infor M3 and Odoo.
* Value maps translate your own codes into the ERP's.
* A table that fails a checkpoint is held back on its own; the others carry on, and the result is marked partly migrated.
* PDF and Excel validation reports, with a SHA-256 fingerprint of the output.

### Desktop app

* Started with `oud-app`: both stages, with your data and the ERP version side by side. Everything runs on your own computer.
