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
