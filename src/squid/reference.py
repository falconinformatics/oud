"""Reference data used by standardisation and validation (ISO codes, units, synonyms)."""
from __future__ import annotations

ISO_COUNTRIES = set("""
AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS
BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE
EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM
HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC
LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA
NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW
SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO
TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW
""".split())

# Names and ISO-3 codes that legacy systems commonly store instead of ISO-2.
COUNTRY_SYNONYMS = {
    "UNITED STATES": "US", "UNITED STATES OF AMERICA": "US", "USA": "US", "U.S.A.": "US", "U.S.": "US",
    "AMERICA": "US", "UNITED KINGDOM": "GB", "UK": "GB", "GREAT BRITAIN": "GB", "ENGLAND": "GB",
    "GBR": "GB", "PAKISTAN": "PK", "PAK": "PK", "INDIA": "IN", "IND": "IN", "UNITED ARAB EMIRATES": "AE",
    "UAE": "AE", "ARE": "AE", "SAUDI ARABIA": "SA", "KSA": "SA", "SAU": "SA", "QATAR": "QA", "QAT": "QA",
    "OMAN": "OM", "OMN": "OM", "KUWAIT": "KW", "KWT": "KW", "BAHRAIN": "BH", "BHR": "BH",
    "CHINA": "CN", "CHN": "CN", "PRC": "CN", "JAPAN": "JP", "JPN": "JP", "GERMANY": "DE", "DEU": "DE",
    "FRANCE": "FR", "FRA": "FR", "ITALY": "IT", "ITA": "IT", "SPAIN": "ES", "ESP": "ES",
    "NETHERLANDS": "NL", "HOLLAND": "NL", "NLD": "NL", "BELGIUM": "BE", "BEL": "BE",
    "SWITZERLAND": "CH", "CHE": "CH", "AUSTRIA": "AT", "AUT": "AT", "SWEDEN": "SE", "SWE": "SE",
    "NORWAY": "NO", "NOR": "NO", "DENMARK": "DK", "DNK": "DK", "FINLAND": "FI", "FIN": "FI",
    "IRELAND": "IE", "IRL": "IE", "PORTUGAL": "PT", "PRT": "PT", "POLAND": "PL", "POL": "PL",
    "TURKEY": "TR", "TURKIYE": "TR", "TUR": "TR", "RUSSIA": "RU", "RUSSIAN FEDERATION": "RU", "RUS": "RU",
    "CANADA": "CA", "CAN": "CA", "MEXICO": "MX", "MEX": "MX", "BRAZIL": "BR", "BRA": "BR",
    "ARGENTINA": "AR", "ARG": "AR", "AUSTRALIA": "AU", "AUS": "AU", "NEW ZEALAND": "NZ", "NZL": "NZ",
    "SINGAPORE": "SG", "SGP": "SG", "MALAYSIA": "MY", "MYS": "MY", "INDONESIA": "ID", "IDN": "ID",
    "THAILAND": "TH", "THA": "TH", "VIETNAM": "VN", "VIET NAM": "VN", "VNM": "VN",
    "PHILIPPINES": "PH", "PHL": "PH", "SOUTH KOREA": "KR", "KOREA": "KR", "KOR": "KR",
    "HONG KONG": "HK", "HKG": "HK", "TAIWAN": "TW", "TWN": "TW", "BANGLADESH": "BD", "BGD": "BD",
    "SRI LANKA": "LK", "LKA": "LK", "NEPAL": "NP", "NPL": "NP", "AFGHANISTAN": "AF", "AFG": "AF",
    "IRAN": "IR", "IRN": "IR", "IRAQ": "IQ", "IRQ": "IQ", "EGYPT": "EG", "EGY": "EG",
    "SOUTH AFRICA": "ZA", "ZAF": "ZA", "NIGERIA": "NG", "NGA": "NG", "KENYA": "KE", "KEN": "KE",
    "MOROCCO": "MA", "MAR": "MA", "JORDAN": "JO", "JOR": "JO", "LEBANON": "LB", "LBN": "LB",
    "ISRAEL": "IL", "ISR": "IL", "GREECE": "GR", "GRC": "GR", "CZECH REPUBLIC": "CZ", "CZECHIA": "CZ",
    "HUNGARY": "HU", "ROMANIA": "RO", "UKRAINE": "UA",
}

ISO_CURRENCIES = set("""
AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN
BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS
GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW
KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD
NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD
SHP SLE SOS SRD SSP STN SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES VND
VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWL
""".split())

