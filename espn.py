"""
ESPN men's college basketball data for scout slides.

Public endpoints (no key):
  Teams:    site.api.espn.com/.../teams?limit=500
  Roster:   site.api.espn.com/.../teams/{id}/roster   (height, weight, class, position)
  Stats:    site.web.api.espn.com/.../athletes/{id}/stats    (per-season averages, with team)
  Game log: site.web.api.espn.com/.../athletes/{id}/gamelog  (current season, per game)
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Any

import requests

import school_photos

SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball"
WEB = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/mens-college-basketball"
SEARCH = "https://site.web.api.espn.com/apis/search/v2"

# No User-Agent override: since Sept 2026 ESPN's site API returns 403 for
# spoofed browser / custom UAs but serves the requests default.
HEADERS = {"Accept": "application/json"}
TIMEOUT = 12

try:
    from zoneinfo import ZoneInfo
    _ET = ZoneInfo("America/New_York")
except Exception:  # no tz database (e.g. bare Windows Python)
    _ET = None


def _get(url: str, **params) -> dict[str, Any] | None:
    try:
        r = requests.get(url, params=params or None, headers=HEADERS, timeout=TIMEOUT)
        return r.json() if r.status_code == 200 else None
    except Exception:
        return None


def current_season_year(today: date | None = None) -> int:
    """ESPN season year: 2027 means 2026-27. Rolls over on July 1."""
    today = today or date.today()
    return today.year + 1 if today.month >= 7 else today.year


def _pick_logo(logos: list[dict[str, Any]]) -> str:
    for lg in logos or []:
        if "default" in (lg.get("rel") or []):
            return lg.get("href", "")
    return (logos or [{}])[0].get("href", "") if logos else ""


# --------------------------------------------------------------------------- #
# Teams
# --------------------------------------------------------------------------- #

def list_teams() -> list[dict[str, Any]]:
    r = requests.get(f"{SITE}/teams", params={"limit": 500}, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for t in r.json()["sports"][0]["leagues"][0]["teams"]:
        tm = t["team"]
        out.append({
            "id": tm["id"],
            "name": tm.get("displayName", ""),
            "location": tm.get("location", ""),
            "abbreviation": tm.get("abbreviation", ""),
            "logo": _pick_logo(tm.get("logos", [])),
        })
    out.sort(key=lambda t: t["name"])
    return out


# --------------------------------------------------------------------------- #
# Roster
# --------------------------------------------------------------------------- #

def _headshot(h: Any) -> str:
    if isinstance(h, dict):
        return h.get("href") or ""
    return h if isinstance(h, str) else ""


def _height(a: dict[str, Any]) -> str:
    inches = a.get("height")
    if inches:
        inches = int(round(float(inches)))
        return f"{inches // 12}\u2019{inches % 12}"
    m = re.match(r"(\d+)'\s*(\d+)", a.get("displayHeight") or "")
    return f"{m.group(1)}\u2019{m.group(2)}" if m else ""


def _roster(team_id: str) -> list[dict[str, Any]]:
    # /roster 404s for the whole team if one athlete record is broken on
    # ESPN's side; the team endpoint with ?enable=roster tolerates that.
    data = _get(f"{SITE}/teams/{team_id}/roster")
    athletes = (data or {}).get("athletes")
    if athletes is None:
        data = _get(f"{SITE}/teams/{team_id}", enable="roster")
        if data is None:
            raise RuntimeError("ESPN roster unavailable")
        athletes = (data.get("team") or {}).get("athletes", [])
    out = []
    for a in athletes:
        exp = a.get("experience") or {}
        wt = a.get("weight")
        out.append({
            "id": str(a.get("id", "")),
            "name": a.get("fullName") or a.get("displayName") or "",
            "jersey": a.get("jersey", "") or "",
            "pos": (a.get("position") or {}).get("abbreviation", ""),
            "yr": exp.get("abbreviation", ""),
            "exp_years": exp.get("years") or 0,
            "ht": _height(a),
            "wt": str(int(round(float(wt)))) if wt else "",
            "photo": _headshot(a.get("headshot")),
        })
    return out


def _name_key(name: str) -> str:
    return " ".join(re.sub(r"[^a-z ]", " ", name.lower()).split())


def _alternate_athlete_ids(name: str, team_id: str, skip_id: str) -> list[str]:
    """ESPN sometimes rosters a broken duplicate record (stats 404) while the
    real one -- often made at a former school -- has the stats. Find records
    with exactly this name whose current team is this team."""
    data = _get(SEARCH, query=name, limit=25, type="player") or {}
    want, ids = _name_key(name), []
    for res in data.get("results", []):
        for c in res.get("contents", []):
            m = re.search(r"l:41~a:(\d+)", c.get("uid", ""))
            if not m or m.group(1) == skip_id or _name_key(c.get("displayName", "")) != want:
                continue
            a = (_get(f"{WEB}/athletes/{m.group(1)}") or {}).get("athlete", {})
            if str((a.get("team") or {}).get("id", "")) == str(team_id):
                ids.append(m.group(1))
    return ids


# --------------------------------------------------------------------------- #
# Stats, history and game log
# --------------------------------------------------------------------------- #

def _splits(category: dict[str, Any]) -> list[dict[str, Any]]:
    return category.get("statistics") or category.get("splits") or []


def _averages(stats: dict[str, Any]) -> tuple[list[str], list[dict[str, Any]]]:
    cat = next((c for c in stats.get("categories", []) if c.get("name") == "averages"), None)
    return (cat.get("labels", []), _splits(cat)) if cat else ([], [])


def _fmt(v: Any, digits: int = 1) -> str:
    try:
        return f"{float(v):.{digits}f}"
    except (TypeError, ValueError):
        return ""


def _season_line(labels: list[str], splits: list[dict[str, Any]], year: int) -> dict[str, Any]:
    line = {"gp": 0, "gs": 0, "min": "", "ppg": "", "apg": "", "rpg": "",
            "fg": "", "tp": "", "ft": "", "min_val": 0.0}
    rows = [s for s in splits if (s.get("season") or {}).get("year") == year]
    if not rows:
        return line
    # A mid-season transfer could show two rows; use the last (current team).
    vals = dict(zip(labels, rows[-1].get("stats") or []))
    line.update({
        "gp": int(float(vals.get("GP") or 0)),
        "gs": int(float(vals.get("GS") or 0)),
        "min": _fmt(vals.get("MIN")),
        "ppg": _fmt(vals.get("PTS")),
        "apg": _fmt(vals.get("AST")),
        "rpg": _fmt(vals.get("REB")),
        "fg": _fmt(vals.get("FG%")),
        "tp": _fmt(vals.get("3P%")),
        "ft": _fmt(vals.get("FT%")),
    })
    try:
        line["min_val"] = float(vals.get("MIN") or 0)
    except ValueError:
        pass
    return line


_LOC_CACHE: dict[str, str] = {}


def _team_location(tid: str, names: dict[str, str], fallback: str = "") -> str:
    """Short school name ('Penn State Abington', not '... Nittany Lions')."""
    if tid in names:
        return names[tid]
    if tid and tid not in _LOC_CACHE:
        detail = (_get(f"{SITE}/teams/{tid}") or {}).get("team") or {}
        _LOC_CACHE[tid] = detail.get("location") or ""
    return _LOC_CACHE.get(tid) or fallback


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _background(p: dict[str, Any], labels: list[str], splits: list[dict[str, Any]],
                team_id: str, team_loc: str, names: dict[str, str], year: int) -> str:
    """'Freshman' / 'Returner, started 31 games last season' /
    '4th year at Dayton' / 'Kentucky and Ole Miss transfer'."""
    prior = sorted((s for s in splits if ((s.get("season") or {}).get("year") or 0) < year),
                   key=lambda s: (s.get("season") or {}).get("year") or 0)
    others: list[str] = []
    for s in prior:
        tid = str(s.get("teamId") or "")
        if tid and tid != str(team_id):
            name = _team_location(tid, names, (s.get("teamSlug") or "").replace("-", " ").title())
            if name and name not in others:
                others.append(name)
    if others:
        joined = others[0] if len(others) == 1 else ", ".join(others[:-1]) + " and " + others[-1]
        return f"{joined} transfer"
    if not prior:
        return "Freshman" if p.get("yr") == "FR" else "Newcomer"
    # Class year catches redshirt seasons that have no stats row.
    seasons_here = max(len({(s.get("season") or {}).get("year") for s in prior}) + 1,
                       int(p.get("exp_years") or 0))
    text = f"{_ordinal(seasons_here)} year at {team_loc}" if seasons_here >= 4 else "Returner"
    last = _season_line(labels, splits, year - 1)
    if last["gs"] >= 10:
        text += f", started {last['gs']} games last season"
    return text


def _game_date(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return ""
    dt = dt.astimezone(_ET) if _ET else dt - timedelta(hours=5)
    return f"{dt.month}/{dt.day}"


def _int(v: Any) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _highlights(gamelog: dict[str, Any] | None, names: dict[str, str]) -> str:
    """Season-high points game plus the most notable other stat line, e.g.
    'had 21 points vs Siena 11/10 including 5 made threes, had 5 blocks vs NJIT 11/2'."""
    if not gamelog:
        return ""
    labels = gamelog.get("labels") or []
    events = gamelog.get("events") or {}
    games = []
    for st in gamelog.get("seasonTypes") or []:
        for cat in st.get("categories") or []:
            for row in cat.get("events") or []:
                ev = events.get(str(row.get("eventId")))
                if not ev:
                    continue
                vals = dict(zip(labels, row.get("stats") or []))
                opp = ev.get("opponent") or {}
                oid = str(opp.get("id"))
                games.append({
                    "d1": oid in names,
                    "id": ev.get("id"),
                    "where": "at" if ev.get("atVs") == "@" else "vs",
                    "opp": _team_location(oid, names, opp.get("displayName", "")),
                    "date": _game_date(ev.get("gameDate", "")),
                    "pts": _int(vals.get("PTS")), "reb": _int(vals.get("REB")),
                    "ast": _int(vals.get("AST")), "stl": _int(vals.get("STL")),
                    "blk": _int(vals.get("BLK")),
                    "threes": _int((vals.get("3PT") or "0-0").split("-")[0]),
                })
    if not games:
        return ""
    # Games against D1 opponents make better scouting notes; use the rest
    # only if there are none.
    games = [g for g in games if g["d1"]] or games

    def where(g):
        return f"{g['where']} {g['opp']} {g['date']}".strip()

    parts = []
    top = max(games, key=lambda g: (g["pts"], g["reb"] + g["ast"]))
    other = None
    best_ratio = 1.0
    for key, label, threshold in (("reb", "rebounds", 8), ("ast", "assists", 6),
                                  ("blk", "blocks", 3), ("stl", "steals", 3)):
        g = max(games, key=lambda g: g[key])
        ratio = g[key] / threshold
        if ratio >= best_ratio:
            best_ratio, other = ratio, (g, key, label)

    if top["pts"] > 0:
        if other and other[0]["id"] == top["id"]:
            text = f"had {top['pts']} points and {top[other[1]]} {other[2]} {where(top)}"
            other = None
        else:
            text = f"had {top['pts']} points {where(top)}"
        if top["threes"] >= 4:
            text += f" including {top['threes']} made threes"
        parts.append(text)
    if other:
        g, key, label = other
        parts.append(f"had {g[key]} {label} {where(g)}")
    return ", ".join(parts)


def _player(p: dict[str, Any], team_id: str, team_loc: str,
            names: dict[str, str], year: int) -> dict[str, Any]:
    aid = p["id"]
    stats = _get(f"{WEB}/athletes/{aid}/stats")
    if stats is None and p["name"]:
        for alt in _alternate_athlete_ids(p["name"], team_id, aid):
            stats = _get(f"{WEB}/athletes/{alt}/stats")
            if stats is not None:
                aid = alt
                break
    labels, splits = _averages(stats or {})
    line = _season_line(labels, splits, year)
    gamelog = _get(f"{WEB}/athletes/{aid}/gamelog") if line["gp"] else None
    moments = [m for m in (_background(p, labels, splits, team_id, team_loc, names, year),
                           _highlights(gamelog, names)) if m]
    return {**p, **line, "moments": ", ".join(moments)}


def _last_game_starters(team_id: str) -> set[str]:
    """Athlete ids who started the team's most recent completed game."""
    sched = _get(f"{SITE}/teams/{team_id}/schedule") or {}
    done = [e for e in sched.get("events", [])
            if ((e.get("competitions") or [{}])[0].get("status") or {}).get("type", {}).get("completed")]
    if not done:
        return set()
    summary = _get(f"{SITE}/summary", event=done[-1]["id"]) or {}
    for team in (summary.get("boxscore") or {}).get("players", []):
        if str((team.get("team") or {}).get("id")) == str(team_id):
            return {str(a["athlete"]["id"]) for st in team.get("statistics", [])
                    for a in st.get("athletes", []) if a.get("starter")}
    return set()


