# VNS Plate Scanner

## PC and Android voice calling

Android microphone permission requires a build containing RECORD_AUDIO in its merged manifest. Keep the image-picker microphonePermission text enabled, because setting it to false removes the permission globally. After changing native permission configuration, install a new development APK. When a call connects, allow the microphone prompt. If permission is permanently denied, enable Microphone under Android Settings → Apps → VNS Plate Scanner → Permissions. A missing Microphone entry in an older APK requires installing the corrected build.

Set `LIVEKIT_URL` (the LiveKit Cloud WebSocket URL), `LIVEKIT_API_KEY`, and
`LIVEKIT_API_SECRET` in the backend environment, then restart FastAPI. Run the
existing PostgreSQL and Redis services. A voice-enabled vehicle needs a verified
claim and an active, unexpired MASKED or PREMIUM subscription owned by the vehicle
owner. For local trials, set DEV_CALLS_ALL_PLANS=true in the root .env and restart the backend. In development this enables calls to every verified vehicle, including vehicles without a subscription. The production rule still applies in every other environment. The latest subscription takes precedence, and its plan must be active.

Run **Run VNS Expo Go.cmd** from the repository root. On the PC open http://localhost:8081. On Android open the VNS development APK on the same Wi-Fi and enter the Metro address printed by the launcher. Browser microphone access requires localhost or HTTPS.

Select **Find a vehicle** on the sign-in screen or **Lookup** after signing in. Enter the other vehicle?s registration, select **Look up vehicle**, then **Call owner**. The owner must be signed in with VNS open to receive the **Accept call** prompt. Allow microphone access on both clients. If the browser asks, select **Enable call audio**. Either participant can mute or end the call.

The Android and iOS app sends a selected photo to the existing ONNX detector on your computer. Photos are processed in memory. The form shows the registration number, state, RTO code and available office name. You can correct a number and tap **Look up details**. Maharashtra office names are supported. The app leaves uncertain reads for review.

## Start the local scanner

From the repository root in PowerShell, use the existing scanner environment:

```powershell
$python = "$env:LOCALAPPDATA/vns-onnx-plates/.venv/Scripts/python.exe"
& $python -m pip install -r plate_recognition/requirements-mobile.txt
& $python plate_recognition/fetch_onnx.py
& $python -m uvicorn mobile_api:app --app-dir plate_recognition --host 0.0.0.0 --port 8765 --limit-concurrency 8
```

## Open the app on a phone

On Windows, put the PC and phone on the same trusted Wi-Fi and double-click **Run VNS Expo Go.cmd** from the project root. The launcher detects the Wi-Fi address, starts the configured local scanner backend, then shows Expo Go's QR code. Open it with the iPhone Camera app and allow camera and Local Network access in Expo Go. Keep the window open while using VNS. Press Ctrl+C to stop the development session.

Install the scanner environment above and run `npm ci` from `mobile` once before the first launch. The launcher can start this PC's PostgreSQL 17 cluster and Redis installation when they are stopped. Other machines need their configured PostgreSQL and Redis services running. If several Wi-Fi adapters are active, set `VNS_LAN_HOST` to the correct PC address before running the launcher. The phone needs access to ports 8081 and 8765. The LAN development server uses HTTP. Use HTTPS on deployed endpoints.

To start Expo manually with an already running backend, set `EXPO_PUBLIC_SCANNER_URL` to the backend's Wi-Fi URL in `mobile/.env.local` and run `npx expo start --go --lan` from `mobile`. Use Expo Go with SDK 58 support. For a photo with multiple suggested registrations, select the one you can verify in the preview.


## Owner and vehicle workspace

Open the PC workspace with **Run Plate Scanner.cmd**. PostgreSQL and Redis must be running at the addresses in the backend environment. Use the same combined API for Expo on a phone. From the project root, install the mobile service requirements and start the server as described above. Email sign-in and sign-up require SMTP. Existing phone accounts can use the recovery option to verify their profile email. The development mock SMS provider writes recovery codes to the server console. A signed-in session is kept in memory until sign-out, token expiry, or app restart.

Complete **Profile** first. **Garage** registers vehicles against active plans and shows the owner's vehicle details, pending payment links and alerts. **Lookup** applies the backend's plan-specific visibility rules. Eligible vehicles can receive incident reports. **Plans** lists available plans. To grant plan management to a trusted account, have the database administrator resolve the verified account with a parameterized query against users.phone and users.user_id, set `ADMIN_USER_IDS=["the-actual-user-uuid"]` in the backend .env, then restart the service. The default admin list is empty. An administrator can create the first plan in a fresh database.

Active plan reads are public. The vehicle catalog requires sign-in. Owner, reporting, scanner and health routes require a bearer token. The Razorpay webhook has separate signature authentication. The sign-in page, its assets, and the OTP request and verify actions are accessible before sign-in. Local payments default to the mock provider. Its return page does not activate subscriptions.


