import 'package:brvm_mobile/features/market/stock_detail_models.dart';
import 'package:brvm_mobile/features/market/stock_detail_providers.dart';
import 'package:brvm_mobile/features/market/stock_detail_screen.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_models.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_providers.dart';
import 'package:brvm_mobile/features/watchlist/watchlist_providers.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';

class _FakeWlNotifier extends WatchlistNotifier {
  String? addedSymbol;

  @override
  Future<List<WatchlistEntry>> build() async => <WatchlistEntry>[];

  @override
  Future<String?> add(String symbol) async {
    addedSymbol = symbol;
    return null;
  }
}

class _FakePfNotifier extends PortfolioNotifier {
  _FakePfNotifier(this._data);
  final PortfolioData _data;

  @override
  Future<PortfolioData> build() async => _data;
}

Map<String, dynamic> _richJson() {
  return <String, dynamic>{
    'symbol': 'SNTS',
    'period': '3M',
    'quote': <String, dynamic>{
      'symbol': 'SNTS',
      'name': 'SONATEL',
      'cours_actuel': 3990.0,
      'cours_veille': 3985.0,
      'variation_pct': 0.13,
      'volume': 78013.0,
      'capitalisation': 3990000000000.0,
    },
    'history': <Map<String, dynamic>>[
      <String, dynamic>{'date': '2026-11-01', 'price': 3800.0},
      <String, dynamic>{'date': '2026-11-15', 'price': 3900.0},
      <String, dynamic>{'date': '2026-11-30', 'price': 3990.0},
    ],
    'quote_stats': <String, dynamic>{
      'open': 3990.0, 'high': 4000.0, 'low': 3970.0, 'volume': 78013.0,
      'week_52_high': 4700.0, 'week_52_low': 2440.0, 'avg_volume_20d': 108100.0, 'per': 9.65,
    },
    'score': <String, dynamic>{
      'score': 68.5,
      'signal': 'Accumuler',
      'reasons': <String>['Tendance haussière : cours au-dessus des MM50 et MM200'],
      'technical_block': 65.0,
      'fundamental_block': 74.0,
    },
    'profile': <String, dynamic>{'company_name': 'SONATEL'},
    'dividends': <String, dynamic>{'items': <dynamic>[]},
    'news': <String, dynamic>{'items': <dynamic>[]},
    'events': <String, dynamic>{
      'items': <Map<String, dynamic>>[
        <String, dynamic>{'date': '2026-12-20', 'title': 'Fractionnement d’actions', 'url': 'https://www.brvm.org/x.pdf'},
      ],
    },
    'valuation': <String, dynamic>{
      'price': 3990.0,
      'fair_value': 4214.0,
      'fair_value_low': 3700.0,
      'fair_value_high': 4720.0,
      'upside_pct': 5.61,
      'margin_of_safety_pct': 5.3,
      'label': 'Dans sa juste valeur',
      'gauge_position': 0.546,
      'confidence': 'moyenne',
      'cost_of_equity_pct': 14.84,
      'sector': 'Télécommunications',
      'methods': <Map<String, dynamic>>[
        <String, dynamic>{'key': 'ddm', 'label': 'Dividendes actualisés (DDM + rendement)', 'value': 3038.0, 'weight': 0.35, 'detail': 'D0 = 174 FCFA'},
        <String, dynamic>{'key': 'pe', 'label': 'Multiple de bénéfices (PER)', 'value': 5069.0, 'weight': 0.4, 'detail': 'BPA = 413 FCFA'},
        <String, dynamic>{'key': 'pb', 'label': 'PBR justifié (ROE / coût du capital)', 'value': 4491.0, 'weight': 0.25, 'detail': 'ROE = 29,6 %'},
      ],
      'multiples': <String, dynamic>{'per': 9.65, 'per_sector_median': 11.94, 'pbr': 2.85, 'dividend_yield_pct': 4.36},
      'sector_comparison': <Map<String, dynamic>>[
        <String, dynamic>{'key': 'per', 'label': 'PER', 'value': 9.65, 'median': 11.94, 'rank': '1/3', 'better_than_median': true, 'unit': 'x', 'peers_count': 3, 'sector_label': 'Télécom · 3 sociétés', 'tooltip': 'PER expliqué'},
      ],
      'key_indicators': <Map<String, dynamic>>[
        <String, dynamic>{'key': 'ca_cagr3', 'label': 'Croissance du CA (3 ans)', 'value': 9.7, 'display': '9,7 %', 'status': 'good', 'category': 'growth', 'tooltip': 'TCAM du CA'},
        <String, dynamic>{'key': 'per', 'label': 'PER (multiple de bénéfices)', 'value': 9.65, 'display': '9,65x', 'status': 'good', 'category': 'valuation', 'tooltip': 'PER cours/BPA'},
      ],
      'health_summary': <String, dynamic>{'score_pct': 85.0, 'label': 'Fondamentaux solides', 'good': 15, 'neutral': 4, 'bad': 1, 'rated': 20},
      'green_flags': <String>['ROE élevé (29,6 %)'],
      'red_flags': <String>[],
      'dividend_detail': <String, dynamic>{
        'fiscal_year': 2025,
        'last_amount': 174.0,
        'yield_current_pct': 4.36,
        'payout_ratio_pct': 42.07,
        'cagr_3y_pct': 5.74,
        'never_cut': true,
        'history': <Map<String, dynamic>>[
          <String, dynamic>{'year': 2023, 'amount': 157.5, 'yield_pct': 3.9},
          <String, dynamic>{'year': 2024, 'amount': 165.5, 'yield_pct': 4.1},
          <String, dynamic>{'year': 2025, 'amount': 174.0, 'yield_pct': 4.36},
        ],
        'projected_next': <String, dynamic>{'amount': 184.0, 'yield_pct': 4.6},
      },
      'tooltips': <String, String>{'valuation': 'Explication méthode juste valeur'},
      'data_warnings': <dynamic>[],
    },
    'financials': <String, dynamic>{
      'unit': 'MFCFA',
      'has_balance_sheet': true,
      'income_statement': <String, dynamic>{
        'years': <String>['2021', '2022', '2023', '2024', '2025'],
        'rows': <Map<String, dynamic>>[
          <String, dynamic>{'key': 'revenue', 'label': "Chiffre d'affaires", 'kind': 'money', 'unit': 'MFCFA', 'values': <String, dynamic>{'2024': 1776443, '2025': 1923122}},
          <String, dynamic>{'key': 'net_income', 'label': 'Résultat net', 'kind': 'money', 'unit': 'MFCFA', 'values': <String, dynamic>{'2024': 393662, '2025': 413588}},
        ],
      },
      'balance_sheet': <String, dynamic>{
        'years': <String>['2024', '2025'],
        'rows': <Map<String, dynamic>>[
          <String, dynamic>{'key': 'equity', 'label': 'Capitaux propres', 'kind': 'money', 'unit': 'MFCFA', 'values': <String, dynamic>{'2024': 1274638, '2025': 1399263}},
        ],
      },
    },
    'technicals_detail': <String, dynamic>{
      'as_of': '2026-12-28',
      'gauges': <String, dynamic>{
        'summary': <String, dynamic>{'label': 'Haussier', 'position': 0.7, 'up': 20, 'down': 5, 'neutral': 3, 'total': 28},
        'moving_averages': <String, dynamic>{'label': 'Fortement haussier', 'position': 0.85, 'up': 12, 'down': 2, 'neutral': 1, 'total': 15},
        'oscillators': <String, dynamic>{'label': 'Neutre', 'position': 0.52, 'up': 3, 'down': 2, 'neutral': 7, 'total': 12},
      },
      'moving_averages': <Map<String, dynamic>>[
        for (var i = 0; i < 15; i++)
          <String, dynamic>{'key': 'sma_$i', 'label': 'Moy. mobile simple (${10 + i})', 'value': 3900.0 + i, 'action': 'Haussier'},
      ],
      'oscillators': <Map<String, dynamic>>[
        for (var i = 0; i < 12; i++)
          <String, dynamic>{'key': 'osc_$i', 'label': i == 0 ? 'RSI (14)' : 'Osc $i', 'value': 51.52, 'action': 'Neutre'},
        <String, dynamic>{'key': 'atr_14', 'label': 'ATR (14)', 'value': 1.2, 'action': 'Volatilité', 'display': '3,1 % (124)'},
      ],
      'stats': <String, dynamic>{},
    },
  };
}

