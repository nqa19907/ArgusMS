import 'dart:async';

import 'package:flutter/foundation.dart';

import 'config.dart';
import 'fixtures.dart';
import 'models.dart';
import 'services/alarm_service.dart';
import 'services/api_client.dart';
import 'services/alert_coordinator.dart';
import 'services/device_store.dart';
import 'services/notification_service.dart';
import 'services/ws_client.dart';

class AppController extends ChangeNotifier {
  AppController({
    ApiClient? api,
    DeviceStore? store,
    WsClient? ws,
    NotificationService? notifications,
    AlertCoordinator? alerts,
  }) : api = api ?? ApiClient(),
       store = store ?? DeviceStore(),
       ws = ws ?? WsClient(),
       notifications = notifications ?? NotificationService(),
       alerts = alerts ?? AlertCoordinator(alarm: AlarmService()) {
    this.alerts.addListener(_changed);
  }

  final ApiClient api;
  final DeviceStore store;
  final WsClient ws;
  final NotificationService notifications;
  final List<StreamSubscription<dynamic>> _subscriptions = [];
  final AlertCoordinator alerts;
  PairingSession? pairing;
  SystemStatus? status;
  FallEvent? get lastEvent => alerts.selected?.event;
  String get eventSource => alerts.selected?.source ?? '';
  bool get showAlert => alerts.detailOpen && alerts.selected != null;
  bool get foreground => _foreground;
  bool cameraBusy = false;
  bool cameraPending = false;
  String? cameraError;
  String? cameraNotice;
  int cameraRevision = 0;
  int _eventCursor = 0;
  bool _syncingEvents = false;
  bool _syncAgain = false;
  bool _refreshAgain = false;
  Future<void>? _initialization;
  Future<void> _alertStateWrite = Future.value();
  final Set<String> _pushLookups = {};
  String? _pendingPushOpen;
  String? error;
  String? notice;
  String? pushError;
  String? pushEventNotice;
  String? alertStorageError;
  int foregroundPushCount = 0;
  int openedPushCount = 0;
  String wsState = 'Chưa kết nối';
  bool loading = true;
  bool busy = false;
  bool isDemo = false;
  bool backendOnline = false;
  bool statusCheckFailed = false;
  (String, bool)? _registeredPush;
  bool _foreground = true;
  bool _disposed = false;
  bool _refreshing = false;
  bool _registering = false;
  bool _registerAgain = false;
  bool _promptPush = false;
  bool _promptAfterPairing = false;
  Future<void>? _clearingPairing;
  int _generation = 0;
  int _foregroundGeneration = 0;
  Timer? _poll;
  DateTime? statusReceivedAt;
  bool get hasSession => pairing != null || isDemo;
  bool get registeringPush => _registering;
  bool get soundEnabled => alerts.soundEnabled;
  bool get pushSynced =>
      notifications.allowed &&
      _registeredPush == (notifications.cachedEndpoint, soundEnabled);

  void _changed() {
    if (!_disposed) notifyListeners();
  }

  Future<void> initialize() => _initialization ??= _initialize();

  Future<void> _initialize() async {
    _subscriptions.add(ws.messages.listen(_onWs));
    _subscriptions.add(
      ws.states.listen((state) {
        wsState = state;
        if (state == 'Đã kết nối') unawaited(syncEvents());
        if (state == 'Khóa bị từ chối') unawaited(refresh());
        _changed();
      }),
    );
    _subscriptions.add(notifications.notices.listen((_) => _changed()));
    _subscriptions.add(
      notifications.tokens.listen(
        (_) => unawaited(registerPush(prompt: false)),
      ),
    );
    _subscriptions.add(notifications.messages.listen(_onPush));
    try {
      pairing = await store.loadPairing();
    } catch (_) {
      error = 'Không đọc được thông tin ghép. Có thể xóa dữ liệu ghép cũ rồi thử lại.';
    }
    if (_disposed) return;
    await _restoreAlerts();
    if (_disposed) return;
    loading = false;
    _changed();
    if (pairing != null) _startConnection();
    // Firebase failures never block the UI, pairing, status or WS.
    unawaited(
      notifications.initialize().then((_) {
        _changed();
        if (_promptAfterPairing || notifications.allowed) {
          unawaited(registerPush(prompt: _promptAfterPairing));
          _promptAfterPairing = false;
        }
      }),
    );
  }

