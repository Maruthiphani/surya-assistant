# Firestore security-rule tests

Emulator-only tests for `firestore.rules`. These run **locally against the
Firebase emulator** and never touch production data.

## Setup (one-time)

```bash
# Prerequisites: Node 18+, Java 11+ (emulator requires a JRE).
npm install -g firebase-tools
cd firestore-tests
npm install
```

## Run

```bash
cd firestore-tests
npm run test:emulator
```

This boots the Firestore emulator on port `8080` (configured in the repo-root
`firebase.json`), runs the Jest suite in the same process, then tears the
emulator down.

If you already have the emulator running (`firebase emulators:start --only
firestore`), you can run the tests directly with `npm test`.

## What's covered

The suite enforces the Phase 7a Option A security model (CLAUDE.md §10):

- **Reads** — members can read the family doc; non-members cannot; non-existent
  docs return `null` (stale-pointer recovery); the `families` and `familyCodes`
  collections cannot be listed.
- **Create** — client-side `families.create` is denied. All family creation
  goes through the backend's Admin SDK.
- **Join (no direct Firestore writes)** — a non-member cannot add themselves to
  `memberUids`; member-list changes only come from the backend.
- **Member edits** — members may leave (remove self + own `memberNames` entry),
  rename the family, and edit their own display name — and nothing else. They
  cannot kick other members, change the `inviteCode`, promote themselves to
  `ownerUid`, impersonate another member, or mutate `createdAt`.
- **Disband** — only the owner may delete the family.
- **`familyCodes`** — client-side create/update/delete is always denied; the
  collection cannot be listed.
- **Shared inventory** — `families/{fid}/items/**` is readable/writable only
  by current members.
- **Personal data** — `users/{uid}/**` (reminders, items, ideas) remains
  private to the owner.

Admin-SDK writes (backend) are simulated with `withSecurityRulesDisabled`,
which is what `@firebase/rules-unit-testing` provides for seeding fixtures.