Future<void> _scrollTo(WidgetTester tester, Finder finder) async {
  await tester.dragUntilVisible(
    finder,
    find.byType(CustomScrollView),
    const Offset(0, -260),
  );
  await tester.pumpAndSettle();
}

void main() {
  setUpAll(() async => initializeDateFormatting('fr_FR'));

  testWidgets('fiche investisseur complète : nouvelles cartes, filtres, infos et actions',
      (tester) async {
    tester.view.physicalSize = const Size(430, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final detail = SymbolDetail.fromJson('SNTS', _richJson());
    final pfData = PortfolioData(
      summary: const PortfolioSummary(totalValueFcfa: 19950.0),
      positions: const <Position>[
        Position(symbol: 'SNTS', quantity: 5, avgBuyPrice: 3800.0, totalCost: 19000.0, currentPrice: 3990.0, currentValueFcfa: 19950.0),
      ],
      sgiBreakdown: const <SgiSummary>[],
      dividends: const <DividendEntry>[DividendEntry(symbol: 'SNTS', amount: 500.0)],
    );
    final wl = _FakeWlNotifier();

    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[
          stockDetailProvider.overrideWith((ref, symbol) async => detail),
          stockHistoryProvider.overrideWith((ref, record) async => detail.history),
          watchlistProvider.overrideWith(() => wl),
          portfolioProvider.overrideWith(() => _FakePfNotifier(pfData)),
        ],
        child: const MaterialApp(home: StockDetailScreen(symbol: 'SNTS')),
      ),
    );
    await tester.pumpAndSettle();

    // Cartes du haut visibles dans la viewport initiale (avant tout scroll)
    expect(find.textContaining('Évolution sur la période'), findsOneWidget);
    expect(find.text('Estimation de juste valeur'), findsOneWidget);
    expect(find.text('Dans sa juste valeur'), findsOneWidget);

    // Watchlist star button (AppBar toujours montée)
    await tester.tap(find.byTooltip('Suivre ce titre'));
    await tester.pumpAndSettle();
    expect(wl.addedSymbol, 'SNTS');

    // Score signal français (sous la carte Juste valeur, donc scroll vers le bas)
    await _scrollTo(tester, find.text('ACCUMULER'));
    expect(find.text('ACCUMULER'), findsOneWidget);

    // Face au secteur
    await _scrollTo(tester, find.text('Face au secteur'));
    expect(find.text('1/3'), findsOneWidget);
    expect(find.text('Télécom · 3 sociétés'), findsOneWidget);

    // Indicateurs clés : filtre Valorisation
    await _scrollTo(tester, find.text('Indicateurs clés'));
    expect(find.text('C’est bon'), findsOneWidget);
    await tester.tap(find.widgetWithText(ChoiceChip, 'Valorisation'));
    await tester.pumpAndSettle();
    expect(find.text('Croissance du CA (3 ans)'), findsNothing);
    expect(find.text('PER (multiple de bénéfices)'), findsOneWidget);

    // Ma position sur ce titre
    await _scrollTo(tester, find.text('Ma position sur ce titre'));
    expect(find.text('PRU moyen'), findsOneWidget);

    // Comptes financiers : bascule Bilan & ratios
    await _scrollTo(tester, find.text('Comptes financiers'));
    await tester.tap(find.widgetWithText(ChoiceChip, 'Bilan & ratios'));
    await tester.pumpAndSettle();
    expect(find.text('Capitaux propres'), findsOneWidget);

    // Signaux techniques détaillés : expansion Oscillateurs
    await _scrollTo(tester, find.text('Signaux techniques détaillés'));
    expect(find.text('Résumé technique'), findsOneWidget);
    await tester.tap(find.text('Oscillateurs (12)'));
    await tester.pumpAndSettle();
    expect(find.text('RSI (14)'), findsOneWidget);

    // Analyse des dividendes + annonces officielles
    await _scrollTo(tester, find.text('Analyse des dividendes'));
    expect(find.text('Régularité du dividende'), findsOneWidget);

    await _scrollTo(tester, find.text('Annonces officielles'));
    expect(find.text('Fractionnement d’actions'), findsOneWidget);

    expect(tester.takeException(), isNull);
  });

  testWidgets('icône cloche AppBar ouvre l’alerte pré-remplie pour ce symbole',
      (tester) async {
    tester.view.physicalSize = const Size(430, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final detail = SymbolDetail.fromJson('SNTS', _richJson());
    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[
          stockDetailProvider.overrideWith((ref, symbol) async => detail),
          stockHistoryProvider.overrideWith((ref, record) async => detail.history),
          watchlistProvider.overrideWith(() => _FakeWlNotifier()),
          portfolioProvider.overrideWith(
              () => _FakePfNotifier(const PortfolioData(summary: PortfolioSummary(), positions: <Position>[], sgiBreakdown: <SgiSummary>[]))),
        ],
        child: const MaterialApp(home: StockDetailScreen(symbol: 'SNTS')),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byTooltip('Créer une alerte'));
    await tester.pumpAndSettle();
    expect(find.text('Nouvelle alerte'), findsOneWidget);
    expect(find.text('Type d’alerte'), findsOneWidget);
    await tester.tap(find.widgetWithText(TextButton, 'Annuler'));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  });
}
