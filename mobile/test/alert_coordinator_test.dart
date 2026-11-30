import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/fixtures.dart';
import 'package:mobile/models.dart';
import 'package:mobile/services/alert_coordinator.dart';

class StopSpy implements AlarmControl {
  int stops = 0;
  @override
  void stop() {
    stops++;
  }
}

void main() {
  test('WS repeated three times + FCM same ID creates only one alert', () {
    final alerts = AlertCoordinator()..reset('installation-demo');
    final event = FallEvent.fromJson(eventFixture());
    expect(alerts.handleEvent(event, 'WS', foreground: true), true);
    alerts.closeDetail();
    for (var i = 0; i < 3; i++) {
      expect(alerts.handleEvent(event, 'WS/FCM', foreground: true), false);
    }
    expect(alerts.entries.length, 1);
    expect(alerts.detailOpen, false);
    alerts.handleEvent(event, 'FCM tap', foreground: true, opened: true);
    expect(alerts.detailOpen, true);
    alerts.dispose();
  });
  test(
    'wrong installation ignored; REST replay stays in history without popup',
    () {
      final alerts = AlertCoordinator()..reset('installation-demo');
      final event = eventFixture();
      expect(
        alerts.handleEvent(
          FallEvent.fromJson({...event, 'installation_id': 'other'}),
          'WS',
          foreground: true,
        ),
        false,
      );
      alerts.handleEvent(
        FallEvent.fromJson(event),
        'REST',
        foreground: true,
        replay: true,
      );
      expect(alerts.entries.length, 1);
      expect(alerts.detailOpen, false);
      alerts.dispose();
    },
  );
  test(
    'ack stops sound and marks seen BEFORE network; pending can retry',
    () async {
      final alarm = StopSpy();
      final alerts = AlertCoordinator(alarm: alarm)..reset('installation-demo');
      final event = FallEvent.fromJson(eventFixture());
      alerts.handleEvent(event, 'WS', foreground: true);
      final network = Completer<void>();
      final operation = alerts.acknowledge(event.eventId, () => network.future);
      expect(alerts.selected!.seen, true);
      expect(alerts.selected!.silenced, true);
      expect(alerts.selected!.ackState, AckState.sending);
      expect(alarm.stops, 2);
      final fails = expectLater(operation, throwsStateError);
      network.completeError(StateError('offline'));
      await fails;
      expect(alerts.selected!.ackState, AckState.pending);
      expect(alerts.selected!.acknowledged, false);
      await alerts.acknowledge(event.eventId, () async {});
      expect(alerts.selected!.ackState, AckState.confirmed);
      alerts.dispose();
    },
  );
  test(
    'REST enrichment keeps one event; resetting installation drops old events',
    () {
      final alerts = AlertCoordinator()..reset('installation-demo');
      final raw = eventFixture();
      final event = FallEvent.fromJson(raw);
      alerts.handleEvent(event, 'FCM', foreground: true);
      alerts.handleEvent(
        FallEvent.fromJson({
          ...raw,
          'model_id': 'pose-rules-v1',
          'reasons': ['rapid_descent'],
        }),
        'REST',
        foreground: true,
        replay: true,
      );
      expect(alerts.entries.length, 1);
      expect(alerts.selected!.event.reasons, ['rapid_descent']);
      alerts.reset('new-installation');
      expect(alerts.entries, isEmpty);
      expect(alerts.detailOpen, false);
      expect(alerts.handleEvent(event, 'WS', foreground: true), false);
      alerts.dispose();
    },
  );
}
