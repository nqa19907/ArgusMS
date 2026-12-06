import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import '../widgets/monitor_page.dart';

class HistoryScreen extends StatelessWidget {
  const HistoryScreen({super.key, required this.controller});
  final AppController controller;

  @override
  Widget build(BuildContext context) {
    final app = controller;
    final entries = app.alerts.entries.take(10).toList();
    return MonitorPage(
      children: [
        if (app.pushEventNotice != null)
          const Text('Chưa mở được cảnh báo từ thông báo trên điện thoại.'),
        if (app.alertStorageError case final String message) Text(message),
        MonitorSection(
          icon: Icons.history,
          title: 'Sự kiện gần đây',
          children: [
            if (entries.isEmpty)
              const Text('Chưa có cảnh báo.')
            else ...[
              for (final entry in entries)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(
                    entry.event.isTest
                        ? Icons.science_outlined
                        : Icons.warning_amber_rounded,
                  ),
                  title: Text(
                    entry.event.isTest ? 'Thông báo thử' : 'Sự kiện nghi ngã',
                  ),
                  subtitle: Text(
                    '${monitorDateTime(context, entry.event.confirmedAt)}\n'
                    '${entry.seen || entry.acknowledged ? 'Đã xem' : 'Chưa xem'}',
                  ),
                  trailing: IconButton(
                    tooltip: 'Xóa sự kiện',
                    onPressed: () => app.deleteEvent(entry.event.eventId),
                    icon: const Icon(Icons.delete_outline),
                  ),
                  onTap: () => app.openAlert(entry.event.eventId),
                ),
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton.icon(
                  onPressed: app.clearEventHistory,
                  icon: const Icon(Icons.delete_sweep_outlined),
                  label: const Text('Xóa tất cả sự kiện'),
                ),
              ),
            ],
          ],
        ),
        if (app.isDemo)
          FilledButton.tonalIcon(
            onPressed: app.demoEvent,
            icon: const Icon(Icons.science_outlined),
            label: const Text('Tạo sự kiện mẫu'),
          ),
      ],
    );
  }
}