## Pilot providers

Set these variables in the server environment or the git-ignored root .env. Keep actual credentials off phones and out of the repository.

| Feature | Configuration |
|---|---|
| Legacy phone recovery | `SMS_PROVIDER=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM`. Configure a sender approved for the target numbers. |
| Checkout | `PAYMENT_PROVIDER=razorpay`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`. Use test-mode credentials for acceptance testing. |
| Webhook | Register an externally reachable HTTPS endpoint at `/api/v1/payments/webhook` in the matching Razorpay account. Subscribe to `payment_link.paid`, `payment_link.expired` and `payment_link.cancelled`. Use the configured webhook secret. |

Restart the server after changes. A localhost callback is unreachable from Razorpay. Live money movement and SMS delivery require provider accounts. To migrate another existing database, apply outstanding scripts in order (001 checkout and contact, 002 vehicle catalog, 003 agreed price, 004 email verification, 005 email sign-in) in individual transactions using `psql -1 -v ON_ERROR_STOP=1 -f <script>` before starting the new backend. For a fresh database use the current `createTable.sql`.

### Registration and checkout

Sign in with an Indian mobile number. Complete the profile on first sign-in, enter or scan the registration, select the brand and model, choose a plan, then review and confirm. Subsequent sign-ins open Garage. Select a registered vehicle and **Resume checkout** to continue a pending payment. A plan price change before confirmation requires a new review. Vehicle-create API clients must send the selected plan_id and reviewed_price in INR. New registrations retain the agreed price after confirmation. Legacy subscriptions without a stored quote use the existing checkout amount when a pending link exists, otherwise the configured plan price.

The customer list contains every active plan. An empty installation has no plans until an administrator creates them. In Plans, an administrator can select **New plan**, enter the team's actual terms and price in INR, set it active and save. Test plans used by the automated checks roll back.

The starter catalog in `app/vehicle_catalog.json` covers selected passenger cars from four brands. It retains models from the original database and includes selected names from [Honda Cars India](https://www.hondacarindia.com/), [Hyundai India](https://www.hyundai.com/in/en/find-a-car) and [Maruti Suzuki](https://www.marutisuzuki.com/). Edit the JSON and restart the API to change the selectors and validation together. **Other / not listed** accepts older or uncommon vehicles. Those entries stay on the registration and never add a model to the shared catalog. Migrated registrations retain their original labels.

### Email OTP and alerts

Set `APP_ENV=production` explicitly on deployments. Production startup requires SMTP configuration. Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USERNAME`, `SMTP_PASSWORD`, and `SMTP_FROM` in the ignored backend environment or secret manager. Port 587 and `starttls` are the defaults. Use `SMTP_SECURITY=ssl` for implicit TLS on the provider's configured port. Restart the backend after configuration.

Choose **Sign up**, enter your email and a 15–128 character passphrase, then verify the email code. Returning owners can enter their password or choose **Use an email code**. Existing email-code users can choose **Use an email code → Add a password to my account** and verify their inbox to enroll. Owners who forget their password can still sign in by email code. Codes last five minutes, allow five guesses, and have a 30-second resend cooldown and three-request limit per ten minutes.

Existing phone accounts keep their vehicles, subscriptions and administrator role. If the existing account email is unverified, sign in with **Recover an existing phone account** and verify the email in Profile before using it to sign in. Production phone recovery requires a configured Twilio sender only if the team needs to support that migration. Email-only accounts use their verified sign-in email in Profile.

In **Profile → Password**, choose **Set password** and confirm a fresh email code to add password sign-in to an OTP account. Once a password exists, choose **Change password** and enter the current and new passwords. The current device stays signed in and previous sessions expire. Password sign-in uses the verified profile email.

An alert creates a pending item in the owner's **Alerts** tab. The app checks every 30 seconds while open and refreshes when it returns to the foreground. New reports show in the navigation count and a banner; resolving or rejecting a report removes it from the pending inbox.

### Rebuild and verify

From `mobile`, run `npm ci`, `npx expo lint` and `npx tsc --noEmit`. To rebuild the PC site in PowerShell, set `$env:EXPO_PUBLIC_SCANNER_URL='http://127.0.0.1:8766'` then run `npx expo export --platform web --output-dir dist/web-pc`. For phone bundles use the phone-accessible API URL and `npx expo export --platform android --platform ios --output-dir dist/native`. Installable builds require the team's native application identifiers and build environment.

From the repository root, with the backend/scanner Python environment active and PostgreSQL and Redis running, run `python tests/pilot_workflows.py` and `python tests/catalog_migration.py`. For browser acceptance, export the PC site first and run `python tests/browser_workflow.py` with Node Playwright resolvable (or set NODE_PATH to its node_modules). Install its matching Chromium or set TEST_CHROME to the Chromium executable. The harness starts a loopback server, uses a private temporary SMS inbox, and rolls back its SQL fixtures.
