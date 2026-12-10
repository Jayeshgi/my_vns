# Vehicle Number Service

VNS lets owners register vehicles, manage subscriptions, look up plates and send vehicle alerts. On this PC, **Run Plate Scanner.cmd** opens the desktop workspace and **Run VNS Expo Go.cmd** starts the mobile development server.

## Repository map

For PC and Android development together, run **Run VNS Expo Go.cmd** from this folder. Keep its window open and visit http://localhost:8081 on the PC. On Android, open the installed VNS development APK on the same trusted Wi-Fi and enter the PC’s Wi-Fi address with port 8081. The launcher detects the address and starts the scanner-enabled API, local data services and Expo. Set VNS_LAN_HOST to the Wi-Fi IPv4 address if several private adapters are active. Email codes require SMTP configuration.

| Location | Contents |
|---|---|
| `app/` | FastAPI routes, authentication, database models, services and provider adapters |
| `frontend/mobile/` | Expo entry point, assets and build configuration. Screens and shared controls live in `src/`. |
| `plate_recognition/` | Scanner API, inference, training tools and evaluation reports |
| `datasets/` | Local datasets. `plate-transcriptions/` holds the OCR annotations and photos. `plate-localization/` holds detector images and labels. Raw data is excluded from Git. |
| `createTable.sql`, `scripts/` | Fresh database schema, forward migrations and the Windows Expo launcher |
| `tests/` | Database migration, API workflow and browser acceptance suites |
| `fixes.md` | Review findings, release blockers and verification history |

## Requirements

- Python 3.12
- Docker with the Docker Compose plugin, or local PostgreSQL 16 and Redis 7
- PostgreSQL reachable at the URL configured by `DATABASE_URL`
- Redis reachable at the URL configured by `REDIS_URL`

## Local Setup

Create and activate a virtual environment, then install dependencies:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Start PostgreSQL and Redis with Compose:

```sh
docker compose up -d db redis
```

The development Compose configuration binds PostgreSQL to loopback port `5433` and Redis to loopback port `6379`. Phone clients connect to the API. Create a `.env` file in the repository root:

```dotenv
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5433/vns
REDIS_URL=redis://localhost:6379/0
JWT_SECRET=replace-with-a-long-random-development-secret
```

`JWT_SECRET` is a development example. Use a securely managed secret for any shared or deployed environment; do not commit `.env` files or real credentials.

Create the schema in the empty PostgreSQL database:

```sh
psql -h localhost -p 5433 -U postgres -d vns -W -f createTable.sql
```

For every future schema change, update `createTable.sql` to describe the full
current schema and add one forward-only SQL file under `scripts/`, named
`v<DDMMYYYY>_<3-digit sequence>_<description>.sql` (for example,
`v28112026_001_add_new_column_in_table1.sql`). Apply those scripts by hand.
Keep schema files free of data inserts and seed data.

Run the development server:

```sh
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs in development. Expand GET /api/v1/plans, select **Try it out**, then **Execute**. To test owner endpoints, sign in with POST /api/v1/auth/email/password and paste the returned access_token into **Authorize**. Both health checks require a bearer token. Plan writes also require an administrator. Swagger and its schema are enabled only in development.

For existing installations, apply `scripts/v06122026_001_password_login.sql` before deploying the backend and mobile client together. Existing accounts can continue using email codes. Serve production traffic over HTTPS, configure the app with the HTTPS API origin, and configure Uvicorn to trust forwarded scheme and client IP headers only from your TLS proxy. Restrict direct access to the backend at the network boundary. The password endpoint limits attempts to 10 per email and 100 per client IP per ten minutes in Redis.

Passwords use salted PBKDF2-HMAC-SHA256 with 600,000 iterations. The offline common-password list in `app/core/common-passwords.txt.gz` comes from Django 5.2.8, distributed under the accompanying Django license. Refresh the list as part of security maintenance.

## Vehicle workspace

For profile password management, apply `scripts/v06122026_002_password_changes.sql` after the password-login migration, then restart the API. Existing sessions continue until expiry or a password change.

On the configured PC, start the database and Redis and launch **Run Plate Scanner.cmd**. Open http://127.0.0.1:8766. The combined service hosts the account workspace and plate reader on the same origin. See [mobile setup and administrator configuration](frontend/mobile/README.md) for phone access, dependencies, OTP delivery, and plan setup.
