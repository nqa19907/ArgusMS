import 'dart:async';

import 'package:mobile/models.dart';
import 'package:mobile/services/alarm_service.dart';
import 'package:mobile/services/device_store.dart';
import 'package:mobile/services/notification_service.dart';
import 'package:mobile/services/ws_client.dart';

final savedSession = PairingSession(
  server: Uri.parse('http://localhost:8000'),
  deviceId: 'dev-fixture',
  deviceSecret: 'fixture-not-real',
  installationId: 'installation-demo',
);

class MemoryStore extends DeviceStore {
  PairingSession? value = savedSession;
  JsonMap? alertState;
  @override
  Future<PairingSession?> loadPairing() async => value;
  @override
  Future<void> savePairing(PairingSession session) async {
    value = session;
  }

  @override
  Future<void> clearPairing() async {
    value = null;
  }

  @override
  Future<JsonMap?> loadAlertState(PairingSession session) async => alertState;

  @override
  Future<void> saveAlertState(PairingSession session, JsonMap value) async {
    alertState = value;
  }

  @override
  Future<void> clearAlertState(PairingSession session) async {
    alertState = null;
  }
}

class FakeWs extends WsClient {
  final input = StreamController<JsonMap>.broadcast();
  final stateInput = StreamController<String>.broadcast();
  int connections = 0;
  int stops = 0;
  @override
  Stream<JsonMap> get messages => input.stream;
  @override
  Stream<String> get states => stateInput.stream;
  @override
  void connect(PairingSession session) {
    connections++;
  }

  @override
  void stop() {
    stops++;
  }

  @override
  Future<void> dispose() async {
    await input.close();
    await stateInput.close();
  }
}

class FakeNotifications extends NotificationService {
  final input = StreamController<PushMessage>.broadcast();
  final tokenInput = StreamController<String>.broadcast();
  String? endpoint;
  @override
  Stream<PushMessage> get messages => input.stream;
  @override
  Stream<String> get tokens => tokenInput.stream;
  @override
  String? get cachedEndpoint => endpoint;
  @override
  Future<String?> requestEndpoint({bool prompt = true}) async =>
      allowed ? endpoint : null;

  void refreshToken(String token) {
    endpoint = token;
    tokenInput.add(token);
  }

  @override
  Future<void> initialize() async {
    ready = true;
  }

  @override
  Future<void> dispose() async {
    await input.close();
    await tokenInput.close();
    await super.dispose();
  }
}

class FakeAlarm implements AlarmControl {
  final List<String> played = [];
  int stops = 0;

  @override
  void playForEvent(String eventId) => played.add(eventId);

  @override
  void stop() => stops++;

  @override
  void dispose() {}
}

Future<void> flush() async {
  for (var i = 0; i < 8; i++) {
    await Future<void>.delayed(Duration.zero);
  }
}
