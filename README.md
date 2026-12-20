# Scout Slides

Builds La Salle MBB's opponent scouting deck (.pptx) in the staff's existing
format, pre-filled from ESPN:

- Team name on every divider, the title slide and "BEAT ___"
- One card per player: number, name, position, class, height, weight,
  Min / PPG / APG / RPG / FG% / 3FG% / FT%, headshot (school athletics site
  when available, ESPN otherwise) and a draft of **Big Game Moments**
  (Freshman / Returner / "X transfer" / "Nth year at ___" plus season-high games)
- Starters default to the last game's starting five, reserves to everyone else
  averaging 5+ minutes

Everything is editable on the page before downloading (groups, order, every
field, photos, adding players ESPN doesn't have). Overview, Offense, Defense,
Keys to Success, Shoots, Drives and GO TO stay as "x" for the staff to write.

## Run locally

    py -m pip install -r requirements.txt
    py -m uvicorn app:app --reload
    # open http://127.0.0.1:8000

## Deploy

One Render web service (`render.yaml`); it serves both the page and the API.

## Files

- `app.py` – FastAPI app (page + `/api/teams`, `/api/scout/{id}`, `/api/deck`)
- `espn.py` – ESPN roster / stats / game log → draft
- `school_photos.py` – headshots from school roster pages (copied from FT Card;
  add opponents to `SCHOOL_ROSTERS` as needed)
- `deck.py` – fills `template.pptx`
- `template.pptx` – made from the Dayton deck by `tools/make_template.py`;
  to change the look, edit a finished deck in PowerPoint and rerun that script
