import '../models.dart';
import '../services/alert_coordinator.dart';

enum AlertKind {
  fall('Sự kiện nghi ngã'),
  test('Thông báo thử'),
  sample('Sự kiện mẫu');

  const AlertKind(this.label);
  final String label;

  static AlertKind of(FallEvent event) => switch (event) {
    _ when event.isTest => test,
    _ when event.isMock => sample,
    _ => fall,
  };
}

String alertStatusLabel(AckState state) => switch (state) {
  AckState.none => 'Chưa xem',
  AckState.sending => 'Đã xem · Đang đồng bộ',
  AckState.pending => 'Đã xem · Chờ đồng bộ',
  AckState.confirmed => 'Đã xác nhận',
  AckState.localOnly => 'Đã xem trên điện thoại',
};
