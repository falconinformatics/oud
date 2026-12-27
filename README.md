![SQUID - Enterprise Master Data Quality Toolkit](https://raw.githubusercontent.com/falconinformatics/squid/main/docs/squid-logo.jpg)

# SQUID - Standard Quality & Unified Information Data

**Clean your master data before it reaches the ERP - from Python, the command line or a desktop app.**

Pre-ERP master data cleansing and migration. Squid takes messy legacy master data (Excel, CSV or SQLite),
cleans it into a finite, validated dataset, converts it to the target ERP's import format, and hands back
files that are ready to load. Everything runs on your own machine, and no data leaves it.

## Install

Squid needs Python 3.10 or newer.

```powershell
pip install squid-mdq
```

That one command installs all three parts:

| Part | What it is | How you use it |
|---|---|---|
| **Desktop app** | Clean, convert and download in two guided stages | `squid-app` |
| **Command line** | The same steps for scripts and scheduled jobs | `squid run legacy.xlsx -t odoo -o out/` |
| **Python library** | The same engine for your own code | `import squid` |

The desktop app uses Tkinter, which comes with Python on Windows and macOS. On Linux, install it with your package manager, for example `sudo apt install python3-tk`.

To work on Squid itself, clone the [repository](https://github.com/falconinformatics/squid) and run `pip install -e .[dev]` inside it.

## What SQUID is *not*

It is not an ERP, a database or a cloud service, and it does not connect to your ERP. It prepares files that you load with the ERP's own import tool. It never invents missing values, and never merges similar records without telling you.

## Two stages, three checkpoints

| Stage | Step | Checkpoint |
|---|---|---|
| 1 Clean | upload → standardise → dedupe → classify → validate → clean + held-back rows | **1 Source check**: columns present, rows counted, duplicates and blanks flagged, rows reconcile |
| 2 Convert | load clean data → pick ERP → map | **2 Conversion check**: every record mapped, codes/units/lengths valid for the ERP, nothing dropped or invented |
| | finish → download | **3 Final check**: row counts reconcile back to the source, totals match, dataset marked MIGRATED with a SHA-256 fingerprint |

No table moves to the next stage until it passes the current checkpoint. A table that fails is held back on its own: the others carry on, and the result is marked PARTLY MIGRATED. Held-back tables are named in the app, on the command line and in the reports, and are never written to the ERP files. In Python, they are in `conv.held_back`.

## Library

```python
import squid

cleaned = squid.clean("legacy.xlsx", home_country="PK")   # Stage 1
print(cleaned.summary())
cleaned = squid.clean(["customers.csv", "items.xlsx"])     # several files are cleaned together
cleaned.save("out/clean.xlsx")                            # or .db, or format="csv"

conv = squid.convert(cleaned, "d365fo")                   # Stage 2 (or convert("out/clean.xlsx", ...))
conv = squid.finalize(conv)                               # Checkpoint 3
conv.export("out/")                                       # ERP Excel, CSVs, PDF + Excel report, RAR/ZIP
```

## Command line

The sample files are in the [repository](https://github.com/falconinformatics/squid/tree/main/samples), not in the installed package.

```powershell
squid assess samples/legacy_master_data.xlsx
squid clean  samples/legacy_master_data.xlsx -o out/clean.xlsx --home-country PK
squid clean  customers.csv vendors.csv items.xlsx -o out/clean.xlsx    # several files together
squid convert out/clean.xlsx -t infor -o out/infor --value-map samples/infor_value_map.csv
squid run    samples/legacy_master_data.xlsx -t odoo -o out/odoo
squid app    # desktop app
```

Exit codes: `0` everything done, `1` error, `2` or `3` every table failed a checkpoint, `4` done but some tables were held back.

## Desktop app

Run `squid-app` (or `python -m squid app`).
- **Stage 1** lets you choose one or more files and clean them together. **Add more** brings in files from another folder. You see Checkpoint 1, the scores and a preview, then save the clean dataset as Excel, CSV or a database.
- **Stage 2** asks you to load the clean dataset and answer *"Your master data into which ERP system?"*. It then shows two windows side by side: your clean data on the left and the same records in ERP format on the right. Selecting a row on one side selects the matching record on the other. Next you click Finish, which runs Checkpoint 3, and download everything at once or each file separately.

## What is covered

- **Entities:** product master, item, chart of accounts, customer and vendor.
- **Source systems:** Squid maps column names from SAP, Oracle, Odoo, Infor M3, Dynamics and common legacy/POS headers. The aliases live in `src/squid/schemas.py`.
- **Targets:**
  - Dynamics 365 F&O (data entities)
  - Business Central (configuration packages)
  - Infor M3 (MI programs)
  - Odoo 18 and later (CSV import)

  To add an ERP, describe its entities with `TargetEntity`/`TargetField` and call `register_target()`. See `src/squid/erp/targets.py`.

Cleaning rules:

- Ambiguous values (for example the currency "Rs") are never guessed. They are flagged.
- Records with a blank or invalid mandatory field are held back in a *Rejected* sheet with the reason, so they are not silently dropped.
- Records with the same key are merged into the most complete one only if they describe the same thing. If the name, tax ID or barcode differs, or two accounts both carry a balance, all of them are held back.
- Amounts are read in the usual formats (`1,234.50`, `1.234,50`, `1,50,000`, `Rs. 500/-`, `(120.00)`). Anything unclear, such as `2 lakh`, is held back with the reason. In opening balances, `Dr` is positive and `Cr` is negative.
- Every numeric column is tied back to the original file: source = output + held back + duplicates. If the source ledger balances to zero, the clean one must too, or Checkpoint 1 fails.
- A number may be used only once per ERP table. For example, an item and a product with the same number fail Checkpoint 2 for Business Central, Infor M3 and Odoo.
- Similar names, or a shared tax ID, e-mail or barcode, are flagged for review and never merged automatically.
- Every changed cell is recorded in the *Change log* for audit.

**Value maps.** Use these when legacy codes do not fit the target, such as Infor's 3-character payment terms. Supply a cross-reference file with the columns `entity,target_field,source_value,target_value`. Examples are in [`samples/`](https://github.com/falconinformatics/squid/tree/main/samples).

- Weights are converted to kilograms. A weight without a unit is taken as kilograms, with a warning. Only net weight is converted; gross weight stays in the clean dataset.
- Business Central's Posting, Heading and Total account types, and Odoo's finer account types (Receivable, Payable...), are kept and written back to those ERPs.
- A "Blocked" or "Inactive" column is read as the opposite of active. Unclear values (`$`, `¥`, a country written `NA`) are held back.

## Company settings

- **Company currency** (`--company-currency PKR`, or the field in the app): Business Central needs the currency left blank for records in the company's own currency. Credit limits are read in the company currency; Squid lists the ones that belong to foreign-currency records but doesn't convert them.
- **Value map:** a CSV with `entity,target_field,source_value,target_value`. The target value is written exactly as given, and `*` as source value covers every other value. It works for all code fields, including countries and units.
- **Setup codes:** Business Central posting groups exist only in your company, so Squid leaves them blank and warns until the value map supplies them, for example `customer,Gen. Bus. Posting Group,*,DOMESTIC`.

## Known limits (v0.1.5)

- Some standard ERP exports are not recognised yet, including certain Dynamics 365 F&O and Odoo column names, and Business Central configuration packages. Columns cannot be mapped by hand yet, so rename those headers before loading.
- Of the Infor products, only M3 is supported, not CloudSuite Industrial (CSI).
- Target field names and lengths follow each ERP's standard import route. Check them against your ERP version and company setup. The constants are configuration defaults: item model groups, `SiteWH`. Infor M3 field lengths are not confirmed against Infor documentation.
- D365 F&O needs ISO-3 country codes. Squid maps about 100 countries, and an unmapped country fails Checkpoint 2.
- RAR archives need WinRAR's `rar.exe`. Without it, Squid writes ZIP.

## Links

- [Falcon Informatics](https://falconinformatics.com), the company behind SQUID
- [Changelog](https://github.com/falconinformatics/squid/blob/main/CHANGELOG.md)
- [Report a problem](https://github.com/falconinformatics/squid/issues)

## License

GPL-3.0. See [`LICENSE`](https://github.com/falconinformatics/squid/blob/main/LICENSE).

## Tests

```powershell
python -m pytest
```
