"""Reference data used by standardisation and validation (ISO codes, units, synonyms)."""
from __future__ import annotations

import re
import unicodedata

# ISO 3166: alpha-2, alpha-3 and names (alternatives after "/"). "Congo" alone is left out: two countries use it.
_COUNTRY_TABLE = """
AD AND Andorra; AE ARE United Arab Emirates; AF AFG Afghanistan; AG ATG Antigua & Barbuda; AI AIA Anguilla;
AL ALB Albania; AM ARM Armenia; AO AGO Angola; AQ ATA Antarctica; AR ARG Argentina; AS ASM American Samoa;
AT AUT Austria; AU AUS Australia; AW ABW Aruba; AX ALA Åland Islands; AZ AZE Azerbaijan;
BA BIH Bosnia & Herzegovina; BB BRB Barbados; BD BGD Bangladesh; BE BEL Belgium; BF BFA Burkina Faso;
BG BGR Bulgaria; BH BHR Bahrain; BI BDI Burundi; BJ BEN Benin; BL BLM St. Barthélemy; BM BMU Bermuda;
BN BRN Brunei/Brunei Darussalam; BO BOL Bolivia; BQ BES Bonaire, Sint Eustatius and Saba; BR BRA Brazil;
BS BHS Bahamas; BT BTN Bhutan; BV BVT Bouvet Island; BW BWA Botswana; BY BLR Belarus; BZ BLZ Belize;
CA CAN Canada; CC CCK Cocos (Keeling) Islands;
CD COD DR Congo/DRC/Democratic Republic of the Congo/Congo (DRC)/Congo Kinshasa;
CF CAF Central African Republic; CG COG Republic of the Congo/Congo Republic/Congo Brazzaville;
CH CHE Switzerland; CI CIV Côte d'Ivoire/Ivory Coast; CK COK Cook Islands; CL CHL Chile; CM CMR Cameroon;
CN CHN China; CO COL Colombia; CR CRI Costa Rica; CU CUB Cuba; CV CPV Cabo Verde/Cape Verde; CW CUW Curaçao;
CX CXR Christmas Island; CY CYP Cyprus; CZ CZE Czechia/Czech Republic; DE DEU Germany; DJ DJI Djibouti;
DK DNK Denmark; DM DMA Dominica; DO DOM Dominican Republic; DZ DZA Algeria; EC ECU Ecuador; EE EST Estonia;
EG EGY Egypt; EH ESH Western Sahara; ER ERI Eritrea; ES ESP Spain; ET ETH Ethiopia; FI FIN Finland;
FJ FJI Fiji; FK FLK Falkland Islands; FM FSM Micronesia; FO FRO Faroe Islands; FR FRA France; GA GAB Gabon;
GB GBR United Kingdom/Great Britain; GD GRD Grenada; GE GEO Georgia; GF GUF French Guiana; GG GGY Guernsey;
GH GHA Ghana; GI GIB Gibraltar; GL GRL Greenland; GM GMB Gambia; GN GIN Guinea; GP GLP Guadeloupe;
GQ GNQ Equatorial Guinea; GR GRC Greece; GS SGS South Georgia and South Sandwich Islands; GT GTM Guatemala;
GU GUM Guam; GW GNB Guinea-Bissau; GY GUY Guyana; HK HKG Hong Kong/Hong Kong SAR;
HM HMD Heard and McDonald Islands; HN HND Honduras; HR HRV Croatia; HT HTI Haiti; HU HUN Hungary;
ID IDN Indonesia; IE IRL Ireland; IL ISR Israel; IM IMN Isle of Man; IN IND India;
IO IOT British Indian Ocean Territory; IQ IRQ Iraq; IR IRN Iran/Islamic Republic of Iran; IS ISL Iceland;
IT ITA Italy; JE JEY Jersey; JM JAM Jamaica; JO JOR Jordan; JP JPN Japan; KE KEN Kenya; KG KGZ Kyrgyzstan;
KH KHM Cambodia; KI KIR Kiribati; KM COM Comoros; KN KNA St. Kitts & Nevis; KP PRK North Korea; KR KOR Korea;
KW KWT Kuwait; KY CYM Cayman Islands; KZ KAZ Kazakhstan; LA LAO Laos/Lao PDR; LB LBN Lebanon; LC LCA St. Lucia;
LI LIE Liechtenstein; LK LKA Sri Lanka; LR LBR Liberia; LS LSO Lesotho; LT LTU Lithuania; LU LUX Luxembourg;
LV LVA Latvia; LY LBY Libya; MA MAR Morocco; MC MCO Monaco; MD MDA Moldova/Republic of Moldova;
ME MNE Montenegro; MF MAF St. Martin; MG MDG Madagascar; MH MHL Marshall Islands;
MK MKD North Macedonia/Macedonia; ML MLI Mali; MM MMR Myanmar/Burma; MN MNG Mongolia;
MO MAC Macao/Macau/Macao SAR; MP MNP Northern Mariana Islands; MQ MTQ Martinique; MR MRT Mauritania;
MS MSR Montserrat; MT MLT Malta; MU MUS Mauritius; MV MDV Maldives; MW MWI Malawi; MX MEX Mexico;
MY MYS Malaysia; MZ MOZ Mozambique; NA NAM Namibia; NC NCL New Caledonia; NE NER Niger; NF NFK Norfolk Island;
NG NGA Nigeria; NI NIC Nicaragua; NL NLD Netherlands; NO NOR Norway; NP NPL Nepal; NR NRU Nauru; NU NIU Niue;
NZ NZL New Zealand; OM OMN Oman; PA PAN Panama; PE PER Peru; PF PYF French Polynesia; PG PNG Papua New Guinea;
PH PHL Philippines; PK PAK Pakistan; PL POL Poland; PM SPM St. Pierre & Miquelon; PN PCN Pitcairn Islands;
PR PRI Puerto Rico; PS PSE Palestinian Authority/Palestine/State of Palestine; PT PRT Portugal; PW PLW Palau;
PY PRY Paraguay; QA QAT Qatar; RE REU Réunion; RO ROU Romania; RS SRB Serbia; RU RUS Russia; RW RWA Rwanda;
SA SAU Saudi Arabia; SB SLB Solomon Islands; SC SYC Seychelles; SD SDN Sudan; SE SWE Sweden; SG SGP Singapore;
SH SHN St Helena, Ascension, Tristan da Cunha; SI SVN Slovenia; SJ SJM Svalbard & Jan Mayen; SK SVK Slovakia;
SL SLE Sierra Leone; SM SMR San Marino; SN SEN Senegal; SO SOM Somalia; SR SUR Suriname; SS SSD South Sudan;
ST STP São Tomé & Príncipe; SV SLV El Salvador; SX SXM Sint Maarten; SY SYR Syria/Syrian Arab Republic;
SZ SWZ Eswatini/Swaziland; TC TCA Turks & Caicos Islands; TD TCD Chad; TF ATF French Southern Territories;
TG TGO Togo; TH THA Thailand; TJ TJK Tajikistan; TK TKL Tokelau; TL TLS Timor-Leste/East Timor;
TM TKM Turkmenistan; TN TUN Tunisia; TO TON Tonga; TR TUR Türkiye; TT TTO Trinidad & Tobago; TV TUV Tuvalu;
TW TWN Taiwan; TZ TZA Tanzania/United Republic of Tanzania; UA UKR Ukraine; UG UGA Uganda;
UM UMI U.S. Outlying Islands; US USA United States; UY URY Uruguay; UZ UZB Uzbekistan;
VA VAT Vatican City/Holy See; VC VCT St. Vincent & Grenadines; VE VEN Venezuela; VG VGB British Virgin Islands;
VI VIR U.S. Virgin Islands; VN VNM Vietnam; VU VUT Vanuatu; WF WLF Wallis & Futuna; WS WSM Samoa; YE YEM Yemen;
YT MYT Mayotte; ZA ZAF South Africa; ZM ZMB Zambia; ZW ZWE Zimbabwe
"""


