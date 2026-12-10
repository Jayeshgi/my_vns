# VNS frontend architecture

## Purpose

VNS has one cross-platform user interface built with React Native and Expo. The same screens run in Expo Go on iOS and Android and export as a browser app for the desktop. This folder owns presentation, navigation state, image picking, and HTTP calls. The API, database, OTP rules, payments, vehicle ownership decisions, and plate-recognition models belong to `backend/`.

## How a user action reaches the server

```text
Phone camera / photo library / form
                 |
                 v
frontend/mobile/App.js  -- fetch + bearer token -->  backend FastAPI
        |                                               |       |
        | screens and registration flow                |       +--> PostgreSQL / Redis
        |                                               +----------> YOLO + ONNX OCR
        +---------------- displays response <----------------------+
```

`App.js` hosts the Expo application, device-safe layout, and plate scanner surface. Its request helper sends API calls to `EXPO_PUBLIC_SCANNER_URL`, attaches the in-memory bearer token after login, applies a request timeout, and turns server errors into visible messages. It uses Expo Image Picker to capture or select a photo. The app sends the encoded image to the authenticated `/scan` route and lets the owner review or correct the resulting plate and registration details.

## Files and responsibilities

| Path | Why it exists |
|---|---|
| `mobile/App.js` | Expo root component, API request helper, camera and photo-library actions, scanner result review. |
| `mobile/src/Workspace.js` | Main application state and screens for sign-in, garage, vehicle lookup, alerts, plans, and profile. It calls the backend API and decides which user-facing state to show. |
| `mobile/src/Registration.js` | Step-by-step vehicle and plan registration form. Brand and model choices come from the API catalog. It passes the selected plan and reviewed price back to the API. |
| `mobile/src/ProfilePassword.js` | Set a first password or change an existing password from Profile. First-time enrollment verifies the profile email with OTP. |
| `mobile/src/ui.js` | Shared VNS/Jio visual identity, buttons, inputs, plate rendering, and design tokens. Shared controls keep the screens visually consistent. |
| `mobile/assets/` | App icons, splash art, and the Jio brand image. |
| `mobile/app.json` | Expo identity, platform permissions, image-picker configuration, and native build settings. |
| `mobile/package.json` and `package-lock.json` | Pinned JavaScript dependencies and repeatable npm installation. Keep them together when changing dependencies. |
| `mobile/index.js` | Expo entry point. |
| `mobile/eslint.config.js`, `mobile/tsconfig.json` | Lint and JavaScript type-check configuration. |

The `node_modules/`, `.expo/`, and `dist/` directories are local or generated artifacts. They are not source files and should not be committed.

## Screen and account flow

New users select **Sign up**, verify an email code, and create their password. Returning users can sign in with a password or email OTP. Older phone accounts can recover through the phone OTP route. A completed profile opens the Garage. An incomplete profile must be completed before vehicle registration.

Registration gathers a plate, brand, model, and plan. The catalog is fetched from the backend so the client and server share one source of vehicle choices. The owner reviews the plan price and confirms registration. Paid plans can leave a pending checkout, which Garage can resume later. The backend makes the final decisions about access, price, plan status, and ownership.

Alerts appear in the Alerts tab. While the app is open it refreshes the owner's pending alerts periodically and when the app returns to the foreground. The app presents a notification count and banner for pending reports. It does not send device push notifications.

## API connection and local run

The frontend has no direct PostgreSQL, Redis, SMTP, Twilio, or Razorpay connection. All requests go to the single FastAPI service. Set `EXPO_PUBLIC_SCANNER_URL` to that service's reachable address. A desktop browser build commonly uses `http://127.0.0.1:8766`. An iPhone on the same Wi-Fi must use the PC's LAN address and the phone API port `8765`.

From `frontend/mobile`, install the locked packages with `npm ci`. Run `npm run lint` and `npx --no-install tsc --noEmit` before submitting frontend changes. Use `npx --no-install expo export --platform web` for the PC browser bundle and platform-specific Expo exports for Android and iOS. Installable native apps still require the team's signing and build setup.

On this Windows development setup, `Run Plate Scanner.cmd` builds/serves the PC browser experience, while `Run VNS Expo Go.cmd` runs Expo and the LAN API. The launch scripts currently live at the repository root. For a frontend-only commit, include this guide and the contents of `frontend/`, not the backend implementation.

## Frontend contribution boundary

Keep screen layout, interaction state, copy, accessible labels, images, and API request construction here. When the API response or business rule needs to change, make the matching change under `backend/` and describe the contract in `backend/backend.mb`. Coordinate any endpoint or response-shape change across both folders. Never put provider credentials, JWT secrets, database passwords, or server-only authorization rules in the Expo bundle.
