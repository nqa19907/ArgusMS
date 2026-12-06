import 'dart:collection';

import 'package:flutter/foundation.dart';

import '../models.dart';
import 'alarm_service.dart';

enum AckState { none, sending, confirmed, pending, localOnly }

class AlertEntry {
  AlertEntry(this.event, this.source)
    : acknowledged = event.ackAt != null,
      ackState = event.ackAt == null ? AckState.none : AckState.confirmed;
  FallEvent event;
  String source;
  bool seen = false;
  bool silenced = false;
  bool hidden = false;
  bool acknowledged;
  AckState ackState;
  bool _replayedInForeground = false;

  factory AlertEntry.fromStorage(JsonMap json) {
    final entry = AlertEntry(
      FallEvent.fromJson(jsonObject(json['event'])),
      requiredString(json, 'source'),
    );
    entry.seen = entry.acknowledged || json['seen'] == true;
    entry.silenced = json['silenced'] == true;
    entry.hidden = json['hidden'] == true;
    if (entry.acknowledged || json['ack'] == AckState.confirmed.name) {
      entry.acknowledged = true;
      entry.ackState = AckState.confirmed;
    } else if (entry.seen) {
      entry.ackState = AckState.pending;
    }
    return entry;
  }

  JsonMap toStorage() => {
    'event': event.toJson(),
    'source': source,
    'seen': seen,
    'silenced': silenced,
    'hidden': hidden,
    'ack': ackState.name,
  };
}

class AlertCoordinator extends ChangeNotifier {
  AlertCoordinator({AlarmControl? alarm})
    : _alarm = alarm ?? QuietAlarmControl();
  final AlarmControl _alarm;
  final LinkedHashMap<String, AlertEntry> _entries = LinkedHashMap();
  String? _installation;
  String? _selected;
  String? _playingEventId;
  bool _soundEnabled = true;
  bool detailOpen = false;
  bool _disposed = false;
  int _generation = 0;
  DateTime _foregroundSince = DateTime.now();

  List<AlertEntry> get entries =>
      List.unmodifiable(storedEntries.where((entry) => !entry.hidden));
  // Keep hidden entries for deduplication and pending acknowledgements.
  List<AlertEntry> get storedEntries =>
      List.unmodifiable(_entries.values.toList().reversed);
  AlertEntry? get selected => entryFor(_selected);
  AlertEntry? entryFor(String? eventId) => _entries[eventId];
  bool get soundEnabled => _soundEnabled;

  void reset(
    String? installation, {
    Iterable<AlertEntry> restored = const [],
    bool soundEnabled = true,
  }) {
    _generation++;
    stopAlarm();
    _entries.clear();
    _selected = null;
    detailOpen = false;
    _installation = installation;
    _soundEnabled = soundEnabled;
    resumeForeground();
    for (final entry in restored) {
      if (entry.event.installationId == installation) _remember(entry);
    }
    _notify();
  }

  bool handleEvent(
    FallEvent event,
    String source, {
    required bool foreground,
    bool opened = false,
    bool replay = false,
  }) {
    if (_disposed ||
        _installation == null ||
        event.installationId != _installation) {
      return false;
    }
    final live = foreground && !opened && !replay;
    final existing = _entries[event.eventId];
    if (existing != null) {
      final hasDetails = event.cursor != null || event.modelId != null;
      if (hasDetails &&
          (existing.event.cursor == null || event.cursor != null)) {
        existing.event = event;
      }
      if (event.ackAt != null) {
        if (_playingEventId == event.eventId) stopAlarm();
        existing.seen = true;
        existing.acknowledged = true;
        existing.ackState = AckState.confirmed;
      }
      final promote =
          live &&
          !existing.hidden &&
          existing._replayedInForeground &&
          !existing.event.confirmedAt.isBefore(_foregroundSince) &&
          !existing.seen &&
          !existing.silenced &&
          !existing.acknowledged;
      if (live || opened) existing._replayedInForeground = false;
      if (opened) {
        open(event.eventId);
      } else if (promote) {
        existing.source = source;
        _present(existing, play: true);
        _notify();
      } else if (hasDetails || event.ackAt != null) {
        _notify();
      }
      return false;
    }
    if (!foreground && !opened && !replay) return false;
    final entry = AlertEntry(event, source)
      .._replayedInForeground = foreground && replay && !opened;
    if (opened || live) _present(entry, play: live);
    _remember(entry);
    _notify();
    return true;
  }

  void _present(AlertEntry entry, {required bool play}) {
    stopAlarm();
    _selected = entry.event.eventId;
    detailOpen = true;
    if (play && _soundEnabled && !entry.acknowledged) {
      _playingEventId = entry.event.eventId;
      _alarm.playForEvent(entry.event.eventId);
    }
  }

  void resumeForeground() {
    _foregroundSince = DateTime.now();
  }

  void _remember(AlertEntry entry) {
    _entries[entry.event.eventId] = entry;
    while (_entries.length > 100) {
      final removable = _entries.keys.firstWhere((key) => key != _selected);
      _entries.remove(removable);
    }
  }

  void open(String eventId) {
    final entry = _entries[eventId];
    if (entry == null) return;
    entry._replayedInForeground = false;
    if (_playingEventId != eventId) stopAlarm();
    _selected = eventId;
    detailOpen = true;
    _notify();
  }

  void closeDetail() {
    stopAlarm();
    detailOpen = false;
    _notify();
  }

  void deleteFromHistory(String eventId) {
    final entry = _entries[eventId];
    if (entry == null || entry.hidden) return;
    entry.hidden = true;
    entry._replayedInForeground = false;
    if (_selected == eventId) {
      stopAlarm();
      _selected = null;
      detailOpen = false;
    }
    _notify();
  }

  void clearHistory() {
    for (final entry in _entries.values) {
      entry.hidden = true;
      entry._replayedInForeground = false;
    }
    stopAlarm();
    _selected = null;
    detailOpen = false;
    _notify();
  }

  void setSoundEnabled(bool enabled) {
    if (_soundEnabled == enabled) return;
    _soundEnabled = enabled;
    if (!enabled) stopAlarm();
    _notify();
  }

  void stopAlarm() {
    if (_playingEventId == null) return;
    _playingEventId = null;
    _alarm.stop();
  }

  void silence(String eventId) {
    final entry = _entries[eventId];
    if (entry == null) return;
    if (_playingEventId == eventId) stopAlarm();
    entry.silenced = true;
    _notify();
  }

  Future<void> acknowledge(
    String eventId,
    Future<void> Function()? send,
  ) async {
    final entry = _entries[eventId];
    if (entry == null || entry.ackState == AckState.sending) return;
    silence(eventId);
    entry.seen = true;
    if (entry.acknowledged) {
      _notify();
      return;
    }
    if (send == null) {
      entry.ackState = AckState.localOnly;
      _notify();
      return;
    }
    final generation = _generation;
    entry.ackState = AckState.sending;
    _notify();
    try {
      await send();
      if (_disposed || generation != _generation) return;
      entry.acknowledged = true;
      entry.ackState = AckState.confirmed;
    } catch (_) {
      if (_disposed || generation != _generation || entry.acknowledged) return;
      entry.ackState = AckState.pending;
      _notify();
      rethrow;
    }
    _notify();
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _generation++;
    _alarm.dispose();
    super.dispose();
  }
}