def country_key(text: str) -> str:
    """Compare country names without accents, punctuation or a leading 'the'."""
    text = unicodedata.normalize("NFKD", str(text).upper().replace("&", " AND "))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^A-Z0-9]+", " ", text.replace(".", "").replace("'", "").replace("\u2019", "")).strip()
    return re.sub(r"^THE ", "", text)


_COUNTRIES = [entry.strip().split(" ", 2) for entry in _COUNTRY_TABLE.replace("\n", " ").split(";")]
ISO_COUNTRIES = {iso2 for iso2, _, _ in _COUNTRIES}
ISO2_TO_ISO3 = {iso2: iso3 for iso2, iso3, _ in _COUNTRIES}   # Dynamics 365 F&O stores ISO-3 by default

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
COUNTRY_LOOKUP = {country_key(k): v for k, v in COUNTRY_SYNONYMS.items()}
for _iso2, _iso3, _names in _COUNTRIES:
    for _name in (_iso3, *_names.split("/")):
        COUNTRY_LOOKUP.setdefault(country_key(_name), _iso2)

ISO_CURRENCIES = set("""
AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN
BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS
GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW
KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD
NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD
SHP SLE SOS SRD SSP STN SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES VND
VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWL
""".split())

# Only unambiguous symbols/words. "RS" (INR/PKR/LKR...), "$" (USD/CAD/AUD/SGD...) and
# "¥" (JPY/CNY) are deliberately absent:
# an ambiguous value is flagged for a human rather than guessed.
CURRENCY_SYNONYMS = {
    "US$": "USD", "USD$": "USD", "US DOLLAR": "USD", "US DOLLARS": "USD",
    "€": "EUR", "EURO": "EUR", "EUROS": "EUR", "£": "GBP", "POUND STERLING": "GBP", "STERLING": "GBP",
    "GBP£": "GBP", "YEN": "JPY", "RMB": "CNY", "YUAN": "CNY", "₹": "INR",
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

# Weights are held in kilograms, the unit the ERP weight columns are read in.
KG_PER_UNIT = {"KG": 1.0, "G": 0.001, "MG": 0.000001, "T": 1000.0, "LB": 0.45359237, "OZ": 0.028349523125}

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
    "COST OF REVENUE": "Expense", "COST OF REVENUES": "Expense", "COST OF INCOME": "Expense",
    "DIRECT COST": "Expense", "DIRECT COSTS": "Expense",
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
    "COST", "COSTS", "COMPREHENSIVE", "CAPITALISED", "CAPITALIZED", "UNBILLED", "PAYABLE", "RECEIVABLE", "ASSET", "LIABILITY",
}

