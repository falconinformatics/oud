"""Generate messy legacy master data for trying Squid.

Each sheet imitates a different source system's column names, so the
alias mapping is exercised: Oracle-style customers, SAP-style vendors,
a legacy POS item list, an Odoo-style product export and a GL chart.

    python samples/make_samples.py
"""
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent

customers = pd.DataFrame([
    # Oracle-like headers
    ["C001", "ACME TRADING LIMITED", "PK-1234567", "12 Mall Road", "Lahore", "54000", "Pakistan", "042-111-222-333", "sales@acme.pk", "pkr", "NET30", "500,000", "Retail"],
    ["C002", "globex corporation", "US-998877", "1 Globex Way", "Springfield", "62701", "USA", "+1 (217) 555-0100", "AP@Globex.com", "US$", "NET45", "1,250,000.00", "Wholesale"],
    ["C003", "Initech  Pvt. Ltd.", "", "Plot 4, I-9", "Islamabad", "44000", "PK", "051 2345678", "accounts@initech", "PKR", "NET30", "250000", ""],
    ["c001 ", "Acme Trading Ltd", "PK-1234567", "", "Lahore", "", "pakistan", "", "sales@acme.pk", "PKR", "", "", "Retail"],
    ["C004", "Umbrella Holdings LLC", "AE-55511", "Sheikh Zayed Rd", "Dubai", "", "United Arab Emirates", "+971 4 555 1234", "finance@umbrella.ae", "AED", "NET60", "(5,000)", "Wholesale"],
    ["C005", "", "", "Unknown", "Karachi", "", "PK", "", "", "PKR", "", "", ""],
    ["C006", "Stark Industries Inc.", "US-1112223", "10880 Malibu Point", "Malibu", "90265", "U.S.A.", "310-555-0199", "tony@stark.com", "USD", "NET30", "9,000,000", "Key account"],
    ["C007", "Wayne Enterprises", "US-4445556", "1007 Mountain Dr", "Gotham", "10001", "United States", "", "bruce@wayne.com", "Rs", "NET30", "750000", ""],
    ["C008", "Glob ex Corporation", "US-998877", "1 Globex Way", "Springfield", "62701", "US", "", "ap@globex.com", "USD", "NET45", "", "Wholesale"],
    ["C009", "Hooli GmbH", "DE-123456789", "Unter den Linden 5", "Berlin", "10117", "Germany", "+49 30 1234567", "buchhaltung@hooli.de", "EUR", "NET30", "1.500.000,00", ""],
    ["C010", "Pied Piper", "", "5230 Newell Rd", "Palo Alto", "94303", "Narnia", "650-555-0123", "richard@piedpiper.com", "USD", "", "", ""],
    ["C006", "Stark Industries Inc.", "US-1112223", "10880 Malibu Point", "Malibu", "90265", "U.S.A.", "310-555-0199", "tony@stark.com", "USD", "NET30", "9,000,000", "Key account"],
], columns=["CUSTOMER_NUMBER", "PARTY_NAME", "TAX_REFERENCE", "ADDRESS1", "CITY", "POSTAL_CODE",
            "COUNTRY", "PHONE_NUMBER", "EMAIL_ADDRESS", "CURRENCY_CODE", "PAYMENT_TERMS", "CREDIT_LIMIT",
            "CUSTOMER_CLASS"])

vendors = pd.DataFrame([
    # SAP-like headers
    ["V-100", "Paper World (Pvt) Ltd", "NTN-778899", "Karachi", "PK", "021-3456789", "orders@paperworld.pk", "PKR", "Z030", "Local"],
    ["V-101", "TECHPARTS SUPPLY CO.", "CN-2233", "Shenzhen", "China", "+86 755 1234 5678", "sales@techparts.cn", "CNY", "Z060", "Import"],
    ["V-102", "Fresh Foods Distribution", "", "Lahore", "PAK", "", "", "PKR", "", ""],
    ["V-103", "Office Hub LLC", "AE-99812", "Dubai", "UAE", "+971 4 222 3333", "hello@officehub", "AED", "Z030", "Import"],
    ["V-104", "Paper World Pvt Ltd", "NTN-778899", "Karachi", "Pakistan", "", "orders@paperworld.pk", "PKR", "Z030", "Local"],
    ["V-105", "Bolt & Nut Hardware", "NTN-112233", "Sialkot", "PK", "052 3555666", "info@boltnut.pk", "", "Z030", "Local"],
], columns=["LIFNR", "NAME1", "STCD1", "ORT01", "LAND1", "TELF1", "SMTP_ADDR", "WAERS", "ZTERM", "KTOKK"])

