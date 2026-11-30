import 'dart:async';

import 'package:mobile/models.dart';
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
  @override
  Stream<PushMessage> get messages => input.stream;
  @override
  Future<void> initialize() async {
    ready = true;
  }

  @override
  Future<void> dispose() async {
    await input.close();
    await super.dispose();
  }
}

Future<void> flush() async {
  for (var i = 0; i < 8; i++) {
    await Future<void>.delayed(Duration.zero);
  }
}
