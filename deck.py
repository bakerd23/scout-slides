"""
Builds the scout deck from template.pptx (made from La Salle's Dayton deck by
tools/make_template.py).

Template slides (0-based):
  0-12  title, film dividers, Overview / Offense / Defense / Keys, Personnel,
        Starters divider -- only the opponent's name changes ({{TEAM}} tokens)
  13    the player card, duplicated once per player
  14    Reserves divider
  15    closing "BEAT {{TEAM_UPPER}}" slide

On each card the stats, bio, photo and Big Game Moments are filled in; the
Shoots / Drives / GO TO boxes keep their "x" for the staff to write.
"""

from __future__ import annotations

import base64
import copy
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import requests
from PIL import Image
from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Pt

TEMPLATE = Path(__file__).resolve().parent / "template.pptx"
STARTERS_DIVIDER, CARD, RESERVES_DIVIDER, CLOSING = 12, 13, 14, 15
PHOTO_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; Scout-Slides/1.0)"}
R_EMBED = qn("r:embed")


# --------------------------------------------------------------------------- #
# Text helpers
# --------------------------------------------------------------------------- #

def _set_para(p, text: str, size: int | None = None) -> None:
    """Replace a paragraph's text, keeping the first run's formatting."""
    runs = p.runs
    if not runs:
        runs = [p.add_run()]
    runs[0].text = text
    if size:
        runs[0].font.size = Pt(size)
    for r in runs[1:]:
        r._r.getparent().remove(r._r)


def _replace_tokens(prs, team: dict[str, Any]) -> None:
    loc = team.get("location") or team.get("name") or ""
    full = team.get("name") or loc
    for slide in prs.slides:
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            for p in shape.text_frame.paragraphs:
                for r in p.runs:
                    if "{{" in r.text:
                        r.text = (r.text.replace("{{TEAM_FULL}}", full)
                                  .replace("{{TEAM_UPPER}}", loc.upper())
                                  .replace("{{TEAM}}", loc))


def _v(x: Any) -> str:
    return str(x) if x not in (None, "") else "x"


def _name_size(text: str) -> int:
    # The template's name box fits ~17 characters at 30pt (Aaron used 26pt
    # for "#14 Julian Washington").
    return 30 if len(text) <= 17 else max(20, int(30 * 17.5 / len(text)))


# --------------------------------------------------------------------------- #
# Slide duplication
# --------------------------------------------------------------------------- #

def _duplicate(prs, src):
    new = prs.slides.add_slide(src.slide_layout)
    tree = new.shapes._spTree
    for el in list(tree)[2:]:          # drop layout placeholders
        tree.remove(el)
    for el in list(src.shapes._spTree)[2:]:
        tree.append(copy.deepcopy(el))
    src_bg = src._element.cSld.bg
    if src_bg is not None:
        new._element.cSld.insert(0, copy.deepcopy(src_bg))
    # Re-point image references at relationships on the new slide.
    for el in new._element.iter():
        rid = el.get(R_EMBED)
        if rid and rid in src.part.rels:
            rel = src.part.rels[rid]
            el.set(R_EMBED, new.part.relate_to(rel.target_part, rel.reltype))
    return new


def _reorder(prs, order: list) -> None:
    """Rewrite the slide list as `order` (slides); slides not listed are removed."""
    sld_ids = prs.slides._sldIdLst
    by_slide = {id(s): sid for s, sid in zip(prs.slides, list(sld_ids))}
    keep = [by_slide[id(s)] for s in order]
    for sid in list(sld_ids):
        if sid not in keep:
            prs.part.drop_rel(sid.rId)
        sld_ids.remove(sid)
    for sid in keep:
        sld_ids.append(sid)


# --------------------------------------------------------------------------- #
# Photos
# --------------------------------------------------------------------------- #

def _photo_bytes(url: str, aspect: float) -> bytes | None:
    """Download and crop to the card's photo frame (width / height)."""
    if not url:
        return None
    try:
        if url.startswith("data:"):                    # uploaded on the page
            raw = base64.b64decode(url.split(",", 1)[1])
        elif url.startswith(("http://", "https://")):
            r = requests.get(url, headers=PHOTO_HEADERS, timeout=15)
            r.raise_for_status()
            raw = r.content
        else:
            return None
        img = Image.open(io.BytesIO(raw))
    except Exception:
        return None
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        img = bg
    else:
        img = img.convert("RGB")
    w, h = img.size
    if w / h > aspect:                 # too wide: crop the sides
        nw = int(h * aspect)
        img = img.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:                              # too tall: keep the top (the face)
        img = img.crop((0, 0, w, int(w / aspect)))
    if img.height > 900:
        img = img.resize((int(900 * aspect), 900), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


# --------------------------------------------------------------------------- #
# Card
# --------------------------------------------------------------------------- #

def _fill_card(slide, p: dict[str, Any], photo: bytes | None) -> None:
    for shape in slide.shapes:
        if shape.shape_type == 13 and photo:            # picture
            _, rid = slide.part.get_or_add_image_part(io.BytesIO(photo))
            shape._element.blipFill.blip.rEmbed = rid
            continue
        if not shape.has_text_frame:
            continue
        paras = shape.text_frame.paragraphs
        text = shape.text_frame.text.strip()
        if text.startswith("#"):
            name = f"#{p.get('jersey', '')} {p.get('name', '')}".strip()
            _set_para(paras[0], name, _name_size(name))
        elif text.startswith("Pos:") and len(paras) >= 2:
            _set_para(paras[0], f"Pos: {_v(p.get('pos'))} Yr: {_v(p.get('yr'))}  ")
            _set_para(paras[1], f"HT: {_v(p.get('ht'))}  WT: {_v(p.get('wt'))}")
        elif text.startswith("Min:") and len(paras) >= 2:
            _set_para(paras[0], f"Min: {_v(p.get('min'))} PPG: {_v(p.get('ppg'))} "
                                f"APG: {_v(p.get('apg'))}\u00a0 RPG: {_v(p.get('rpg'))}")
            _set_para(paras[1], f"FG%: {_v(p.get('fg'))}%  3FG%: {_v(p.get('tp'))}%  "
                                f"FT%: {_v(p.get('ft'))}%")
        elif text.startswith("Big Game Moments"):
            moments = (p.get("moments") or "").strip() or "x"
            if len(paras) >= 2:
                _set_para(paras[1], moments)
                for extra in paras[2:]:
                    extra._p.getparent().remove(extra._p)
            else:
                _set_para(paras[0], f"Big Game Moments:\n{moments}")


def build_deck(team: dict[str, Any], players: list[dict[str, Any]]) -> bytes:
    prs = Presentation(TEMPLATE)
    _replace_tokens(prs, team)
    slides = list(prs.slides)
    card = slides[CARD]
    frame = next(s for s in card.shapes if s.shape_type == 13)
    aspect = frame.width / frame.height

    starters = [p for p in players if p.get("role") == "starter"]
    reserves = [p for p in players if p.get("role") == "reserve"]
    with ThreadPoolExecutor(max_workers=8) as ex:
        photos = list(ex.map(lambda p: _photo_bytes(p.get("photo", ""), aspect),
                             starters + reserves))

    made = []
    for p, photo in zip(starters + reserves, photos):
        s = _duplicate(prs, card)
        _fill_card(s, p, photo)
        made.append(s)

    order = (slides[:STARTERS_DIVIDER + 1] + made[:len(starters)]
             + [slides[RESERVES_DIVIDER]] + made[len(starters):] + [slides[CLOSING]])
    _reorder(prs, order)

    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()
