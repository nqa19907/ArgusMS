import 'package:material_ui/material_ui.dart';

class MonitorPage extends StatelessWidget {
  const MonitorPage({super.key, required this.children});
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Center(
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 680),
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
        children: [
          for (final child in children)
            Padding(padding: const EdgeInsets.only(bottom: 12), child: child),
        ],
      ),
    ),
  );
}

class MonitorSection extends StatelessWidget {
  const MonitorSection({
    super.key,
    required this.icon,
    required this.title,
    required this.children,
  });

  final IconData icon;
  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      margin: EdgeInsets.zero,
      elevation: 0,
      color: theme.colorScheme.surfaceContainerLow,
      shape: RoundedRectangleBorder(
        side: BorderSide(color: theme.colorScheme.outlineVariant),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Icon(icon, size: 22, color: theme.colorScheme.primary),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(title, style: theme.textTheme.titleMedium),
                ),
              ],
            ),
            const SizedBox(height: 10),
            ...children,
          ],
        ),
      ),
    );
  }
}

String monitorDateTime(BuildContext context, DateTime value) {
  final date = value.toLocal();
  final time = MaterialLocalizations.of(
    context,
  ).formatTimeOfDay(TimeOfDay.fromDateTime(date), alwaysUse24HourFormat: true);
  return '$time · ${date.day}/${date.month}/${date.year}';
}

String cameraStatusLabel(String? state) => switch (state) {
  'STOPPED' => 'Chưa bật camera',
  'CONNECTING' => 'Đang kết nối',
  'CONNECTED' => 'Đã kết nối',
  'RECONNECTING' => 'Đang kết nối lại',
  'ERROR' => 'Kiểm tra kết nối camera',
  _ => 'Đang chờ trạng thái',
};

String recognitionStatusLabel(String? state) => switch (state) {
  'LOADING' || 'WARMUP' => 'Đang khởi động',
  'READY' => 'Sẵn sàng',
  'DEGRADED' => 'Chất lượng nhận diện giảm',
  'ERROR' => 'Nhận diện không hoạt động',
  _ => 'Đang chờ trạng thái',
};
