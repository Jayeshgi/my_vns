# VNS backend fixes

This document records seven findings from the backend review. The priorities assume a small pilot with real vehicle owners and public users. The findings come from reading the code. The scenarios below are acceptance checks for the fixes.

Use the existing team stack: Python 3.12, PostgreSQL 16, Redis 7, and the versions pinned in `requirements.txt`. For database changes, update `createTable.sql` for fresh databases and add a forward-only SQL script in `scripts/` for existing databases. Keep schema files free of seed data.

## Implementation status

### Release review, 6 December 2026

- Production requires HTTPS across the combined service, a sufficiently long signing key, and SMTP configuration. Use a TLS proxy that strips untrusted forwarding headers, enforces request-size and timeout limits, and is the only upstream allowed to connect to Uvicorn. Keep Compose's development database credentials local.
- Authenticated API responses carry `Cache-Control: no-store`. Public OTP delivery has a shared, per-IP Redis limit in addition to the existing per-recipient limits. Legacy phone recovery binds each code to the account that owned the number when it was requested.
- Production paid checkout fails clearly while Razorpay is disabled. Selecting Razorpay requires API and webhook credentials. Verify live delivery and signed callbacks with the team's providers before rollout.
- The dependency audit prompted patching the pinned DNS and telemetry packages. The Expo 58 lockfile still has moderate minimatch advisories through `@expo/fingerprint`. Track advisories GHSA-g3hv-75wg-m249 and GHSA-c859-jr93-m5j4 before approving a production build. The scanner environment's installer, pip 24.3.1, also has audit findings. Use a patched installer in the release environment.
- CI runs Python lint and formatting, migrations, API workflows, scanner unit tests, mobile lint and type checks, and Expo exports. Run the browser acceptance suite locally with ONNX weights as described in the mobile setup guide. Physical-device acceptance, capacity testing and a backup restore drill are still release checks.

| Finding | Implemented behavior |
|---|---|
| 1. Plan access | Catalog reads are public. Plan writes require a verified session and a UUID in the server-controlled admin allowlist. |
| 2. Checkout | Owner-only links snapshot the price and INR currency. Subscription locking serializes retries. Razorpay callbacks verify a raw-body HMAC and match the link, currency, and amount before activating a subscription. Expired or cancelled links can be retried. |
| 3. Alerts | Reporters can submit a plate. Approved vehicles appear in Lookup and accept in-app reports even if checkout is pending or the plan has expired. A vehicle lock enforces the configured cooldown per vehicle, incident type and severity across reporters. A higher severity can be reported immediately. The owner sees a pending count and banner while the app is open, and can resolve or reject reports from the in-app inbox. Reporter IP stays internal. |
| 4. Claims and privacy | New claims are pending. A different administrator checks the registration certificate and claimant identity offline before approval. Free-plan contact sharing defaults off. Owners can withdraw consent at any time. A reviewer can suspend a disputed claim by rejecting it. Transfers require manual adjudication; the app does not automatically reassign ownership or expose previous owners? alerts. |
| 5. OTP | Redis scripts atomically issue and consume 5-minute challenges. Resends have a 30-second cooldown. Requests are limited to three per ten minutes and a challenge allows five guesses. A failed send invalidates only that generation. Twilio is available for pilot delivery. The configured SMTP provider sends sign-in and sign-up codes. Existing unverified phone accounts can use the recovery flow before switching to email. |
| 6. Deletion | Owner checks remain in force. A foreign-key restriction returns 409 and rolls back. Alert history is retained. |
| 7. Eligibility | Contact sharing uses the latest effective ACTIVE subscription. Null expiry has no time limit, and expiry at or before database time ends contact sharing. A pending renewal keeps the prior effective plan available. Owner vehicle data includes the effective plan separately from the latest checkout. |

