import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'app_controller.dart';
import 'screens/home_screen.dart';
import 'screens/alert_screen.dart';
import 'screens/pair_screen.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const ArgusApp());
}

class ArgusApp extends StatefulWidget {
  const ArgusApp({super.key, this.controller, this.initialize = true});
  final AppController? controller;
  final bool initialize;

  @override
  State<ArgusApp> createState() => _ArgusAppState();
}

class _ArgusAppState extends State<ArgusApp> with WidgetsBindingObserver {
  late final AppController controller;

  @override
  void initState() {
    super.initState();
    controller = widget.controller ?? AppController();
    WidgetsBinding.instance.addObserver(this);
    if (widget.initialize) unawaited(controller.initialize());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Permission dialogs may cause inactive. Pause only on actual background.
    if (state == AppLifecycleState.resumed) controller.setForeground(true);
    if (state == AppLifecycleState.hidden ||
        state == AppLifecycleState.paused ||
        state == AppLifecycleState.detached) {
      controller.setForeground(false);
    }
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'ArgusMS',
    debugShowCheckedModeBanner: false,
    theme: ThemeData(
      colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xff176858)),
      useMaterial3: true,
    ),
    home: AnimatedBuilder(
      animation: controller,
      builder: (context, _) {
        if (controller.loading) {
          return const Scaffold(
            body: Center(child: CircularProgressIndicator()),
          );
        }
        if (!controller.hasSession) return PairScreen(controller: controller);
        final alertOpen = controller.showAlert;
        return Stack(
          fit: StackFit.expand,
          children: [
            Offstage(
              offstage: alertOpen,
              child: TickerMode(
                enabled: !alertOpen,
                child: ExcludeFocus(
                  excluding: alertOpen,
                  child: HomeScreen(controller: controller),
                ),
              ),
            ),
            if (alertOpen) AlertScreen(controller: controller),
          ],
        );
      },
    ),
  );

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    if (widget.controller == null) controller.dispose();
    super.dispose();
  }
}
