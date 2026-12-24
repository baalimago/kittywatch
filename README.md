# Kittywatch

Instructions for looking after your cat, on a page you share with your pet-guards. They check in there each day and leave notes.

Each cat gets its own page, picked out by the `watch` argument in the URL: `/?watch=<random id>`. There are no accounts. Anyone who has the link can read the page, check in and edit the instructions, so share it only with people you trust.

It's a Flask app that keeps its data in PostgreSQL and runs on [Wasmer Edge](https://docs.wasmer.io/edge).

## Run it locally

You need Python 3.13 and a PostgreSQL server.

```bash
createdb kittywatch
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt

export DB_HOST=localhost DB_PORT=5432 DB_NAME=kittywatch
export DB_USERNAME=<you> DB_PASSWORD=<your password> DB_SSLMODE=prefer

python main.py            # http://127.0.0.1:8000
python -m pytest          # adds rows to the same database
```

## The cat on the page

`static/play/` holds a cat that hunts the mouse pointer, plus yarn, a laser pointer and paw cursors. It is loaded by one script tag in `base.html` and draws in its own shadow root on top of the page.

- `cat.js` decides what the cat does. How hard it is to escape is set by `RULES` at the top. Test it with `node --test tests/cat.test.mjs`.
- `yarn.js` moves the yarn, `art.js` and `play.css` draw everything, and `play.js` ties it to the browser.
- The cat never hunts while the pointer or the focus is in a form, a dialog is open, or an element with a `data-cat-nap` attribute is showing. Add that attribute to anything else that must not be interrupted.
- The bed in the corner turns it all off, and the browser remembers that. It starts off for people who ask for reduced motion.

## Deploy to Wasmer

1. Import this repository at [wasmer.io/new](https://wasmer.io/new). If you're asked about a database, turn it on and pick **PostgreSQL**.
2. In the app's **Settings > Git**, set the deployment branch to `main`. Each push to `main` then deploys.
3. Open `/healthz` on the live app. `{"status":"ok"}` means that it reaches the database.

`app.yaml` requests the PostgreSQL database, and Wasmer sets the variables below, so there are no secrets to add. The app creates its tables the first time it uses the database.

An app's database engine can't be changed later. If the app already has a MySQL database, delete that one first.

| Variable | Set by | Meaning |
| --- | --- | --- |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USERNAME`, `DB_PASSWORD` | Wasmer | Database connection |
| `DB_SSLMODE` | You, only when running locally | Defaults to `require`, which Wasmer needs |
