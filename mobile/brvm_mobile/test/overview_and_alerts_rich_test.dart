import 'package:brvm_mobile/features/alerts/alerts_providers.dart';
import 'package:brvm_mobile/features/alerts/alerts_screen.dart';
import 'package:brvm_mobile/features/market/investor_models.dart';
import 'package:brvm_mobile/features/market/investor_providers.dart';
import 'package:brvm_mobile/features/market/overview_tab.dart';
import 'package:brvm_mobile/features/market/valuation_screener_screen.dart';
import 'package:brvm_mobile/features/market/market_providers.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_models.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_providers.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_screen.dart';
import 'package:brvm_mobile/features/watchlist/watchlist_providers.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/date_symbol_data_local.dart';

class _FakeWl extends WatchlistNotifier {
  @override
  Future<List<WatchlistEntry>> build() async => const <WatchlistEntry>[];
}

class _FakeAlertsRich extends AlertsNotifier {
  String? createdType;
  String? createdFreq;
  String? createdNote;
  double? createdPrice;
  String? createdSymbol;

  @override
  Future<List<PriceAlert>> build() async => <PriceAlert>[];

  @override
  Future<String?> createRich({
    required String symbol,
    double? targetPrice,
    String direction = 'above',
    String alertType = 'price',
    String frequency = 'once',
    String note = '',
    String indicator = '',
  }) async {
    createdSymbol = symbol;
    createdType = alertType;
    createdPrice = targetPrice;
    createdFreq = frequency;
    createdNote = note;
    state = AsyncData(List<PriceAlert>.of(state.valueOrNull ?? const <PriceAlert>[]));
    return null;
  }

  @override
  Future<String?> create(
      String symbol, double targetPrice, String direction) async {
    createdSymbol = symbol;
    createdType = 'price';
    createdPrice = targetPrice;
    createdFreq = 'once';
    state = AsyncData(<PriceAlert>[]);
    return null;
  }
}

MarketOverview _overviewFixture() => const MarketOverview(
      isOpen: false,
      statusLabel: 'Marché fermé',
      sessionDate: '2026-12-28',
      note: 'Marché fermé (week-end).',
      up: 2,
      down: 1,
      flat: 1,
      totalVolume: 70000,
      totalValueFcfa: 300000000,
      undervalued: <ValuationBrief>[
        ValuationBrief(symbol: 'BOAC', name: 'BOA CI', price: 10950, fairValue: 12540, upsidePct: 14.52, label: 'Plutôt sous-évaluée', gaugePosition: 0.62),
      ],
      overvalued: <ValuationBrief>[
        ValuationBrief(symbol: 'ETIT', name: 'Ecobank', price: 50, fairValue: 20, upsidePct: -60.0, label: 'Surévaluée', gaugePosition: 0.05),
      ],
      high52w: <OverviewStockRow>[
        OverviewStockRow(symbol: 'SGBC', name: 'SGBCI', price: 37140, variationPct: 0.09, week52High: 38000),
      ],
      low52w: <OverviewStockRow>[
        OverviewStockRow(symbol: 'CABC', name: 'Sicable', price: 2590, variationPct: -1.0, week52Low: 2500),
      ],
      mostActiveVolume: <OverviewStockRow>[
        OverviewStockRow(symbol: 'ETIT', name: 'Ecobank', price: 50, variationPct: 0, history: <double>[49, 50, 49]),
      ],
      mostActiveValue: <OverviewStockRow>[
        OverviewStockRow(symbol: 'SNTS', name: 'Sonatel', price: 3995, variationPct: 0.13, valueFcfa: 300000000, history: <double>[3980, 3990, 3995]),
      ],
      topGainers: <OverviewStockRow>[
        OverviewStockRow(symbol: 'SDSC', name: 'AGL', price: 2725, variationPct: 6.24),
      ],
      topLosers: <OverviewStockRow>[
        OverviewStockRow(symbol: 'CABC', name: 'Sicable', price: 2590, variationPct: -1.0),
      ],
      dividendTopYields: <DividendYieldRow>[
        DividendYieldRow(symbol: 'SPHC', name: 'SAPH', dividendYieldPct: 5.7, dividendPerShare: 430),
      ],
    );

