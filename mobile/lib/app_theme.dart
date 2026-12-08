import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

final ThemeData argusLightTheme = _buildLightTheme();

ThemeData _buildLightTheme() {
  const accent = Color(0xff0065d0);
  const canvas = Color(0xfff2f2f7);
  const ink = Color(0xff1c1c1e);
  const muted = Color(0xff53535f);
  const line = Color(0xffdedee6);
  const blueTint = Color(0xffe7f1ff);

  final colors = ColorScheme.fromSeed(seedColor: accent).copyWith(
    primary: accent,
    onPrimary: Colors.white,
    primaryContainer: blueTint,
    onPrimaryContainer: const Color(0xff004a9e),
    secondaryContainer: blueTint,
    onSecondaryContainer: ink,
    surface: Colors.white,
    surfaceContainerLowest: Colors.white,
    surfaceContainerLow: Colors.white,
    surfaceContainer: const Color(0xfff7f7fa),
    surfaceContainerHigh: canvas,
    surfaceContainerHighest: const Color(0xffe9e9ef),
    onSurface: ink,
    onSurfaceVariant: muted,
    outline: const Color(0xff73737e),
    outlineVariant: line,
    surfaceTint: Colors.transparent,
  );
  final base = ThemeData(useMaterial3: true, colorScheme: colors);
  final inputShape = OutlineInputBorder(
    borderRadius: BorderRadius.circular(12),
    borderSide: const BorderSide(color: line),
  );

  return base.copyWith(
    scaffoldBackgroundColor: canvas,
    textTheme: base.textTheme.copyWith(
      headlineSmall: base.textTheme.headlineSmall?.copyWith(
        fontWeight: FontWeight.w700,
        letterSpacing: -0.35,
      ),
      titleMedium: base.textTheme.titleMedium?.copyWith(
        fontWeight: FontWeight.w600,
      ),
    ),
    appBarTheme: const AppBarThemeData(
      backgroundColor: canvas,
      foregroundColor: ink,
      elevation: 0,
      scrolledUnderElevation: 0,
      systemOverlayStyle: SystemUiOverlayStyle.dark,
      titleTextStyle: TextStyle(
        color: ink,
        fontSize: 23,
        fontWeight: FontWeight.w700,
        letterSpacing: -0.4,
      ),
    ),
    cardTheme: const CardThemeData(
      color: Colors.white,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.all(Radius.circular(16)),
      ),
    ),
    dividerTheme: const DividerThemeData(color: line, thickness: 1),
    inputDecorationTheme: InputDecorationThemeData(
      filled: true,
      fillColor: Colors.white,
      border: inputShape,
      enabledBorder: inputShape,
      focusedBorder: inputShape.copyWith(
        borderSide: const BorderSide(color: accent, width: 2),
      ),
      errorBorder: inputShape.copyWith(
        borderSide: BorderSide(color: colors.error),
      ),
      focusedErrorBorder: inputShape.copyWith(
        borderSide: BorderSide(color: colors.error, width: 2),
      ),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: Colors.white,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      indicatorColor: blueTint,
      iconTheme: WidgetStateProperty.resolveWith(
        (states) => IconThemeData(
          color: states.contains(WidgetState.selected) ? accent : muted,
        ),
      ),
      labelTextStyle: WidgetStateProperty.resolveWith(
        (states) => TextStyle(
          color: states.contains(WidgetState.selected) ? accent : muted,
          fontSize: 12,
          fontWeight: FontWeight.w600,
        ),
      ),
    ),
  );
}
