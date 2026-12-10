# VNS backend architecture

## Purpose

The backend is the authority for accounts, owner profiles, vehicle registrations, subscriptions, payments, public lookup, alerts, and plate scanning. It serves a versioned JSON API from FastAPI, stores durable business records in PostgreSQL, uses Redis for short-lived OTP challenges and abuse limits, and runs the plate detector and OCR models on the server. The React Native frontend in `frontend/mobile` never talks directly to PostgreSQL, Redis, email, SMS, or the model files.

## Runtime architecture

```text
Expo app / PC browser
        |
        | HTTPS in deployment. Local development uses HTTP on a trusted LAN.
        v
FastAPI routers and authentication
        |                         |
        | SQLAlchemy              | Redis scripts / counters
        v                         v
PostgreSQL                 OTP challenges and rate limits
        |
        +---- provider adapters ---- SMTP / Twilio / Razorpay
        |
        +---- authenticated /scan route ---- image validation
                                               |
                                               v
                                      YOLO ONNX detector
                                               |
                                               v
                                      ONNX plate text reader
                                               |
                                               v
                                     normalized plate details
```

The desktop entry point `plate_recognition/desktop_api.py` imports the same FastAPI app and mounts the exported Expo web files. The phone entry point `plate_recognition/mobile_api.py` imports the same app and adds authenticated scan and registration-detail routes. These entry points combine the existing application backend with the scanner in one process. The scanner models are loaded once when the phone API module starts. Photo bytes are checked and processed in memory. The scan route limits request size and image pixel count, protects it with bearer authentication, serializes model access with a lock, and sends inference to a worker thread so it does not block FastAPI's event loop.

## Main code areas

| Path | Responsibility and reason |
|---|---|
| `app/main.py` | Creates FastAPI, hides API schema pages, adds request validation/error handling and security headers, and mounts routers. |
| `app/api/v1/` | HTTP route layer. Validates request bodies, obtains the authenticated user/database/Redis dependencies, calls a service, and translates domain errors into HTTP status codes. |
| `app/api/deps.py` | Decodes bearer tokens, loads the account, rejects expired or revoked sessions, and enforces the server-side administrator allowlist. |
| `app/schemas/` | Pydantic request and response contracts. They validate and normalize untrusted input before it reaches business logic. |
| `app/services/` | Business rules and database workflows. This layer checks ownership, plan eligibility, registration uniqueness, alert rules, OTP behavior, and checkout state. |
| `app/models/` | SQLAlchemy representations of PostgreSQL users, vehicles, plans, subscriptions, payments, lookups, and alerts. |
| `app/db/` | Async SQLAlchemy engine and per-request database sessions. `hide_parameters=True` prevents SQL parameter values from appearing in engine logs. |
| `app/core/config.py` | Reads environment-based settings and rejects unsafe or incomplete production provider configuration. Secrets belong in the server environment or secret manager. |
| `app/core/security.py`, `app/core/passwords.py` | JWT sessions, salted password hashing, password checks, and session-version revocation. Passwords are not stored as plaintext. |
| `app/core/redis.py`, `app/services/otp.py` | Shared asynchronous Redis connection and atomic, expiring OTP issue/consume operations. Redis also holds per-email, per-phone, per-IP, and password-attempt limits. |
| `app/providers/` | Mock and live adapters for SMS, email, and payments. API routes use the provider interface so the business flow does not embed provider HTTP or SMTP code. |
| `app/catalog.py`, `app/vehicle_catalog.json` | One server-owned catalog supplies both frontend selectors and backend brand/model validation. Unlisted owner-entered values stay custom. |
| `plate_recognition/mobile_api.py` | Attaches the authenticated image scanner routes to the application FastAPI object. |
| `plate_recognition/desktop_api.py` | Serves the exported browser frontend and the same API through the PC development port. |
| `plate_recognition/detect.py` | Resizes and letterboxes images, invokes the plate detector, maps boxes back to photo pixels, crops detections, and combines results. |
| `plate_recognition/recognize.py`, `registration.py` | Normalize OCR text into likely Indian registration formats and derive state/RTO suggestions. OCR suggestions remain editable by the user. |
| `scripts/` | Forward-only database migrations and the Windows Expo/backend launcher. |
| `createTable.sql` | Full schema for a fresh database. Existing databases receive numbered SQL migrations instead of a destructive rebuild. |
| `requirements.txt`, `plate_recognition/requirements-*.txt` | Pinned backend, scanner inference, and optional OCR dependencies. The mobile scanner installs CPU ONNX dependencies; PaddleOCR is a separate optional path. |
| `tests/` | Workflow, migration, browser, and scanner checks. Use disposable databases for integration tests. |

## Business data and request flow

PostgreSQL owns durable records. A `users` row stores verified account identifiers, profile details, password hash, and session version. A `vehicles` row belongs to an owner and contains the normalized registration, make/model, claim verification state, and contact-sharing consent. `plans` describes what an administrator configures. `subscriptions` connects a user, vehicle, and selected plan while keeping the agreed checkout price and expiry. `payments` records the provider link, INR amount, and payment state. `alerts` records reports against vehicles; `lookups` holds lookup audit data.

