"""
Headshots from a school's own athletics roster page (copied from the FT Card app).

ESPN often has no headshots for newcomers, and its photos lag behind transfers,
so for teams listed in SCHOOL_ROSTERS we default to the school's photos and
keep ESPN's only for players we can't match.

Athletics sites run on a few platforms (Sidearm nextgen, Sidearm legacy, WMT),
so rather than parse each layout we collect every image on the roster page
with a text label -- its alt/title text, its filename, or (WMT's JSON payload)
the filename stored next to the URL, or the aria-label of the bio link that
wraps a roster card -- and match a player when both their first and last
names appear in the label, preferring headshots and roster-card photos over
news/action photos that also carry the player's name.

Every photo is served through Sidearm's public image resizer, which works for
any source URL: it returns a ~60 KB 600x800 JPEG (the originals are 0.5-1 MB,
which bloats the PDF) with CORS headers, which the PDF export needs.

ESPN doesn't link to school sites, so add teams here as needed:
  ESPN team id -> men's basketball roster URL
"""

from __future__ import annotations

import html
import re
import unicodedata
from typing import Any
from urllib.parse import parse_qs, quote, urljoin, urlparse

import requests

SCHOOL_ROSTERS: dict[str, str] = {
    # Virginia Tech and its 2026-27 opponents, plus Duke (added Nov 2026).
    "259":  "https://hokiesports.com/sports/mens-basketball/roster",         # Virginia Tech
    "150":  "https://goduke.com/sports/mens-basketball/roster",              # Duke
    "2382": "https://mercerbears.com/sports/mens-basketball/roster",         # Mercer
    "2154": "https://coppinstatesports.com/sports/mens-basketball/roster",   # Coppin State
    "2294": "https://hawkeyesports.com/sports/mbball/roster",                # Iowa
    "116":  "https://mountathletics.com/sports/mens-basketball/roster",      # Mount St. Mary's
    "257":  "https://richmondspiders.com/sports/mens-basketball/roster",     # Richmond
    "77":   "https://nusports.com/sports/mens-basketball/roster",            # Northwestern
    "197":  "https://okstate.com/sports/mens-basketball/roster",             # Oklahoma State
    "295":  "https://odusports.com/sports/mens-basketball/roster",           # Old Dominion
    "145":  "https://olemisssports.com/sports/mens-basketball/roster",       # Ole Miss
    "277":  "https://wvusports.com/sports/mens-basketball/roster",           # West Virginia
    "2379": "https://umeshawksports.com/sports/mbball/roster",               # Maryland Eastern Shore
    "2515": "https://radfordathletics.com/sports/mens-basketball/roster",    # Radford
    "2116": "https://ucfknights.com/sports/mens-basketball/roster",          # UCF
    "2678": "https://vmikeydets.com/sports/mens-basketball/roster",          # VMI
    "97":   "https://gocards.com/sports/mens-basketball/roster",             # Louisville
    "154":  "https://godeacs.com/sports/mens-basketball/roster",             # Wake Forest
    "87":   "https://fightingirish.com/sports/mbball/roster",                # Notre Dame
    "103":  "https://bceagles.com/sports/mens-basketball/roster",            # Boston College
    "2567": "https://smumustangs.com/sports/mens-basketball/roster",         # SMU
    "52":   "https://seminoles.com/sports/mens-basketball/roster",           # Florida State
    "2390": "https://miamihurricanes.com/sports/mens-basketball/roster",     # Miami
    "221":  "https://pittsburghpanthers.com/sports/mens-basketball/roster",  # Pitt
    "258":  "https://virginiasports.com/sports/mbball/roster",               # Virginia
    "228":  "https://clemsontigers.com/sports/mens-basketball/roster",       # Clemson
    "25":   "https://calbears.com/sports/mens-basketball/roster",            # California
    "24":   "https://gostanford.com/sports/mens-basketball/roster",          # Stanford
    "152":  "https://gopack.com/sports/mens-basketball/roster",              # NC State
    "153":  "https://goheels.com/sports/mens-basketball/roster",             # North Carolina
    "183":  "https://cuse.com/sports/mens-basketball/roster",                # Syracuse
    "59":   "https://ramblinwreck.com/sports/m-baskbl/roster",               # Georgia Tech
    # La Salle and its 2026-27 opponents (added Dec 2026). Penn State
    # Brandywine (111199) is left out: its roster page has no photos.
    "2325": "https://goexplorers.com/sports/mens-basketball/roster",         # La Salle
    "248":  "https://uhcougars.com/sports/mens-basketball/roster",           # Houston
    "112358": "https://www.liuathletics.com/sports/mens-basketball/roster",  # LIU
    "222":  "https://villanova.com/sports/mens-basketball/roster",           # Villanova
    "218":  "https://owlsports.com/sports/mens-basketball/roster",           # Temple
    "219":  "https://pennathletics.com/sports/mens-basketball/roster",       # Penn
    "2083": "https://bucknellbison.com/sports/mens-basketball/roster",       # Bucknell
    "2747": "https://woffordterriers.com/sports/mens-basketball/roster",     # Wofford
    "2405": "https://monmouthhawks.com/sports/mens-basketball/roster",       # Monmouth
    "2619": "https://stonybrookathletics.com/sports/mens-basketball/roster", # Stony Brook
    "2808": "https://athletics.delval.edu/sports/mens-basketball/roster",    # Delaware Valley
    "252":  "https://byucougars.com/sports/mens-basketball/roster",          # BYU
    "2168": "https://daytonflyers.com/sports/mens-basketball/roster",        # Dayton
    "2230": "https://fordhamsports.com/sports/mens-basketball/roster",       # Fordham
    "45":   "https://gwsports.com/sports/mens-basketball/roster",            # George Washington
    "227":  "https://gorhody.com/sports/mens-basketball/roster",             # Rhode Island
    "2670": "https://vcuathletics.com/sports/mens-basketball/roster",        # VCU
    "139":  "https://slubillikens.com/sports/mens-basketball/roster",        # Saint Louis
    "2166": "https://davidsonwildcats.com/sports/mens-basketball/roster",    # Davidson
    "2603": "https://sjuhawks.com/sports/mens-basketball/roster",            # Saint Joseph's
    "2184": "https://goduquesne.com/sports/mens-basketball/roster",          # Duquesne
    "2244": "https://gomason.com/sports/mens-basketball/roster",             # George Mason
    "2350": "https://loyolaramblers.com/sports/mens-basketball/roster",      # Loyola Chicago
    "179":  "https://gobonnies.com/sports/mens-basketball/roster",           # St. Bonaventure
}

