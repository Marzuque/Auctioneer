# Auctioneer backend

FastAPI + Postgres. Dealers log in with Supabase, enter a car, and get an estimated value and the
most they should bid. Everything a dealership saves (appraisals, watchlist, settings) is shared with
its own staff and invisible to other dealerships.

Interactive API docs are at **`/docs`** once the server runs. That page is the contract with the frontend.

## Run it locally

Python 3.10+.

```
cd backend
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env            # macOS/Linux: cp; then edit .env
```

You need a Postgres database. Pick one:
- **Docker:** `docker compose up -d db` (Postgres on port 5434, matches `.env.example`)
- **Supabase:** paste the project's connection string into `DATABASE_URL`

Then:

```
alembic upgrade head                                            # create the tables
python -m app.scripts.import_vehicles ../copart_modeling_ready.csv  # ~2 min, 247k VINs
python -m app.valuation.baseline ../copart_with_spv.csv models/baseline.json
python -m app.scripts.load_fee_schedule data/fee_schedules/example-not-real.json
uvicorn app.main:app --reload
```

`copart_with_spv.csv` is the output of `python -m spv_scraper.merge` (see `spv_scraper/README.md`).

**Logging in without Supabase:** set `SUPABASE_JWT_SECRET` in `.env` to any long random string,
then `python -m app.scripts.dev_token you@example.com` prints a token. Click **Authorize** on `/docs`
and paste it. Use different emails to act as different people.

## Tests

```
pytest                                                # in-memory SQLite, a few seconds
set TEST_DATABASE_URL=postgresql://...  &&  pytest    # same tests on a real Postgres (wipes that database)
```

## For the frontend

1. Log users in with the Supabase JS client. Send `session.access_token` on every call as
   `Authorization: Bearer <token>`.
2. After login, call `GET /me`. If `org` is `null`, show "create a dealership" (`POST /orgs`) or
   "accept invite". Every other endpoint answers **403** until the user is in a dealership.
3. Invite links look like `<FRONTEND_URL>/invite/<code>`. That page should make sure the user is
   logged in (sign-up if new), then call `POST /invites/<code>/accept`. The invite only works for the
   email it was sent to. v1 sends no email: the owner copies the link from the `POST /orgs/invites` response.

| Area | Endpoints |
|---|---|
| Account | `GET /me` |
| Dealership | `POST /orgs`, `PATCH /orgs` (rename, owner) |
| Members | `GET /orgs/members`, `PATCH /orgs/members/{user_id}` (role, owner), `DELETE /orgs/members/{user_id}` (owner, or yourself to leave) |
| Invites | `POST /orgs/invites`, `GET /orgs/invites`, `DELETE /orgs/invites/{id}` (owner), `POST /invites/{code}/accept` |
| Settings | `GET /orgs/settings`, `PUT /orgs/settings` (owner), `GET /fee-schedules` |
| Vehicles | `GET /vehicles/{vin}`: prefill the appraisal form |
| Appraisals | `POST /appraisals`, `GET /appraisals?vin=&limit=&offset=`, `GET /appraisals/{id}` |
| What-if | `POST /max-bid`: recalculate the max bid with other costs, nothing saved |
| Watchlist | `GET /watchlist`, `POST /watchlist` (same VIN again updates the entry), `PATCH /watchlist/{id}`, `DELETE /watchlist/{id}` |
| Ops | `GET /health` |

Money is whole dollars. Errors come back as `{"detail": "<message a user can read>"}`.

## For the model team

The API only needs an object with a `version` string and `predict(VehicleFeatures) -> Valuation`
(`app/valuation/__init__.py`). `VehicleFeatures` uses the Copart column names: year, make, model
(Copart `model_group`, with `model_detail` when that says "ALL Models"), trim, mileage,
odometer_status, damage, title_type, runs_drives, has_keys. `Valuation` is the estimate plus a
low/high range and any warnings.

To ship a trained model: save it to a file, add a branch for that file type in `valuation.load()`,
and point `MODEL_PATH` at it. The placeholder in `app/valuation/baseline.py` is the median SPV of
similar make/model/year with a 10th–90th percentile range, and it ignores mileage and condition.

Every appraisal stores the `model_version` that produced it, so give each model file a new version.

**Matching names:** VINs that aren't in the Copart data are decoded by NHTSA, whose model names
don't always match Copart's (NHTSA says `ES`, Copart says `ES350`). The baseline falls back to
make + year when that happens. A trained model should normalise these names, or the frontend can
let the dealer correct the model before appraising.

## How it is put together

```
app/
  main.py          app setup, loads the model at startup
  config.py        settings from environment / .env
  auth.py          checks Supabase tokens (JWKS, or HS256 secret for local dev)
  deps.py          current user, current dealership, owner-only guard
  models.py        database tables
  schemas.py       request/response bodies
  routers/         orgs (accounts, members, invites, settings), vehicles, appraisals, watchlist
  services/        max_bid (pure maths), fees, vpic (NHTSA decoder), vehicles, copart (CSV helpers)
  valuation/       model interface + baseline placeholder
  scripts/         import_vehicles, load_fee_schedule, dev_token
migrations/        Alembic. After changing models.py: alembic revision --autogenerate -m "..."
data/fee_schedules/  fee chart JSON files
```

Decisions worth knowing:

- **Login is Supabase's job.** The backend never sees passwords. It checks each token's signature,
  audience and expiry, and creates a `users` row the first time someone calls.
- **One dealership per user in v1.** It's enforced by a single unique constraint, so lifting it later is easy.
- **Isolation between dealerships** is done in the API: every query filters by the caller's dealership,
  and the tests check that a second dealership sees nothing. The migration also turns on row-level
  security with no policies on every table. Supabase publishes the `public` schema through its REST
  API to anyone holding the anon key, and this shuts that off, so the only way in is this backend.
  Don't add RLS policies or query these tables from the frontend with the Supabase client. Go through the API.
- **No SPV values in the database.** They are Black Book data. Only the model file is built from them,
  and `backend/models/` is gitignored for that reason.
- **Fee schedules are data.** `data/fee_schedules/example-not-real.json` uses made-up numbers. Before
  real use, someone needs to copy the auction's published buyer-fee chart for the dealer's account type
  into a new file and load it. The max-bid search assumes fees never go down as the price goes up,
  and the loader rejects charts that break that.
- **Appraisals are never edited.** They record the inputs, costs, fee schedule and model version as they
  were at the time.

## Deploying (free tiers)

- **Database and auth:** a Supabase project. Set `DATABASE_URL` to its session-pooler connection string
  and `SUPABASE_URL` to the project URL. Leave `SUPABASE_JWT_SECRET` empty in production.
- **API:** any host that runs a Dockerfile (Render, Fly.io, Cloud Run). The container runs
  `alembic upgrade head` and then starts the server on `$PORT`. Set `FRONTEND_URL` and `CORS_ORIGINS`
  to the deployed web app.
- **The model file** isn't in git, so the server needs another way to get it. That isn't built yet;
  see next steps.

## Not built yet

- Getting the model file to the deployed server, for example downloading it at startup from a private
  Supabase Storage bucket.
- Invite emails (the owner copies the link for now).
- Bulk CSV appraisals, purchase tracking, usage metering, alerts.
