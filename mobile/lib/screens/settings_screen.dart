import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import '../widgets/monitor_page.dart';

class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key, required this.controller});
  final AppController controller;

  @override
  Widget build(BuildContext context) {
    final app = controller;
    final session = app.pairing;
    return MonitorPage(
      children: [
        MonitorSection(
          icon: Icons.notifications_outlined,
          title: 'Thông báo',
          children: [
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Âm thanh cảnh báo'),
              value: app.soundEnabled,
              onChanged: app.setSoundEnabled,
            ),
            if (!app.isDemo) ..._notificationControls(context),
          ],
        ),
        MonitorSection(
          icon: Icons.devices_outlined,
          title: 'Thông tin thiết bị',
          children: [
            if (session == null)
              const Text('Đang dùng chế độ mẫu.')
            else ...[
              _deviceValue(context, 'Mã thiết bị', session.deviceId),
              _deviceValue(context, 'Mã hệ thống', session.installationId),
              _deviceValue(
                context,
                'Địa chỉ máy chủ',
                session.server.toString(),
              ),
              if (app.statusReceivedAt case final DateTime time)
                _deviceValue(
                  context,
                  'Cập nhật lần cuối',
                  monitorDateTime(context, time),
                ),
            ],
          ],
        ),
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton(
            onPressed: app.busy
                ? null
                : app.isDemo
                ? () => app.unpair(localOnly: true)
                : () => _unpair(context),
            child: Text(app.isDemo ? 'Thoát demo' : 'Hủy ghép thiết bị'),
          ),
        ),
        if (app.busy) const LinearProgressIndicator(),
      ],
    );
  }

  Widget _deviceValue(BuildContext context, String label, String value) =>
      Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(label, style: Theme.of(context).textTheme.labelMedium),
            SelectableText(value),
          ],
        ),
      );

  List<Widget> _notificationControls(BuildContext context) {
    final app = controller;
    final canRetry = app.notifications.ready && app.notifications.allowed;
    final message = switch ((
      app.registeringPush,
      app.notifications.ready,
      app.notifications.allowed,
      app.pushSynced,
    )) {
      (true, _, _, _) => 'Đang thiết lập thông báo…',
      (_, false, _, _) => 'Thông báo chưa khả dụng trên thiết bị này.',
      (_, _, false, _) =>
        'Bật quyền thông báo trong cài đặt Android để nhận cảnh báo.',
      (_, _, _, true) => 'Thông báo đã sẵn sàng.',
      _ => 'Chưa thiết lập xong thông báo. Kiểm tra kết nối mạng rồi thử lại.',
    };
    return [
      Text(message),
      if (canRetry && !app.pushSynced && !app.registeringPush)
        Align(
          alignment: Alignment.centerLeft,
          child: FilledButton.tonal(
            onPressed: app.busy ? null : () => app.registerPush(prompt: false),
            child: const Text('Thử lại'),
          ),
        ),
      Align(
        alignment: Alignment.centerLeft,
        child: TextButton(
          onPressed: () async {
            final opened = await app.openNotificationSettings();
            if (opened || !context.mounted) return;
            ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(
                content: Text(
                  'Vào Cài đặt Android và bật thông báo cho ArgusMS.',
                ),
              ),
            );
          },
          child: const Text('Mở cài đặt thông báo Android'),
        ),
      ),
    ];
  }

  Future<void> _unpair(BuildContext context) async {
    final localOnly = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Hủy ghép thiết bị?'),
        content: const Text(
          'Hủy ghép sẽ ngừng gửi cảnh báo đến điện thoại này. '
          'Nếu đang mất kết nối, bạn có thể chỉ xóa thông tin ghép trên điện thoại.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Giữ lại'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Chỉ quên trên điện thoại'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Hủy ghép'),
          ),
        ],
      ),
    );
    if (localOnly == null || !context.mounted) return;
    await controller.unpair(localOnly: localOnly);
    if (!context.mounted ||
        !controller.hasSession ||
        controller.error == null) {
      return;
    }
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text('Chưa hủy ghép được. Kiểm tra kết nối và thử lại.'),
      ),
    );
  }
}