# Only unambiguous symbols/words. "RS" (INR/PKR/LKR...) is deliberately absent:
# an ambiguous value is flagged for a human rather than guessed.
CURRENCY_SYNONYMS = {
    "$": "USD", "US$": "USD", "USD$": "USD", "DOLLAR": "USD", "US DOLLAR": "USD", "DOLLARS": "USD",
    "€": "EUR", "EURO": "EUR", "EUROS": "EUR", "£": "GBP", "POUND STERLING": "GBP", "STERLING": "GBP",
    "GBP£": "GBP", "¥": "JPY", "YEN": "JPY", "RMB": "CNY", "YUAN": "CNY", "₹": "INR",
    "INDIAN RUPEE": "INR", "PAKISTANI RUPEE": "PKR", "PKRS": "PKR", "AED DIRHAM": "AED",
    "UAE DIRHAM": "AED", "SAUDI RIYAL": "SAR", "QATARI RIYAL": "QAR", "CAD$": "CAD", "C$": "CAD",
    "A$": "AUD", "AU$": "AUD", "NZ$": "NZD", "S$": "SGD", "CHF.": "CHF", "SFR": "CHF",
}

# Words allowed around an amount. Any other word ('lakh', 'million', 'kg') changes its meaning.
AMOUNT_WORDS = ISO_CURRENCIES | {
    "RS", "RE", "RUPEE", "RUPEES", "PKRS", "US", "DOLLAR", "DOLLARS", "EURO", "EUROS", "POUND", "POUNDS",
    "DH", "DHS", "DIRHAM", "DIRHAMS", "SR", "RIYAL", "RIYALS", "RMB", "YUAN", "YEN", "SFR", "TK", "AU", "NZ",
    "HK", "C", "A", "S", "LCY", "ONLY",
}

# Squid canonical units of measure and the spellings found in legacy data.
UOM_CANONICAL = {
    "EA": "Each", "BOX": "Box", "PACK": "Pack", "DZ": "Dozen", "SET": "Set", "PAIR": "Pair",
    "ROLL": "Roll", "CTN": "Carton", "BAG": "Bag", "BTL": "Bottle", "CAN": "Can",
    "KG": "Kilogram", "G": "Gram", "MG": "Milligram", "T": "Tonne", "LB": "Pound", "OZ": "Ounce",
    "L": "Litre", "ML": "Millilitre", "GAL": "Gallon",
    "M": "Metre", "CM": "Centimetre", "MM": "Millimetre", "KM": "Kilometre",
    "IN": "Inch", "FT": "Foot", "YD": "Yard", "M2": "Square metre", "M3": "Cubic metre",
    "HR": "Hour", "DAY": "Day",
}

UOM_SYNONYMS = {
    "EACH": "EA", "PC": "EA", "PCS": "EA", "PCE": "EA", "PIECE": "EA", "PIECES": "EA", "UNIT": "EA",
    "UNITS": "EA", "NOS": "EA", "NO": "EA", "NUMBER": "EA", "ST": "EA", "STK": "EA", "UN": "EA",
    "BX": "BOX", "BOXES": "BOX", "PK": "PACK", "PKT": "PACK", "PACKET": "PACK", "PACKS": "PACK",
    "DOZEN": "DZ", "DOZ": "DZ", "SETS": "SET", "PR": "PAIR", "PAIRS": "PAIR", "RL": "ROLL",
    "ROLLS": "ROLL", "CARTON": "CTN", "CARTONS": "CTN", "BAGS": "BAG", "BOTTLE": "BTL",
    "BOTTLES": "BTL", "CANS": "CAN",
    "KGS": "KG", "KILO": "KG", "KILOS": "KG", "KILOGRAM": "KG", "KILOGRAMS": "KG",
    "GM": "G", "GMS": "G", "GR": "G", "GRAM": "G", "GRAMS": "G", "MILLIGRAM": "MG",
    "TON": "T", "TONS": "T", "TONNE": "T", "TONNES": "T", "MT": "T",
    "LBS": "LB", "POUND": "LB", "POUNDS": "LB", "OUNCE": "OZ", "OUNCES": "OZ",
    "LT": "L", "LTR": "L", "LTRS": "L", "LITRE": "L", "LITER": "L", "LITRES": "L", "LITERS": "L",
    "MILLILITRE": "ML", "MILLILITER": "ML", "GALLON": "GAL", "GALLONS": "GAL",
    "MTR": "M", "MTRS": "M", "METER": "M", "METRE": "M", "METERS": "M", "METRES": "M",
    "CENTIMETER": "CM", "CENTIMETRE": "CM", "MILLIMETER": "MM", "MILLIMETRE": "MM",
    "KILOMETER": "KM", "KILOMETRE": "KM", "INCH": "IN", "INCHES": "IN", "FEET": "FT",
    "FOOT": "FT", "YARD": "YD", "YARDS": "YD", "SQM": "M2", "SQ M": "M2", "SQ.M": "M2",
    "CBM": "M3", "CU M": "M3", "H": "HR", "HRS": "HR", "HOUR": "HR", "HOURS": "HR",
    "DAYS": "DAY", "D": "DAY",
}

