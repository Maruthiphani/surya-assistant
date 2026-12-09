import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:surya/services/ai_service.dart';
import 'package:surya/services/family_repository.dart';

/// Verifies that the Phase 7a (Option A) repository routes create/join/rotate
/// through AiService — i.e. through the backend admin SDK — and never performs
/// a direct client-side write to `families/*` or `familyCodes/*` for those
/// operations. Leave/disband still go through Firestore, which is covered by
/// the emulator rule tests in `firestore-tests/`.
class _RecordingAiService implements AiService {
  final List<String> calls = [];

  FamilyCreateResult createResult =
      const FamilyCreateResult(familyId: 'fam-1', inviteCode: 'ABC234');
  String joinResult = 'fam-1';
  String rotateResult = 'XYZ789';

  AiServiceException? throwOn;

  @override
  Future<ParseResult> parse(String text, {double? lat, double? lng}) async =>
      throw UnimplementedError();

  @override
  Future<List<PlaceCandidate>> nearby(String q, double lat, double lng,
          {int radiusMeters = 30000, int limit = 20}) async =>
      throw UnimplementedError();

  @override
  Future<String> confirm(String t, String l, String a) async =>
      throw UnimplementedError();

  @override
  Future<FamilyCreateResult> familyCreate({
    required String name,
    required String displayName,
  }) async {
    calls.add('create:$name|$displayName');
    final err = throwOn;
    if (err != null) throw err;
    return createResult;
  }

  @override
  Future<String> familyJoin({
    required String code,
    required String displayName,
  }) async {
    calls.add('join:$code|$displayName');
    final err = throwOn;
    if (err != null) throw err;
    return joinResult;
  }

  @override
  Future<String> familyRotateCode({required String familyId}) async {
    calls.add('rotate:$familyId');
    final err = throwOn;
    if (err != null) throw err;
    return rotateResult;
  }
}

void main() {
  late _RecordingAiService ai;
  late FirestoreFamilyRepository repo;

  setUp(() {
    ai = _RecordingAiService();
    // No Firestore here: create/join/rotate must not touch it. The repo's
    // leave/disband paths DO touch Firestore and are covered by the emulator
    // rule tests; passing a plain FirebaseFirestore instance here would try
    // to initialize Firebase, so we only exercise the backend-routed methods.
    repo = FirestoreFamilyRepository(
      aiService: ai,
      firestore: FakeFirebaseFirestore(),
    );
  });

  group('createFamily (server-authoritative)', () {
    test('calls AiService.familyCreate and builds a Family locally', () async {
      ai.createResult =
          const FamilyCreateResult(familyId: 'fam-42', inviteCode: 'ABC234');
      final fam = await repo.createFamily(
        uid: 'alice',
        name: 'Sharma family',
        displayName: 'Asha',
      );
      expect(ai.calls, ['create:Sharma family|Asha']);
      expect(fam.id, 'fam-42');
      expect(fam.ownerUid, 'alice');
      expect(fam.memberUids, ['alice']);
      expect(fam.inviteCode, 'ABC234');
      expect(fam.name, 'Sharma family');
      expect(fam.memberNames['alice'], 'Asha');
    });

    test('backend errors surface as FamilyException', () async {
      ai.throwOn = const AiServiceException('Already in a family.');
      expect(
        () => repo.createFamily(uid: 'alice', name: 'x', displayName: 'A'),
        throwsA(isA<FamilyException>()
            .having((e) => e.message, 'message', 'Already in a family.')),
      );
    });

    test('empty name falls back to default', () async {
      await repo.createFamily(uid: 'alice', name: '   ', displayName: 'A');
      expect(ai.calls.single, 'create:My family|A');
    });
  });

  group('joinByCode (server-authoritative)', () {
    test('normalizes code and calls AiService.familyJoin', () async {
      ai.joinResult = 'fam-9';
      final id = await repo.joinByCode(
        uid: 'bob', code: ' ab-c 234 ', displayName: 'Bob',
      );
      expect(id, 'fam-9');
      expect(ai.calls, ['join:ABC234|Bob']);
    });

    test('rejects obviously-bad codes without calling the backend', () async {
      expect(
        () => repo.joinByCode(uid: 'bob', code: '12', displayName: 'B'),
        throwsA(isA<FamilyException>()),
      );
      expect(ai.calls, isEmpty);
    });

    test('backend errors surface as FamilyException', () async {
      ai.throwOn = const AiServiceException('No family found for that code.');
      expect(
        () => repo.joinByCode(uid: 'bob', code: 'ABC234', displayName: 'B'),
        throwsA(isA<FamilyException>().having(
            (e) => e.message, 'message', 'No family found for that code.')),
      );
    });
  });

  group('rotateInviteCode (server-authoritative)', () {
    test('calls AiService.familyRotateCode and returns the new code', () async {
      ai.rotateResult = 'ZZZ999';
      final code = await repo.rotateInviteCode(uid: 'alice', familyId: 'fam-1');
      expect(code, 'ZZZ999');
      expect(ai.calls, ['rotate:fam-1']);
    });

    test('backend errors surface as FamilyException', () async {
      ai.throwOn = const AiServiceException(
          'Only the owner can rotate the invite code.');
      expect(
        () => repo.rotateInviteCode(uid: 'bob', familyId: 'fam-1'),
        throwsA(isA<FamilyException>()),
      );
    });
  });
}

/// Minimal FirebaseFirestore placeholder: the Option A backend-routed methods
/// never touch Firestore, so we only need an instance that won't be invoked.
/// Any method call on it will throw, which doubles as a safety net — if a
/// future refactor accidentally re-adds a client-side write to create/join/
/// rotate, these tests will fail loudly.
class FakeFirebaseFirestore implements FirebaseFirestore {
  @override
  dynamic noSuchMethod(Invocation invocation) =>
      throw StateError(
        'Option A: create/join/rotate must not touch Firestore directly '
        '(called ${invocation.memberName}).',
      );
}
