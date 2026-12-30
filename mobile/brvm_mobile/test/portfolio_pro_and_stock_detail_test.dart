import 'package:brvm_mobile/core/api_client.dart';
import 'package:brvm_mobile/core/token_storage.dart';
import 'package:brvm_mobile/features/market/stock_detail_models.dart';
import 'package:brvm_mobile/features/market/stock_detail_providers.dart';
import 'package:brvm_mobile/features/market/stock_detail_screen.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_models.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_pro_models.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_pro_providers.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_pro_tabs.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_providers.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_screen.dart';
import 'package:brvm_mobile/features/watchlist/watchlist_providers.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/date_symbol_data_local.dart';

Map<String, dynamic> _overviewJson() => <String, dynamic>{
  'account': 'Principal',
  'accounts': <Map<String, dynamic>>[
    <String, dynamic>{
      'name': 'Principal',
      'positions_count': 1,
      'current_value_fcfa': 200000,
    },
    <String, dynamic>{
      'name': 'Simulation',
      'is_virtual': true,
      'positions_count': 0,
      'current_value_fcfa': 0,
    },
  ],
  'positions': <Map<String, dynamic>>[
    <String, dynamic>{
      'symbol': 'NTLC',
      'sgi': 'Non affecté',
      'sector': 'CONSO',
      'quantity': 10,
      'avg_buy_price': 15000,
      'total_cost': 150000,
      'current_price': 20000,
      'current_value_fcfa': 200000,
      'gain_loss_fcfa': 50000,
      'gain_loss_pct': 33.3,
      'weight_pct': 100,
    },
  ],
  'summary': <String, dynamic>{
    'total_value_fcfa': 200000,
    'cash_balance_fcfa': 800000,
    'total_cost_fcfa': 150000,
  },
  'performance': <String, dynamic>{
    'gross': <String, dynamic>{
      'unrealized_pl_fcfa': 50000,
      'realized_pl_fcfa': 12000,
      'dividends_received_fcfa': 8000,
      'total_gain_fcfa': 70000,
      'total_gain_pct': 10.5,
      'annualized_return_pct': 9.4,
    },
    'net': <String, dynamic>{
      'unrealized_pl_fcfa': 48500,
      'realized_pl_fcfa': 12000,
      'dividends_received_fcfa': 8000,
      'total_gain_fcfa': 68500,
      'total_gain_pct': 10.2,
      'annualized_return_pct': 9.1,
    },
    'net_note': 'Frais SGI indicatifs.',
    'annualized_note': 'XIRR des flux.',
    'realized_estimated': false,
    'broker_fee_pct': 0.75,
  },
  'ai_score': <String, dynamic>{
    'score': 72.5,
    'label': 'Bon',
    'tone': 'good',
    'categories': <Map<String, dynamic>>[
      <String, dynamic>{
        'key': 'diversification',
        'label': 'Diversification',
        'score': 15,
        'max': 25,
        'comment': '1 secteur',
      },
      <String, dynamic>{
        'key': 'quality',
        'label': 'Solidité financière',
        'score': 20,
        'max': 25,
        'comment': 'ROE solide',
      },
      <String, dynamic>{
        'key': 'dividend',
        'label': 'Dividendes',
        'score': 19,
        'max': 25,
        'comment': 'Rendement correct',
      },
      <String, dynamic>{
        'key': 'risk',
        'label': 'Risque',
        'score': 18.5,
        'max': 25,
        'comment': 'Bêta modéré',
      },
    ],
    'strengths': <String>['Bon ROE des positions'],
    'improvements': <String>['Ajouter un second secteur'],
    'methodology_note':
        'Score de 0 à 100 réparti en 4 catégories de 25 points.',
  },
  'goal': <String, dynamic>{'has_goal': false, 'goal_type': 'capital'},
  'bilans': <Map<String, dynamic>>[
    <String, dynamic>{
      'month': '2026-11',
      'label': 'Novembre 2026',
      'start_value_fcfa': 180000,
      'end_value_fcfa': 195000,
      'change_fcfa': 15000,
      'change_pct': 8.3,
    },
  ],
  'transactions': <Map<String, dynamic>>[
    <String, dynamic>{
      'key': 'tx-1',
      'id': 1,
      'side': 'buy',
      'symbol': 'NTLC',
      'quantity': 10,
      'price': 15000,
      'amount': 150000,
      'tx_date': '2026-01-10',
      'portfolio_name': 'Principal',
    },
    <String, dynamic>{
      'key': 'tx-2',
      'id': 2,
      'side': 'sell',
      'symbol': 'NTLC',
      'quantity': 2,
      'price': 18000,
      'amount': 36000,
      'realized_pl': 6000,
      'tx_date': '2026-05-10',
      'portfolio_name': 'Principal',
    },
  ],
};