For a protected request, FastAPI validates the bearer JWT and checks that its session version still matches the user row. The route validates input using a schema, then calls the service. Services enforce owner isolation and business rules before committing via SQLAlchemy. Response schemas limit what is returned to the client. Administrator checks are performed on the server using `ADMIN_USER_IDS`.

New vehicle claims start pending. A different administrator reviews them before public vehicle details become eligible. Public lookups and alert routes do not rely on a client-supplied owner identifier. Contact information is exposed only when plan eligibility, verification, and owner consent allow it. Subscription expiry uses database time. A pending renewal does not by itself erase a still-effective prior subscription.

## Authentication and OTP

Email OTP is the current primary sign-in and sign-up channel. Signup verifies the mailbox before account creation and password enrollment. Passwords are length-checked, checked against a bundled common-password list, and PBKDF2-HMAC-SHA256 hashed with unique salts. Password login and password changes are rate-limited using Redis. Changing a password increments the session version, invalidating older access tokens. A user can keep using email OTP as an alternative.

Existing phone accounts retain their account, vehicles, subscriptions, and admin identity. Phone OTP recovery uses SMS when a provider is configured. A code is short-lived, one-use, limited by attempts, resend cooldown, recipient limits, and an overall IP limit. Redis Lua scripts keep challenge updates and consumption atomic across concurrent requests. SMTP, Twilio, and Razorpay credentials are read only by the server. Mock delivery and payment are for local development. Production refuses mock paid checkout and requires real SMTP configuration.

## YOLO plate detector and OCR path

The mobile client requests camera or photo-library access through Expo Image Picker and sends the selected image to the authenticated `POST /scan` endpoint. The scanner API accepts a bounded base64 request body, decodes the image, applies EXIF orientation, converts it to RGB/BGR in memory, and rejects unreadable or oversized input.

`PlateDetector` loads `yolo-v9-s-608.onnx` through ONNX Runtime's CPU provider. It letterboxes each image to the model input, runs detection, filters low-confidence outputs, and maps each box back to the original photo coordinates. Optional road-scene mode scans overlapping crops of a wide image and merges duplicates with non-maximum suppression.

For each candidate box, `PlateReader` loads `cct_s_v2_global.onnx`, resizes the crop, predicts character slots, and passes text through registration-format normalization. The API returns each candidate box and OCR suggestion, plus a top-level registration only when the result is sufficiently unambiguous. `registration.py` maps supported state and RTO prefixes to human-readable details. The frontend shows these details as editable suggestions. The model does not verify legal vehicle ownership or read all decorative/Devanagari plates reliably.

Model weights are downloaded to the machine-local `%LOCALAPPDATA%/vns-onnx-plates` cache and checked against pinned SHA-256 digests by `fetch_onnx.py`. They are intentionally separate from Git and the backend source checkout. Dataset and model training/evaluation tools live beside inference code under `plate_recognition/`; raw data is kept under repository-level `datasets/` and is gitignored. Model evaluation reports document limits and measured results.

## Payments and alerts

Registration snapshots the plan price into the pending subscription. The owner-only payment route creates or resumes a link for that subscription. Razorpay callbacks are accepted only after raw-body HMAC verification and matching provider link, amount, and currency. Paid status and subscription activation are updated together. Repeated successful callbacks are idempotent. A browser return page alone cannot activate a plan. Live payment requires Razorpay API and webhook secrets and a publicly reachable HTTPS callback.

Public users can report alerts by plate. The server resolves the vehicle, validates claim eligibility, and applies a cooldown while locking the vehicle row. Owners see pending reports in their authenticated in-app inbox and can resolve or reject them. The app currently polls while in the foreground; no device push provider is configured.

## Running and deploying

For local development, configure root `.env` with `DATABASE_URL`, `REDIS_URL`, and `JWT_SECRET`. Keep this file out of version control. Start PostgreSQL and Redis using `backend/docker-compose.yml` from `backend/` or use the configured local services. Install Python requirements in the team's pinned environment. The desktop launcher runs `desktop_api:app` from `backend/plate_recognition` on port 8766. The Expo launcher runs `mobile_api:app` from that same scanner directory on the PC's LAN address at port 8765 and starts Expo from `frontend/mobile` on port 8081.

For frontend-only changes, commit `frontend/` and the frontend guide. For backend-only changes, commit `backend/` and this guide. The root launcher scripts and root `.env` contract are shared integration points, so include their changes if a change alters how the two sides connect. The current root README and CI paths may need follow-up after the directory move.

Production requires HTTPS at the public edge, a unique strong JWT secret, real SMTP, restricted database/Redis network access, backups, and reviewed migrations. Paid transactions additionally require configured Razorpay credentials and a verified live webhook. Test with disposable PostgreSQL/Redis, then verify external credentials and real iOS/Android devices before claiming deployment readiness.
