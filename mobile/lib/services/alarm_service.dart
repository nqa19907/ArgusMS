import 'dart:async';

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';

abstract interface class AlarmControl {
  void playForEvent(String eventId);
  void stop();
  void dispose();
}

class QuietAlarmControl implements AlarmControl {
  @override
  void playForEvent(String eventId) {}
  @override
  void stop() {}
  @override
  void dispose() {}
}

class AlarmService implements AlarmControl {
  AlarmService({AudioPlayer Function()? createPlayer})
    : _createPlayer = createPlayer ?? AudioPlayer.new;

  static const maxDuration = Duration(seconds: 100);
  static const _asset = 'audio/fall_alarm.wav';
  final AudioPlayer Function() _createPlayer;
  AudioPlayer? _player;
  Future<void> _preparing = Future.value();
  Timer? _timeout;
  String? _eventId;
  int _generation = 0;
  bool _prepared = false;
  bool _disposed = false;

  @override
  void playForEvent(String eventId) {
    if (_disposed || _eventId == eventId) return;
    stop();
    _eventId = eventId;
    final generation = _generation;
    _timeout = Timer(maxDuration, stop);
    _preparing = _preparing.then(
      (_) => _run(() async {
        if (generation != _generation) return;
        final player = _player ??= _createPlayer();
        if (!_prepared) {
          await player.setAudioContext(
            AudioContext(
              android: const AudioContextAndroid(
                contentType: AndroidContentType.sonification,
                usageType: AndroidUsageType.notification,
                audioFocus: AndroidAudioFocus.gainTransientMayDuck,
              ),
            ),
          );
          await player.setReleaseMode(ReleaseMode.loop);
          await player.setSourceAsset(_asset);
          _prepared = true;
        }
        if (generation == _generation) await player.resume();
      }),
    );
  }

  @override
  void stop() {
    if (_eventId == null) return;
    _generation++;
    _eventId = null;
    _timeout?.cancel();
    final player = _player;
    if (player != null) unawaited(_run(player.stop));
  }

  @override
  void dispose() {
    if (_disposed) return;
    _disposed = true;
    stop();
    unawaited(
      _preparing.then((_) async {
        final player = _player;
        if (player != null) await _run(player.dispose);
      }),
    );
  }

  Future<void> _run(Future<void> Function() operation) async {
    try {
      await operation();
    } catch (error) {
      debugPrint('ArgusMS alarm audio: $error');
    }
  }
}
