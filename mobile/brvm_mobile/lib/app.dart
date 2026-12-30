import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'core/config.dart';
import 'core/providers.dart';
import 'core/push_service.dart';
import 'core/theme_provider.dart';
import 'features/auth/identifier_screen.dart';
import 'features/chat/chat_screen.dart';
import 'features/chat/conversations_screen.dart';
import 'features/market/article_screen.dart';
import 'features/market/bond_detail_screen.dart';
import 'features/market/broker_detail_screen.dart';
import 'features/market/market_screen.dart';
import 'features/market/stock_detail_screen.dart';
import 'features/market/valuation_screener_screen.dart';
import 'features/market/dividends_screen.dart';
import 'features/market/stock_compare_screen.dart';
import 'features/market/market_heatmap_screen.dart';
import 'features/learn/learn_screen.dart';
import 'features/notifications/notifications_screen.dart';
import 'features/sgi/sgi_ranking_screen.dart';
import 'features/tools/simulators_screen.dart';
import 'features/portfolio/portfolio_import_screen.dart';
import 'features/portfolio/portfolio_screen.dart';
import 'features/settings/settings_screen.dart';
import 'features/settings/terms_screen.dart';
import 'features/sgi/sgi_screen.dart';
import 'features/subscription/subscription_screen.dart';
import 'features/updates/app_update_models.dart';
import 'features/updates/app_update_providers.dart';
import 'features/updates/update_dialog.dart';

/// Palette « fintech futuriste » : fond bleu nuit profond, émeraude vive,
/// accent doré. Le thème sombre est le thème par défaut.
class AppPalette {
  const AppPalette._();

  static const emerald = Color(0xFF00C896);
  static const emeraldLight = Color(0xFF10B981);
  static const gold = Color(0xFFD4A94E);

  static const darkScaffold = Color(0xFF0A0E14);
  static const darkSurface = Color(0xFF0D1117);
  static const darkCard = Color(0xFF141C28);
  static const darkOnSurface = Color(0xFFE6EDF3);

  static const lightScaffold = Color(0xFFF5F7FA);
  static const lightCard = Color(0xFFFFFFFF);
  static const lightBorder = Color(0xFFE2E8F0);
}

