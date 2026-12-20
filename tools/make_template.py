"""One-off: turn a finished scout deck (the Dayton one) into template.pptx.

Keeps the intro slides, the Starters divider, ONE player card, the Reserves
divider and the closing slide; replaces the opponent's name with tokens and
blanks the player photo. Usage:  py tools/make_template.py "Dayton Flyers Scout Slides.pptx"
"""
import io
import sys
from pathlib import Path

from PIL import Image
from pptx import Presentation

src = sys.argv[1]
out = Path(__file__).resolve().parent.parent / "template.pptx"
prs = Presentation(src)

KEEP = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 19, 27}  # 1-based
sld_ids = prs.slides._sldIdLst
for i, sid in reversed(list(enumerate(list(sld_ids), start=1))):
    if i not in KEEP:
        prs.part.drop_rel(sid.rId)
        sld_ids.remove(sid)

for slide in prs.slides:
    for shape in slide.shapes:
        if not shape.has_text_frame:
            continue
        for p in shape.text_frame.paragraphs:
            for r in p.runs:
                t = r.text
                t = t.replace("Dayton Flyers", "{{TEAM_FULL}}")
                t = t.replace("DAYTON", "{{TEAM_UPPER}}")
                t = t.replace("Dayton", "{{TEAM}}")
                r.text = t

# Blank the sample player's photo with a light grey fill.
card = prs.slides[13]
buf = io.BytesIO()
Image.new("RGB", (300, 400), (225, 225, 225)).save(buf, "PNG")
for shape in card.shapes:
    if shape.shape_type == 13:  # picture
        old = shape._element.blipFill.blip.rEmbed
        part, rid = card.part.get_or_add_image_part(io.BytesIO(buf.getvalue()))
        shape._element.blipFill.blip.rEmbed = rid
        card.part.drop_rel(old)  # don't ship the sample player's photo

prs.save(out)
print("wrote", out, "slides:", len(prs.slides))
