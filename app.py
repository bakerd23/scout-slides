"""
Scout Slides -- builds La Salle's opponent scouting deck (.pptx) with the
roster, stats, photos and Big Game Moments pre-filled from ESPN. Everything is
editable on the page before download; ESPN only provides the starting draft.

  GET  /                  -> the page (static/index.html)
  GET  /api/teams         -> [{ id, name, location, abbreviation, logo }]
  GET  /api/scout/{id}    -> { team, season, players: [...] }  (draft)
  POST /api/deck          -> .pptx built from the (edited) draft
"""

import logging
import re
import time
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import deck
import espn

app = FastAPI(title="Scout Slides", version="1.0.0")
log = logging.getLogger("scout-slides")
STATIC = __file__.rsplit("app.py", 1)[0] + "static"

_CACHE: dict[str, tuple[float, Any]] = {}


def _cached(key: str, ttl: int, loader):
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    value = loader()
    _CACHE[key] = (time.time(), value)
    return value


def _teams():
    return _cached("teams", 24 * 3600, espn.list_teams)


@app.get("/")
def index():
    return FileResponse(f"{STATIC}/index.html")


@app.get("/healthz")
def health():
    return {"ok": True}


@app.get("/api/teams")
def teams():
    try:
        return _teams()
    except Exception as e:
        raise HTTPException(502, f"ESPN fetch failed: {e}")


@app.get("/api/scout/{team_id}")
def scout(team_id: str):
    if not team_id.isdigit():
        raise HTTPException(400, "team_id must be numeric")
    try:
        return _cached(f"scout:{team_id}", 15 * 60, lambda: espn.scout(team_id, _teams()))
    except Exception as e:
        raise HTTPException(502, f"ESPN fetch failed: {e}")


class DeckRequest(BaseModel):
    team: dict[str, Any]
    players: list[dict[str, Any]]


@app.post("/api/deck")
def build(req: DeckRequest):
    try:
        data = deck.build_deck(req.team, req.players)
    except Exception as e:
        # Log the full traceback (Render logs) and tell the page what broke.
        log.exception("deck build failed")
        raise HTTPException(500, f"Deck build failed: {type(e).__name__}: {e}")
    name = (req.team.get("name") or req.team.get("location") or "Opponent").strip()
    filename = re.sub(r'[\\/:*?"<>|]', "", f"{name} Scout Slides.pptx")
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


app.mount("/static", StaticFiles(directory=STATIC), name="static")
