"""One-off: turn a finished scout deck (the Dayton one) into template.pptx.

Keeps the intro slides, the Starters divider, ONE player card, the Reserves
divider and the closing slide, in Aaron's order, and tidies them:

  * opponent name -> {{TEAM}} / {{TEAM_FULL}} / {{TEAM_UPPER}} tokens
  * La Salle x adidas logos at one fixed spot (top right) on every slide,
    adidas mark recoloured white so it reads on navy
  * Overview / Offense / Defense / Keys titles and text at the same heights
  * the player card rebuilt on a grid: name + bio line, seven stat tiles,
    labelled Shoots / Drives / GO TO / Big Game Moments boxes, photo frame.
    Card shapes are named (see CARD_NAMES) so deck.py can fill them.

Usage:  py tools/make_template.py "Dayton Flyers Scout Slides.pptx"
"""
import copy
import io
import sys
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

src = sys.argv[1]
out = Path(__file__).resolve().parent.parent / "template.pptx"
prs = Presentation(src)

NAVY_TILE = RGBColor(0x14, 0x3A, 0x8A)
GOLD = RGBColor(0xF5, 0xC4, 0x00)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
SOFT = RGBColor(0xC9, 0xD6, 0xF2)
BOX = RGBColor(0xEF, 0xF1, 0xF5)
INK = RGBColor(0x1B, 0x22, 0x33)
LABEL = RGBColor(0x00, 0x20, 0x60)

# ----------------------------------------------------------------- slides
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
                t = (r.text.replace("Dayton Flyers", "{{TEAM_FULL}}")
                     .replace("DAYTON", "{{TEAM_UPPER}}")
                     .replace("Dayton", "{{TEAM}}"))
                # Trailing spaces/nbsp before a line break pushed titles off centre.
                r.text = t.rstrip(" \u00a0") if shape.is_placeholder else t

slides = list(prs.slides)
CARD = 13

# ----------------------------------------------------------------- logos
# Lockup: [La Salle] [x] [adidas], 0.6" tall, top right, 0.35" margins.
LOGO_H = Inches(0.6)
TOP = Inches(0.25)
RIGHT = prs.slide_width - Inches(0.35)


def is_picture(s):
    return s.shape_type == 13


def is_x_mark(s):
    return (s.shape_type == 1 and not (s.has_text_frame and s.text_frame.text.strip())
            and abs(s.width - s.height) < Inches(0.05) and s.width < Inches(0.5))


def white_mark(blob: bytes) -> bytes:
    img = Image.open(io.BytesIO(blob)).convert("RGBA")
    alpha = img.split()[-1]
    white = Image.new("RGBA", img.size, (255, 255, 255, 255))
    white.putalpha(alpha)
    buf = io.BytesIO()
    white.save(buf, "PNG")
    return buf.getvalue()


# Reference images (from the title slide) for the card, which has none.
ref = slides[0]
pics = sorted([s for s in ref.shapes if is_picture(s)], key=lambda s: s.width / s.height)
lasalle_blob, adidas_blob = pics[0].image.blob, white_mark(pics[-1].image.blob)
lasalle_ratio = pics[0].width / pics[0].height
adidas_ratio = pics[-1].width / pics[-1].height
x_template = copy.deepcopy(next(s for s in ref.shapes if is_x_mark(s))._element)

X_SIZE = Inches(0.26)
GAP = Inches(0.14)
ad_w = int(LOGO_H * adidas_ratio)
ls_w = int(LOGO_H * lasalle_ratio)
ad_x = RIGHT - ad_w
x_x = ad_x - GAP - X_SIZE
ls_x = x_x - GAP - ls_w
LOCKUP_LEFT = ls_x


def place_lockup(slide):
    for s in list(slide.shapes):
        if is_picture(s) and slide is not slides[CARD] or is_x_mark(s):
            s._element.getparent().remove(s._element)
    slide.shapes.add_picture(io.BytesIO(lasalle_blob), ls_x, TOP, ls_w, LOGO_H).name = "logo_lasalle"
    slide.shapes.add_picture(io.BytesIO(adidas_blob), ad_x, TOP, ad_w, LOGO_H).name = "logo_adidas"
    xm = copy.deepcopy(x_template)
    slide.shapes._spTree.append(xm)
    x_shape = slide.shapes[-1]
    x_shape.left, x_shape.top = x_x, TOP + (LOGO_H - X_SIZE) // 2
    x_shape.width = x_shape.height = X_SIZE
    x_shape.name = "logo_x"


for i, slide in enumerate(slides):
    if i != CARD:
        place_lockup(slide)