  Future<void> _restoreAlerts() async {
    final session = pairing;
    if (session == null) return;
    try {
      final snapshot = await store.loadAlertState(session);
      if (_disposed) return;
      if (snapshot != null) {
        final cursor = snapshot['cursor'];
        final enabled = snapshot['sound_enabled'];
        final entries = snapshot['entries'];
        if (cursor is! int ||
            cursor < 0 ||
            enabled is! bool ||
            entries is! List) {
          throw const FormatException('Dữ liệu cảnh báo đã lưu sai định dạng.');
        }
        final restored = entries
            .map((entry) => AlertEntry.fromStorage(jsonObject(entry)))
            .toList();
        _eventCursor = cursor;
        alerts.reset(
          session.installationId,
          restored: restored,
          soundEnabled: enabled,
        );
        return;
      }
    } catch (_) {
      alertStorageError =
          'Chưa đọc được lịch sử cảnh báo đã lưu trên thiết bị.';
    }
    if (!_disposed) alerts.reset(session.installationId);
  }

  void _saveAlerts() {
    final session = pairing;
    if (session == null || _disposed) return;
    final generation = _generation;
    final snapshot = <String, dynamic>{
      'cursor': _eventCursor,
      'sound_enabled': soundEnabled,
      'entries': [
        for (final entry in alerts.storedEntries.reversed) entry.toStorage(),
      ],
    };
    _alertStateWrite = _alertStateWrite.then((_) async {
      String? failure;
      try {
        await store.saveAlertState(session, snapshot);
      } catch (_) {
        failure = 'Chưa lưu được cài đặt và lịch sử cảnh báo trên thiết bị.';
      }
      if (generation == _generation &&
          !_disposed &&
          failure != alertStorageError) {
        alertStorageError = failure;
        _changed();
      }
    });
  }

  String _friendly(Object exception) => switch (exception) {
    ApiException e => e.message,
    FormatException e => e.message,
    StateError e => e.message,
    TimeoutException _ =>
      'FCM phản hồi quá chậm. Kiểm tra Internet và Google Play.',
    _ => 'Thao tác thất bại. Kiểm tra kết nối/cấu hình rồi thử lại.',
  };

  Future<void> _handleError(Object exception) async {
    if (exception is ApiException && exception.unauthorized) {
      await _clearLocal();
    }
    error = _friendly(exception);
    _changed();
  }

  Future<void> checkHealth(String linkText) async {
    if (busy) return;
    busy = true;
    error = null;
    notice = null;
    _changed();
    try {
      await api.health(PairingLink.parse(linkText).server);
      notice =
          'API đang sống. Health chưa xác nhận camera, AI hoặc push sẵn sàng.';
    } catch (e) {
      error = _friendly(e);
    } finally {
      busy = false;
      _changed();
    }
  }

  Future<void> pair(String linkText) async {
    if (busy) return;
    busy = true;
    error = null;
    notice = null;
    _changed();
    try {
      await _clearingPairing;
      final session = await api.pair(PairingLink.parse(linkText));
      try {
        await store.savePairing(session);
      } catch (_) {
        throw StateError(
          'Claim thành công nhưng không lưu được khóa. Kiểm tra secure storage và tạo link mới.',
        );
      }
      pairing = session;
      isDemo = false;
      _generation++;
      alerts.reset(session.installationId);
      notice = 'Đã ghép thiết bị. Đang lấy trạng thái backend.';
      _startConnection();
      if (notifications.ready) {
        unawaited(registerPush());
      } else {
        _promptAfterPairing = true;
      }
    } catch (e) {
      error = _friendly(e);
    } finally {
      busy = false;
      _changed();
    }
  }

