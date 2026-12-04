import 'dart:async';

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/services/alarm_service.dart';

class _Player implements AudioPlayer {
  Future<void>? preparation;
  bool playing = false;
  bool disposed = false;
  int resumes = 0;
  AudioContext? context;
  ReleaseMode? configuredReleaseMode;
  String? asset;

  @override
  Future<void> setAudioContext(AudioContext ctx) async {
    context = ctx;
  }

  @override
  Future<void> setReleaseMode(ReleaseMode releaseMode) async {
    configuredReleaseMode = releaseMode;
  }

  @override
  Future<void> setSourceAsset(String path, {String? mimeType}) async {
    asset = path;
    await preparation;
  }

  @override
  Future<void> resume() async {
    resumes++;
    playing = true;
  }

  @override
  Future<void> stop() async {
    playing = false;
  }

  @override
  Future<void> dispose() async {
    disposed = true;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  testWidgets('foreground alarm stops at 100 seconds and disposes the player', (
    tester,
  ) async {
    final player = _Player();
    final service = AlarmService(createPlayer: () => player);
    service.playForEvent('evt-1');
    await tester.pump();
    expect(player.playing, true);
    expect(player.context?.android.usageType, AndroidUsageType.notification);
      expect(player.configuredReleaseMode, ReleaseMode.loop);
    expect(player.asset, 'audio/fall_alarm.wav');
    await tester.pump(const Duration(seconds: 99));
    service.playForEvent('evt-1');
    expect(player.playing, true);
    await tester.pump(const Duration(seconds: 1));
    expect(player.playing, false);
    expect(player.resumes, 1);
    service.dispose();
    await tester.pump();
    expect(player.disposed, true);
  });

  testWidgets('a stop during asset preparation prevents delayed playback', (
    tester,
  ) async {
    final prepared = Completer<void>();
    final player = _Player()..preparation = prepared.future;
    final service = AlarmService(createPlayer: () => player);
    service.playForEvent('evt-1');
    await tester.pump();
    expect(player.asset, 'audio/fall_alarm.wav');
    service.stop();
    prepared.complete();
    await tester.pump();
    expect(player.resumes, 0);
    service.dispose();
    await tester.pump();
  });
}
