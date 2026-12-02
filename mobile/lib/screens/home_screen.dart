import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import '../widgets/camera_form.dart';
import '../widgets/camera_view.dart';

const _cameraLabels = {
  'STOPPED': 'Chưa bật camera',
  'CONNECTING': 'Đang kết nối',
  'CONNECTED': 'Có hình',
  'RECONNECTING': 'Đang kết nối lại',
  'ERROR': 'Lỗi camera',
};
const _aiLabels = {
  'LOADING': 'Đang tải',
  'WARMUP': 'Đang khởi động',
  'READY': 'Sẵn sàng',
  'DEGRADED': 'Chất lượng giảm',
  'ERROR': 'Nhận diện không hoạt động',
};

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key, required this.controller});
  final AppController controller;
  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  bool _showPreview = true;
  @override
  Widget build(BuildContext context) {
    final app = widget.controller;
    final status = app.status;
    final session = app.pairing;
    final event = app.lastEvent;
    return Scaffold(
      appBar: AppBar(
        title: Text(app.isDemo ? 'ArgusMS · DEMO' : 'ArgusMS · Theo dõi'),
        actions: [
          IconButton(
            tooltip: 'Làm mới status',
            onPressed: app.isDemo ? app.cycleDemo : () => app.refresh(),
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: ListView(
              key: const PageStorageKey('home'),
              padding: const EdgeInsets.all(20),
              children: [
                if (app.isDemo)
                  _banner(
                    context,
                    'DỮ LIỆU MẪU · không kết nối backend, không phải kết quả AI.',
                  ),
                if (app.error != null)
                  _banner(context, app.error!, error: true),
                if (app.pushEventNotice != null)
                  _banner(context, app.pushEventNotice!),
                if (app.alertStorageError != null)
                  _banner(context, app.alertStorageError!, error: true),
                if (app.notice != null) _banner(context, app.notice!),
                _card(context, 'Kết nối', [
                  if (session != null) Text('Backend: ${session.server}'),
                  Text(
                    app.isDemo
                        ? 'Backend: demo offline'
                        : app.backendOnline
                        ? 'HTTP: đã nhận status'
                        : 'HTTP: chưa có status mới / mất kết nối',
                  ),
                  Text('WebSocket: ${app.wsState}'),
                  if (session != null &&
                      !app.backendOnline &&
                      (status != null || app.error != null))
                    const Text(
                      'Nếu backend chạy trong mạng nội bộ, kết nối lại Wi-Fi của hệ thống để cập nhật trạng thái và xem camera.',
                    ),
                  if (app.statusReceivedAt != null)
                    Text('Lần nhận status: ${app.statusReceivedAt!.toLocal()}'),
                  if (!app.backendOnline && status != null && !app.isDemo)
                    const Text(
                      'Dữ liệu bên dưới là lần nhận trước; chưa xác nhận trạng thái hiện tại.',
                    ),
                ]),
                if (status == null)
                  const Padding(
                    padding: EdgeInsets.all(20),
                    child: Text(
                      'Đang chờ status. App sẽ tự thử lại khi đang mở.',
                    ),
                  ),
                if (status != null) ...[
                  _card(context, 'Camera · ${status.cameraId}', [
                    Text(
                      '${_cameraLabels[status.cameraState]} (${status.cameraState})',
                    ),
                    if (status.lastFrameAgeMs != null)
                      Text('Tuổi frame gần nhất: ${status.lastFrameAgeMs} ms'),
                    if (app.cameraPending)
                      const Text(
                        'Đang chờ camera kết nối sau yêu cầu cấu hình; chưa xác nhận có hình.',
                      ),
                  ]),
                  _card(context, 'AI', [
                    Text('${_aiLabels[status.aiState]} (${status.aiState})'),
                    if (status.aiMode == 'mock' ||
                        status.modelId.startsWith('mock'))
                      const Text(
                        'MOCK: kết quả giả để ghép hệ thống, không phải AI thật.',
                      ),
                    Text('FPS xử lý: ${status.processedFps}'),
                    if (status.cameraState == 'CONNECTED' &&
                        status.aiState == 'ERROR')
                      const Text(
                        'Camera có hình nhưng nhận diện không hoạt động.',
                      ),
                  ]),
                ],
                _card(context, 'Cấu hình camera', [
                  CameraForm(
                    busy: app.cameraBusy,
                    onSubmit: (url, label) async {
                      await app.configureCamera(url, label);
                      return app.cameraError == null;
                    },
                  ),
                  if (app.cameraError != null)
                    Text(
                      app.cameraError!,
                      style: TextStyle(
                        color: Theme.of(context).colorScheme.error,
                      ),
                    ),
                  if (app.cameraNotice != null) Text(app.cameraNotice!),
                ]),
                _card(context, 'Hình camera', [
                  SwitchListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text('Mở khung xem'),
                    value: _showPreview,
                    onChanged: (value) => setState(() => _showPreview = value),
                  ),
                  if (app.isDemo)
                    const Text(
                      'Demo không tải hình. Ghép backend thật để xem camera.',
                    )
                  else if (session != null)
                    CameraView(
                      key: ValueKey(
                        'camera-${app.cameraRevision}-${session.deviceId}',
                      ),
                      session: session,
                      active:
                          _showPreview &&
                          app.foreground &&
                          app.backendOnline &&
                          !app.cameraBusy &&
                          !app.cameraPending &&
                          [
                            'CONNECTED',
                            'RECONNECTING',
                          ].contains(status?.cameraState),
                      backendFrameAgeMs: status?.lastFrameAgeMs,
                      statusReceivedAt: app.statusReceivedAt,
                      onUnauthorized: () => app.previewUnauthorized(),
                    ),
                ]),
                _card(context, 'Thông báo', [
                  SwitchListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text('Âm thanh cảnh báo'),
                    value: app.soundEnabled,
                    onChanged: app.setSoundEnabled,
                  ),
                  if (!app.isDemo) ...[
                    Text(app.notifications.state),
                    if (app.pushError != null) Text(app.pushError!),
                    Text('FCM đã nhận khi app mở: ${app.foregroundPushCount}'),
                    Text('Lần mở từ notification: ${app.openedPushCount}'),
                    Text(
                      app.pushSynced
                          ? 'Backend đã lưu cài đặt âm thanh cho thông báo nền.'
                          : 'Đang dùng cài đặt âm thanh trên app. Thông báo nền còn chờ đồng bộ với backend.',
                    ),
                    if (status != null)
                      Text('Lần gửi của backend: ${status.lastSendState}'),
                    const SizedBox(height: 8),
                    FilledButton.tonal(
                      onPressed:
                          app.registeringPush ||
                              app.busy ||
                              !app.notifications.ready
                          ? null
                          : () => app.registerPush(),
                      child: Text(
                        app.registeringPush
                            ? 'Đang đăng ký…'
                            : 'Bật / đăng ký lại thông báo',
                      ),
                    ),
                    OutlinedButton(
                      onPressed: app.busy || !app.pushSynced
                          ? null
                          : () => app.sendTest(),
                      child: const Text('Yêu cầu backend gửi thử'),
                    ),
                    TextButton(
                      onPressed: app.openNotificationSettings,
                      child: const Text('Mở cài đặt thông báo Android'),
                    ),
                  ],
                ]),
                if (app.busy || app.registeringPush)
                  const LinearProgressIndicator(),
                if (event != null)
                  _card(
                    context,
                    event.isTest ? 'THÔNG BÁO THỬ' : 'Sự kiện nghi ngã',
                    [
                      Text(event.message),
                      Text('Camera: ${event.cameraId}'),
                      Text('Thời gian: ${event.confirmedAt.toLocal()}'),
                      TextButton(
                        onPressed: () => app.openAlert(event.eventId),
                        child: const Text('Xem chi tiết cảnh báo'),
                      ),
                    ],
                  ),
                if (app.alerts.entries.isNotEmpty)
                  _card(context, 'Sự kiện gần đây', [
                    Align(
                      alignment: Alignment.centerRight,
                      child: TextButton.icon(
                        onPressed: app.clearEventHistory,
                        icon: const Icon(Icons.delete_sweep_outlined),
                        label: const Text('Xóa tất cả sự kiện'),
                      ),
                    ),
                    for (final entry in app.alerts.entries.take(10))
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        title: Text(
                          entry.event.isTest
                              ? 'Thông báo thử'
                              : 'Sự kiện nghi ngã',
                        ),
                        subtitle: Text(
                          '${entry.event.cameraId} · ${entry.event.confirmedAt.toLocal()}',
                        ),
                        trailing: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(
                              entry.acknowledged
                                  ? Icons.done_all
                                  : Icons.chevron_right,
                            ),
                            IconButton(
                              tooltip: 'Xóa sự kiện',
                              onPressed: () =>
                                  app.deleteEvent(entry.event.eventId),
                              icon: const Icon(Icons.delete_outline),
                            ),
                          ],
                        ),
                        onTap: () => app.openAlert(entry.event.eventId),
                      ),
                  ]),
                if (app.isDemo) ...[
                  OutlinedButton(
                    onPressed: app.cycleDemo,
                    child: const Text('Đổi trạng thái mẫu'),
                  ),
                  FilledButton(
                    onPressed: app.demoEvent,
                    child: const Text('Tạo sự kiện mẫu'),
                  ),
                  TextButton(
                    onPressed: () => app.unpair(localOnly: true),
                    child: const Text('Thoát demo'),
                  ),
                ] else ...[
                  const SizedBox(height: 12),
                  OutlinedButton(
                    onPressed: app.busy ? null : () => _unpair(context),
                    child: const Text('Hủy ghép thiết bị'),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _unpair(BuildContext context) async {
    final choice = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Hủy ghép thiết bị?'),
        content: const Text(
          'Thu hồi trên backend sẽ ngừng gửi đến thiết bị này. '
          'Nếu chọn chỉ quên trên app khi offline, cần nhờ SV2 thu hồi phía server sau.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Giữ lại'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, 'local'),
            child: const Text('Chỉ quên trên app'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, 'server'),
            child: const Text('Thu hồi trên backend'),
          ),
        ],
      ),
    );
    if (choice != null) {
      await widget.controller.unpair(localOnly: choice == 'local');
    }
  }

  Widget _card(BuildContext context, String title, List<Widget> children) =>
      Card(
        margin: const EdgeInsets.only(bottom: 16),
        child: Padding(
          padding: const EdgeInsets.all(18),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(title, style: Theme.of(context).textTheme.titleLarge),
              const SizedBox(height: 10),
              ...children.map(
                (child) => Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: child,
                ),
              ),
            ],
          ),
        ),
      );

  Widget _banner(BuildContext context, String text, {bool error = false}) =>
      Container(
        margin: const EdgeInsets.only(bottom: 16),
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(12),
          color: error
              ? Theme.of(context).colorScheme.errorContainer
              : Theme.of(context).colorScheme.secondaryContainer,
        ),
        child: Text(text),
      );
}
