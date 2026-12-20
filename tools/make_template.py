"""One-off: turn a finished scout deck (the Dayton one) into template.pptx.

Keeps the intro slides, the Starters divider, ONE player card, the Reserves
divider and the closing slide; replaces the opponent's name with tokens and
blanks the player photo. The format stays exactly as the staff made it, except
that the La Salle x adidas logos are put at one identical, centred spot on
every slide that has them (they drifted slightly from slide to slide). Usage:  py tools/make_template.py "Dayton Flyers Scout Slides.pptx"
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
            # Spaces/nbsp right before a line break pushed divider titles
            # ("Dayton / Transition Offense") off centre: trim only those.
            before_break = False
            for el in reversed(list(p._p)):
                tag = el.tag.rsplit("}", 1)[-1]
                if tag == "br":
                    before_break = True
                elif tag == "r":
                    t_el = el.find("{http://schemas.openxmlformats.org/drawingml/2006/main}t")
                    if t_el is not None and before_break:
                        t_el.text = (t_el.text or "").rstrip(" \u00a0")
                        before_break = not t_el.text   # keep going past emptied runs
                    else:
                        before_break = False

# Logos: same size and spot on every slide, the x mark on the centre line,
# La Salle to its left and adidas to its right, sized as on the title slide.
from pptx.util import Inches

def is_x_mark(sh):
    return (sh.shape_type == 1 and not (sh.has_text_frame and sh.text_frame.text.strip())
            and abs(sh.width - sh.height) < Inches(0.05) and sh.width < Inches(0.5))

ref = prs.slides[0]
ref_pics = sorted((sh for sh in ref.shapes if sh.shape_type == 13), key=lambda sh: sh.width / sh.height)
LS_W, LS_H = ref_pics[0].width, ref_pics[0].height      # La Salle (squarer)
AD_W, AD_H = ref_pics[-1].width, ref_pics[-1].height    # adidas (wider)
X = next(sh for sh in ref.shapes if is_x_mark(sh)).width
LOGO_TOP, GAP = Inches(0.08), Inches(0.2)
mid = prs.slide_width // 2
x_left = mid - X // 2
logo_h = max(LS_H, AD_H)

for i, slide in enumerate(prs.slides):
    if i == 13:                       # player card has no logos
        continue
    pics = [sh for sh in slide.shapes if sh.shape_type == 13]
    if len(pics) != 2:
        continue
    lasalle, adidas = sorted(pics, key=lambda sh: sh.width / sh.height)
    lasalle.left, lasalle.top, lasalle.width, lasalle.height = (
        x_left - GAP - LS_W, LOGO_TOP + (logo_h - LS_H) // 2, LS_W, LS_H)
    adidas.left, adidas.top, adidas.width, adidas.height = (
        x_left + X + GAP, LOGO_TOP + (logo_h - AD_H) // 2, AD_W, AD_H)
    for sh in slide.shapes:
        if is_x_mark(sh):
            sh.left, sh.top, sh.width, sh.height = x_left, LOGO_TOP + (logo_h - X) // 2, X, X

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
