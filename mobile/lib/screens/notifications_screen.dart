import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import '../widgets/monitor_page.dart';

class NotificationsScreen extends StatelessWidget {
  const NotificationsScreen({super.key, required this.controller});
  final AppController controller;

  @override
  Widget build(BuildContext context) => MonitorPage(
    children: [
      MonitorSection(
        icon: Icons.notifications_outlined,
        title: 'Cảnh báo trên điện thoại',
        children: [
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Âm thanh cảnh báo'),
            value: controller.soundEnabled,
            onChanged: controller.setSoundEnabled,
          ),
          if (!controller.isDemo) ..._notificationControls(context),
        ],
      ),
    ],
  );

  List<Widget> _notificationControls(BuildContext context) {
    final app = controller;
    final serverUnavailable =
        app.backendOnline && app.status?.notificationsConfigured == false;
    final canRetry =
        app.notifications.ready &&
        app.notifications.allowed &&
        !serverUnavailable;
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
      (_, _, _, _) when serverUnavailable =>
        'Máy chủ chưa bật gửi thông báo. Liên hệ người quản lý hệ thống.',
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
}
