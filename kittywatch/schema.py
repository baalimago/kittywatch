"""Numbered migrations, applied in order. Append new ones, never edit old ones.

During a deploy the previous version still runs for a moment, so a migration
must not break it: add columns, and leave old ones in place.
"""

FIRST_VERSION = """
CREATE TABLE IF NOT EXISTS watches (
    id           text PRIMARY KEY,
    cat_name     text NOT NULL,
    instructions text NOT NULL DEFAULT '',
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS checkins (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    watch_id   text NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
    day        date NOT NULL,
    guard_name text NOT NULL,
    fed        boolean NOT NULL DEFAULT false,
    water      boolean NOT NULL DEFAULT false,
    litter     boolean NOT NULL DEFAULT false,
    note       text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS checkins_by_watch
    ON checkins (watch_id, day DESC, id DESC);
"""

VISITS_AND_PHOTOS = """
-- A watch has two random ids: `id` is the guard's link and `owner_id` the
-- owner's, which can also change things. Pages from before this keep their one
-- link, which stays able to edit.
ALTER TABLE watches
    ADD COLUMN owner_id   text,
    ADD COLUMN timezone   text NOT NULL DEFAULT 'UTC',
    ADD COLUMN food       text NOT NULL DEFAULT '',
    ADD COLUMN food_place text NOT NULL DEFAULT '',
    ADD COLUMN meal_prep  text NOT NULL DEFAULT '';
UPDATE watches SET owner_id = id;
CREATE UNIQUE INDEX watches_by_owner ON watches (owner_id);

-- The days when the owner is away. Each one gets its own album.
CREATE TABLE stays (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    watch_id        text NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
    starts_on       date NOT NULL,
    ends_on         date NOT NULL,
    album_announced boolean NOT NULL DEFAULT false,
    CHECK (starts_on <= ends_on)
);
CREATE INDEX stays_by_watch ON stays (watch_id, starts_on);
CREATE INDEX stays_by_end ON stays (ends_on);

CREATE TABLE visit_times (
    id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    watch_id text NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
    at       time NOT NULL,
    label    text NOT NULL DEFAULT ''
);
CREATE INDEX visit_times_by_watch ON visit_times (watch_id, at);

CREATE TABLE tasks (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    watch_id  text NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
    title     text NOT NULL,
    details   text NOT NULL DEFAULT '',
    kind      text NOT NULL DEFAULT 'other',
    -- 'visit': at every visit. 'weekly': once on each of `weekdays`.
    -- 'date': once, on `on_date`.
    repeats   text NOT NULL CHECK (repeats IN ('visit', 'weekly', 'date')),
    weekdays  smallint[] NOT NULL DEFAULT '{}',  -- ISO: Monday is 1
    on_date   date,
    position  integer NOT NULL DEFAULT 0
);
CREATE INDEX tasks_by_watch ON tasks (watch_id, position);
INSERT INTO tasks (watch_id, title, kind, repeats, weekdays, position)
SELECT w.id, t.title, t.kind, t.repeats, t.weekdays::smallint[], t.position
FROM watches w, (VALUES
    ('Food', 'fed', 'visit', '{}', 0),
    ('Fresh water', 'water', 'visit', '{}', 1),
    ('Scoop the litter box', 'litter', 'weekly', '{1,2,3,4,5,6,7}', 2)
) AS t (title, kind, repeats, weekdays, position);

-- Titles are copied into the check-in, so that later edits don't rewrite the
-- log. `fed`, `water` and `litter` are no longer used.
ALTER TABLE checkins
    ADD COLUMN visit_time_id bigint REFERENCES visit_times (id) ON DELETE SET NULL,
    ADD COLUMN done_ids      bigint[] NOT NULL DEFAULT '{}',
    ADD COLUMN done_titles   text[] NOT NULL DEFAULT '{}',
    ADD COLUMN announced     boolean NOT NULL DEFAULT false;
UPDATE checkins SET
    announced = true,
    done_titles = array_remove(ARRAY[
        CASE WHEN fed THEN 'Fed' END,
        CASE WHEN water THEN 'Fresh water' END,
        CASE WHEN litter THEN 'Litter scooped' END
    ], NULL);
CREATE INDEX checkins_by_visit ON checkins (visit_time_id, day);
CREATE INDEX checkins_to_announce ON checkins (id) WHERE NOT announced;

-- The images are in blob storage under the photo's id. A photo is uploaded
-- before its check-in is sent, and has no check-in until then.
CREATE TABLE photos (
    id         text PRIMARY KEY,
    watch_id   text NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
    checkin_id bigint REFERENCES checkins (id) ON DELETE CASCADE,
    position   integer NOT NULL DEFAULT 0,
    width      integer NOT NULL,
    height     integer NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX photos_by_watch ON photos (watch_id);
CREATE INDEX photos_by_checkin ON photos (checkin_id);
CREATE INDEX photos_unused ON photos (created_at) WHERE checkin_id IS NULL;

CREATE TABLE push_subscriptions (
    watch_id   text NOT NULL REFERENCES watches (id) ON DELETE CASCADE,
    endpoint   text NOT NULL,
    p256dh     text NOT NULL,
    auth       text NOT NULL,
    is_owner   boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (watch_id, endpoint)
);

-- One row per reminder sent, so that none goes out twice.
CREATE TABLE reminders_sent (
    visit_time_id bigint NOT NULL REFERENCES visit_times (id) ON DELETE CASCADE,
    day           date NOT NULL,
    at            time NOT NULL,
    late          boolean NOT NULL,
    PRIMARY KEY (visit_time_id, day, at, late)
);

CREATE TABLE settings (
    key   text PRIMARY KEY,
    value text NOT NULL
);
"""

HOMES = """
-- Rounded, see places.py. Both are null until the owner has pinned their home.
ALTER TABLE watches
    ADD COLUMN home_lat double precision,
    ADD COLUMN home_lng double precision;
"""

MIGRATIONS = [FIRST_VERSION, VISITS_AND_PHOTOS, HOMES]