ACCOUNT_TYPES = ("Asset", "Liability", "Equity", "Revenue", "Expense")

ACCOUNT_TYPE_SYNONYMS = {
    "A": "Asset", "ASSET": "Asset", "ASSETS": "Asset", "CURRENT ASSET": "Asset", "FIXED ASSET": "Asset",
    "BANK": "Asset", "CASH": "Asset", "RECEIVABLE": "Asset", "INVENTORY": "Asset",
    "L": "Liability", "LIABILITY": "Liability", "LIABILITIES": "Liability", "PAYABLE": "Liability",
    "CURRENT LIABILITY": "Liability", "LONG TERM LIABILITY": "Liability",
    "Q": "Equity", "EQUITY": "Equity",   # a bare "E" may be Equity or Expense, so it is not guessed
    "CAPITAL": "Equity", "OWNERS EQUITY": "Equity",
    "RETAINED EARNINGS": "Equity",
    "R": "Revenue", "REVENUE": "Revenue", "INCOME": "Revenue", "SALES": "Revenue",
    "OTHER INCOME": "Revenue", "I": "Revenue",
    "X": "Expense", "EXPENSE": "Expense", "EXPENSES": "Expense", "EXP": "Expense", "COST": "Expense",
    "COGS": "Expense", "COST OF SALES": "Expense", "COST OF GOODS SOLD": "Expense",
    "OPERATING EXPENSE": "Expense",
    # names whose words point to the wrong statement
    "PREPAID EXPENSE": "Asset", "PREPAID EXPENSES": "Asset", "PREPAYMENT": "Asset", "PREPAYMENTS": "Asset",
    "ACCRUED INCOME": "Asset", "ACCRUED REVENUE": "Asset", "ACCUMULATED DEPRECIATION": "Asset",
    "ACCRUED EXPENSE": "Liability", "ACCRUED EXPENSES": "Liability", "ACCRUALS": "Liability",
    "DEFERRED INCOME": "Liability", "DEFERRED REVENUE": "Liability", "UNEARNED INCOME": "Liability",
    "UNEARNED REVENUE": "Liability", "BANK LOAN": "Liability", "BANK LOANS": "Liability",
    "BANK OVERDRAFT": "Liability",
    "CASH AND BANK": "Asset", "BANK AND CASH": "Asset", "SHARE CAPITAL": "Equity",
}

# Last word of a longer type name.
ACCOUNT_TYPE_ENDINGS_ALWAYS = {
    "PAYABLE": "Liability", "PAYABLES": "Liability", "RECEIVABLE": "Asset", "RECEIVABLES": "Asset",
    "LIABILITY": "Liability", "LIABILITIES": "Liability", "ASSET": "Asset", "ASSETS": "Asset", "EQUITY": "Equity",
}
ACCOUNT_TYPE_ENDINGS = {
    "EXPENSE": "Expense", "EXPENSES": "Expense", "REVENUE": "Revenue", "REVENUES": "Revenue", "INCOME": "Revenue",
}
ACCOUNT_TYPE_REVERSERS = {
    "PREPAID", "ACCRUED", "DEFERRED", "UNEARNED", "ADVANCE", "OUTSTANDING", "PROVISION", "PROVISIONS", "RESERVE",
    "COMPREHENSIVE", "CAPITALISED", "CAPITALIZED", "UNBILLED", "PAYABLE", "RECEIVABLE", "ASSET", "LIABILITY",
}

ITEM_TYPES = ("Inventory", "Service", "NonInventory")

ITEM_TYPE_SYNONYMS = {
    "INVENTORY": "Inventory", "STOCK": "Inventory", "STOCKED": "Inventory", "STORABLE": "Inventory",
    "PRODUCT": "Inventory", "GOODS": "Inventory", "ITEM": "Inventory", "FERT": "Inventory",
    "HAWA": "Inventory", "ROH": "Inventory", "FINISHED": "Inventory", "RAW": "Inventory",
    "SERVICE": "Service", "SERVICES": "Service", "SRV": "Service", "DIEN": "Service",
    "NON INVENTORY": "NonInventory", "NON-INVENTORY": "NonInventory", "NONINVENTORY": "NonInventory",
    "NON STOCK": "NonInventory", "NON-STOCK": "NonInventory", "CONSUMABLE": "NonInventory",
    "CONSU": "NonInventory", "NLAG": "NonInventory",
}