  void _startConnection() {
    final session = pairing;
    if (session == null || !_foreground || _disposed) return;
    ws.connect(session);
    _poll?.cancel();
    _poll = Timer.periodic(
      AppConfig.statusInterval,
      (_) => unawaited(refresh()),
    );
    unawaited(refresh());
    unawaited(syncEvents());
  }

  Future<void> refresh() async {
    final session = pairing;
    if (session == null || !_foreground || _disposed || cameraBusy) return;
    if (_refreshing) {
      _refreshAgain = true;
      return;
    }
    final generation = _generation;
    final revision = cameraRevision;
    _refreshing = true;
    try {
      final current = await api.getStatus(session);
      if (generation != _generation ||
          revision != cameraRevision ||
          _disposed) {
        return;
      }
      status = current;
      if (cameraPending &&
          ['CONNECTED', 'ERROR', 'STOPPED'].contains(current.cameraState)) {
        cameraPending = false;
        cameraNotice = current.cameraState == 'CONNECTED'
            ? 'Camera đã kết nối.'
            : 'Camera chưa kết nối được. Kiểm tra địa chỉ camera rồi thử lại.';
      }
      backendOnline = true;
      statusCheckFailed = false;
      statusReceivedAt = DateTime.now();
      error = null;
      final pending = _pendingPushOpen;
      if (pending != null) unawaited(_loadPushDetails(pending));
    } catch (e) {
      if (generation != _generation || _disposed) return;
      backendOnline = false;
      statusCheckFailed = true;
      if (e is ApiException && e.unauthorized) await _handleError(e);
    } finally {
      _refreshing = false;
      _changed();
      if (_refreshAgain && !_disposed && _foreground) {
        _refreshAgain = false;
        unawaited(refresh());
      }
    }
  }

  void _onWs(JsonMap message) {
    if (!_foreground || pairing == null) return;
    try {
      switch (message['type']) {
        case 'fall.confirmed':
          _receive(FallEvent.fromJson(message), 'WebSocket');
        case 'camera.status':
        case 'ai.status':
          unawaited(refresh());
        default:
          break;
      }
    } on FormatException {
      error = 'Bỏ qua sự kiện WS sai schema; cần đối chiếu contract SV2.';
      _changed();
    }
  }

  void _receive(FallEvent event, String source, {bool opened = false}) {
    alerts.handleEvent(event, source, foreground: _foreground, opened: opened);
    if (event.installationId == pairing?.installationId) _saveAlerts();
  }

  void _onPush(PushMessage push) {
    final session = pairing;
    if (_disposed || session == null || (!push.opened && !_foreground)) return;
    try {
      final incoming = FallPush.fromData(push.message.data);
      if (incoming.installationId != session.installationId) return;
      final cached = alerts.entryFor(incoming.eventId)?.event;
      final event = cached ?? incoming.event;
      if (push.opened) {
        openedPushCount++;
        _pendingPushOpen = event == null ? incoming.eventId : null;
        pushEventNotice = event == null ? 'Đang tải sự kiện từ backend…' : null;
        if (event == null) {
          alerts.closeDetail();
        } else {
          _receive(event, 'Chạm thông báo FCM', opened: true);
        }
      } else {
        foregroundPushCount++;
        if (incoming.event case final summary?) {
          _receive(summary, 'FCM foreground');
        }
      }
      if (cached?.cursor == null) {
        unawaited(
          _loadPushDetails(
            incoming.eventId,
            live: !push.opened && event == null,
          ),
        );
      }
      _changed();
    } on FormatException {
      pushEventNotice = 'Bỏ qua push sai định dạng.';
      _changed();
    }
  }

