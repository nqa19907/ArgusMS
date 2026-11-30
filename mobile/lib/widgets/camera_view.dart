import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../models.dart';
import '../services/camera_preview.dart';

class CameraView extends StatefulWidget {
  const CameraView({
    super.key,
    required this.session,
    required this.active,
    required this.onUnauthorized,
    this.backendFrameAgeMs,
    this.statusReceivedAt,
    this.previewFactory,
  });
  final PairingSession session;
  final bool active;
  final VoidCallback onUnauthorized;
  final int? backendFrameAgeMs;
  final DateTime? statusReceivedAt;
  final CameraPreview Function()? previewFactory;
  @override
  State<CameraView> createState() => _CameraViewState();
}

class _CameraViewState extends State<CameraView> {
  late final CameraPreview preview;
  Timer? _clock;
  @override
  void initState() {
    super.initState();
    preview =
        widget.previewFactory?.call() ??
        CameraPreview(onUnauthorized: widget.onUnauthorized);
    preview.addListener(_changed);
    _sync();
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  void _sync() {
    _clock?.cancel();
    if (widget.active) {
      preview.start(widget.session);
      _clock = Timer.periodic(const Duration(seconds: 1), (_) => _changed());
    } else {
      preview.stop();
    }
  }

  @override
  void didUpdateWidget(CameraView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.active != widget.active ||
        oldWidget.session != widget.session) {
      _sync();
    }
  }

  @override
  void dispose() {
    _clock?.cancel();
    preview.removeListener(_changed);
    preview.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final frame = preview.frame;
    final now = DateTime.now();
    final stale = previewIsStale(
      now: now,
      receivedAt: preview.receivedAt,
      backendFrameAgeMs: widget.backendFrameAgeMs,
      statusReceivedAt: widget.statusReceivedAt,
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text('Ảnh cập nhật chậm · tối đa khoảng 1 ảnh/giây'),
        const SizedBox(height: 8),
        ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: AspectRatio(
            aspectRatio: 16 / 9,
            child: ColoredBox(
              color: Colors.black87,
              child: frame == null
                  ? Center(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Text(
                          !widget.active
                              ? 'Khung xem đang tạm dừng.'
                              : preview.message ?? 'Đang chờ ảnh camera…',
                          textAlign: TextAlign.center,
                          style: const TextStyle(color: Colors.white),
                        ),
                      ),
                    )
                  : Image.memory(
                      frame,
                      fit: BoxFit.contain,
                      gaplessPlayback: true,
                      errorBuilder: (_, _, _) => const Center(
                        child: Text(
                          'Không giải mã được ảnh.',
                          style: TextStyle(color: Colors.white),
                        ),
                      ),
                    ),
            ),
          ),
        ),
        if (preview.loading && frame == null && widget.active)
          const LinearProgressIndicator(),
        if (!widget.active)
          const Text(
            'Đã ngắt tải ảnh trên app; backend vẫn tiếp tục giám sát.',
          ),
        if (frame != null &&
            (stale || preview.message != null || !widget.active))
          const Text(
            'Ảnh có thể đã cũ. Không dùng khung hình này để kết luận giám sát đang hoạt động.',
          ),
        if (preview.message != null && frame != null) Text(preview.message!),
        if (preview.receivedAt != null)
          Text('Lần tải ảnh: ${preview.receivedAt!.toLocal()}'),
      ],
    );
  }
}
