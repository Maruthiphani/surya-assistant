/**
 * Surya Firestore security-rule tests (CLAUDE.md §10, Phase 7a — Option A).
 *
 * Covers authorized and unauthorized access for:
 *   - families/{familyId}       — create/read/update/delete + membership
 *   - families/{familyId}/items — shared inventory (membership-gated)
 *   - familyCodes/{code}        — invite-code lookup (backend-only writes)
 *   - users/{uid}/**            — personal data is private
 *
 * All family membership mutations (create / join / rotate invite code) go
 * through the backend, which uses the Admin SDK and bypasses rules. Here, we
 * simulate the backend's writes via `withSecurityRulesDisabled`.
 */

const {
  initializeTestEnvironment,
  assertSucceeds,
  assertFails,
} = require('@firebase/rules-unit-testing');
const {
  doc,
  collection,
  getDoc,
  getDocs,
  setDoc,
  updateDoc,
  deleteDoc,
  deleteField,
  serverTimestamp,
  setLogLevel,
} = require('firebase/firestore');
const { readFileSync } = require('fs');
const path = require('path');

const PROJECT_ID = 'surya-rules-test';
const RULES_PATH = path.resolve(__dirname, '..', '..', 'firestore.rules');

/** @type {import('@firebase/rules-unit-testing').RulesTestEnvironment} */
let testEnv;

beforeAll(async () => {
  setLogLevel('error');
  testEnv = await initializeTestEnvironment({
    projectId: PROJECT_ID,
    firestore: {
      rules: readFileSync(RULES_PATH, 'utf8'),
      host: '127.0.0.1',
      port: 8080,
    },
  });
});

afterAll(async () => {
  await testEnv.cleanup();
});

beforeEach(async () => {
  await testEnv.clearFirestore();
});

/** Seed a tree of docs with rules disabled (simulating backend/admin writes). */
async function seed(tree) {
  await testEnv.withSecurityRulesDisabled(async (ctx) => {
    const db = ctx.firestore();
    for (const [p, value] of Object.entries(tree)) {
      await setDoc(doc(db, p), value);
    }
  });
}

const ownerDb = () => testEnv.authenticatedContext('owner').firestore();
const memberDb = () => testEnv.authenticatedContext('member').firestore();
const strangerDb = () => testEnv.authenticatedContext('stranger').firestore();
const anonDb = () => testEnv.unauthenticatedContext().firestore();

const familyFixture = () => ({
  ownerUid: 'owner',
  memberUids: ['owner', 'member'],
  name: 'Sharma family',
  inviteCode: 'ABC234',
  memberNames: { owner: 'Asha', member: 'Priya' },
  createdAt: new Date('2026-11-01T00:00:00Z'),
});

// -------------------------------------------------------------------------
// families/{familyId} — reads
// -------------------------------------------------------------------------

describe('families/{fid} — read access', () => {
  beforeEach(async () => {
    await seed({ 'families/fam1': familyFixture() });
  });

  test('owner can read', async () => {
    await assertSucceeds(getDoc(doc(ownerDb(), 'families/fam1')));
  });

  test('member can read', async () => {
    await assertSucceeds(getDoc(doc(memberDb(), 'families/fam1')));
  });

  test('stranger cannot read', async () => {
    await assertFails(getDoc(doc(strangerDb(), 'families/fam1')));
  });

  test('anonymous cannot read', async () => {
    await assertFails(getDoc(doc(anonDb(), 'families/fam1')));
  });

  test('stale pointer: non-existent family returns null to signed-in users', async () => {
    await assertSucceeds(getDoc(doc(strangerDb(), 'families/does-not-exist')));
  });

  test('listing families is denied', async () => {
    await assertFails(getDocs(collection(strangerDb(), 'families')));
  });
});

// -------------------------------------------------------------------------
// families/{fid} — create (client always denied; backend seeds via admin)
// -------------------------------------------------------------------------

describe('families/{fid} — create', () => {
  test('client-side family create is denied even with a valid-looking shape', async () => {
    const payload = {
      ownerUid: 'owner',
      memberUids: ['owner'],
      name: 'Sharma family',
      inviteCode: 'ABC234',
      memberNames: { owner: 'Asha' },
      createdAt: serverTimestamp(),
    };
    await assertFails(setDoc(doc(ownerDb(), 'families/newfam'), payload));
  });

  test('client cannot create a family claiming someone else as owner', async () => {
    await assertFails(
      setDoc(doc(ownerDb(), 'families/newfam'), {
        ownerUid: 'other',
        memberUids: ['other'],
        name: 'x',
        inviteCode: 'ABC234',
        memberNames: { other: 'X' },
        createdAt: serverTimestamp(),
      }),
    );
  });
});

