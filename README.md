# Kittywatch

A private page for your cat while you're away. You plan the visits, write down the food, the prep and the special jobs, and send your cat guard a link. They tick off each visit and take photos, and when the stay is over the photos become an album with a slideshow.

There are no accounts, only random links (`/?watch=<random id>`), and each cat has two of them:

| Link | Can do |
| --- | --- |
| Owner's | Everything below, plus change the plan and delete the page |
| Guard's | Read the instructions, check in, add and remove photos, see the albums |

Every page and every photo needs one of the two, so share the guard's link only with people you trust. The owner's link is the only way back to the setup.

It's a Flask app that keeps its data in PostgreSQL and its photos on a volume, and runs on [Wasmer Edge](https://docs.wasmer.io/edge).

## How it fits together

| Where | What |
| --- | --- |
| `main.py` | The routes, reading forms, and response headers |
| `kittywatch/watches.py` | All queries for a cat's page, and what there is to do today |
| `kittywatch/schema.py`, `db.py` | Migrations, which run by themselves, and reused connections |
| `kittywatch/photos.py` | Shrinks photos, strips their metadata (such as GPS) and stores them |
| `kittywatch/places.py` | Where home is, and whether a guard is within 300 metres of it |
| `kittywatch/reminders.py`, `push.py` | What to notify about, and Web Push |
| `static/features.css` | Layout of the app's features, apart from the look in `style.css` |

Every five minutes the job in `app.yaml` calls `/jobs/reminders`. It tells guards when a visit is due, tells everyone when one is an hour late, tells owners about check-ins, and announces finished albums. On iPhones, notifications only work once Kittywatch is on the Home Screen.

### The thank-you on arrival

The owner can pin their home in the setup. A guard who shares their location is then thanked when they come within 300 metres.

- Browsers don't give websites a position in the background, so it only works while the guard has the page open, or when they open it there.
- The home is stored rounded to three decimals (about 100 metres) and never sent to guards. A guard's position is compared on the server and not stored.
- No map service is involved, so nobody else learns where the home is.

## Run it locally

You need Python 3.13 and a PostgreSQL server.

```bash
createdb kittywatch
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt

export DB_HOST=localhost DB_PORT=5432 DB_NAME=kittywatch
export DB_USERNAME=<you> DB_PASSWORD=<your password> DB_SSLMODE=prefer

python main.py            # http://127.0.0.1:8000, photos go in data/photos
curl -X POST http://127.0.0.1:8000/jobs/reminders   # what the job does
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
3. Open `/healthz` on the live app. `{"status":"ok"}` means that it reaches the database and can save photos.

`app.yaml` requests the PostgreSQL database, and Wasmer sets the variables below, so there are no secrets to add. The app creates its tables and its notification key the first time it needs them. `app.yaml` also creates the `photos` volume. **Renaming or removing that volume deletes every photo.**

An app's database engine can't be changed later. If the app already has a MySQL database, delete that one first.

| Variable | Set by | Meaning |
| --- | --- | --- |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USERNAME`, `DB_PASSWORD` | Wasmer | Database connection |
| `DB_SSLMODE` | You, only when running locally | Defaults to `require`, which Wasmer needs |
| `PHOTO_DIR` | `app.yaml` | Where photos are kept. Defaults to `data/photos` |