The PC database has the checkout, vehicle catalog and agreed-price migrations. Free is the only configured customer plan. The registration wizard lists every active plan, supports custom makes and models, and opens pending checkouts from Garage. No account was promoted to administrator. To test a configured PostgreSQL and Redis installation, run `tests/pilot_workflows.py` with the scanner Python environment and HTTPX installed. Its SQL fixtures roll back. See the [provider configuration](mobile/README.md#pilot-providers) before enabling live delivery. Physical Android/iOS camera testing and live provider acceptance require devices and external accounts.

## Original review and acceptance criteria

## 1. Restrict plan changes to administrators

**Original behavior:** The plan router exposes `POST /api/v1/plans`, `PATCH /api/v1/plans/{plan_id}`, and `DELETE /api/v1/plans/{plan_id}` without an authentication or authorization dependency. The route comment identifies this as temporary. Anyone who can reach the API can attempt to create a plan or change an eligible plan's price, name, or status. An inactive plan can no longer be selected during vehicle registration.

**Proposed fix:** Use the existing current-user dependency to authenticate plan writers, then check a server-controlled admin role. Decide with the team how admin access is granted and revoked. If the role is stored in PostgreSQL, existing accounts should default to ordinary users. Keep plan listing and detail endpoints public. Preserve the existing restrictions against editing plans with active subscriptions and deleting plans with linked subscriptions.

**Acceptance checks:** Anonymous writes return `401`. Authenticated owners without admin access receive `403`. An administrator can create, edit, and soft-delete an eligible plan. A rejected request leaves the plan unchanged. Anonymous reads continue to work.

**Code:** [Plan routes](app/api/v1/plans.py), [current-user dependency](app/api/deps.py), [plan service](app/services/plan.py).

## 2. Activate paid subscriptions after verified payment

**Original behavior:** Registration creates paid subscriptions in `PENDING`. The payment link endpoint accepts a subscription ID without checking the caller's ownership, creates a mock payment URL, and writes a `CREATED` payment. Repeating the request can create another payment record. The success page renders HTML, and no provider callback records a successful payment or activates the subscription. An owner who leaves registration also lacks a clear way to retrieve the subscription ID from the vehicle list or detail response and resume checkout.

**Proposed fix:** Require a signed-in owner and verify that the subscription belongs to them before creating a link. Give the owner a way to retrieve or resume their pending checkout from the vehicle detail or a subscription endpoint. Store the expected amount and currency for the checkout so later plan edits cannot silently change what gets verified. Reuse an existing usable link for the same pending subscription and protect link creation against duplicate requests.

Use the payment provider selected by the team. Verify the provider's webhook signature and match its payment or link identifier, amount, and currency against the stored checkout. In one database transaction, record a successful payment and change its subscription from `PENDING` to `ACTIVE`. Make duplicate provider events safe to process. Treat the browser success page as a status display. Failed or expired checkout attempts should leave the subscription pending and let the owner retry.

**Acceptance checks:** Owner A cannot create or retrieve a link for owner B's subscription. A retry reuses a usable link. Visiting the success page leaves the subscription pending. A verified matching payment activates the subscription once, including when the provider repeats the event. An invalid signature, a mismatched amount, and a failed checkout each leave access unchanged. The owner can resume payment after leaving the registration screen.

**Code:** [Vehicle registration](app/services/vehicle.py), [payment routes](app/api/v1/payments.py), [payment service](app/services/payment.py), [payment model](app/models/payment.py), [mock provider](app/providers/mock.py).

## 3. Complete the public plate-to-alert flow

**Original behavior:** A public lookup of an eligible vehicle with an active `MASKED` or `PREMIUM` subscription returns only the plan type. Creating an alert requires a `vehicle_id` UUID that the public lookup does not provide. The vehicle has an `alert_cooldown_minutes` field, but alert creation does not enforce it. Owners can list and reject alerts. There is no resolve route or delivery to notify the owner that an alert arrived.

**Proposed fix:** Make the public alert endpoint accept the plate and resolve the vehicle on the server using the same plate normalization as public lookup. Require an approved ownership claim for vehicle lookup and in-app reports. Apply subscription checks when publishing contact information. Keep the reporting IP internal if it is needed for abuse controls. Define the cooldown with the team, including whether it applies per vehicle or per reporter and how to handle urgent reports. Enforce the agreed rule in a way that holds across concurrent requests. Add an owner-only resolve action that updates `status` and `resolved_at` together. Decide whether the pilot uses an in-app alert inbox or also needs an outbound notification.

**Acceptance checks:** A reporter can start with only a plate and submit an eligible alert. A plate with an ineligible subscription cannot receive one. A burst of duplicate submissions follows the cooldown rule. The correct owner can see and resolve the alert, while another owner cannot. An outbound notification, if enabled, is sent only for an alert that was saved.

**Code:** [Public routes](app/api/v1/public.py), [alert service](app/services/alert.py), [alert schemas](app/schemas/alert.py), [owner routes](app/api/v1/owners.py), [vehicle model](app/models/vehicle.py).

## 4. Verify vehicle claims before publishing owner contact details

**Original behavior:** OTP confirms control of a phone number. A user with a completed profile can still claim an unused vehicle plate without demonstrating ownership. New vehicles have a verification status, but public lookup does not check it. An active `FREE` subscription can therefore make the claimant's name and phone public for a plate that has not been verified.

**Proposed fix:** Agree on acceptable proof of ownership, who can review a claim, and how disputed claims or ownership transfers work. For a pilot, an admin review can be the first implementation if the team agrees. Keep claims pending until approved, and check verification status before the public API publishes contact information. Define separately whether publishing a phone number requires explicit owner consent and what a lookup should return if the owner declines or later withdraws consent.

**Acceptance checks:** A verified phone with a pending or rejected vehicle claim cannot publish contact details for the plate. An approved claim exposes only the details allowed by the plan and privacy policy. An ordinary owner cannot approve their own claim through the API. Any agreed change in consent or ownership takes effect on subsequent public lookups.

**Code:** [OTP routes](app/api/v1/auth.py), [vehicle registration](app/services/vehicle.py), [vehicle verification state](app/models/vehicle.py), [public lookup](app/services/public.py).

## 5. Deliver SMS codes and make verification single-use

**Original behavior:** The current SMS provider writes the verification code to application logs. Redis gives codes a five-minute lifetime and tracks request and verification attempts. Verification reads the stored code, compares it, and then deletes it in a separate operation. Two verifications close together can both read the same code before either deletes it.

**Proposed fix:** Keep the mock SMS provider for local development and use the team's SMS provider in the pilot. Keep live codes out of shared logs and define how the API reports provider failure. Keep the existing rate and attempt limits. Make successful verification check and consume the stored code in one atomic Redis operation. A wrong guess should count toward the attempt limit, and clearing or consuming a code must not accidentally clear a newer code issued by a resend.

**Acceptance checks:** A pilot user receives a code, and shared logs do not contain it. A wrong or expired code does not issue a token. A correct code issues a token once, even when two verification requests arrive together. Request and attempt limits still apply. Test a resend while the previous code is being verified and a failure from the SMS provider.

**Code:** [OTP service](app/services/otp.py), [auth routes](app/api/v1/auth.py), [provider selection](app/providers/__init__.py), [mock SMS provider](app/providers/mock.py).

## 6. Handle vehicle deletion when alert history exists

**Original behavior:** The owner delete route attempts to delete the vehicle row. PostgreSQL requires every alert to reference an existing vehicle, so deleting a vehicle with alerts fails the foreign key check. The route does not translate that failure into a clear response. The subscription relationship already has a separate deletion rule that sets its vehicle reference to null.

**Proposed fix:** As a first fix, return `409 Conflict` with a clear message when alert history prevents removal. Handle the database constraint failure as well, since an alert could be added while deletion is in progress. Roll back the failed transaction and preserve the existing ownership check. For permanent behavior, decide whether owner removal means archiving the vehicle or deleting related records. If the team chooses archiving, define whether an archived vehicle appears in owner lists, public lookups, alert submission, and later registration of the same plate.

**Acceptance checks:** A vehicle with alert history receives the documented response or is archived according to the agreed policy. The API does not return an unhandled `500`. Removing an eligible vehicle without alerts still works. An owner cannot remove another owner's vehicle. Existing subscription and alert records follow the agreed retention policy.

**Code:** [Vehicle delete route](app/api/v1/vehicles.py), [vehicle service](app/services/vehicle.py), [database constraints](createTable.sql).

## 7. Apply one rule for subscription eligibility and expiry

**Original behavior:** Public lookup and alert creation each select the latest subscription and test whether its status is `ACTIVE`. Neither checks `expires_at`. An expired subscription still marked active therefore grants access. A newer pending renewal can also hide a previous active subscription because both queries select the newest row before checking its status.

**Proposed fix:** Agree on the lifecycle first. Define whether a null expiration means no expiry, whether a valid current plan stays effective during a pending renewal, and when an upgrade takes effect. Implement one shared rule for determining the effective subscription and use it in both public lookup and alert creation. Treat a subscription as expired at its expiration timestamp if the team adopts that boundary. Check whether owner-facing responses need to show the effective plan and a pending checkout separately.

**Acceptance checks:** An expired active row grants neither lookup benefits nor alert eligibility. A valid active plan behaves consistently across both endpoints. A pending renewal follows the agreed rule when an earlier subscription is still valid. Test an exact expiration boundary, null expiry, a cancelled subscription, and a vehicle with no subscription.

**Code:** [Public lookup](app/services/public.py), [alert eligibility](app/services/alert.py), [subscription model](app/models/subscription.py), [owner vehicle queries](app/services/vehicle.py).

## Suggested delivery order

Start with admin authorization, the plate-to-alert flow, and predictable vehicle deletion. In parallel, agree on ownership proof, contact visibility, and subscription lifecycle rules so payment and lookup implement the same product decisions. Before a public pilot, verify payment activation and single-use OTPs with integration tests against the team's PostgreSQL and Redis versions. Include tests for denied requests, duplicate requests, and transitions that update more than one record.