TRUE_VALUES = {"1", "Y", "YES", "TRUE", "T", "ACTIVE", "A", "ENABLED", "OPEN"}
FALSE_VALUES = {"0", "N", "NO", "FALSE", "F", "INACTIVE", "I", "DISABLED", "BLOCKED", "CLOSED", "OBSOLETE"}

# Legal-form spellings normalised in organisation names (applied to the end of the name).
LEGAL_SUFFIXES = [
    (r"(?:private\s+limited|pvt\.?\s*ltd\.?|\(pvt\.?\)\s*ltd\.?)", "Pvt Ltd"),
    (r"(?:limited|ltd\.?)", "Ltd"),
    (r"(?:incorporated|inc\.?)", "Inc"),
    (r"(?:corporation|corp\.?)", "Corp"),
    (r"(?:l\.\s*l\.\s*c\.?|llc\.?)", "LLC"),
    (r"(?:gmbh)", "GmbH"),
    (r"(?:plc\.?)", "PLC"),
    (r"(?:company|co\.)", "Co"),
]

# Words ignored when comparing names for duplicates.
NAME_NOISE_WORDS = {
    "the", "ltd", "limited", "inc", "incorporated", "corp", "corporation", "co", "company", "llc",
    "pvt", "private", "gmbh", "plc", "and", "&", "of", "sa", "ag", "bv", "group", "trading",
}

# Default keyword rules for classifying items/products with no category.
DEFAULT_CATEGORY_RULES = {
    "SERVICE": ["service", "installation", "install", "repair", "maintenance", "consulting",
                 "labour", "labor", "support", "subscription", "freight", "delivery"],
    "ELEC": ["cable", "charger", "laptop", "monitor", "keyboard", "mouse", "usb", "battery",
                    "adapter", "printer", "router", "phone", "headset", "led", "hdmi"],
    "STATIONERY": ["pen", "pencil", "paper", "notebook", "stapler", "a4", "envelope", "marker",
                   "folder", "toner", "ink", "file"],
    "FOODBEV": ["water", "juice", "coffee", "tea", "rice", "sugar", "oil", "milk", "flour",
                 "biscuit", "snack", "soda"],
    "CLEANING": ["soap", "detergent", "bleach", "cleaner", "mop", "tissue", "sanitizer", "wipes"],
    "HARDWARE": ["screw", "bolt", "nut", "hammer", "drill", "pipe", "nail", "valve", "wire",
                 "spanner", "wrench", "tape"],
    "APPAREL": ["shirt", "trouser", "shoe", "jacket", "cap", "glove", "uniform", "sock"],
    "FURNITURE": ["chair", "desk", "table", "cabinet", "shelf", "sofa"],
}

# Default first-digit convention for chart-of-accounts classification.
DEFAULT_COA_DIGIT_RULES = {
    "1": "Asset", "2": "Liability", "3": "Equity", "4": "Revenue",
    "5": "Expense", "6": "Expense", "7": "Expense", "8": "Expense", "9": "Expense",
}


# ISO-2 -> ISO-3 (Dynamics 365 F&O stores ISO-3 country/region IDs by default).
ISO2_TO_ISO3 = {v: k for k, v in COUNTRY_SYNONYMS.items() if len(k) == 3 and k.isalpha()}
ISO2_TO_ISO3.update({"US": "USA", "GB": "GBR", "CZ": "CZE", "HU": "HUN", "RO": "ROU", "UA": "UKR",
                     "LU": "LUX", "IS": "ISL", "CY": "CYP", "MT": "MLT", "SK": "SVK", "SI": "SVN",
                     "HR": "HRV", "RS": "SRB", "BG": "BGR", "LT": "LTU", "LV": "LVA", "EE": "EST",
                     "CL": "CHL", "CO": "COL", "PE": "PER", "VE": "VEN", "EC": "ECU", "UY": "URY",
                     "DZ": "DZA", "TN": "TUN", "LY": "LBY", "ET": "ETH", "GH": "GHA", "TZ": "TZA",
                     "UG": "UGA", "SY": "SYR", "YE": "YEM", "KZ": "KAZ", "UZ": "UZB", "MM": "MMR",
                     "KH": "KHM", "MO": "MAC", "MV": "MDV"})