  Future<void> _loadPushDetails(String eventId, {bool live = false}) async {
    final session = pairing;
    if (session == null || _disposed || !_pushLookups.add(eventId)) return;
    final generation = _generation;
    final foregroundGeneration = _foregroundGeneration;
    try {
      final event = await api.findEvent(session, eventId);
      if (generation != _generation || _disposed) return;
      final opened = _pendingPushOpen == eventId;
      if (opened) {
        _pendingPushOpen = null;
        pushEventNotice = event == null
            ? 'Sự kiện đã hết hạn hoặc chưa có trong lịch sử backend.'
            : null;
      }
      if (event != null) {
        if (opened ||
            (live &&
                _foreground &&
                foregroundGeneration == _foregroundGeneration)) {
          _receive(
            event,
            opened ? 'Chạm thông báo FCM' : 'FCM foreground',
            opened: opened,
          );
        } else {
          alerts.handleEvent(
            event,
            'Chi tiết sự kiện',
            foreground: false,
            replay: true,
          );
          _saveAlerts();
        }
      }
      _changed();
    } catch (e) {
      if (generation != _generation || _disposed) return;
      if (e is ApiException && e.unauthorized) {
        await _handleError(e);
      } else if (_pendingPushOpen == eventId) {
        pushEventNotice =
            'Chưa tải được sự kiện. App sẽ thử lại khi kết nối được backend.';
        _changed();
      }
    } finally {
      if (generation == _generation) _pushLookups.remove(eventId);
    }
  }

  Future<void> configureCamera(String url, String label) async {
    if (cameraBusy || _disposed) return;
    // Validate before changing state; never keep/log the private URL.
    try {
      validateRtspUrl(url);
    } on FormatException catch (e) {
      cameraError = e.message;
      _changed();
      return;
    }
    if (isDemo) {
      cameraRevision++;
      cameraError = null;
      cameraPending = true;
      status = SystemStatus.fromJson(
        statusFixture(camera: 'CONNECTING', ai: 'WARMUP'),
      );
      cameraNotice = 'Demo: đã nhận cấu hình mẫu, chưa kết nối camera thật.';
      _changed();
      return;
    }
    final session = pairing;
    if (session == null) return;
    final generation = _generation;
    cameraBusy = true;
    cameraPending = true;
    cameraRevision++;
    cameraError = null;
    cameraNotice = null;
    _changed();
    try {
      await api.configureCamera(session, url, label);
      if (generation != _generation || _disposed) return;
      cameraNotice = 'Đang chờ camera kết nối…';
    } catch (e) {
      if (generation != _generation || _disposed) return;
      cameraPending = false;
      cameraError = 'Chưa kết nối được camera. Kiểm tra mạng và địa chỉ camera rồi thử lại.';
      if (e is ApiException && e.unauthorized) await _handleError(e);
    } finally {
      cameraBusy = false;
      _changed();
      if (generation == _generation && !_disposed) unawaited(refresh());
    }
  }

  Future<void> syncEvents() async {
    final session = pairing;
    if (session == null || !_foreground || _disposed) return;
    if (_syncingEvents) {
      _syncAgain = true;
      return;
    }
    final generation = _generation;
    _syncingEvents = true;
    try {
      for (var pageIndex = 0; pageIndex < 10; pageIndex++) {
        final page = await api.listEvents(session, after: _eventCursor);
        if (generation != _generation || _disposed || !_foreground) return;
        for (final event in page.events) {
          final opened = _pendingPushOpen == event.eventId;
          if (opened) {
            _pendingPushOpen = null;
            pushEventNotice = null;
          }
          alerts.handleEvent(
            event,
            opened ? 'Chạm thông báo FCM' : 'Đồng bộ lịch sử',
            foreground: true,
            opened: opened,
            replay: true,
          );
        }
        if (page.nextCursor != _eventCursor) {
          _eventCursor = page.nextCursor;
          _saveAlerts();
        }
        if (page.events.length < ApiClient.eventPageSize) break;
      }
    } catch (e) {
      if (generation == _generation && !_disposed) {
        if (e is ApiException && e.unauthorized) {
          await _handleError(e);
        } else if (backendOnline) {
          error = 'Chưa cập nhật được lịch sử sự kiện.';
          _changed();
        }
      }
    } finally {
      _syncingEvents = false;
      if (_syncAgain && !_disposed && _foreground) {
        _syncAgain = false;
        unawaited(syncEvents());
      }
    }
  }

