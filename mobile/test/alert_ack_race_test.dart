import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/fixtures.dart';
import 'package:mobile/models.dart';
import 'package:mobile/services/alert_coordinator.dart';

void main() {
  test('a timed-out request cannot undo an ack confirmed by history', () async {
    final raw = eventFixture();
    final event = FallEvent.fromJson(raw);
    final alerts = AlertCoordinator()..reset(event.installationId);
    addTearDown(alerts.dispose);
    alerts.handleEvent(event, 'WS', foreground: true);

    final response = Completer<void>();
    final pending = alerts.acknowledge(event.eventId, () => response.future);
    expect(alerts.selected?.ackState, AckState.sending);
    alerts.handleEvent(
      FallEvent.fromJson({...raw, 'ack_at': raw['confirmed_at']}),
      'REST',
      foreground: true,
      replay: true,
    );

    final completed = expectLater(pending, completes);
    response.completeError(TimeoutException('response arrived too late'));
    await completed;
    expect(alerts.selected?.ackState, AckState.confirmed);
    expect(alerts.selected?.acknowledged, isTrue);
  });
}