/// Thème Material 3 : fintech futuriste mais sobre et professionnel.
ThemeData _buildTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final scheme =
      ColorScheme.fromSeed(
        seedColor: AppPalette.emeraldLight,
        brightness: brightness,
      ).copyWith(
        primary: dark ? AppPalette.emerald : AppPalette.emeraldLight,
        onPrimary: dark ? const Color(0xFF03231A) : Colors.white,
        secondary: AppPalette.gold,
        onSecondary: dark ? const Color(0xFF2A1E06) : const Color(0xFF3B2B07),
        surface: dark ? AppPalette.darkSurface : Colors.white,
        onSurface: dark ? AppPalette.darkOnSurface : const Color(0xFF16202B),
        surfaceContainerHighest: dark
            ? const Color(0xFF182233)
            : const Color(0xFFE9EEF4),
        // Accent tertiaire (bleu-cyan) : dividendes, détails de graphiques,
        // liens — complète le duo émeraude/doré (ref. new-design-ref).
        tertiary: dark ? const Color(0xFF5CC8F0) : const Color(0xFF0284C7),
        onTertiary: dark ? const Color(0xFF06202B) : Colors.white,
        // Textes secondaires : contrastes ≥ 4,5:1 sur les surfaces sombres.
        onSurfaceVariant: dark
            ? const Color(0xFF9BA7B8)
            : const Color(0xFF57657A),
        outline: dark ? const Color(0xFF5C6675) : const Color(0xFF8A97A8),
        outlineVariant: dark ? const Color(0xFF3A4352) : AppPalette.lightBorder,
        error: dark ? const Color(0xFFFF6E63) : const Color(0xFFD23B31),
      );

  final cardColor = dark ? AppPalette.darkCard : AppPalette.lightCard;
  final borderColor = scheme.outlineVariant;

  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: dark
        ? AppPalette.darkScaffold
        : AppPalette.lightScaffold,
    appBarTheme: AppBarTheme(
      centerTitle: false,
      backgroundColor: Colors.transparent,
      scrolledUnderElevation: 0,
      surfaceTintColor: Colors.transparent,
      foregroundColor: scheme.onSurface,
      systemOverlayStyle: dark
          ? SystemUiOverlayStyle.light
          : SystemUiOverlayStyle.dark,
    ),
    cardTheme: CardThemeData(
      elevation: 0,
      color: cardColor,
      clipBehavior: Clip.antiAlias,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(color: borderColor.withValues(alpha: 0.75)),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size.fromHeight(48),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
      ),
    ),
    chipTheme: ChipThemeData(
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
      side: BorderSide(color: borderColor),
      backgroundColor: scheme.surfaceContainerHighest,
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: scheme.surfaceContainerHighest.withValues(alpha: 0.5),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(14),
        borderSide: BorderSide(color: borderColor),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(14),
        borderSide: BorderSide(color: borderColor),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(14),
        borderSide: BorderSide(color: scheme.primary, width: 1.6),
      ),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: cardColor,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
    ),
    // TabBar « pilule » : indicateur émeraude plein, libellés non sélectionnés
    // atténués — aligné sur les onglets à soulignement des références.
    tabBarTheme: TabBarThemeData(
      indicatorSize: TabBarIndicatorSize.label,
      labelColor: scheme.primary,
      unselectedLabelColor: scheme.onSurfaceVariant,
      indicatorColor: scheme.primary,
      labelStyle: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13),
      unselectedLabelStyle: const TextStyle(
        fontWeight: FontWeight.w500,
        fontSize: 13,
      ),
      dividerColor: Colors.transparent,
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: (dark ? AppPalette.darkSurface : Colors.white)
          .withValues(alpha: 0.92),
      indicatorColor: scheme.primary.withValues(alpha: dark ? 0.22 : 0.16),
      labelTextStyle: WidgetStateProperty.resolveWith(
        (states) => TextStyle(
          fontWeight: states.contains(WidgetState.selected)
              ? FontWeight.w600
              : FontWeight.w400,
          fontSize: 12,
        ),
      ),
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
    ),
  );
}

/// Notifie go_router des changements d'état d'authentification.
class _AuthRefreshNotifier extends ChangeNotifier {
  _AuthRefreshNotifier(Ref ref) {
    ref.listen(authStateProvider, (_, _) => notifyListeners());
  }
}

