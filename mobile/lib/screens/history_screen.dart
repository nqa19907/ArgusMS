import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import '../services/alert_coordinator.dart';
import '../widgets/alert_status.dart';
import '../widgets/monitor_page.dart';

enum _HistoryStatus {
  unread('Chưa xem'),
  pending('Chờ đồng bộ'),
  confirmed('Đã xác nhận'),
  local('Đã xem trên điện thoại');

  const _HistoryStatus(this.label);
  final String label;

  static _HistoryStatus of(AckState state) => switch (state) {
    AckState.none => unread,
    AckState.pending || AckState.sending => pending,
    AckState.confirmed => confirmed,
    AckState.localOnly => local,
  };
}

class HistoryScreen extends StatefulWidget {
  const HistoryScreen({super.key, required this.controller});
  final AppController controller;

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  static const _pageSize = 10;
  AlertKind? _kind;
  _HistoryStatus? _status;
  int _limit = _pageSize;

  @override
  Widget build(BuildContext context) {
    final app = widget.controller;
    final entries = app.alerts.entries;
    final hasFilters = _kind != null || _status != null;
    final matches =
        entries.where((entry) {
          return (_kind == null || AlertKind.of(entry.event) == _kind) &&
              (_status == null || _HistoryStatus.of(entry.ackState) == _status);
        }).toList()..sort(
          (first, second) =>
              second.event.confirmedAt.compareTo(first.event.confirmedAt),
        );
    final visibleEntries = matches.take(_limit).toList();
    return MonitorPage(
      children: [
        if (app.pushEventNotice != null)
          const Text('Chưa mở được cảnh báo từ thông báo trên điện thoại.'),
        if (app.alertStorageError case final String message) Text(message),
        MonitorSection(
          icon: Icons.history,
          title: 'Sự kiện gần đây',
          children: [
            if (entries.isNotEmpty || hasFilters)
              ExpansionTile(
                key: const PageStorageKey('history-filters'),
                tilePadding: EdgeInsets.zero,
                expandedCrossAxisAlignment: CrossAxisAlignment.start,
                title: const Text('Bộ lọc'),
                subtitle: hasFilters
                    ? Text(
                        [
                          if (_kind case final kind?) kind.label,
                          if (_status case final status?) status.label,
                        ].join(' · '),
                      )
                    : null,
                children: [
                  _choices(
                    title: 'Loại sự kiện',
                    choices: AlertKind.values,
                    selected: _kind,
                    label: (kind) => kind.label,
                    select: (kind) => setState(() {
                      _kind = kind;
                      _limit = _pageSize;
                    }),
                  ),
                  const SizedBox(height: 12),
                  _choices(
                    title: 'Trạng thái',
                    choices: _HistoryStatus.values,
                    selected: _status,
                    label: (status) => status.label,
                    select: (status) => setState(() {
                      _status = status;
                      _limit = _pageSize;
                    }),
                  ),
                  if (hasFilters)
                    TextButton(
                      onPressed: _resetFilters,
                      child: const Text('Bỏ bộ lọc'),
                    ),
                ],
              ),
            if (entries.isEmpty)
              const Text('Chưa có cảnh báo.')
            else if (matches.isEmpty)
              const Text('Không có cảnh báo phù hợp.')
            else ...[
              if (hasFilters || matches.length > _pageSize)
                Text(
                  'Đang hiển thị ${visibleEntries.length}/${matches.length} sự kiện',
                ),
              for (final entry in visibleEntries)
                ListTile(
                  key: ValueKey(entry.event.eventId),
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(
                    entry.event.isTest || entry.event.isMock
                        ? Icons.science_outlined
                        : Icons.warning_amber_rounded,
                  ),
                  title: Text(AlertKind.of(entry.event).label),
                  subtitle: Text(
                    '${monitorDateTime(context, entry.event.confirmedAt)}\n'
                    '${alertStatusLabel(entry.ackState)}',
                  ),
                  trailing: IconButton(
                    tooltip: 'Xóa sự kiện',
                    onPressed: () => app.deleteEvent(entry.event.eventId),
                    icon: const Icon(Icons.delete_outline),
                  ),
                  onTap: () => app.openAlert(entry.event.eventId),
                ),
              if (visibleEntries.length < matches.length)
                OutlinedButton(
                  onPressed: () => setState(() => _limit += _pageSize),
                  child: const Text('Xem thêm sự kiện'),
                ),
              if (!hasFilters)
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton.icon(
                    onPressed: () => _confirmClearHistory(context),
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

  Widget _choices<T extends Object>({
    required String title,
    required Iterable<T> choices,
    required T? selected,
    required String Function(T) label,
    required ValueChanged<T?> select,
  }) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(title),
      Wrap(
        spacing: 8,
        children: [
          for (final choice in [null, ...choices])
            ChoiceChip(
              label: Text(choice == null ? 'Tất cả' : label(choice)),
              selected: selected == choice,
              onSelected: (value) => select(value ? choice : null),
            ),
        ],
      ),
    ],
  );

  void _resetFilters() => setState(() {
    _kind = null;
    _status = null;
    _limit = _pageSize;
  });

  Future<void> _confirmClearHistory(BuildContext context) async {
    final app = widget.controller;
    final pairing = app.pairing;
    final existingIds = app.alerts.entries
        .map((entry) => entry.event.eventId)
        .toSet();
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Xóa toàn bộ lịch sử?'),
        content: const Text(
          'Các sự kiện sẽ được xóa khỏi lịch sử trên điện thoại này.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Hủy'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            style: TextButton.styleFrom(
              foregroundColor: Theme.of(context).colorScheme.error,
            ),
            child: const Text('Xóa tất cả'),
          ),
        ],
      ),
    );
    if (confirmed != true || !context.mounted || app.pairing != pairing) return;
    if (app.showAlert ||
        app.alerts.entries.any(
          (entry) => !existingIds.contains(entry.event.eventId),
        )) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Có cảnh báo mới. Hãy xem lại lịch sử trước khi xóa.'),
        ),
      );
      return;
    }
    app.clearEventHistory();
    _resetFilters();
  }
}