RESERVE_MIN_MPG = 5.0  # below this, players default to "left out" (walk-ons)


def scout(team_id: str, teams: list[dict[str, Any]]) -> dict[str, Any]:
    names = {t["id"]: t["location"] for t in teams}
    team = next((t for t in teams if t["id"] == team_id), None)
    if team is None:
        detail = (_get(f"{SITE}/teams/{team_id}") or {}).get("team") or {}
        team = {"id": team_id, "name": detail.get("displayName", ""),
                "location": detail.get("location", ""), "logo": _pick_logo(detail.get("logos", []))}
    year = current_season_year()
    stubs = _roster(team_id)
    with ThreadPoolExecutor(max_workers=8) as ex:
        players = list(ex.map(lambda p: _player(p, team_id, team["location"], names, year), stubs))
    school_photos.apply_school_photos(team_id, players)

    # Default grouping: last game's starters (else top 5 in games started);
    # reserves are others averaging RESERVE_MIN_MPG+; the rest are left out.
    last = _last_game_starters(team_id)
    starters = [p for p in players if p["id"] in last]
    if len(starters) != 5:
        players.sort(key=lambda p: (-p["gs"], -p["min_val"]))
        starters = [p for p in players if p["gs"] > 0][:5]
    for p in players:
        p["role"] = ("starter" if p in starters
                     else "reserve" if p["gp"] > 0 and p["min_val"] >= RESERVE_MIN_MPG else "out")
    starters.sort(key=lambda p: -p["min_val"])
    rest = sorted((p for p in players if p["role"] != "starter"),
                  key=lambda p: (p["role"] == "out", -p["min_val"]))
    return {"team": team, "season": f"{year - 1}-{str(year)[2:]}", "players": starters + rest}
