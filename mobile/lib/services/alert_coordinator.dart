import 'dart:collection';

import 'package:flutter/foundation.dart';

import '../models.dart';

/// Week 2 does not play audio. Week 3 injects the actual alarm player here.
abstract interface class AlarmControl {
  void stop();
}

class QuietAlarmControl implements AlarmControl {
  @override
  void stop() {}
}

enum AckState { none, sending, confirmed, pending, localOnly }

class AlertEntry {
  AlertEntry(this.event, this.source)
    : acknowledged = event.ackAt != null,
      ackState = event.ackAt == null ? AckState.none : AckState.confirmed;
  FallEvent event;
  String source;
  bool seen = false;
  bool silenced = false;
  bool acknowledged;
  AckState ackState;
}

class AlertCoordinator extends ChangeNotifier {
  AlertCoordinator({AlarmControl? alarm})
    : _alarm = alarm ?? QuietAlarmControl();
  final AlarmControl _alarm;
  final LinkedHashMap<String, AlertEntry> _entries = LinkedHashMap();
  String? _installation;
  String? _selected;
  bool detailOpen = false;
  bool _disposed = false;
  int _generation = 0;

  List<AlertEntry> get entries =>
      List.unmodifiable(_entries.values.toList().reversed);
  AlertEntry? get selected => _entries[_selected];

  void reset(String? installation) {
    _generation++;
    _alarm.stop();
    _entries.clear();
    _selected = null;
    detailOpen = false;
    _installation = installation;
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
    final existing = _entries[event.eventId];
    if (existing != null) {
      // REST/WS can enrich a reduced FCM message without creating another alert.
      if (event.modelId != null) existing.event = event;
      if (event.ackAt != null) {
        existing.acknowledged = true;
        existing.ackState = AckState.confirmed;
      }
      if (opened) {
        _selected = event.eventId;
        detailOpen = true;
        _notify();
      } else if (event.modelId != null || event.ackAt != null) {
        _notify();
      }
      return false;
    }
    if (!foreground && !opened && !replay) return false;
    _entries[event.eventId] = AlertEntry(event, source);
    while (_entries.length > 100) {
      final removable = _entries.keys.firstWhere(
        (key) => key != _selected,
        orElse: () => _entries.keys.first,
      );
      _entries.remove(removable);
    }
    if (opened || (foreground && !replay)) {
      _selected = event.eventId;
      detailOpen = true;
    }
    _notify();
    return true;
  }

  void open(String eventId) {
    if (!_entries.containsKey(eventId)) return;
    _selected = eventId;
    detailOpen = true;
    _notify();
  }

  void closeDetail() {
    detailOpen = false;
    _notify();
  }

  void silence(String eventId) {
    final entry = _entries[eventId];
    if (entry == null) return;
    _alarm.stop();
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
      if (_disposed || generation != _generation) return;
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
    _alarm.stop();
    super.dispose();
  }
}
