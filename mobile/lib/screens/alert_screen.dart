import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import '../services/alert_coordinator.dart';

class AlertScreen extends StatelessWidget {
  const AlertScreen({super.key, required this.controller});
  final AppController controller;
  @override
  Widget build(BuildContext context) {
    final entry = controller.alerts.selected!;
    final event = entry.event;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, result) {
        if (!didPop) controller.closeAlert();
      },
      child: Scaffold(
        appBar: AppBar(
          title: Text(event.isTest ? 'THÔNG BÁO THỬ' : 'Sự kiện nghi ngã'),
          leading: IconButton(
            onPressed: controller.closeAlert,
            tooltip: 'Về trang theo dõi',
            icon: const Icon(Icons.arrow_back),
          ),
        ),
        body: SafeArea(
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 680),
              child: ListView(
                padding: const EdgeInsets.all(24),
                children: [
                  Icon(
                    event.isTest || event.isMock
                        ? Icons.science_outlined
                        : Icons.warning_amber_rounded,
                    size: 64,
                    color: Theme.of(context).colorScheme.primary,
                  ),
                  const SizedBox(height: 16),
                  Text(
                    event.message,
                    style: Theme.of(context).textTheme.headlineSmall,
                  ),
                  if (controller.isDemo || event.isMock)
                    const Padding(
                      padding: EdgeInsets.only(top: 12),
                      child: Text(
                        'Sự kiện từ dữ liệu mẫu hoặc mock; không phải bằng chứng AI thật.',
                      ),
                    ),
                  const SizedBox(height: 20),
                  Text('Camera: ${event.cameraId}'),
                  Text('Thời điểm xác nhận: ${event.confirmedAt.toLocal()}'),
                  if (event.occurredAt != null)
                    Text('Thời điểm bắt đầu: ${event.occurredAt!.toLocal()}'),
                  Text('Nguồn nhận: ${entry.source}'),
                  SelectableText('Event ID: ${event.eventId}'),
                  if (event.modelId != null) Text('Model: ${event.modelId}'),
                  if (event.reasons.isNotEmpty)
                    Text('Bằng chứng: ${event.reasons.join(', ')}'),
                  const SizedBox(height: 24),
                  OutlinedButton.icon(
                    onPressed: controller.silenceAlert,
                    icon: const Icon(Icons.volume_off_outlined),
                    label: const Text('Tắt âm thanh'),
                  ),
                  Text(
                    entry.silenced ? 'Đã tắt âm cục bộ cho sự kiện này.' : 'Bản tuần 2 chưa phát âm báo vòng lặp; chức năng âm thanh hoàn thiện ở tuần 3.',
                  ),
                  const SizedBox(height: 12),
                  FilledButton.icon(
                    onPressed: entry.ackState == AckState.sending
                        ? null
                        : controller.acknowledgeAlert,
                    icon: const Icon(Icons.done),
                    label: Text(
                      entry.ackState == AckState.sending
                          ? 'Đang gửi xác nhận…'
                          : entry.ackState == AckState.pending
                          ? 'Gửi lại xác nhận đã xem'
                          : 'Đã xem',
                    ),
                  ),
                  const SizedBox(height: 8),
                  Text(switch (entry.ackState) {
                    AckState.none => 'Xác nhận đã xem không có nghĩa người được theo dõi đã hồi phục.',
                    AckState.sending =>
                      'Đã xem trên app; đang chờ backend xác nhận.',
                    AckState.confirmed =>
                      'Backend đã xác nhận bạn đã xem sự kiện.',
                    AckState.pending => 'Đã xem và tắt âm trên app. Chưa gửi được backend; bạn có thể thử lại.',
                    AckState.localOnly =>
                      'Demo: đã xem trên app, không gửi backend.',
                  }),
                  const SizedBox(height: 16),
                  TextButton(
                    onPressed: controller.closeAlert,
                    child: const Text('Về trang theo dõi'),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
