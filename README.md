# Surya Assistant

A voice-driven, location-aware AI reminder app for **Android and iOS**, built with Flutter.

Say *"Hey Surya, remind me to buy rice when I'm at Costco"*. Surya understands the
sentence, saves the reminder, and notifies you **when you walk into any Costco**,
even with the phone locked. It also handles time and recurring reminders, a shared
family shopping list, a private ideas notebook, and English, Hindi and Telugu.

You choose your assistant's name during onboarding (default **Surya**). The name
appears in the UI, in confirmations and in notifications.

> **Status:** feature-complete for development and tested on the Android emulator
> (87 Flutter tests and the backend tests pass). Real-device testing (iPhone) and the
> production backend deploy are still pending. See [Project status](#project-status).

---

## Table of contents
1. [Features](#features)
2. [How it works](#how-it-works)
3. [Tech stack](#tech-stack)
4. [Requirements: what you need to install, and why](#requirements-what-you-need-to-install-and-why)
5. [Quick start: download and test](#quick-start-download-and-test)
6. [Configuration reference](#configuration-reference)
7. [Running the tests](#running-the-tests)
8. [Deploying the backend](#deploying-the-backend)
9. [Repository layout](#repository-layout)
10. [Project status](#project-status)
11. [Privacy and honesty notes](#privacy-and-honesty-notes)

---

## Features

### 1. Location reminders (the core loop)
- **Dynamic reminders (default):** "remind me to buy rice at Costco" fires at *any*
  nearby Costco. Categories work too: "a pharmacy", "grocery store", "gas station".
- **Specific reminders:** "Costco in Cumming" resolves to one exact branch through
  Google Places. If several match, you pick one.
- Fires **once** when you enter the radius (default 500 m, adjustable). You can then
  mark it complete, cancel it or delete it.
- Branch discovery refreshes as you travel, using battery-friendly
  significant-location changes rather than continuous GPS. It stays within OS limits
  (iOS ≤ 20 regions, Android ~100).

### 2. Hybrid voice parsing (local-first, AI fallback)
- Most commands are parsed **on the device**, with no network and no AI call.
- If one detail is missing, Surya asks a single on-device question
  ("What should I remind you to do at Home?").
- Only unusual phrasing goes to **Gemini** on the backend.
- **Always shows a confirmation screen** before saving, so nothing is created silently.
- Times are never mistaken for places: in "call Mom at 5 PM", 5 PM is a time.

### 3. Time and recurring reminders
- One-off dates, birthdays (yearly), daily, weekly, monthly and yearly repeats.
- Recurring reminders survive app restarts and phone reboots.

### 4. Smart inventory: personal and family
- Two lists: **Present Items** (at home) and **Need to Buy**.
- One-tap **Bought** moves an item to Present for everyone instantly, so no one
  buys it twice.
- A duplicate guard, "updated 5m ago by Asha" labels, and a Personal ⇄ Family switch.

### 5. Family sharing
- Create a family and invite people with a 6-character code. Anyone with the code
  can join.
- Any member can edit items. Only the owner can disband the family. One family per
  user.

### 6. Location shopping alerts
- When **any family member** walks into a store likely to carry a needed item, *that
  member* gets an alert listing what to buy, with a one-tap Bought button.
- No spam: the same store won't alert again within 30 minutes, and an empty list
  sends no alert.

### 7. Multilingual (English / हिन्दी / తెలుగు)
- Voice recognition, spoken confirmations (text-to-speech), notifications and the
  core screens in your language.

### 8. My Ideas
- A private notebook for ideas, with voice capture, editing and search.

### 9. Sync, offline and subscription
- **Offline-first:** create anything offline, and it syncs when you reconnect.
- Live updates everywhere through Firestore.
- Push notifications (FCM) and an iOS Siri Shortcut ("Tell Surya to remind me…").
- **Free:** 5 active location reminders. **Pro:** unlimited, through RevenueCat.
  Billing is off until you add keys.

For a full example-by-example tour, see [WALKTHROUGH.md](WALKTHROUGH.md).

---

## How it works

```
Phone (Flutter)
 ├─ Mic → on-device speech-to-text → text
 ├─ On-device IntentParser ──► understood?   → use it (no network)
 │                          ├► one gap?      → ask one question locally
 │                          └► can't parse   → POST /v1/parse (Gemini fallback)
 ├─ Confirmation screen → save to Firestore
 ├─ Register OS geofences (one per nearby branch; /v1/nearby finds branches)
 └─ You enter a geofence → local notification (no server, no AI involved)

Backend (FastAPI on Google Cloud Run)
 ├─ /v1/parse    Gemini structured extraction (fallback only)
 ├─ /v1/nearby   Google Places: nearest matching branches within a radius
 ├─ /v1/confirm  confirmation message
 └─ /health      liveness check (the only unauthenticated endpoint)
```

Geofence checks and notifications happen **entirely on the phone**. The backend
handles only AI parsing, place lookup and family operations. Every endpoint except
`/health` requires a Firebase ID token.

---

## Tech stack

| Layer | Technology |
|---|---|
| Mobile app | Flutter (Dart ≥ 3.6), Riverpod |
| Speech | `speech_to_text` (on-device), `flutter_tts` |
| Location | `geolocator`, `geofence_service`, `flutter_local_notifications` |
| Auth / DB / Push | Firebase Auth (Google sign-in), Cloud Firestore, Firebase Cloud Messaging |
| Billing | RevenueCat (`purchases_flutter`), optional |
| Backend | Python 3.12, FastAPI, Pydantic v2, LangGraph |
| AI | Google Gemini Flash (`google-genai`) |
| Places | Google Places API (New): Text Search |
| Tracing | Langfuse (optional) |
| Hosting | Google Cloud Run (Docker) + Secret Manager |

---

## Requirements: what you need to install, and why

### To run the mobile app

| Install | Why you need it |
|---|---|
| **Flutter SDK** (stable, Dart ≥ 3.6.1) | The app is written in Flutter. It builds the Android and iOS apps from one codebase. |
| **Android Studio** + Android SDK + an emulator, *or* an Android phone with USB debugging | To build and run the Android app. Android Studio also provides the JDK that Gradle needs. |
| **Xcode** on a **Mac** (iOS only) + CocoaPods | Apple requires a Mac to build iOS apps. Not needed if you only test on Android. |
| **Firebase CLI** + **FlutterFire CLI** (`dart pub global activate flutterfire_cli`) | To connect the app to *your own* Firebase project, which handles sign-in, the database and push notifications. |
| **Git** | To download (clone) the project. |

### To run the backend (needed for AI fallback and store discovery)

| Install | Why you need it |
|---|---|
| **Python 3.12** | The backend is a FastAPI (Python) service. |
| **Docker** (optional) | To run the backend exactly as it runs in production. |
| **Google Cloud CLI** (`gcloud`, only to deploy) | To deploy to Cloud Run and store keys in Secret Manager. |

### Accounts and keys (all have free tiers)

| Account / key | Why you need it |
|---|---|
| **Firebase project** (Auth with Google enabled, Firestore, Cloud Messaging) | Sign-in, storing reminders and inventory, family sync and push notifications. |
| **Gemini API key** ([Google AI Studio](https://aistudio.google.com/apikey)) | AI fallback for sentences the on-device parser can't understand. |
| **Google Places API (New) key** | Finding store branches near you ("any Costco") and resolving named places. |
| RevenueCat keys (optional) | Only for testing the Pro subscription. Without them the app runs as the Free tier. |
| Langfuse keys (optional) | Only for AI call tracing. |

### Device / hardware specs

| | Minimum |
|---|---|
| Dev machine | Windows, macOS or Linux, 8 GB RAM (16 GB recommended for the emulator), ~15 GB free disk |
| iOS build | A Mac with Xcode |
| Android phone | Location services, Google Play Services (for maps, geofencing and sign-in), a microphone |
| iPhone | Location set to **"Always"** for background reminders, microphone and speech recognition permissions |
| For Hindi/Telugu voice | The device's Hindi/Telugu speech and voice language packs installed |

> **Tip:** you can try almost everything on the **Android emulator** with no phone.
> Use the emulator's *Extended controls → Location* to "walk" into a store and fire a
> reminder. The app also has a debug screen that simulates entering a geofence.

---

## Quick start: download and test

### 1. Clone the project
```bash
git clone <repo-url> surya
cd surya
```

### 2. Check your Flutter setup
```bash
flutter doctor
```
Fix anything marked ✗ for the platform you want: Android toolchain, or Xcode for iOS.

### 3. Connect the app to your own Firebase project
1. Create a project at <https://console.firebase.google.com>.
2. Enable **Authentication → Google**, **Firestore Database** and **Cloud Messaging**.
3. Generate the app config (this overwrites `app/lib/firebase_options.dart` and
   creates `google-services.json` / `GoogleService-Info.plist`):
   ```bash
   cd app
   flutterfire configure
   ```
4. **Android Google sign-in:** add your debug SHA-1 to the Firebase Android app.
   Otherwise sign-in fails with `ApiException 10`.
   ```bash
   cd android && ./gradlew signingReport   # copy the SHA1 of the debug variant
   ```
5. Deploy the security rules from the repo root:
   ```bash
   firebase deploy --only firestore:rules
   ```

### 4. Run the backend locally
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then fill in GEMINI_API_KEY, GOOGLE_PLACES_API_KEY, FIREBASE_PROJECT_ID
uvicorn app.main:app --reload --host 0.0.0.0 --port 8011
```
Check that it's up by opening <http://localhost:8011/health>.

> For quick local testing **only**, you can set `AUTH_DISABLED=true` in `.env` to skip
> token checks. Never deploy with it set.

### 5. Run the app
```bash
cd app
flutter pub get
flutter run                                   # Android emulator: talks to http://10.0.2.2:8011
```
On a **real phone**, point the app at a backend the phone can reach, using your
computer's LAN IP or the Cloud Run URL:
```bash
flutter run --dart-define=API_BASE_URL=http://192.168.1.20:8011
```

### 6. Try the demo loop
1. Sign in with Google and name your assistant (for example, "Surya").
2. Tap the mic and say: **"Hey Surya, remind me to buy rice when I'm at Costco."**
3. On the review screen, keep **Match any branch** on and tap **Save**.
4. Grant location permission: *While Using*, then *Always* after the explanation screen.
5. Move into the radius. On the emulator, set a location next to a Costco from
   Extended controls, or use the debug screen's **Simulate ENTER**.
6. The notification fires **once**. Mark it **Complete** and it never fires again.

Without a backend or with no internet, simple commands still work: local parsing,
dynamic reminders and notifications. Only unusual sentences and finding branches need
the backend.

---

## Configuration reference

### App (`--dart-define` at build/run time)
| Key | Default | Purpose |
|---|---|---|
| `API_BASE_URL` | `http://10.0.2.2:8011` | Backend URL (`10.0.2.2` is the Android emulator's alias for your computer) |
| `RC_API_KEY_ANDROID` | *(empty)* | RevenueCat Android key. Empty means the Free tier only. |
| `RC_API_KEY_IOS` | *(empty)* | RevenueCat iOS key |

### Backend (`backend/.env`, see `.env.example`)
| Key | Purpose |
|---|---|
| `GEMINI_API_KEY`, `GEMINI_MODEL` | AI fallback parsing (default model `gemini-flash-latest`) |
| `GOOGLE_PLACES_API_KEY` | Store and place lookup (enable "Places API (New)") |
| `FIREBASE_PROJECT_ID` | Firebase ID-token verification |
| `AUTH_DISABLED` | `true` skips auth. **Local development only.** |
| `LANGFUSE_*` | Optional tracing |
| `APP_ENV`, `PORT` | Environment name and port (Cloud Run sets `PORT`) |

Never commit `.env`, `google-services.json` or `GoogleService-Info.plist`. They are
already in `.gitignore`.

---

## Running the tests

```bash
# Flutter: unit tests for the parser, composer, family, multilingual and more
cd app && flutter analyze && flutter test

# Backend: pytest with Gemini and Places mocked (no keys needed)
cd backend && python -m pytest -q

# Firestore security rules: runs against the Firebase emulator
cd firestore-tests && npm install && npm run test:emulator
```

---

## Deploying the backend

`backend/deploy.sh` builds the Docker image and deploys it to Cloud Run, with keys
taken from Secret Manager:
```bash
gcloud auth login
gcloud config set project <PROJECT_ID>
# one-time: create the GEMINI_API_KEY and GOOGLE_PLACES_API_KEY secrets (see the script header)
cd backend && ./deploy.sh <PROJECT_ID> [REGION]
```
Then run the app with `--dart-define=API_BASE_URL=<cloud-run-url>`.

Store-release notes are in [`store/RELEASE.md`](store/RELEASE.md). The privacy policy
page is in [`public/`](public/) and is served by Firebase Hosting.

---

## Repository layout

```
.
├── app/               Flutter app (Android + iOS)
│   └── lib/
│       ├── parsing/      on-device intent parser, time grammar, place dictionaries
│       ├── services/     location, geofencing, notifications, AI, repositories, TTS/STT
│       ├── providers/    Riverpod providers
│       ├── l10n/         English / Hindi / Telugu strings
│       ├── models/       reminder, user profile, family, inventory, ideas
│       └── screens/      onboarding, home, add reminder, inventory, family, ideas, settings…
├── backend/           FastAPI service (parse, nearby, confirm, family) + Dockerfile + deploy.sh
├── firestore.rules    Firestore security rules (membership-gated family data)
├── firestore-tests/   Security-rules tests (Jest + Firebase emulator)
├── public/            Landing and privacy policy pages (Firebase Hosting)
├── store/             App Store / Play Store listings and release checklist
├── PROGRESS.md        Phase-by-phase build log, what was verified, known issues
└── WALKTHROUGH.md     Every feature, with examples
```

---

## Project status

| Area | Status |
|---|---|
| All feature groups (reminders, parsing, time/recurring, inventory, family, store alerts, multilingual, ideas) | ✅ Built and passing tests on the Android emulator |
| Real iPhone testing | ⏳ Pending (needs a Mac with Xcode) |
| Live Gemini and Places keys + Cloud Run deploy | ⏳ Pending |
| Updated Firestore rules deployed, two-device family test | ⏳ Pending |
| Full UI translation (inventory, family, ideas, paywall screens) | 🟡 Core screens done; the rest are in English |
| App Store / Play Store release | ⏳ Not started (assets prepared in `store/`) |

Details are in [PROGRESS.md](PROGRESS.md).

---

## Privacy and honesty notes
- **Location never leaves your phone for geofencing.** Arrival detection runs on the
  device. The backend sees a location only when it looks up nearby stores.
- **No AI in the notification path.** Notifications fire offline from OS geofences.
- **Store alerts are likelihood, not stock.** "Likely to have rice" comes from store
  categories, not real-time inventory.
- **Your words are never machine-translated.** Task and item names are kept exactly as
  you said them.
- Each user's data is private. Family data is readable only by that family's members,
  which Firestore security rules enforce.