TIMEOUT = 15
RESIZER = "https://images.sidearmdev.com/crop"

_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_ATTR_RE = re.compile(r'([\w:-]+)="([^"]*)"')
_UNICODE_ESC_RE = re.compile(r"\\u([0-9a-fA-F]{4})")
# WMT (Nuxt) payloads store an image as ... "<original filename>","<url>" ...
# or, on some sites, with up to three strings (caption/description/alt) between.
_JSON_PAIR_RE = re.compile(
    r'"([^"/<>]{3,200}\.(?:jpe?g|png|webp))",(?:"[^"<>]{0,400}",){0,3}"(https?://[^"\s]+)"',
    re.IGNORECASE)
# Sidearm legacy pages that render the roster client-side (e.g. George Mason)
# still ship schema.org JSON-LD: {"image":{..."url":"<photo>",...},"name":"<Player>"}
_JSONLD_PERSON_RE = re.compile(
    r'"url":"(https?://[^"\s]+\.(?:jpe?g|png|webp))"[^{}]*\},"name":"([^"<>]{3,100})"',
    re.IGNORECASE)
# "head"/"headshot" in a label marks a headshot -- but not "header" (banner).
_HEAD_RE = re.compile(r"head(?!er)", re.IGNORECASE)
# Season in a label: "2026", "25-26" -> 2026. Used to prefer this year's
# headshot over an old one still on the page.
_YEAR_RE = re.compile(r"(?<!\d)(?:20(\d\d)|\d\d[-_](\d\d))(?!\d)")
# A staff title next to a photo on the roster page. Only used to keep a
# last-name-only match off a coach who shares the name (BYU: player Adam
# Stewart vs. "Chief of Staff" Doug Stewart). Whole titles only: single words
# like "video" or "coach" also turn up in JSON keys and player bios.
_STAFF_RE = re.compile(
    r"\b(?:(?:associate |assistant )?head coach|assistant coach|chief of staff|"
    r"director of [a-z]+|[a-z]+ coordinator|graduate (?:assistant|manager)|"
    r"athletic trainer|strength (?:and|&) conditioning|coaches ?/ ?staff|"
    r"coaching staff|support staff)\b", re.IGNORECASE)
