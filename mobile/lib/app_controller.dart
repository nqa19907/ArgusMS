import 'dart:async';

import 'package:flutter/foundation.dart';

import 'config.dart';
import 'fixtures.dart';
import 'models.dart';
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
       alerts = alerts ?? AlertCoordinator() {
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
  String? error;
  String? notice;
  String? pushError;
  int foregroundPushCount = 0;
  int openedPushCount = 0;
  String wsState = 'Chưa kết nối';
  bool loading = true;
  bool busy = false;
  bool isDemo = false;
  bool backendOnline = false;
  bool pushSynced = false;
  bool _foreground = true;
  bool _disposed = false;
  bool _refreshing = false;
  bool _registering = false;
  int _generation = 0;
  Timer? _poll;
  DateTime? statusReceivedAt;
  bool get hasSession => pairing != null || isDemo;
  bool get registeringPush => _registering;

  void _changed() {
    if (!_disposed) notifyListeners();
  }

  Future<void> initialize() async {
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
      notifications.tokens.listen((token) {
        if (pairing != null) unawaited(_registerToken(token));
      }),
    );
    _subscriptions.add(
      notifications.messages.listen((push) {
        try {
          final event = FallEvent.fromPushData(push.message.data);
          if (event.installationId != pairing?.installationId) return;
          if (push.opened) {
            openedPushCount++;
          } else if (_foreground) {
            foregroundPushCount++;
          }
          _receive(
            event,
            push.opened ? 'Chạm thông báo FCM' : 'FCM foreground',
            opened: push.opened,
          );
          _changed();
        } on FormatException {
          error = 'Bỏ qua push sai schema; kiểm tra payload với SV2.';
          _changed();
        }
      }),
    );
    try {
      pairing = await store.loadPairing();
    } catch (_) {
      error = 'Không đọc được thông tin ghép. Có thể xóa dữ liệu ghép cũ rồi thử lại.';
    }
    if (_disposed) return;
    alerts.reset(pairing?.installationId);
    loading = false;
    _changed();
    if (pairing != null) _startConnection();
    // Firebase failures never block the UI, pairing, status or WS.
    unawaited(
      notifications.initialize().then((_) {
        _changed();
        if (pairing != null && notifications.allowed) unawaited(registerPush());
      }),
    );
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
            ? 'Camera đã có frame. Kiểm tra riêng trạng thái nhận diện.'
            : 'Backend đã cập nhật trạng thái camera.';
      }
      backendOnline = true;
      statusReceivedAt = DateTime.now();
      error = null;
    } catch (e) {
      if (generation != _generation || _disposed) return;
      backendOnline = false;
      await _handleError(e);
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
    cameraNotice = 'Đang gửi cấu hình camera…';
    _changed();
    try {
      final accepted = await api.configureCamera(session, url, label);
      if (generation != _generation || _disposed) return;
      cameraNotice =
          'Backend đã nhận yêu cầu ${accepted.requestId}; đang chờ camera có frame.';
    } catch (e) {
      if (generation != _generation || _disposed) return;
      cameraPending = false;
      cameraError = _friendly(e);
      cameraNotice =
          'Chưa xác nhận camera đã kết nối. Kiểm tra status trước khi gửi lại.';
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
          alerts.handleEvent(
            event,
            'Đồng bộ lịch sử',
            foreground: true,
            replay: true,
          );
        }
        _eventCursor = page.nextCursor;
        if (page.events.length < 50) break;
      }
    } catch (e) {
      if (generation == _generation && !_disposed) await _handleError(e);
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
      await alerts.acknowledge(
        event.eventId,
        isDemo || session == null
            ? null
            : () => api.acknowledge(session, event.eventId),
      );
    } catch (e) {
      if (generation != _generation || _disposed) return;
      if (e is ApiException && e.unauthorized) {
        await _handleError(e);
      } else {
        notice = 'Đã xem trên app; chưa gửi được xác nhận tới backend. Có thể thử lại.';
        _changed();
      }
    }
  }

  void silenceAlert() {
    final event = lastEvent;
    if (event != null) alerts.silence(event.eventId);
  }

  void openAlert(String eventId) => alerts.open(eventId);
  void closeAlert() => alerts.closeDetail();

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

  Future<void> registerPush() async {
    if (_registering || pairing == null || isDemo || _disposed) return;
    _registering = true;
    pushError = null;
    _changed();
    try {
      final generation = _generation;
      final token = await notifications.requestEndpoint();
      if (generation != _generation || _disposed) return;
      await _registerToken(token);
    } catch (e) {
      pushError = _friendly(e);
      error = pushError;
    } finally {
      _registering = false;
      _changed();
    }
  }

  Future<void> _registerToken(String token) async {
    final session = pairing;
    if (session == null || _disposed) return;
    final generation = _generation;
    pushSynced = false;
    try {
      await api.registerPush(session, token);
      if (generation != _generation || _disposed) return;
      pushSynced = true;
      pushError = null;
      notice =
          'Backend đã lưu endpoint. Cần nhận push thử để xác nhận đường FCM.';
      error = null;
    } catch (e) {
      if (generation == _generation && !_disposed) {
        pushError = _friendly(e);
        await _handleError(e);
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

  Future<void> _clearLocal() async {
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
    pushSynced = false;
    pushError = null;
    foregroundPushCount = 0;
    openedPushCount = 0;
    backendOnline = false;
    statusReceivedAt = null;
    wsState = 'Chưa kết nối';
    await store.clearPairing();
  }

  void setForeground(bool active) {
    if (_foreground == active || _disposed) return;
    _foreground = active;
    if (active) {
      _startConnection();
      final token = notifications.cachedEndpoint;
      if (token != null && !pushSynced) unawaited(_registerToken(token));
    } else {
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
