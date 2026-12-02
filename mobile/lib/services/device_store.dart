import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../config.dart';
import '../models.dart';

class DeviceStore {
  DeviceStore({FlutterSecureStorage? storage})
    : _storage = storage ?? const FlutterSecureStorage();
  final FlutterSecureStorage _storage;
  static const _key = 'argusms.pairing.v1';

  Future<PairingSession?> loadPairing() async {
    final raw = await _storage.read(key: _key);
    if (raw == null) return null;
    final json = jsonObject(jsonDecode(raw));
    return PairingSession.fromJson(
      json,
      parseServerUri(requiredString(json, 'server')),
    );
  }

  Future<void> savePairing(PairingSession value) =>
      _storage.write(key: _key, value: jsonEncode(value.toStorageJson()));

  Future<void> clearPairing() => _storage.delete(key: _key);

  String _alertKey(PairingSession session) =>
      'argusms.alerts.v1.${jsonEncode([session.server.toString(), session.installationId, session.deviceId])}';

  Future<JsonMap?> loadAlertState(PairingSession session) async {
    final raw = await _storage.read(key: _alertKey(session));
    return raw == null ? null : jsonObject(jsonDecode(raw));
  }

  Future<void> saveAlertState(PairingSession session, JsonMap value) =>
      _storage.write(key: _alertKey(session), value: jsonEncode(value));

  Future<void> clearAlertState(PairingSession session) =>
      _storage.delete(key: _alertKey(session));
}