_STAFF_WINDOW = 400
# Some athletics sites (e.g. UMES) 404 the python-requests default UA.
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; Scout-Slides/1.0)"}
_IMG_EXT_RE = re.compile(r"\.(?:jpe?g|png|webp)$", re.IGNORECASE)
_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def _tokens(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"\.(?:jpe?g|png|webp)\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)   # BucknerAce -> Buckner Ace
    text = re.sub(r"(?<=[A-Za-z])[.'](?=[A-Za-z])", "", text)  # L.J. -> LJ, O'Neal -> ONeal
    return [t for t in re.split(r"[^a-z]+", text.lower()) if t]


def _filename(url: str) -> str:
    return urlparse(url).path.rsplit("/", 1)[-1]


def _source_url(raw: str, base: str) -> str | None:
    raw = html.unescape(raw).strip().split()[0] if raw.strip() else ""
    if not raw or raw.startswith("data:"):
        return None
    url = urljoin(base, raw)
    parsed = urlparse(url)
    if parsed.netloc == urlparse(RESIZER).netloc:
        # Already a Sidearm resizer link: unwrap to the original.
        return parse_qs(parsed.query).get("url", [None])[0]
    if _IMG_EXT_RE.search(parsed.path):
        # Sidearm legacy appends ?width=80; drop sizing params.
        return parsed._replace(query="", fragment="").geturl()
    return url


def _link_label(page: str, pos: int) -> str:
    """aria-label of the <a> enclosing the image at pos, if any. Sidearm
    nextgen roster cards wrap the headshot in a link labeled "<Full Name>
    jersey number N full bio", even when the image's own alt is a nickname
    (Ole Miss: alt="santi trouet" for Santiago Trouet)."""
    before = page[max(0, pos - 4000):pos]
    start = before.rfind("<a ")
    if start < 0 or "</a>" in before[start:]:
        return ""
    attrs = dict(_ATTR_RE.findall(before[start:before.find(">", start) + 1]))
    return html.unescape(attrs.get("aria-label", ""))


def _candidates(page: str, base: str) -> list[tuple[str, str]]:
    """(label, original image url) pairs found on the page."""
    page = _UNICODE_ESC_RE.sub(lambda m: chr(int(m.group(1), 16)), page)
    json_pairs = _JSON_PAIR_RE.findall(page)
    by_filename = {name: url for name, url in json_pairs}
    out: list[tuple[str, str]] = []
    for m in _IMG_TAG_RE.finditer(page):
        tag = m.group(0)
        attrs = dict(_ATTR_RE.findall(tag))
        url = None
        for key in ("data-src", "src", "data-srcset", "srcset"):
            url = _source_url(attrs.get(key, ""), base)
            if url:
                break
        if not url:
            # WMT: lazy <img> with a placeholder src, alt="<Player Name>" and
            # title="<filename>"; the real URL is in the JSON payload under
            # that filename.
            url = by_filename.get(html.unescape(attrs.get("title", "")))
        if not url:
            continue
        label = " ".join([html.unescape(attrs.get("alt", "")),
                          html.unescape(attrs.get("title", "")),
                          _filename(url),
                          _link_label(page, m.start())])
        out.append((label, url))
    for name, url in json_pairs:
        out.append((name, url))
    for url, name in _JSONLD_PERSON_RE.findall(page):
        # A roster Person record, so rank it like a bio-linked roster card.
        out.append((f"{name} full bio", url))
    return out


def _resized(url: str) -> str:
    return (f"{RESIZER}?url={quote(url, safe='')}"
            "&width=600&height=800&gravity=north&type=jpeg")


def _first_last(name: str) -> tuple[str, str] | None:
    toks = [t for t in _tokens(name) if t not in _SUFFIXES]
    return (toks[0], toks[-1]) if len(toks) >= 2 else None


def _label_year(label: str) -> int:
    years = [y for y in (int(a or b) for a, b in _YEAR_RE.findall(label))
             if 15 <= y <= 40]
    return max(years, default=0)


def _match(player_name: str, cands: list[tuple[set[str], str, bool, int, bool]],
           unique_last: bool = False) -> str | None:
    """Best image whose label has the player's first and last name. If
    unique_last (no teammate shares the last name), also accept a label with
    only the last name -- some schools name files "Furphy.png" with no alt --
    but only when exactly one image matches it and it does not sit next to
    a staff title. Among equal matches, the newest season wins."""
    fl = _first_last(player_name)
    if not fl:
        return None
    first, last = fl
    best, best_score = None, (0, 0)
    for label_toks, url, is_head, year, _ in cands:
        if first in label_toks and last in label_toks:
            score = (2 + (1 if is_head else 0), year)
            if score > best_score:
                best, best_score = url, score
    if best or not unique_last:
        return best
    last_only = [(url, staff) for label_toks, url, _, _, staff in cands
                 if last in label_toks]
    if len(last_only) != 1 or last_only[0][1]:
        return None
    return last_only[0][0]


def _near_staff(page: str, src: str, names: list[str]) -> bool:
    """Any appearance of the image (by URL, file name, or a label it was
    found under) has a staff title within _STAFF_WINDOW characters."""
    for needle in {src, _filename(src), *names}:
        if len(needle) < 6:
            continue
        i = page.find(needle)
        while i >= 0:
            lo, hi = max(0, i - _STAFF_WINDOW), i + len(needle) + _STAFF_WINDOW
            if _STAFF_RE.search(page, lo, hi):
                return True
            i = page.find(needle, i + 1)
    return False


def scrape(url: str) -> list[tuple[set[str], str, bool, int, bool]]:
    r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    # The same image often appears twice (an unlabeled thumbnail and a
    # labeled full-size card), so merge labels per URL.
    page = _UNICODE_ESC_RE.sub(lambda m: chr(int(m.group(1), 16)), r.text)
    labels: dict[str, str] = {}
    raw_names: dict[str, list[str]] = {}
    for label, src in _candidates(r.text, r.url):
        labels[src] = labels.get(src, "") + " " + label
        raw_names.setdefault(src, []).append(label.strip())
    # Prefer headshots ("head" in the name) and roster-card photos (linked to
    # the player's bio) over news/action photos that also carry the name.
    return [(set(_tokens(lb)), src,
             bool(_HEAD_RE.search(lb)) or "full bio" in lb.lower(),
             _label_year(lb), _near_staff(page, src, raw_names[src]))
            for src, lb in labels.items()]


def apply_school_photos(team_id: str, players: list[dict[str, Any]]) -> None:
    """Overwrite player["photo"] in place with school headshots where matched.
    Never raises: on any failure the ESPN photos are left as-is."""
    url = SCHOOL_ROSTERS.get(team_id)
    if not url:
        return
    try:
        cands = scrape(url)
    except Exception:
        return
    lasts = [fl[1] for fl in (_first_last(p.get("name", "")) for p in players) if fl]
    for p in players:
        fl = _first_last(p.get("name", ""))
        src = _match(p.get("name", ""), cands,
                     unique_last=bool(fl) and lasts.count(fl[1]) == 1)
        if src:
            p["photo"] = _resized(src)
