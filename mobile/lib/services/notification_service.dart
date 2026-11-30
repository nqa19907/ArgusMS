import 'dart:async';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/services.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';

import '../firebase_options.dart';

class PushMessage {
  const PushMessage(this.message, {this.opened = false});
  final RemoteMessage message;
  final bool opened;
}

class NotificationService {
  static const _settings = MethodChannel('argusms/notifications');
  final _messages = StreamController<PushMessage>.broadcast();
  final _tokens = StreamController<String>.broadcast();
  final _notices = StreamController<String>.broadcast();
  Stream<PushMessage> get messages => _messages.stream;
  Stream<String> get tokens => _tokens.stream;
  Stream<String> get notices => _notices.stream;
  final List<StreamSubscription<dynamic>> _subscriptions = [];
  final _plugin = FlutterLocalNotificationsPlugin();
  FirebaseMessaging? _messaging;
  bool ready = false;
  bool allowed = false;
  String state = 'Chưa khởi tạo';
  String? _token;
  Future<void>? _initialization;
  bool _disposed = false;

  void _notice(String message) {
    state = message;
    if (!_disposed) _notices.add(message);
  }

  Future<void> initialize() => _initialization ??= _initialize();

  Future<void> _initialize() async {
    try {
      await Firebase.initializeApp(
        options: DefaultFirebaseOptions.currentPlatform,
      ).timeout(const Duration(seconds: 12));
      if (_disposed) return;
      await createChannels();
      if (_disposed) return;
      final messaging = FirebaseMessaging.instance;
      _messaging = messaging;
      _subscriptions.add(
        FirebaseMessaging.onMessage.listen((message) {
          if (!_disposed) _messages.add(PushMessage(message));
        }),
      );
      _subscriptions.add(
        FirebaseMessaging.onMessageOpenedApp.listen((message) {
          if (!_disposed) _messages.add(PushMessage(message, opened: true));
        }),
      );
      // Match the registration token accepted by the backend FCM sender.
      _subscriptions.add(
        // ignore: deprecated_member_use
        messaging.onTokenRefresh.listen(
          (token) {
            _token = token;
            if (!_disposed) _tokens.add(token);
          },
          onError: (Object error) {
            _notice('Không làm mới được endpoint FCM. Bấm đăng ký lại.');
          },
        ),
      );
      ready = true;
      await refreshPermission();
      final initial = await messaging.getInitialMessage().timeout(
        const Duration(seconds: 5),
      );
      if (initial != null && !_disposed) {
        _messages.add(PushMessage(initial, opened: true));
      }
    } catch (_) {
      _notice('Firebase/Google Play chưa sẵn sàng. HTTP và WS vẫn dùng được.');
    }
  }

  Future<void> createChannels() async {
    final android = _plugin
        .resolvePlatformSpecificImplementation<
          AndroidFlutterLocalNotificationsPlugin
        >();
    for (final channel in const [
      AndroidNotificationChannel(
        'fall_test_v0',
        'Thông báo thử',
        description: 'Smoke test tuần 1',
        importance: Importance.high,
      ),
      // Android retains channel sound settings after app upgrades.
      AndroidNotificationChannel(
        'fall_alerts_v1',
        'Cảnh báo (tương thích phiên bản cũ)',
        importance: Importance.high,
      ),
      AndroidNotificationChannel(
        'fall_alerts_v2',
        'Cảnh báo có âm thanh',
        importance: Importance.high,
        sound: RawResourceAndroidNotificationSound('fall_alarm'),
      ),
      AndroidNotificationChannel(
        'fall_silent_v1',
        'Cảnh báo im lặng',
        importance: Importance.high,
        playSound: false,
        enableVibration: false,
      ),
    ]) {
      await android?.createNotificationChannel(channel);
    }
  }

  Future<void> refreshPermission() async {
    final messaging = _messaging;
    if (messaging == null || _disposed) return;
    _updatePermission(
      await messaging.getNotificationSettings().timeout(
        const Duration(seconds: 5),
      ),
    );
  }

  void _updatePermission(NotificationSettings settings) {
    allowed =
        settings.authorizationStatus == AuthorizationStatus.authorized ||
        settings.authorizationStatus == AuthorizationStatus.provisional;
    _notice(
      allowed
          ? 'Android đã cho phép thông báo.'
          : 'Quyền thông báo Android đang tắt.',
    );
  }

  Future<String?> requestEndpoint({bool prompt = true}) async {
    final messaging = _messaging;
    if (!ready || messaging == null) {
      throw StateError(
        'Firebase chưa sẵn sàng. Kiểm tra cấu hình, mạng và Google Play.',
      );
    }
    if (prompt) {
      _updatePermission(
        await messaging.requestPermission(
          alert: true,
          badge: true,
          sound: true,
        ),
      );
    } else {
      await refreshPermission();
    }
    if (!allowed || _disposed) return null;
    if (!prompt && _token != null) return _token;

    final previousToken = _token;
    // ignore: deprecated_member_use
    final token = await messaging.getToken().timeout(
      const Duration(seconds: 15),
    );
    // A refresh broadcast may have supplied a newer token during getToken().
    if (_token != previousToken) return _token;
    if (token == null || token.isEmpty) throw StateError('FCM chưa cấp token.');
    _token = token;
    return token;
  }

  Future<void> openSettings() => _settings.invokeMethod<void>('openSettings');

  String? get cachedEndpoint => _token;

  Future<void> dispose() async {
    _disposed = true;
    for (final subscription in _subscriptions) {
      await subscription.cancel();
    }
    await _messages.close();
    await _tokens.close();
    await _notices.close();
  }
}
