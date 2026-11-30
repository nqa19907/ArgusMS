import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/widgets/camera_form.dart';

void main() {
  testWidgets(
    'RTSP input is hidden and cleared only after accepted submission',
    (tester) async {
      var submissions = 0;
      final reply = Completer<bool>();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: CameraForm(
                busy: false,
                onSubmit: (url, label) {
                  submissions++;
                  expect(url, 'rtsp://user:pass@camera:554/live');
                  return reply.future;
                },
              ),
            ),
          ),
        ),
      );
      final field = find.byType(TextFormField).last;
      final editable = find.descendant(
        of: field,
        matching: find.byType(EditableText),
      );
      expect(tester.widget<EditableText>(editable).obscureText, true);
      await tester.enterText(field, 'rtsp://user:pass@camera:554/live');
      await tester.ensureVisible(find.text('Kết nối camera'));
      await tester.tap(find.text('Kết nối camera'));
      await tester.pump();
      expect(submissions, 1);
      reply.complete(true);
      await tester.pumpAndSettle();
      expect(tester.widget<EditableText>(editable).controller.text, isEmpty);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );
}
