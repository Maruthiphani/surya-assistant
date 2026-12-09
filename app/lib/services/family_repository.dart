import 'package:cloud_firestore/cloud_firestore.dart';

import '../models/family.dart';
import 'ai_service.dart';

/// A user-facing problem creating/joining/leaving a family (bad code, wrong
/// role, etc.). The message is safe to show in a snackbar.
class FamilyException implements Exception {
  const FamilyException(this.message);
  final String message;
  @override
  String toString() => message;
}

/// Reads/writes `families/{familyId}` and the `familyCodes/{code}` lookup
/// (CLAUDE.md §10). Also maintains the `users/{uid}.familyId` pointer so the
/// app can find the caller's family.
///
/// Phase 7a — Option A (server-authoritative):
///   * createFamily, joinByCode, rotateCode go through the backend (Admin SDK),
///     so Firestore rules deny all client-side writes to `memberUids`,
///     `ownerUid`, and `inviteCode`.
///   * leaveFamily, disbandFamily, clearStalePointer stay on the client under
///     the narrow rules that still allow them.
abstract class FamilyRepository {
  /// Live family document; emits null if it doesn't exist (e.g. disbanded).
  Stream<Family?> watchFamily(String familyId);

  /// Create a new family owned by [uid] and point the user at it. Returns the
  /// created family (with its freshly minted invite code). [displayName] is the
  /// creator's own name, stored in `memberNames` for the shared member list.
  Future<Family> createFamily({
    required String uid,
    required String name,
    required String displayName,
  });

  /// Join an existing family by its invite [code]. Returns the familyId.
  /// Throws [FamilyException] on an unknown/expired code. [displayName] is the
  /// joiner's own name, added to `memberNames`.
  Future<String> joinByCode({
    required String uid,
    required String code,
    required String displayName,
  });

  /// Owner-only: generate a new invite code (invalidates the old one). Returns
  /// the new code.
  Future<String> rotateInviteCode({
    required String uid,
    required String familyId,
  });

  /// Remove [uid] from the family (members only — the owner must disband).
  Future<void> leaveFamily({required String uid, required String familyId});

  /// Delete the family (owner only). Other members' pointers self-heal on next
  /// read via [clearStalePointer].
  Future<void> disbandFamily({required String uid, required String familyId});

  /// Clear this user's `familyId` pointer when the family no longer exists.
  Future<void> clearStalePointer(String uid);
}

class FirestoreFamilyRepository implements FamilyRepository {
  FirestoreFamilyRepository({
    required AiService aiService,
    FirebaseFirestore? firestore,
  })  : _aiService = aiService,
        _db = firestore ?? FirebaseFirestore.instance;

  final AiService _aiService;
  final FirebaseFirestore _db;

  CollectionReference<Map<String, dynamic>> get _families =>
      _db.collection('families');
  DocumentReference<Map<String, dynamic>> _user(String uid) =>
      _db.collection('users').doc(uid);

  @override
  Stream<Family?> watchFamily(String familyId) {
    return _families.doc(familyId).snapshots().map(
          (snap) => snap.exists ? Family.fromFirestore(snap) : null,
        );
  }

  @override
  Future<Family> createFamily({
    required String uid,
    required String name,
    required String displayName,
  }) async {
    final cleanName = name.trim().isEmpty ? Family.defaultName : name.trim();
    final cleanDisplay = _cleanDisplayName(displayName);
    try {
      final result = await _aiService.familyCreate(
        name: cleanName,
        displayName: cleanDisplay,
      );
      if (result.familyId.isEmpty || result.inviteCode.isEmpty) {
        throw const FamilyException(
          'Could not create the family. Please try again.',
        );
      }
      return Family(
        id: result.familyId,
        name: cleanName,
        ownerUid: uid,
        memberUids: [uid],
        inviteCode: result.inviteCode,
        memberNames: {uid: cleanDisplay},
      );
    } on AiServiceException catch (e) {
      throw FamilyException(e.message);
    }
  }

  @override
  Future<String> joinByCode({
    required String uid,
    required String code,
    required String displayName,
  }) async {
    final norm = normalizeInviteCode(code);
    if (norm.length != inviteCodeLength) {
      throw const FamilyException("That code doesn't look right.");
    }
    try {
      final familyId = await _aiService.familyJoin(
        code: norm,
        displayName: _cleanDisplayName(displayName),
      );
      if (familyId.isEmpty) {
        throw const FamilyException('No family found for that code.');
      }
      return familyId;
    } on AiServiceException catch (e) {
      throw FamilyException(e.message);
    }
  }

  @override
  Future<String> rotateInviteCode({
    required String uid,
    required String familyId,
  }) async {
    try {
      final newCode = await _aiService.familyRotateCode(familyId: familyId);
      if (newCode.isEmpty) {
        throw const FamilyException(
          'Could not rotate the code. Please try again.',
        );
      }
      return newCode;
    } on AiServiceException catch (e) {
      throw FamilyException(e.message);
    }
  }

  @override
  Future<void> leaveFamily({
    required String uid,
    required String familyId,
  }) async {
    final famSnap = await _families.doc(familyId).get();
    if (!famSnap.exists) {
      // Family already gone — just drop our stale pointer.
      await clearStalePointer(uid);
      return;
    }
    final family = Family.fromFirestore(famSnap);
    if (family.isOwner(uid)) {
      throw const FamilyException(
        'As the owner, disband the family instead of leaving.',
      );
    }

    // The tightened security rule's `isSelfLeave()` requires that the caller
    // also clear their own `memberNames.{uid}` entry (no stale display name).
    final batch = _db.batch();
    batch.update(_families.doc(familyId), {
      'memberUids': FieldValue.arrayRemove([uid]),
      'memberNames.$uid': FieldValue.delete(),
    });
    batch.set(_user(uid), {'familyId': FieldValue.delete()},
        SetOptions(merge: true));
    await batch.commit();
  }

  @override
  Future<void> disbandFamily({
    required String uid,
    required String familyId,
  }) async {
    final famSnap = await _families.doc(familyId).get();
    if (famSnap.exists) {
      final family = Family.fromFirestore(famSnap);
      if (!family.isOwner(uid)) {
        throw const FamilyException('Only the owner can disband the family.');
      }
    }

    final batch = _db.batch();
    batch.delete(_families.doc(familyId));
    batch.set(_user(uid), {'familyId': FieldValue.delete()},
        SetOptions(merge: true));
    await batch.commit();
    // Other members' pointers self-heal via clearStalePointer on next read.
    // The `familyCodes` doc is owned by the backend and is left to it to
    // clean up (joining a stale code fails cleanly server-side, per tests).
  }

  @override
  Future<void> clearStalePointer(String uid) {
    return _user(uid).set({'familyId': FieldValue.delete()},
        SetOptions(merge: true));
  }

  /// Keep display names short and non-empty for the shared member list.
  static String _cleanDisplayName(String raw) {
    final trimmed = raw.trim();
    if (trimmed.isEmpty) return 'Member';
    return trimmed.length > 40 ? trimmed.substring(0, 40) : trimmed;
  }
}
