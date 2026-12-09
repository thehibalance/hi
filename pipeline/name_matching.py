#!/usr/bin/env python3
"""One company-name normalisation and one NAME_MAP for every script that matches companies by name.

Created 2026-12-09. Before, merge_seed.py and dedupe_scores_v3.py each had normalize() built on
n.replace(" co", "") and the like, which removed suffixes anywhere in a name ("Charter Communications" ->
"chartermmunications", "Universal Health Services" -> "universal healthrvices"), and two NAME_MAP copies
that had drifted 24 keys apart. Legal suffixes now come off only as whole words at the end of the name.
"""
import re
import unicodedata

LEGAL = {"inc", "incorporated", "corp", "corporation", "co", "company", "companies", "ltd", "limited", "llc",
         "lp", "llp", "plc", "sa", "se", "ag", "nv", "bv", "spa", "ab", "asa", "oyj", "group", "holdings", "holding"}


def normalize(name):
    """Lower-case ASCII, no punctuation, legal suffixes removed only as whole trailing words."""
    n = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower().strip()
    n = re.sub(r"\s*[/\\][a-z]{2,3}[/\\]?\s*$", "", n)   # SEC state suffix: /DE/, /MO, \\PA\\
    n = re.sub(r"\s*\(.*?\)", "", n)                       # parentheticals
    n = re.sub(r"\s*/\s*", " ", n)                          # "Alphabet / Google"
    n = n.replace("'", "")                                   # mcdonald's -> mcdonalds
    n = re.sub(r"[^a-z0-9& ]+", " ", n)                      # other punctuation, hyphens -> space
    words = n.split()
    while len(words) > 1 and words[-1] in LEGAL:
        words.pop()
    return " ".join(words)


# Known name mappings: seed name -> pipeline name patterns. Moved verbatim from merge_seed.py, the copy with
# the seed-matching v3 corrections; dedupe_scores_v3.py's older copy is retired.
NAME_MAP = {
    "alphabet / google": ["alphabet"],
    "alphabet": ["alphabet"],
    "ibm": ["international business machines"],
    "tiktok / bytedance": ["bytedance"],
    "meta / facebook": ["meta platforms"],
    "activision blizzard (microsoft)": ["microsoft"],  # owner's measured grade (decided 2026-11-29)
    "x / twitter": ["x corp", "twitter"],
    "ring (amazon)": ["amazon"],  # owner's measured grade (decided 2026-11-29); "ring" matched BrightSpring
    "one medical (amazon)": ["amazon"],  # owner's measured grade (decided 2026-11-29)
    "zara / inditex": ["inditex", "industria de diseno"],
    "37signals / basecamp": ["37signals", "basecamp"],
    "automattic / wordpress": ["automattic"],
    "ikea / ingka group": ["ikea", "ingka"],
    "ben & jerry's": ["ben jerry", "ben & jerry"],  # The Magnum Ice Cream Company since Dec 2025, not Unilever
    "kellanova / wk kellogg": ["kellanova", "kellogg"],
    "block (square)": ["block"],
    "whole foods market": ["whole foods", "amazon"],
    "zappos": ["amazon"],  # owner's measured grade (decided 2026-11-29)
    "ups": ["united parcel"],
    "exxonmobil": ["exxon mobil"],
    "lowe's": ["lowes", "lowe"],
    "mcdonald's": ["mcdonald"],
    "trader joe's": ["trader joe"],  # owned by Aldi Nord; ALDI in the US is Aldi Sud
    "annie's homegrown": ["annies", "annie", "general mills"],
    "burt's bees": ["burts bees", "burt", "clorox"],
    "newman's own": ["newmans own", "newman"],
    "levi strauss & co.": ["levi strauss", "levi"],
    "samsung electronics": ["samsung"],
    "shell plc": ["shell"],
    "bp": ["bp plc", "british petroleum"],
    "toyota": ["toyota motor"],
    "subaru": ["subaru corp", "fuji heavy"],
    "rivian": ["rivian automotive"],
    "accenture": ["accenture plc"],
    "deloitte": ["deloitte touche"],
    "unilever": ["unilever plc", "unilever nv"],
    "hp inc.": ["hp inc", "hewlett"],
    "dell technologies": ["dell tech"],
    "lyft": ["lyft inc"],
    "doordash": ["doordash inc"],
    "instacart": ["maplebear"],
    "robinhood": ["robinhood markets"],
    "beyond meat": ["beyond meat inc"],
    "impossible foods": ["impossible"],
    "oatly": ["oatly group"],
    "warby parker": ["warby parker inc"],
    "allbirds": ["allbirds inc"],
    "lululemon": ["lululemon athletica"],
    "gap inc.": ["gap inc"],
    "nordstrom": ["nordstrom inc"],
    "coursera": ["coursera inc"],
    "duolingo": ["duolingo inc"],
    "chegg": ["chegg inc"],
    "nintendo": ["nintendo co"],
    "danone": ["danone sa"],
    "h&m": ["hennes", "h & m"],
    "spacex": ["space exploration"],
    "dropbox": ["dropbox inc"],
    "stripe": ["stripe inc"],
    "valve corporation": ["valve corp"],
    "the new york times": ["new york times"],
    "the guardian": ["guardian media", "guardian news"],
    "fidelity investments": [],  # FMR LLC, private; "fidelity" matched Fidelity National Financial
    "vanguard": ["vanguard group"],
    "seventh generation": ["seventh gen", "unilever"],
    "kaiser permanente": ["kaiser"],
    "mayo clinic": ["mayo"],
    "wegmans": ["wegmans food"],
    "publix": ["publix super"],
    "aldi": ["aldi inc", "aldi us"],
    "biogen": ["biogen inc"],
    "moderna": ["moderna inc"],
    "reuters / thomson reuters": ["thomson reuters"],
    "aspiration": ["aspiration partners"],
    "amalgamated bank": ["amalgamated"],
}


def _pattern(p):
    """A NAME_MAP pattern in the same alphabet as normalize() output (no suffix stripping): the patterns are
    tested as substrings of normalized names, so "coca-cola" must become "coca cola"."""
    p = unicodedata.normalize("NFKD", str(p)).encode("ascii", "ignore").decode().lower().replace("'", "")
    return " ".join(re.sub(r"[^a-z0-9& ]+", " ", p).split())


NAME_MAP = {k: [_pattern(v) for v in vs] for k, vs in NAME_MAP.items()}