# Finer account types, kept next to the five basic ones so that an ERP that has them gets them back.
# {detail: (basic type, labels)}; the details are named as in Odoo, and only exact labels count.
ACCOUNT_DETAILS = {
    "asset_receivable": ("Asset", ("RECEIVABLE", "ACCOUNTS RECEIVABLE", "TRADE RECEIVABLES")),
    "asset_cash": ("Asset", ("BANK AND CASH", "CASH AND BANK", "BANK", "CASH")),
    "asset_current": ("Asset", ("CURRENT ASSETS", "CURRENT ASSET")),
    "asset_non_current": ("Asset", ("NON CURRENT ASSETS", "NON CURRENT ASSET")),
    "asset_prepayments": ("Asset", ("PREPAYMENTS", "PREPAYMENT", "PREPAID EXPENSES", "PREPAID EXPENSE")),
    "asset_fixed": ("Asset", ("FIXED ASSETS", "FIXED ASSET")),
    "liability_payable": ("Liability", ("PAYABLE", "ACCOUNTS PAYABLE", "TRADE PAYABLES")),
    "liability_credit_card": ("Liability", ("CREDIT CARD",)),
    "liability_current": ("Liability", ("CURRENT LIABILITIES", "CURRENT LIABILITY")),
    "liability_non_current": ("Liability", ("NON CURRENT LIABILITIES", "NON CURRENT LIABILITY",
                                            "LONG TERM LIABILITIES", "LONG TERM LIABILITY")),
    "equity": ("Equity", ("EQUITY",)),
    "equity_unaffected": ("Equity", ("CURRENT YEAR EARNINGS",)),
    "income": ("Revenue", ("INCOME",)),
    "income_other": ("Revenue", ("OTHER INCOME",)),
    "expense": ("Expense", ("EXPENSES", "EXPENSE")),
    "expense_depreciation": ("Expense", ("DEPRECIATION",)),
    "expense_direct_cost": ("Expense", ("COST OF REVENUE", "COST OF GOODS SOLD", "COST OF SALES", "COGS")),
}
ACCOUNT_DETAIL_LOOKUP = {label: detail for detail, (_, labels) in ACCOUNT_DETAILS.items()
                         for label in labels + (detail.replace("_", " ").upper(),)}

# Business Central's Account Type says what an account is for, not whether it is an asset or a liability.
POSTING_TYPES = {"posting": "Posting", "heading": "Heading", "total": "Total", "begintotal": "Begin-Total",
                 "endtotal": "End-Total"}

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

# Values of a "Blocked" style column, where yes means the record is NOT active.
BLOCKED_YES = {"1", "Y", "YES", "TRUE", "T", "X", "ALL", "BLOCKED", "CLOSED", "INACTIVE", "ON HOLD"}
BLOCKED_NO = {"0", "N", "NO", "FALSE", "F", "NONE", "ACTIVE", "OPEN"}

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