final routerProvider = Provider<GoRouter>((ref) {
  final refresh = _AuthRefreshNotifier(ref);
  ref.onDispose(refresh.dispose);
  return GoRouter(
    initialLocation: '/splash',
    refreshListenable: refresh,
    redirect: (context, state) {
      final auth = ref.read(authStateProvider);
      final location = state.matchedLocation;
      final onAuthRoute = location.startsWith('/auth');
      final onSplash = location == '/splash';
      // Pendant la restauration de la session : écran de chargement dédié
      // (évite le flash de l'onglet chat avant la redirection).
      if (auth is AuthLoading) return onSplash ? null : '/splash';
      if (auth is! AuthAuthenticated && !onAuthRoute) {
        return '/auth/identifier';
      }
      if (auth is AuthAuthenticated && (onAuthRoute || onSplash)) {
        return '/chat';
      }
      return null;
    },
    routes: <RouteBase>[
      GoRoute(
        path: '/splash',
        builder: (context, state) => const SplashScreen(),
      ),
      GoRoute(
        path: '/auth/identifier',
        builder: (context, state) => const IdentifierScreen(),
      ),
      GoRoute(
        path: '/outils/simulateurs',
        builder: (context, state) => SimulatorsScreen(
          initialTab: state.uri.queryParameters['tab'] ?? 'patrimoine',
        ),
      ),
      GoRoute(
        path: '/notifications',
        builder: (context, state) => const NotificationsScreen(),
      ),
      GoRoute(
        path: '/apprendre',
        builder: (context, state) => const LearnScreen(),
      ),
      GoRoute(
        path: '/apprendre/article',
        builder: (context, state) =>
            LearnArticleScreen(slug: state.uri.queryParameters['slug'] ?? ''),
      ),
      StatefulShellRoute.indexedStack(
        builder: (context, state, navigationShell) =>
            HomeShell(navigationShell: navigationShell),
        branches: <StatefulShellBranch>[
          StatefulShellBranch(
            routes: <RouteBase>[
              // Onglet Chat : conversation vierge par défaut (icône
              // « Historique » dans l'AppBar pour la liste).
              GoRoute(
                path: '/chat',
                builder: (context, state) => const ChatScreen(),
              ),
              GoRoute(
                path: '/chat/historique',
                builder: (context, state) => const ConversationsScreen(),
              ),
              GoRoute(
                path: '/chat/thread/:threadId',
                builder: (context, state) =>
                    ChatScreen(threadId: state.pathParameters['threadId']),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: <RouteBase>[
              GoRoute(
                path: '/marche',
                builder: (context, state) => const MarketScreen(),
              ),
              GoRoute(
                path: '/marche/symbol/:symbol',
                builder: (context, state) => StockDetailScreen(
                  symbol: state.pathParameters['symbol'] ?? '',
                ),
              ),
              GoRoute(
                path: '/marche/obligation/:symbol',
                builder: (context, state) => BondDetailScreen(
                  symbol: state.pathParameters['symbol'] ?? '',
                ),
              ),
              GoRoute(
                path: '/marche/valorisation',
                builder: (context, state) => ValuationScreenerScreen(
                  initialFilter: state.uri.queryParameters['filter'] ?? 'all',
                  initialSort: state.uri.queryParameters['sort'] ?? 'upside',
                ),
              ),
              GoRoute(
                path: '/marche/dividendes',
                builder: (context, state) => const DividendCalendarScreen(),
              ),
              GoRoute(
                path: '/marche/comparer',
                builder: (context, state) => StockCompareScreen(
                  initialSymbol: state.uri.queryParameters['symbol'],
                ),
              ),
              GoRoute(
                path: '/marche/heatmap',
                builder: (context, state) => const MarketHeatmapScreen(),
              ),
              GoRoute(
                path: '/marche/actualite',
                builder: (context, state) =>
                    ArticleScreen(url: state.uri.queryParameters['url'] ?? ''),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: <RouteBase>[
              GoRoute(
                path: '/sgi',
                builder: (context, state) => const SgiScreen(),
              ),
              GoRoute(
                path: '/sgi/courtier/:id',
                builder: (context, state) => BrokerDetailScreen(
                  id: int.tryParse(state.pathParameters['id'] ?? '') ?? 0,
                ),
              ),
              GoRoute(
                path: '/sgi/classement',
                builder: (context, state) => const SgiRankingScreen(),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: <RouteBase>[
              GoRoute(
                path: '/portefeuille',
                builder: (context, state) => const PortfolioScreen(),
              ),
              GoRoute(
                path: '/portefeuille/form',
                builder: (context, state) => const PositionFormScreen(),
              ),
              GoRoute(
                path: '/portefeuille/importer',
                builder: (context, state) => const PortfolioImportScreen(),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: <RouteBase>[
              GoRoute(
                path: '/moi',
                builder: (context, state) => const SettingsScreen(),
              ),
              GoRoute(
                path: '/moi/conditions',
                builder: (context, state) => const TermsScreen(),
              ),
              GoRoute(
                path: '/moi/abonnement',
                builder: (context, state) => const SubscriptionScreen(),
              ),
            ],
          ),
        ],
      ),
    ],
  );
});

/// Coquille principale : barre de navigation inférieure (5 onglets).
class HomeShell extends ConsumerStatefulWidget {
  const HomeShell({super.key, required this.navigationShell});

  final StatefulNavigationShell navigationShell;

  static const _destinations = <_Destination>[
    _Destination('Chat', Icons.chat_bubble_outline, Icons.chat_bubble),
    _Destination(
      'Marché',
      Icons.candlestick_chart_outlined,
      Icons.candlestick_chart,
    ),
    _Destination('SGI', Icons.business_outlined, Icons.business),
    _Destination('Portefeuille', Icons.pie_chart_outline, Icons.pie_chart),
    _Destination('Moi', Icons.person_outline, Icons.person),
  ];

  @override
  ConsumerState<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends ConsumerState<HomeShell> {
  /// L'invite de mise à jour ne s'affiche qu'une fois par lancement,
  /// quel que soit l'onglet visité.
  bool _updatePromptShown = false;

  void _onTap(int index) => widget.navigationShell.goBranch(
    index,
    initialLocation: index == widget.navigationShell.currentIndex,
  );

  Widget _buildDestination(int index, _Destination d) {
    if (d.label != 'Moi') {
      return NavigationDestination(
        icon: Icon(d.icon),
        selectedIcon: Icon(d.selectedIcon),
        label: d.label,
      );
    }
    final unread = ref.watch(unreadNotificationsCountProvider);
    return NavigationDestination(
      icon: Badge.count(
        count: unread,
        isLabelVisible: unread > 0,
        child: Icon(d.icon),
      ),
      selectedIcon: Badge.count(
        count: unread,
        isLabelVisible: unread > 0,
        child: Icon(d.selectedIcon),
      ),
      label: d.label,
    );
  }

  @override
  Widget build(BuildContext context) {
    ref.listen<AsyncValue<AppUpdate?>>(availableUpdateProvider, (
      previous,
      next,
    ) {
      final update = next.valueOrNull;
      if (update == null || _updatePromptShown) return;
      _updatePromptShown = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        showDialog<void>(
          context: context,
          builder: (context) => UpdateAvailableDialog(update: update),
        );
      });
    });
    return Scaffold(
      body: widget.navigationShell,
      bottomNavigationBar: NavigationBar(
        selectedIndex: widget.navigationShell.currentIndex,
        onDestinationSelected: _onTap,
        destinations: <Widget>[
          for (var i = 0; i < HomeShell._destinations.length; i++)
            _buildDestination(i, HomeShell._destinations[i]),
        ],
      ),
    );
  }
}

class _Destination {
  const _Destination(this.label, this.icon, this.selectedIcon);

  final String label;
  final IconData icon;
  final IconData selectedIcon;
}

class KoraApp extends ConsumerStatefulWidget {
  const KoraApp({super.key});

  @override
  ConsumerState<KoraApp> createState() => _KoraAppState();
}

class _KoraAppState extends ConsumerState<KoraApp> {
  @override
  void initState() {
    super.initState();
    // Navigation sur ouverture d'une notification push (deep link simple).
    PushService.instance.onNavigate = (tab) {
      final router = ref.read(routerProvider);
      const valid = <String>{'chat', 'marche', 'sgi', 'portefeuille', 'moi'};
      router.go(valid.contains(tab) ? '/$tab' : '/chat');
    };
  }

  @override
  Widget build(BuildContext context) {
    final router = ref.watch(routerProvider);
    // Réglage utilisateur (Compte → Apparence) ; défaut : sombre.
    final themeMode = ref.watch(themeModeProvider).value ?? ThemeMode.dark;
    return MaterialApp.router(
      title: AppConfig.appName,
      debugShowCheckedModeBanner: false,
      theme: _buildTheme(Brightness.light),
      darkTheme: _buildTheme(Brightness.dark),
      themeMode: themeMode,
      locale: const Locale('fr', 'FR'),
      supportedLocales: const <Locale>[Locale('fr', 'FR'), Locale('en')],
      localizationsDelegates: const <LocalizationsDelegate<dynamic>>[
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      routerConfig: router,
      builder: (context, child) {
        final dark = Theme.of(context).brightness == Brightness.dark;
        return AnnotatedRegion<SystemUiOverlayStyle>(
          value: dark ? SystemUiOverlayStyle.light : SystemUiOverlayStyle.dark,
          child: child ?? const SizedBox.shrink(),
        );
      },
    );
  }
}

/// Écran de démarrage affiché pendant la restauration de la session
/// (état AuthLoading) : logo + indicateur de progression.
class SplashScreen extends StatelessWidget {
  const SplashScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            Icon(
              Icons.candlestick_chart,
              size: 64,
              color: theme.colorScheme.primary,
            ),
            const SizedBox(height: 16),
            Text(
              'Kora Bourse',
              style: theme.textTheme.headlineMedium?.copyWith(
                fontWeight: FontWeight.bold,
              ),
            ),
            const SizedBox(height: 24),
            const CircularProgressIndicator(),
          ],
        ),
      ),
    );
  }
}