  Future<void> acknowledgeAlert() async {
    final event = lastEvent;
    if (event == null) return;
    final session = pairing;
    final generation = _generation;
    try {
      final operation = alerts.acknowledge(
        event.eventId,
        isDemo || session == null
            ? null
            : () => api.acknowledge(session, event.eventId),
      );
      _saveAlerts();
      await operation;
    } catch (e) {
      if (generation != _generation || _disposed) return;
      if (e is ApiException && e.unauthorized) {
        await _handleError(e);
      } else {
        notice = 'Đã xem trên app; chưa gửi được xác nhận tới backend. Có thể thử lại.';
        _changed();
      }
    } finally {
      if (generation == _generation) _saveAlerts();
    }
  }

  void silenceAlert() {
    final event = lastEvent;
    if (event == null) return;
    alerts.silence(event.eventId);
    _saveAlerts();
  }

  void openAlert(String eventId) => alerts.open(eventId);
  void closeAlert() => alerts.closeDetail();

  void deleteEvent(String eventId) {
    alerts.deleteFromHistory(eventId);
    _saveAlerts();
  }

  void clearEventHistory() {
    alerts.clearHistory();
    _saveAlerts();
  }

  Future<void> previewUnauthorized() async {
    if (pairing != null) {
      await _handleError(
        const ApiException(
          'Khóa xem camera đã bị thu hồi. Hãy ghép lại.',
          statusCode: 401,
        ),
      );
    }
  }

  void setSoundEnabled(bool enabled) {
    if (soundEnabled == enabled) return;
    alerts.setSoundEnabled(enabled);
    _saveAlerts();
    unawaited(registerPush(prompt: false));
  }

  Future<void> openNotificationSettings() async {
    try {
      await notifications.openSettings();
    } catch (_) {
      pushError = 'Không mở được Cài đặt. Vào phần Thông báo của ArgusMS trong Android.';
      _changed();
    }
  }

  Future<void> registerPush({bool prompt = true}) async {
    if (pairing == null || !notifications.ready || _disposed) return;
    _registerAgain = true;
    _promptPush = _promptPush || prompt;
    if (_registering) return;
    _registering = true;
    _changed();
    try {
      while (_registerAgain && pairing != null && !_disposed) {
        _registerAgain = false;
        final requestPermission = _promptPush;
        _promptPush = false;
        await _syncPush(pairing!, prompt: requestPermission);
      }
    } finally {
      _registering = false;
      _changed();
    }
  }

  Future<void> _syncPush(PairingSession session, {required bool prompt}) async {
    final generation = _generation;
    pushError = null;
    try {
      final token = await notifications.requestEndpoint(prompt: prompt);
      if (token == null || generation != _generation || _disposed) return;
      final preference = (token, soundEnabled);
      if (!prompt && preference == _registeredPush) return;
      _registeredPush = null;
      _changed();
      await api.registerPush(session, token, soundEnabled: preference.$2);
      if (generation != _generation || _disposed) return;
      _registeredPush = preference;
    } catch (e) {
      if (generation == _generation && !_disposed) {
        if (e is ApiException && e.unauthorized) {
          await _handleError(e);
        } else {
          pushError = _friendly(e);
        }
      }
    }
    _changed();
  }