// -------------------------------------------------------------------------
// families/{fid} — unauthorized updates (join-by-client blocked)
// -------------------------------------------------------------------------

describe('families/{fid} — unauthorized updates', () => {
  beforeEach(async () => {
    await seed({ 'families/fam1': familyFixture() });
  });

  test('stranger cannot add themselves to memberUids', async () => {
    await assertFails(
      updateDoc(doc(strangerDb(), 'families/fam1'), {
        memberUids: ['owner', 'member', 'stranger'],
        'memberNames.stranger': 'Mallory',
      }),
    );
  });

  test('member cannot promote themselves to ownerUid', async () => {
    await assertFails(
      updateDoc(doc(memberDb(), 'families/fam1'), { ownerUid: 'member' }),
    );
  });

  test('member cannot kick another member', async () => {
    await assertFails(
      updateDoc(doc(memberDb(), 'families/fam1'), {
        memberUids: ['member'], // dropped the owner
      }),
    );
  });

  test('member cannot change the invite code', async () => {
    await assertFails(
      updateDoc(doc(memberDb(), 'families/fam1'), { inviteCode: 'HACKED' }),
    );
  });

  test('member cannot overwrite another member’s display name', async () => {
    await assertFails(
      updateDoc(doc(memberDb(), 'families/fam1'), {
        'memberNames.owner': 'Not Asha',
      }),
    );
  });

  test('member cannot mutate createdAt', async () => {
    await assertFails(
      updateDoc(doc(memberDb(), 'families/fam1'), {
        createdAt: new Date('1999-01-01'),
      }),
    );
  });

  test('owner cannot change ownerUid via the client', async () => {
    await assertFails(
      updateDoc(doc(ownerDb(), 'families/fam1'), { ownerUid: 'member' }),
    );
  });

  test('owner cannot add a new member via the client', async () => {
    await assertFails(
      updateDoc(doc(ownerDb(), 'families/fam1'), {
        memberUids: ['owner', 'member', 'friend'],
        'memberNames.friend': 'Friend',
      }),
    );
  });
});

// -------------------------------------------------------------------------
// families/{fid} — authorized updates (leave, rename, self display name)
// -------------------------------------------------------------------------

describe('families/{fid} — authorized member updates', () => {
  beforeEach(async () => {
    await seed({ 'families/fam1': familyFixture() });
  });

  test('member can leave (removes self from memberUids + memberNames)', async () => {
    await assertSucceeds(
      updateDoc(doc(memberDb(), 'families/fam1'), {
        memberUids: ['owner'],
        'memberNames.member': deleteField(),
      }),
    );
  });

  test('member leaving but keeping their name entry is denied', async () => {
    await assertFails(
      updateDoc(doc(memberDb(), 'families/fam1'), {
        memberUids: ['owner'],
      }),
    );
  });

  test('member cannot remove someone else (not self) via leave', async () => {
    await assertFails(
      updateDoc(doc(memberDb(), 'families/fam1'), {
        memberUids: ['member'], // removed owner instead of self
        'memberNames.owner': deleteField(),
      }),
    );
  });

  test('member can rename the family', async () => {
    await assertSucceeds(
      updateDoc(doc(memberDb(), 'families/fam1'), { name: 'New name' }),
    );
  });

  test('empty family name is rejected', async () => {
    await assertFails(
      updateDoc(doc(memberDb(), 'families/fam1'), { name: '' }),
    );
  });

  test('family name over 80 chars is rejected', async () => {
    await assertFails(
      updateDoc(doc(memberDb(), 'families/fam1'), { name: 'x'.repeat(81) }),
    );
  });

  test('member can update their own display name', async () => {
    await assertSucceeds(
      updateDoc(doc(memberDb(), 'families/fam1'), {
        'memberNames.member': 'Priya S.',
      }),
    );
  });

  test('member cannot update another member’s display name', async () => {
    await assertFails(
      updateDoc(doc(memberDb(), 'families/fam1'), {
        'memberNames.owner': 'Not Asha',
      }),
    );
  });

  test('empty display name is rejected', async () => {
    await assertFails(
      updateDoc(doc(memberDb(), 'families/fam1'), {
        'memberNames.member': '',
      }),
    );
  });
});

// -------------------------------------------------------------------------
// families/{fid} — delete (disband)
// -------------------------------------------------------------------------

