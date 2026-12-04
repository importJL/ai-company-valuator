"""SIC → industry mapping.

The SEC ticker map has no industry code; the SIC code arrives with the
submissions document, one company at a time. To price a company against its
industry before every peer has a submissions document on file, VALOR maps the
SIC code onto the industry names used by the Damodaran reference datasets
(``Software (System & Application)``, ``Drug (Pharmaceutical & Biotechnology)`` …).

The mapping is **curated and explicit**: a SIC code that is not listed falls
back to the median of every industry, and the caller says so in the diagnostics
rather than pretending the match was exact.
"""

from __future__ import annotations

#: SIC prefix → Damodaran industry name.
SIC_TO_INDUSTRY: dict[str, str] = {
    # technology and software
    "3571": "Electronic (Computers & Office Equipment)",
    "3575": "Electronic (Computers & Office Equipment)",
    "3577": "Electronic (Computers & Office Equipment)",
    "3578": "Electronic (Computers & Office Equipment)",
    "3663": "Electronic (Computers & Office Equipment)",
    "3669": "Electronic (Computers & Office Equipment)",
    "3690": "Electronic (Computers & Office Equipment)",
    "7372": "Software (System & Application)",
    "7373": "Information Services",
    "7379": "Software (System & Application)",
    "4812": "Telecom (Equipment & Services)",
    "4813": "Telecom (Equipment & Services)",
    "3661": "Electronic (Computers & Office Equipment)",
    "3674": "Semiconductor",
    "3679": "Semiconductor",
    # healthcare
    "2834": "Chemical (Basic)",
    "2836": "Biotechnology",
    "2833": "Biotechnology",
    "2821": "Chemical (Specialty)",
    "2864": "Chemical (Basic)",
    "8062": "Health Care Services",
    "8069": "Health Care Services",
    "8071": "Health Care Services",
    # consumer
    "2000": "Food Processing",
    "2011": "Food Processing",
    "2030": "Food Processing",
    "2080": "Beverage (Alcoholic)",
    "2082": "Beverage (Non-Alcoholic)",
    "5812": "Restaurant",
    "5411": "Retail (General)",
    "5311": "Retail (General)",
    "5651": "Retail (Apparel & Specialty)",
    "7011": "Hotel/Gaming",
    "5814": "Restaurant",
    # financial
    "6021": "Banks/Insurance (other)",
    "6022": "Banks/Insurance (other)",
    "6199": "Banks/Insurance (other)",
    "6211": "Banks/Insurance (other)",
    "6311": "Insurance (Life)",
    "6321": "Insurance (Life)",
    "6331": "Insurance (Life)",
    "6411": "Banks/Insurance (other)",
    # industrials and energy
    "2911": "Petroleum (Production & Refining)",
    "1311": "Oil & Gas Operations",
    "1220": "Coal (Mining)",
    "2819": "Chemical (Basic)",
    "3312": "Steel/Iron Ore",
    "2411": "Steel/Iron Ore",
    "2621": "Paper",
    "3220": "Paper",
    "3350": "Steel/Iron Ore",
    "3711": "Auto: OEMs & Parts",
    "3714": "Auto: OEMs & Parts",
    "3716": "Auto: OEMs & Parts",
    "3760": "Auto: OEMs & Parts",
    "4512": "Air Transport",
    "4513": "Air Transport",
    "4212": "Transportation",
    "4213": "Transportation",
    "4214": "Transportation",
    "4700": "Transportation",
    "1600": "Construction (General Contracting & Heavy Building)",
    "1623": "Construction (General Contracting & Heavy Building)",
    "3271": "Containers/Packaging",
    "3272": "Containers/Packaging",
    "2731": "Publishers (Printing & Publishing)",
    "2741": "Publishers (Printing & Publishing)",
    "2721": "Publishers (Printing & Publishing)",
    "7532": "Auto: OEMs & Parts",
    "5088": "Transportation",
    "5045": "Transportation",
    "7371": "Precious Metals",
    "1040": "Precious Metals",
    "3550": "Machinery (Farm/Heavy Construction)",
    "3559": "Machinery (Farm/Heavy Construction)",
    "3531": "Machinery (Farm/Heavy Construction)",
    "2211": "Textile (Mill Products)",
    "2221": "Apparel",
    "2331": "Apparel",
    "3942": "Toys & Games",
    "5099": "Clothing",
}


def industry_for_sic(sic: str | int | None) -> str | None:
    """The Damodaran industry for a SIC code, or ``None`` when it is not mapped."""

    if sic is None:
        return None
    text = str(sic).strip()
    if not text:
        return None
    # SIC codes are 4 digits; the leading digits identify the industry group.
    for length in (4, 3, 2):
        if len(text) >= length:
            match = SIC_TO_INDUSTRY.get(text[:length])
            if match:
                return match
    return None


def match_industry(industry: str | None, available: list[str]) -> tuple[str | None, bool]:
    """Find the closest stored industry name.

    Returns the match and whether it was exact — a fuzzy match is reported as
    such, because a wrong industry multiple is a wrong valuation.
    """

    if not industry:
        return None, False
    lookup = {name.lower(): name for name in available}
    if industry.lower() in lookup:
        return lookup[industry.lower()], True
    # a contained match ("Software (System & Application)" inside a longer name)
    for lowered, original in lookup.items():
        if industry.lower() in lowered or lowered in industry.lower():
            return original, False
    return None, False
