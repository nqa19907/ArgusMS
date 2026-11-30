import 'package:material_ui/material_ui.dart';

import '../config.dart';

class CameraForm extends StatefulWidget {
  const CameraForm({super.key, required this.busy, required this.onSubmit});
  final bool busy;
  final Future<bool> Function(String url, String label) onSubmit;
  @override
  State<CameraForm> createState() => _CameraFormState();
}

class _CameraFormState extends State<CameraForm> {
  final _form = GlobalKey<FormState>();
  final _url = TextEditingController();
  final _label = TextEditingController(text: 'Phòng khách');
  bool _showUrl = false;
  @override
  void dispose() {
    _url.dispose();
    _label.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (widget.busy || !(_form.currentState?.validate() ?? false)) return;
    final accepted = await widget.onSubmit(_url.text, _label.text);
    if (!mounted) return;
    if (accepted) {
      _url.clear();
      setState(() => _showUrl = false);
    }
  }

  @override
  Widget build(BuildContext context) => Form(
    key: _form,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        TextFormField(
          controller: _label,
          enabled: !widget.busy,
          maxLength: 128,
          decoration: const InputDecoration(
            labelText: 'Nhãn camera',
            border: OutlineInputBorder(),
          ),
          validator: (value) => value == null || value.trim().isEmpty
              ? 'Nhập nhãn camera.'
              : null,
        ),
        const SizedBox(height: 12),
        TextFormField(
          controller: _url,
          enabled: !widget.busy,
          obscureText: !_showUrl,
          autocorrect: false,
          enableSuggestions: false,
          enableIMEPersonalizedLearning: false,
          decoration: InputDecoration(
            labelText: 'URL RTSP',
            errorMaxLines: 4,
            hintText: 'rtsp://host:554/path',
            helperText: 'URL có thể chứa mật khẩu. Chỉ gửi tới backend đã ghép; không lưu URL trên app.',
            helperMaxLines: 3,
            border: const OutlineInputBorder(),
            suffixIcon: IconButton(
              onPressed: () => setState(() => _showUrl = !_showUrl),
              tooltip: _showUrl ? 'Ẩn URL' : 'Hiện URL',
              icon: Icon(_showUrl ? Icons.visibility_off : Icons.visibility),
            ),
          ),
          validator: (value) {
            try {
              validateRtspUrl(value ?? '');
              return null;
            } on FormatException catch (e) {
              return e.message;
            }
          },
        ),
        const SizedBox(height: 12),
        FilledButton.icon(
          onPressed: widget.busy ? null : _submit,
          icon: const Icon(Icons.videocam_outlined),
          label: Text(widget.busy ? 'Đang gửi cấu hình…' : 'Kết nối camera'),
        ),
      ],
    ),
  );
}