# ------------------------------------------------- content slide alignment
# Overview (7), Offense (8), Defense (9), Keys (10): same title and body box.
TITLE_Y, TITLE_H = Inches(0.95), Inches(1.15)
BODY_Y = Inches(2.15)
for i in (7, 8, 9, 10):
    s = slides[i]
    for sh in s.shapes:
        if sh.is_placeholder:
            sh.left, sh.top, sh.width, sh.height = Inches(0.4), TITLE_Y, Inches(9.2), TITLE_H
        elif sh.has_text_frame and sh.text_frame.text.strip():
            sh.top = BODY_Y
            if i != 10:
                sh.left, sh.width = Inches(0.5), Inches(9.0)
    if i == 10:  # Keys: two equal columns
        cols = sorted((sh for sh in s.shapes if not sh.is_placeholder and sh.has_text_frame
                       and sh.text_frame.text.strip()), key=lambda sh: sh.left)
        for sh, x in zip(cols, (Inches(0.5), Inches(5.1))):
            sh.left, sh.width = x, Inches(4.4)

# ----------------------------------------------------------------- card
card = slides[CARD]
tree = card.shapes._spTree
for el in list(tree)[2:]:
    tree.remove(el)
place_lockup(card)

M = Inches(0.4)                      # outer margin
PHOTO_Y = Inches(1.45)
PHOTO_H = Inches(3.75)
PHOTO_W = int(PHOTO_H * 3 / 4)
RX = M + PHOTO_W + Inches(0.3)       # right column start
RW = prs.slide_width - M - RX        # right column width
G = Inches(0.1)                      # gutter


def text_box(name, x, y, w, h, text, size, color, bold=False, align=PP_ALIGN.LEFT,
             anchor=MSO_ANCHOR.TOP):
    tb = card.shapes.add_textbox(x, y, w, h)
    tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    r.font.size, r.font.bold, r.font.color.rgb = Pt(size), bold, color
    return tb


def panel(name, x, y, w, h, fill, label, body, label_color, body_color, label_size,
          body_size, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, bold_body=False,
          pad=Inches(0.12)):
    sh = card.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
    sh.name = name
    sh.adjustments[0] = 0.08
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.line.fill.background()
    sh.shadow.inherit = False
    tf = sh.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = pad
    tf.margin_top = tf.margin_bottom = Inches(0.07)
    for i, (text, size, color, bold) in enumerate(((label, label_size, label_color, True),
                                                   (body, body_size, body_color, bold_body))):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = text
        r.font.size, r.font.bold, r.font.color.rgb = Pt(size), bold, color
    return sh


# Name + bio line
text_box("name", M, Inches(0.22), LOCKUP_LEFT - M - Inches(0.2), Inches(0.62),
         "#4 Player Name", 30, WHITE, bold=True, anchor=MSO_ANCHOR.MIDDLE)
text_box("bio", M, Inches(0.86), LOCKUP_LEFT - M, Inches(0.38),
         "G  \u2022  FR  \u2022  6\u20196  \u2022  193 lbs", 16, SOFT, anchor=MSO_ANCHOR.MIDDLE)

# Photo frame (grey placeholder)
buf = io.BytesIO()
Image.new("RGB", (300, 400), (225, 225, 225)).save(buf, "PNG")
card.shapes.add_picture(buf, M, PHOTO_Y, PHOTO_W, PHOTO_H).name = "photo"

# Stat tiles
STATS = [("stat_min", "MIN"), ("stat_ppg", "PPG"), ("stat_apg", "APG"), ("stat_rpg", "RPG"),
         ("stat_fg", "FG%"), ("stat_tp", "3P%"), ("stat_ft", "FT%")]
TILE_H = Inches(0.8)
tile_w = (RW - G * (len(STATS) - 1)) // len(STATS)
for k, (name, label) in enumerate(STATS):
    panel(name, RX + k * (tile_w + G), PHOTO_Y, tile_w, TILE_H, NAVY_TILE, label, "x",
          GOLD, WHITE, 10, 19, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, bold_body=True,
          pad=Inches(0.02))

# Scouting boxes
BOX_H = Inches(0.72)
y = PHOTO_Y + TILE_H + Inches(0.15)
half = (RW - G) // 2
panel("shoots", RX, y, half, BOX_H, BOX, "SHOOTS", "x", LABEL, INK, 10, 14)
panel("drives", RX + half + G, y, half, BOX_H, BOX, "DRIVES", "x", LABEL, INK, 10, 14)
y += BOX_H + Inches(0.15)
panel("goto", RX, y, RW, BOX_H, BOX, "GO TO", "x", LABEL, INK, 10, 14)
y += BOX_H + Inches(0.15)
bottom = PHOTO_Y + PHOTO_H
panel("moments", RX, y, RW, bottom - y, BOX, "BIG GAME MOMENTS", "x", LABEL, INK, 10, 13)

# Drop relationships to images no slide references any more (old logos).
from pptx.oxml.ns import qn
IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
for slide in prs.slides:
    used = {el.get(qn("r:embed")) for el in slide._element.iter() if el.get(qn("r:embed"))}
    for rid, rel in list(slide.part.rels.items()):
        if rel.reltype == IMAGE and rid not in used:
            slide.part.drop_rel(rid)

prs.save(out)
print("wrote", out, "slides:", len(prs.slides))