void main() {
  setUpAll(() async => initializeDateFormatting('fr_FR'));

  testWidgets('Aperçu : cartes, toggles et navigation vers le screener / détail',
      (tester) async {
    tester.view.physicalSize = const Size(430, 932);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final router = GoRouter(
      initialLocation: '/',
      routes: <RouteBase>[
        GoRoute(path: '/', builder: (_, _) => const Scaffold(body: MarketOverviewTab())),
        GoRoute(
          path: '/marche/symbol/:symbol',
          builder: (_, state) =>
              Text('DETAIL:${state.pathParameters['symbol']}'),
        ),
        GoRoute(
          path: '/marche/valorisation',
          builder: (_, state) => ValuationScreenerScreen(
            initialFilter: state.uri.queryParameters['filter'] ?? 'all',
          ),
        ),
        GoRoute(
          path: '/marche/dividendes',
          builder: (_, _) => const Text('DIVIDENDS_PAGE'),
        ),
        GoRoute(
          path: '/outils/simulateurs',
          builder: (_, _) => const Text('SIMULATORS_PAGE'),
        ),
      ],
    );

    final seenCalls = <(String, String)>[];

    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[
          marketOverviewProvider.overrideWith((ref) async => _overviewFixture()),
          watchlistProvider.overrideWith(() => _FakeWl()),
          valuationScreenerProvider.overrideWith((ref, params) async {
            seenCalls.add(params);
            return const <ValuationBrief>[
              ValuationBrief(symbol: 'BOAC', name: 'BOA CI', price: 10950, fairValue: 12540, upsidePct: 14.5, label: 'Plutôt sous-évaluée', gaugePosition: 0.62),
            ];
          }),
        ],
        child: MaterialApp.router(routerConfig: router),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Sous-évaluées'), findsWidgets);
    await tester.dragUntilVisible(find.text('Top 52 semaines'), find.byType(ListView).first, const Offset(0, -250));
    await tester.pumpAndSettle();
    expect(find.text('Plus actifs du jour'), findsOneWidget);
    await tester.dragUntilVisible(find.text('Outils de l’investisseur'), find.byType(ListView).first, const Offset(0, -250));
    await tester.pumpAndSettle();
    expect(find.text('Outils de l’investisseur'), findsOneWidget);
    // Retour en haut de liste pour tester la carte de valorisation
    await tester.drag(find.byType(ListView).first, const Offset(0, 8000));
    await tester.pumpAndSettle();

    // Toggle Surévaluées dans la carte de valorisation
    final buttons = find.widgetWithText(InkWell, 'Surévaluées');
    await tester.tap(buttons.first);
    await tester.pumpAndSettle();
    expect(find.text('-60 %'), findsOneWidget);

    // Voir plus -> screener
    await tester.tap(find.text('Voir plus').first);
    await tester.pumpAndSettle();
    expect(find.text('Justes valeurs & valorisation'), findsOneWidget);
    expect(seenCalls, isNotEmpty);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Alerte RSI en fréquence quotidienne avec note : createRich appelé',
      (tester) async {
    final notifier = _FakeAlertsRich();
    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[
          alertsProvider.overrideWith(() => notifier),
          watchlistProvider.overrideWith(() => _FakeWl()),
          allSymbolsProvider.overrideWithValue(const AsyncData<List<String>>(['SNTS'])),
          quoteProvider.overrideWith((ref, symbol) async => 3990.0),
        ],
        child: const MaterialApp(home: AlertsScreen()),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Nouvelle alerte'));
    await tester.pumpAndSettle();

    // Sélection du symbole SNTS dans le menu déroulant
    await tester.tap(find.descendant(
      of: find.byType(DropdownMenu<String>),
      matching: find.byType(EditableText),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.text('SNTS').last);
    await tester.pumpAndSettle();

    await tester.tap(find.widgetWithText(ChoiceChip, 'RSI'));
    await tester.pumpAndSettle();

    // Prix pré-rempli à 70 pour RSI
    final field = tester.widget<TextFormField>(
        find.byKey(const Key('alert-price-field')));
    expect(field.controller!.text, '70');

    await tester.ensureVisible(find.text('À chaque fois · max 1×/jour'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('À chaque fois · max 1×/jour'));
    await tester.pumpAndSettle();
    await tester.enterText(
        find.widgetWithText(TextFormField, 'Note (facultatif)'), 'Prise de bénéfices');
    await tester.pumpAndSettle();

    await tester.tap(find.widgetWithText(FilledButton, 'Créer'));
    await tester.pumpAndSettle();

    expect(notifier.createdSymbol, 'SNTS');
    expect(notifier.createdType, 'rsi');
    expect(notifier.createdPrice, 70.0);
    expect(notifier.createdFreq, 'daily');
    expect(notifier.createdNote, 'Prise de bénéfices');
    expect(find.byType(AlertDialog), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Portefeuille : performance du jour et masquage œil des montants',
      (tester) async {
    tester.view.physicalSize = const Size(420, 1600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final pfData = PortfolioData(
      summary: const PortfolioSummary(
        totalValueFcfa: 152000.0,
        totalCostFcfa: 138000.0,
        gainLossFcfa: 14000.0,
        gainLossPct: 10.14,
        totalGainLossFcfa: 14000.0,
        totalGainLossPct: 10.14,
        gainLossTodayFcfa: 12000.0,
        gainLossTodayPct: 8.57,
        positionsCount: 2,
      ),
      positions: const <Position>[],
      sgiBreakdown: const <SgiSummary>[],
      analytics: const PortfolioAnalytics(
        sectorBreakdown: <SectorWeight>[SectorWeight(sector: 'BANQUES', weightPct: 72.3, valueFcfa: 110000)],
        concentrationLabel: 'Concentré',
        topPositionSymbol: 'BOAC',
        top1WeightPct: 72.3,
        estDividendYieldPct: 6.2,
        estAnnualDividendsFcfa: 9424.0,
      ),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[
          portfolioRepositoryProvider.overrideWithValue(_FakePfRepo(pfData)),
        ],
        child: const MaterialApp(home: PortfolioScreen()),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));

    expect(find.text('Performance du jour'), findsOneWidget);
    expect(find.text('Diversification & rendement'), findsOneWidget);

    // Masquage via l'icône œil
    await tester.tap(find.byTooltip('Masquer les montants'));
    await tester.pumpAndSettle();
    expect(find.text('••••••'), findsWidgets);
    expect(find.text('152 000 FCFA'), findsNothing);

    await tester.tap(find.byTooltip('Afficher les montants'));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  });
}

class _FakePfRepo implements PortfolioRepository {
  _FakePfRepo(this._data);
  final PortfolioData _data;

  @override
  Future<PortfolioData> get({String? sgi}) async => _data;

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}
