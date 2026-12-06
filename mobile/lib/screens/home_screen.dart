import 'package:material_ui/material_ui.dart';

import '../app_controller.dart';
import 'camera_screen.dart';
import 'history_screen.dart';
import 'overview_screen.dart';
import 'settings_screen.dart';

enum _Tab {
  overview('Theo dõi', Icons.dashboard_outlined, Icons.dashboard),
  camera('Camera', Icons.videocam_outlined, Icons.videocam),
  history('Cảnh báo', Icons.notifications_outlined, Icons.notifications),
  settings('Cài đặt', Icons.settings_outlined, Icons.settings);

  const _Tab(this.label, this.icon, this.selectedIcon);
  final String label;
  final IconData icon;
  final IconData selectedIcon;
}

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key, required this.controller});
  final AppController controller;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  _Tab _tab = _Tab.overview;

  void _select(_Tab tab) {
    if (_tab == tab) return;
    FocusManager.instance.primaryFocus?.unfocus();
    setState(() => _tab = tab);
  }

  @override
  Widget build(BuildContext context) {
    final app = widget.controller;
    final alertOpen = app.showAlert;
    final canRefresh = _tab == _Tab.overview || _tab == _Tab.camera;
    return PopScope(
      canPop: alertOpen || _tab == _Tab.overview,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && !alertOpen) _select(_Tab.overview);
      },
      child: Scaffold(
        appBar: AppBar(
          title: Text(_tab == _Tab.overview ? 'ArgusMS' : _tab.label),
          actions: [
            if (canRefresh)
              IconButton(
                tooltip: app.isDemo ? 'Đổi trạng thái mẫu' : 'Làm mới',
                onPressed: app.isDemo ? app.cycleDemo : app.refresh,
                icon: const Icon(Icons.refresh),
              ),
          ],
        ),
        body: SafeArea(
          bottom: false,
          child: IndexedStack(
            index: _tab.index,
            children: [
              OverviewScreen(
                controller: app,
                openCamera: () => _select(_Tab.camera),
                openHistory: () => _select(_Tab.history),
                openSettings: () => _select(_Tab.settings),
              ),
              CameraScreen(
                controller: app,
                visible: !alertOpen && _tab == _Tab.camera,
              ),
              HistoryScreen(controller: app),
              SettingsScreen(controller: app),
            ],
          ),
        ),
        bottomNavigationBar: NavigationBar(
          height: 68,
          selectedIndex: _tab.index,
          onDestinationSelected: (index) => _select(_Tab.values[index]),
          destinations: [
            for (final tab in _Tab.values)
              NavigationDestination(
                key: ValueKey('tab-${tab.name}'),
                icon: Icon(tab.icon),
                selectedIcon: Icon(tab.selectedIcon),
                label: tab.label,
              ),
          ],
        ),
      ),
    );
  }
}