items = pd.DataFrame([
    # legacy POS headers
    ["00123", "USB-C Charging Cable 1m", "pcs", "", "4.50", "9.99", "8901234567890", "Y"],
    ["00124", "A4 Copy Paper 80gsm", "box", "Stationery", "18", "25", "8901234567891", "Y"],
    ["00125", "Mineral Water 1.5 Ltr", "Bottle", "", "0.30", "0.60", "", "Y"],
    ["00126", "Installation Service", "hrs", "", "", "45", "", "Y"],
    ["00127", "Laptop Stand Aluminium", "each", "ELEC", "22.00", "39.00", "8901234567894", "1"],
    ["00128", "Steel Screw M4 x 20", "kgs", "", "3.20", "2.90", "", "Y"],
    ["00129", "", "pcs", "", "1.00", "2.00", "", "N"],
    ["00130", "Liquid Hand Soap 500ml", "btl", "", "1,10", "2,50", "8901234567897", "Y"],
    ["00131", "Desk Chair Ergonomic", "unit", "", "85", "149", "", "Y"],
    ["00132", "Mystery item", "gross", "", "1", "2", "", "Y"],
    ["00124", "A4 Copy Paper 80gsm", "box", "Stationery", "18", "25", "8901234567891", "Y"],
], columns=["SKU", "Item Desc", "Unit", "Item Group", "Std Cost", "Retail Price", "Barcode", "Active"])

products = pd.DataFrame([
    # Odoo-like headers
    ["P-1000", "Classic Cotton Shirt", "Breathable cotton shirt", "Stitchwell", "", "Units", "storable", "0.25"],
    ["P-1001", "Wireless Mouse", "2.4GHz optical mouse", "Clicky", "ELEC", "Units", "storable", "0.08"],
    ["P-1002", "Annual Maintenance Plan", "On-site maintenance, 12 months", "", "", "Hours", "service", ""],
    ["P-1003", "Office Desk 140cm", "", "WoodWorks", "FURNITURE", "pcs", "", "32"],
    ["P-1004", "Wireless Mouse ", "2.4GHz optical mouse", "Clicky", "ELEC", "Units", "storable", "0.08"],
], columns=["default_code", "name", "description_sale", "x_brand", "categ_id", "uom_id", "detailed_type", "weight"])

coa = pd.DataFrame([
    ["1000", "ASSETS", "Asset", "", "0"],
    ["1100", "Cash and Bank", "", "1000", "0"],
    ["1110", "Cash in Hand", "Current Asset", "", "15,000.00"],
    ["1120", "Bank - HBL Current", "Bank", "1100", "1,250,000.00"],
    ["1200", "Accounts Receivable", "Receivable", "1000", "830,500.50"],
    ["2000", "LIABILITIES", "L", "", "0"],
    ["2100", "Accounts Payable", "Payable", "2000", "(410,200.00)"],
    ["3000", "Owners Equity", "Capital", "", "(1,500,000.00)"],
    ["4000", "Sales Revenue", "Income", "", "0"],
    ["5000", "Cost of Goods Sold", "COGS", "", "0"],
    ["6100", "Rent Expense", "", "", "0"],
    ["6200", "Utilities", "Expense", "6000", "0"],
    ["", "Suspense", "Asset", "", "185,300.50"],
], columns=["GL Account", "Account Description", "Account Category", "Parent", "Opening Balance"])


def main():
    xlsx = HERE / "legacy_master_data.xlsx"
    with pd.ExcelWriter(xlsx) as xw:
        customers.to_excel(xw, sheet_name="Customers", index=False)
        vendors.to_excel(xw, sheet_name="Vendors", index=False)
        items.to_excel(xw, sheet_name="Items", index=False)
        products.to_excel(xw, sheet_name="Products", index=False)
        coa.to_excel(xw, sheet_name="Chart of Accounts", index=False)
    customers.to_csv(HERE / "oracle_customers.csv", index=False)
    items.to_csv(HERE / "pos_items.csv", index=False)
    print(f"wrote {xlsx.name}, oracle_customers.csv, pos_items.csv")


if __name__ == "__main__":
    main()