describe('families/{fid} — delete', () => {
  beforeEach(async () => {
    await seed({ 'families/fam1': familyFixture() });
  });

  test('owner can disband', async () => {
    await assertSucceeds(deleteDoc(doc(ownerDb(), 'families/fam1')));
  });

  test('non-owner member cannot disband', async () => {
    await assertFails(deleteDoc(doc(memberDb(), 'families/fam1')));
  });

  test('stranger cannot disband', async () => {
    await assertFails(deleteDoc(doc(strangerDb(), 'families/fam1')));
  });
});

// -------------------------------------------------------------------------
// familyCodes/{code}
// -------------------------------------------------------------------------

describe('familyCodes/{code}', () => {
  beforeEach(async () => {
    await seed({ 'familyCodes/ABC234': { familyId: 'fam1' } });
  });

  test('signed-in user can read a specific code', async () => {
    await assertSucceeds(getDoc(doc(strangerDb(), 'familyCodes/ABC234')));
  });

  test('anonymous cannot read a code', async () => {
    await assertFails(getDoc(doc(anonDb(), 'familyCodes/ABC234')));
  });

  test('listing familyCodes is denied (no enumeration)', async () => {
    await assertFails(getDocs(collection(strangerDb(), 'familyCodes')));
  });

  test('client cannot create a new code (backend-only)', async () => {
    await assertFails(
      setDoc(doc(strangerDb(), 'familyCodes/DEF567'), { familyId: 'fam1' }),
    );
  });

  test('client cannot update an existing code', async () => {
    await assertFails(
      updateDoc(doc(strangerDb(), 'familyCodes/ABC234'), {
        familyId: 'other',
      }),
    );
  });

  test('client cannot delete a code', async () => {
    await assertFails(deleteDoc(doc(strangerDb(), 'familyCodes/ABC234')));
  });
});

// -------------------------------------------------------------------------
// families/{fid}/items/** — shared inventory
// -------------------------------------------------------------------------

describe('families/{fid}/items/**', () => {
  beforeEach(async () => {
    await seed({
      'families/fam1': familyFixture(),
      'families/fam1/items/rice': {
        name: 'rice',
        state: 'needed',
        createdBy: 'owner',
        updatedBy: 'owner',
      },
    });
  });

  test('member can read a shared item', async () => {
    await assertSucceeds(getDoc(doc(memberDb(), 'families/fam1/items/rice')));
  });

  test('member can write a shared item', async () => {
    await assertSucceeds(
      setDoc(doc(memberDb(), 'families/fam1/items/milk'), {
        name: 'milk',
        state: 'needed',
        createdBy: 'member',
        updatedBy: 'member',
      }),
    );
  });

  test('stranger cannot read a shared item', async () => {
    await assertFails(getDoc(doc(strangerDb(), 'families/fam1/items/rice')));
  });

  test('stranger cannot write a shared item', async () => {
    await assertFails(
      setDoc(doc(strangerDb(), 'families/fam1/items/milk'), {
        name: 'milk',
        state: 'needed',
      }),
    );
  });

  test('stranger who failed to join still cannot read shared items', async () => {
    // Confirm that the prior join-blocking rule means strangers also lose
    // inventory access — the two gates agree.
    await assertFails(
      updateDoc(doc(strangerDb(), 'families/fam1'), {
        memberUids: ['owner', 'member', 'stranger'],
      }),
    );
    await assertFails(getDoc(doc(strangerDb(), 'families/fam1/items/rice')));
  });
});

// -------------------------------------------------------------------------
// users/{uid}/** — personal data remains private
// -------------------------------------------------------------------------

describe('users/{uid}/** — private data isolation', () => {
  beforeEach(async () => {
    await seed({
      'users/owner': { assistantName: 'Hanu' },
      'users/owner/reminders/r1': { task: 'buy rice', status: 'active' },
      'users/owner/items/i1': { name: 'rice', state: 'needed' },
      'users/owner/ideas/x1': { title: 'idea' },
    });
  });

  test('owner can read their own profile', async () => {
    await assertSucceeds(getDoc(doc(ownerDb(), 'users/owner')));
  });

  test('stranger cannot read another user’s profile', async () => {
    await assertFails(getDoc(doc(strangerDb(), 'users/owner')));
  });

  test('stranger cannot read another user’s reminders', async () => {
    await assertFails(
      getDoc(doc(strangerDb(), 'users/owner/reminders/r1')),
    );
  });

  test('stranger cannot read another user’s personal inventory', async () => {
    await assertFails(getDoc(doc(strangerDb(), 'users/owner/items/i1')));
  });

  test('stranger cannot read another user’s ideas', async () => {
    await assertFails(getDoc(doc(strangerDb(), 'users/owner/ideas/x1')));
  });
});