class _FakeProRepo extends PortfolioProRepository {
  _FakeProRepo(this.json)
    : super(ApiClient(TokenStorage(MemoryKeyValueStore())));

  final Map<String, dynamic> json;
  final List<Map<String, dynamic>> createdBodies = <Map<String, dynamic>>[];
  final List<String> createdAccounts = <String>[];

  @override
  Future<PortfolioProOverview> overview({
    String? account,
    double brokerFeePct = 0.75,
    bool dividendsAreGross = false,
  }) async {
    return PortfolioProOverview.fromJson(json);
  }

  @override
  Future<Map<String, dynamic>> createTransaction(
    Map<String, dynamic> body,
  ) async {
    createdBodies.add(body);
    return <String, dynamic>{'ok': true, 'message': 'Opération enregistrée'};
  }

  @override
  Future<String?> createAccount(String name, {bool isVirtual = false}) async {
    createdAccounts.add(name);
    return null;
  }
}

class _FakePfNotifier extends PortfolioNotifier {
  _FakePfNotifier(this._data);
  final PortfolioData _data;

  @override
  Future<PortfolioData> build() async => _data;
}

class _FakeWlNotifier extends WatchlistNotifier {
  @override
  Future<List<WatchlistEntry>> build() async => <WatchlistEntry>[];
}

PortfolioData _emptyPf() => PortfolioData(
  summary: const PortfolioSummary(),
  positions: const <Position>[],
  sgiBreakdown: const <SgiSummary>[],
);

Future<void> settleFrames(WidgetTester t) async {
  await t.pump();
  await t.pump(const Duration(milliseconds: 500));
  await t.pump(const Duration(milliseconds: 300));
}

