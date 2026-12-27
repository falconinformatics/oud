# Changelog

All notable changes to SQUID. The library, the command line and the desktop app share one version.

## 0.1.5 - not released yet

First release on PyPI, as `squid-mdq`. It needs Python 3.10 or newer.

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

* Started with `squid-app`: both stages, with your data and the ERP version side by side. Everything runs on your own computer.
