import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/fixtures.dart';
import 'package:mobile/models.dart';
import 'package:mobile/services/alert_coordinator.dart';

import 'support/fakes.dart';

void main() {
  test(
    'deleted history stays hidden after replay and restore; new alerts work',
    () {
      final alarm = FakeAlarm();
      final alerts = AlertCoordinator(alarm: alarm)..reset('installation-demo');
      final event = FallEvent.fromJson(eventFixture());
      alerts.handleEvent(event, 'REST', foreground: true, replay: true);
      alerts.deleteFromHistory(event.eventId);
      alerts.handleEvent(event, 'WS', foreground: true);
      expect(alerts.entries, isEmpty);
      expect(alerts.detailOpen, false);
      expect(alarm.played, isEmpty);

      final saved = alerts.storedEntries.reversed
          .map((entry) => AlertEntry.fromStorage(entry.toStorage()))
          .toList();
      alerts.reset('installation-demo', restored: saved);
      alerts.handleEvent(event, 'REST', foreground: true, replay: true);
      expect(alerts.entries, isEmpty);
      final next = FallEvent.fromJson({
        ...eventFixture(),
        'event_id': 'evt-new',
      });
      alerts.handleEvent(next, 'WS', foreground: true);
      expect(alerts.entries.single.event.eventId, next.eventId);
      expect(alarm.played, [next.eventId]);
      alerts.dispose();
    },
  );

  test(
    'clearing history stops sound and preserves an acknowledgement in flight',
    () async {
      final alarm = FakeAlarm();
      final alerts = AlertCoordinator(alarm: alarm)..reset('installation-demo');
      final first = FallEvent.fromJson(eventFixture());
      alerts.handleEvent(first, 'WS', foreground: true);
      final network = Completer<void>();
      final ack = alerts.acknowledge(first.eventId, () => network.future);
      final next = FallEvent.fromJson({
        ...eventFixture(),
        'event_id': 'evt-next',
      });
      alerts.handleEvent(next, 'WS', foreground: true);
      alerts.clearHistory();
      expect(alerts.entries, isEmpty);
      expect(alerts.selected, isNull);
      expect(alerts.detailOpen, false);
      expect(alarm.stops, 2);
      network.complete();
      await ack;
      expect(alerts.entryFor(first.eventId)!.ackState, AckState.confirmed);
      expect(alerts.storedEntries.every((entry) => entry.hidden), true);
      alerts.dispose();
    },
  );

  test('WS repeated three times + FCM same ID creates only one alert', () {
    final alarm = FakeAlarm();
    final alerts = AlertCoordinator(alarm: alarm)..reset('installation-demo');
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
    expect(alarm.played, [event.eventId]);
    final next = FallEvent.fromJson({
      ...eventFixture(),
      'event_id': 'evt-next',
    });
    alerts.handleEvent(next, 'FCM', foreground: true);
    alerts.handleEvent(next, 'WS', foreground: true);
    expect(alarm.played, [event.eventId, next.eventId]);
    alerts.dispose();
  });
  test(
    'wrong installation ignored; REST replay stays in history without popup',
    () {
      final alarm = FakeAlarm();
      final alerts = AlertCoordinator(alarm: alarm)..reset('installation-demo');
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
      expect(alarm.played, isEmpty);
      alerts.dispose();
    },
  );
  test(
    'ack stops sound and marks seen BEFORE network; pending can retry',
    () async {
      final alarm = FakeAlarm();
      final alerts = AlertCoordinator(alarm: alarm)..reset('installation-demo');
      final event = FallEvent.fromJson(eventFixture());
      alerts.handleEvent(event, 'WS', foreground: true);
      final network = Completer<void>();
      final operation = alerts.acknowledge(event.eventId, () => network.future);
      expect(alerts.selected!.seen, true);
      expect(alerts.selected!.silenced, true);
      expect(alerts.selected!.ackState, AckState.sending);
      expect(alarm.stops, 1);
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
  test('mute stops the player and suppresses the next alarm', () {
    final alarm = FakeAlarm();
    final alerts = AlertCoordinator(alarm: alarm)..reset('installation-demo');
    alerts.handleEvent(
      FallEvent.fromJson(eventFixture()),
      'WS',
      foreground: true,
    );
    alerts.setSoundEnabled(false);
    expect(alarm.stops, 1);
    final next = FallEvent.fromJson({
      ...eventFixture(),
      'event_id': 'evt-muted',
    });
    alerts.handleEvent(next, 'FCM', foreground: true);
    expect(alerts.selected?.event.eventId, next.eventId);
    expect(alarm.played, hasLength(1));
    alerts.dispose();
  });
  test('a fresh event arriving via REST first can still alert once via a live source', () {
    final alarm = FakeAlarm();
    final alerts = AlertCoordinator(alarm: alarm)..reset('installation-demo');
    final event = FallEvent.fromJson(eventFixture());
    alerts.handleEvent(event, 'REST', foreground: true, replay: true);
    expect(alarm.played, isEmpty);
    alerts.handleEvent(event, 'FCM', foreground: true);
    alerts.handleEvent(event, 'WS', foreground: true);
    expect(alarm.played, [event.eventId]);
    expect(alerts.selected?.source, 'FCM');
    alerts.dispose();
  });
}