void main() {
  setUpAll(() async => initializeDateFormatting('fr_FR'));

  test('PortfolioProOverview.fromJson parses nested blocks safely', () {
    final ov = PortfolioProOverview.fromJson(_overviewJson());
    expect(ov.aiScore.score, 72.5);
    expect(ov.aiScore.categories, hasLength(4));
    expect(ov.performance.gross.realizedPl, 12000);
    expect(ov.performance.net.totalGain, 68500);
    expect(ov.transactions, hasLength(2));
    expect(ov.bilans.single.changeFcfa, 15000);
  });

  testWidgets(
    'Portfolio Pro views switch via menu and render AI score, performance, goal, transactions',
    (tester) async {
      tester.view.physicalSize = const Size(420, 1000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      final repo = _FakeProRepo(_overviewJson());
      await tester.pumpWidget(
        ProviderScope(
          overrides: <Override>[
            portfolioProRepositoryProvider.overrideWithValue(repo),
            portfolioProvider.overrideWith(() => _FakePfNotifier(_emptyPf())),
          ],
          child: const MaterialApp(home: PortfolioScreen()),
        ),
      );
      await settleFrames(tester);

      // Default view = classic portfolio unchanged
      expect(find.byType(PortfolioAiScoreTab), findsNothing);

      Future<void> selectView(String label) async {
        await tester.tap(find.byKey(const Key('portfolio-section-menu')));
        await settleFrames(tester);
        await tester.tap(find.text(label).last);
        await settleFrames(tester);
      }

      await selectView('Analyse IA');
      expect(find.text('Score IA du portefeuille'), findsOneWidget);
      expect(find.text('Points forts'), findsOneWidget);
      expect(find.text('Axes d’amélioration'), findsOneWidget);

      await selectView('Performance');
      expect(find.text('D’où vient le gain'), findsOneWidget);
      expect(find.text('Plus-value réalisée'), findsOneWidget);
      expect(find.text('Bilans mensuels'), findsOneWidget);
      await tester.tap(find.text('Net'));
      await settleFrames(tester);
      expect(find.textContaining('Frais SGI indicatifs'), findsOneWidget);

      await selectView('Objectif');
      expect(find.text('Donnez un cap à votre portefeuille'), findsOneWidget);
      expect(find.text('Créer un objectif'), findsOneWidget);

      await selectView('Transactions');
      expect(find.text('Achat · NTLC'), findsOneWidget);
      expect(find.text('Vente · NTLC'), findsOneWidget);

      // Filter to sells
      await tester.ensureVisible(find.text('Ventes'));
      await settleFrames(tester);
      await tester.tap(find.text('Ventes'));
      await settleFrames(tester);
      expect(find.text('Achat · NTLC'), findsNothing);
      expect(find.text('Vente · NTLC'), findsOneWidget);

      // Open unified transaction sheet and record a SELL
      await tester.tap(find.byKey(const Key('add-transaction-btn')));
      await settleFrames(tester);
      expect(find.text('Nouvelle transaction'), findsOneWidget);
      await tester.ensureVisible(find.widgetWithText(ChoiceChip, 'Vente'));
      await settleFrames(tester);
      await tester.tap(find.widgetWithText(ChoiceChip, 'Vente'));
      await settleFrames(tester);
      await tester.enterText(find.byKey(const Key('tx-qty')), '4');
      await tester.enterText(find.byKey(const Key('tx-price')), '20000');
      await tester.ensureVisible(
        find.widgetWithText(FilledButton, 'Enregistrer'),
      );
      await settleFrames(tester);
      await tester.tap(find.widgetWithText(FilledButton, 'Enregistrer'));
      await settleFrames(tester);

      expect(repo.createdBodies, hasLength(1));
      expect(repo.createdBodies.single['side'], 'sell');
      expect(repo.createdBodies.single['symbol'], 'NTLC');
      expect(repo.createdBodies.single['quantity'], 4.0);
      expect(repo.createdBodies.single['price'], 20000.0);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('Portfolio account switcher creates a virtual portfolio', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(420, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final repo = _FakeProRepo(_overviewJson());
    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[
          portfolioProRepositoryProvider.overrideWithValue(repo),
          portfolioProvider.overrideWith(() => _FakePfNotifier(_emptyPf())),
        ],
        child: const MaterialApp(home: PortfolioScreen()),
      ),
    );
    await settleFrames(tester);
    await tester.tap(find.byKey(const Key('portfolio-section-menu')));
    await settleFrames(tester);
    await tester.tap(find.text('Analyse IA').last);
    await settleFrames(tester);

    await tester.ensureVisible(
      find.byKey(const Key('new-portfolio-account-chip')),
    );
    await settleFrames(tester);
    await tester.tap(find.byKey(const Key('new-portfolio-account-chip')));
    await settleFrames(tester);
    expect(find.text('Créer un portefeuille'), findsOneWidget);
    await tester.enterText(
      find.byKey(const Key('new-account-name')),
      'Simulation Retraite',
    );
    await tester.ensureVisible(find.widgetWithText(FilledButton, 'Créer'));
    await settleFrames(tester);
    await tester.tap(find.widgetWithText(FilledButton, 'Créer'));
    await settleFrames(tester);

    expect(repo.createdAccounts, contains('Simulation Retraite'));
    expect(tester.takeException(), isNull);
  });

  testWidgets(
    'StockDetailScreen renders Guru card, 3x3 grid and compare button',
    (tester) async {
      tester.view.physicalSize = const Size(1200, 7000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      final detailJson = <String, dynamic>{
        'symbol': 'SNTS',
        'quote': <String, dynamic>{
          'symbol': 'SNTS',
          'name': 'SONATEL',
          'cours_actuel': 18000,
          'cours_veille': 17900,
          'variation_pct': 0.56,
        },
        'history': <Map<String, dynamic>>[
          <String, dynamic>{'date': '2026-11-01', 'price': 17000},
          <String, dynamic>{'date': '2026-12-01', 'price': 18000},
        ],
        'quote_stats': <String, dynamic>{
          'open': 17900,
          'high': 18050,
          'low': 17850,
          'volume': 5000,
          'week_52_high': 19500,
          'week_52_low': 12000,
          'avg_volume_20d': 6000,
          'per': 10.5,
        },
        'profile': <String, dynamic>{'company_name': 'SONATEL'},
        'dividends': <String, dynamic>{'items': <dynamic>[]},
        'news': <String, dynamic>{'items': <dynamic>[]},
        'valuation': <String, dynamic>{
          'price': 18000,
          'fair_value': 22500,
          'upside_pct': 25.0,
          'label': 'Sous-évaluée',
          'multiples': <String, dynamic>{'per': 10.5},
          'guru': <String, dynamic>{
            'disclaimer': 'Grilles éducatives mécaniques.',
            'strategies': <Map<String, dynamic>>[
              <String, dynamic>{
                'key': 'graham',
                'name': 'Value (style Graham)',
                'score_pct': 85.0,
                'label': 'Très solide',
                'tone': 'good',
                'passed': 7,
                'neutral': 0,
                'failed': 1,
                'total': 8,
                'criteria': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'key': 'per',
                    'label': 'PER modéré',
                    'value': '10,5x',
                    'rule': 'PER ≤ 15x',
                    'status': 'pass',
                    'detail': 'OK',
                  },
                ],
              },
            ],
          },
        },
      };

      final router = GoRouter(
        initialLocation: '/',
        routes: <RouteBase>[
          GoRoute(
            path: '/',
            builder: (_, _) => const StockDetailScreen(symbol: 'SNTS'),
          ),
          GoRoute(
            path: '/marche/comparer',
            builder: (_, state) => Scaffold(
              body: Text('COMPARE_PAGE:${state.uri.queryParameters['symbol']}'),
            ),
          ),
        ],
      );

      await tester.pumpWidget(
        ProviderScope(
          overrides: <Override>[
            stockDetailProvider.overrideWith(
              (ref, symbol) async => SymbolDetail.fromJson('SNTS', detailJson),
            ),
            stockHistoryProvider.overrideWith(
              (ref, record) async => const StockHistory(points: <PricePoint>[]),
            ),
            watchlistProvider.overrideWith(() => _FakeWlNotifier()),
            portfolioProvider.overrideWith(() => _FakePfNotifier(_emptyPf())),
          ],
          child: MaterialApp.router(routerConfig: router),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Style d’investisseur'), findsOneWidget);
      expect(find.text('PER modéré'), findsOneWidget);
      expect(find.text('52s H'), findsOneWidget);
      expect(find.text('Ouv.'), findsOneWidget);
      expect(find.textContaining('Juste valeur'), findsWidgets);
      expect(tester.takeException(), isNull);

      await tester.tap(find.byKey(const Key('compare-symbol-btn')));
      await tester.pumpAndSettle();
      expect(find.text('COMPARE_PAGE:SNTS'), findsOneWidget);
    },
  );
}