  Future<void> sendTest() async {
    final session = pairing;
    if (session == null || busy || !pushSynced) return;
    final generation = _generation;
    busy = true;
    error = null;
    _changed();
    try {
      final eventId = await api.sendTest(session);
      if (generation != _generation || _disposed) return;
      notice =
          'Backend nhận yêu cầu thử: $eventId. HTTP 202/WS không chứng minh FCM đã đến.';
    } catch (e) {
      if (generation == _generation && !_disposed) await _handleError(e);
    } finally {
      busy = false;
      _changed();
    }
  }

  Future<void> unpair({bool localOnly = false}) async {
    if (busy) return;
    busy = true;
    error = null;
    _changed();
    try {
      if (!localOnly && pairing != null) await api.revoke(pairing!);
      await _clearLocal();
      notice = localOnly
          ? 'Đã quên khóa trên app. Thiết bị có thể còn active tại backend; nhờ SV2 revoke.'
          : 'Đã thu hồi thiết bị và xóa thông tin ghép.';
    } catch (e) {
      if (e is ApiException && e.unauthorized) {
        await _clearLocal();
      } else {
        error = 'Chưa hủy ghép được. Có thể Quên trên app nếu offline; cần revoke phía server sau.';
      }
    } finally {
      busy = false;
      _changed();
    }
  }

  Future<void> _clearLocal() =>
      _clearingPairing ??= Future<void>.microtask(_resetPairing)
          .whenComplete(() => _clearingPairing = null);

  Future<void> _resetPairing() async {
    final session = pairing;
    _generation++;
    _poll?.cancel();
    ws.stop();
    pairing = null;
    isDemo = false;
    status = null;
    alerts.reset(null);
    _eventCursor = 0;
    cameraPending = false;
    cameraError = null;
    cameraNotice = null;
    cameraRevision++;
    _registeredPush = null;
    _registerAgain = false;
    _promptPush = false;
    _promptAfterPairing = false;
    _pendingPushOpen = null;
    _pushLookups.clear();
    pushError = null;
    pushEventNotice = null;
    alertStorageError = null;
    foregroundPushCount = 0;
    openedPushCount = 0;
    backendOnline = false;
    statusCheckFailed = false;
    statusReceivedAt = null;
    wsState = 'Chưa kết nối';
    await Future.wait([
      store.clearPairing(),
      if (session != null)
        _alertStateWrite.then((_) => store.clearAlertState(session)),
    ]);
  }

  void setForeground(bool active) {
    if (_foreground == active || _disposed) return;
    _foreground = active;
    _foregroundGeneration++;
    if (active) {
      alerts.resumeForeground();
      _startConnection();
      unawaited(registerPush(prompt: false));
    } else {
      alerts.stopAlarm();
      _poll?.cancel();
      ws.stop();
      wsState = 'Tạm dừng khi app ở nền';
    }
    _changed();
  }

  void useDemo() {
    if (busy || pairing != null) return;
    isDemo = true;
    alerts.reset('installation-demo');
    error = null;
    notice = null;
    status = SystemStatus.fromJson(statusFixture());
    _changed();
  }

  void cycleDemo() {
    if (!isDemo) return;
    final connected = status?.cameraState != 'CONNECTED';
    cameraPending = false;
    cameraNotice =
        'Demo: trạng thái mẫu đã thay đổi; không kết nối camera thật.';
    status = SystemStatus.fromJson(
      statusFixture(
        camera: connected ? 'CONNECTED' : 'RECONNECTING',
        ai: connected ? 'ERROR' : 'WARMUP',
      ),
    );
    _changed();
  }

  void demoEvent() {
    if (isDemo) _receive(FallEvent.fromJson(eventFixture()), 'Fixture demo');
  }

  void dismissEvent() {
    alerts.closeDetail();
  }

  @override
  void dispose() {
    _disposed = true;
    _generation++;
    _poll?.cancel();
    for (final subscription in _subscriptions) {
      unawaited(subscription.cancel());
    }
    alerts.removeListener(_changed);
    alerts.dispose();
    unawaited(ws.dispose());
    unawaited(notifications.dispose());
    api.close();
    super.dispose();
  }
}
