import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import '../services/alert_coordinator.dart';
import '../widgets/alert_status.dart';
import '../widgets/monitor_page.dart';

class AlertScreen extends StatelessWidget {
  const AlertScreen({super.key, required this.controller});
  final AppController controller;
  @override
  Widget build(BuildContext context) {
    final entry = controller.alerts.selected!;
    final event = entry.event;
    final colors = Theme.of(context).colorScheme;
    final sample = event.isTest || event.isMock;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, result) {
        if (!didPop) controller.closeAlert();
      },
      child: Scaffold(
        appBar: AppBar(
          title: Text(
            event.isTest ? 'THÔNG BÁO THỬ' : AlertKind.of(event).label,
          ),
          leading: IconButton(
            onPressed: controller.closeAlert,
            tooltip: 'Quay lại',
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
                    sample
                        ? Icons.science_outlined
                        : Icons.warning_amber_rounded,
                    size: 64,
                    color: sample ? colors.primary : colors.error,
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
                  Text(
                    'Thời điểm xác nhận: ${monitorDateTime(context, event.confirmedAt)}',
                  ),
                  if (event.occurredAt != null)
                    Text(
                      'Thời điểm bắt đầu: ${monitorDateTime(context, event.occurredAt!)}',
                    ),
                ],
              ),
            ),
          ),
        ),
        bottomNavigationBar: Material(
          color: colors.surface,
          child: SafeArea(
            top: false,
            minimum: const EdgeInsets.fromLTRB(16, 12, 16, 12),
            child: Center(
              heightFactor: 1,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 632),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Wrap(
                      spacing: 12,
                      runSpacing: 6,
                      alignment: WrapAlignment.center,
                      children: [
                        OutlinedButton.icon(
                          onPressed: entry.silenced || entry.acknowledged
                              ? null
                              : controller.silenceAlert,
                          icon: const Icon(Icons.volume_off_outlined),
                          label: Text(
                            entry.silenced ? 'Đã tắt âm' : 'Tắt âm thanh',
                          ),
                        ),
                        FilledButton.icon(
                          onPressed: switch (entry.ackState) {
                            AckState.none ||
                            AckState.pending => controller.acknowledgeAlert,
                            _ => null,
                          },
                          icon: const Icon(Icons.done),
                          label: Text(switch (entry.ackState) {
                            AckState.pending => 'Gửi lại xác nhận',
                            AckState.sending => 'Đang xác nhận…',
                            _ => 'Đã xem',
                          }),
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Semantics(
                      liveRegion: true,
                      child: Text(
                        alertStatusLabel(entry.ackState),
                        textAlign: TextAlign.center,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
