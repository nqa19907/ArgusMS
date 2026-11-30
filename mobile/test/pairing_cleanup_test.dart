import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mobile/app_controller.dart';
import 'package:mobile/fixtures.dart';
import 'package:mobile/models.dart';
import 'package:mobile/services/api_client.dart';

import 'support/fakes.dart';

class _DelayedClearStore extends MemoryStore {
  final started = Completer<void>();
  final finish = Completer<void>();

  @override
  Future<void> clearPairing() async {
    started.complete();
    await finish.future;
    await super.clearPairing();
  }
}

void main() {
  test(
    're-pair waits for the revoked session to be removed from storage',
    () async {
      final store = _DelayedClearStore();
      final next = PairingSession(
        server: Uri.parse('http://127.0.0.1:18765'),
        deviceId: 'new-device',
        deviceSecret: 'placeholder-secret',
        installationId: 'new-installation',
      );
      final link = Uri(
        scheme: 'fallguard',
        host: 'pair',
        queryParameters: {
          'server': next.server.toString(),
          'code': 'new-fixture-code',
          'installation': next.installationId,
        },
      );
      var claims = 0;
      final app = AppController(
        store: store,
        ws: FakeWs(),
        notifications: FakeNotifications(),
        api: ApiClient(
          client: MockClient((request) async {
            switch (request.url.path) {
              case '/api/v1/pairing/claim':
                claims++;
                return http.Response(jsonEncode(next.toStorageJson()), 201);
              case '/api/v1/status':
                if (request.url.port != next.server.port) {
                  return http.Response('{}', 401);
                }
                return http.Response(
                  jsonEncode({
                    ...statusFixture(),
                    'installation_id': next.installationId,
                  }),
                  200,
                );
              default:
                return http.Response(
                  '{"schema_version":1,"events":[],"next_cursor":0}',
                  200,
                );
            }
          }),
        ),
      );
      addTearDown(() {
        if (!store.finish.isCompleted) store.finish.complete();
        app.dispose();
      });

      await app.initialize();
      await store.started.future.timeout(const Duration(seconds: 3));
      final attempt = app.pair(link.toString());
      await flush();
      final claimsBeforeClear = claims;
      store.finish.complete();
      await attempt;
      await flush();

      expect(claimsBeforeClear, 0);
      expect(claims, 1);
      expect(app.pairing?.installationId, next.installationId);
      expect((await store.loadPairing())?.installationId, next.installationId);
    },
  );
}
