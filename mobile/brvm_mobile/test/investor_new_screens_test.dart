import 'package:brvm_mobile/core/api_client.dart';
import 'package:brvm_mobile/core/token_storage.dart';
import 'package:brvm_mobile/core/widgets/treemap.dart';
import 'package:brvm_mobile/features/chat/chat_providers.dart';
import 'package:brvm_mobile/features/learn/learn_screen.dart';
import 'package:brvm_mobile/features/market/guru_scorecard_card.dart';
import 'package:brvm_mobile/features/market/investor_models.dart';
import 'package:brvm_mobile/features/market/market_heatmap_screen.dart';
import 'package:brvm_mobile/features/market/market_models.dart';
import 'package:brvm_mobile/features/market/market_providers.dart';
import 'package:brvm_mobile/features/market/stock_compare_screen.dart';
import 'package:brvm_mobile/features/notifications/notifications_screen.dart';
import 'package:brvm_mobile/features/sgi/sgi_ranking_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/date_symbol_data_local.dart';

GuruPack _guruPack() => GuruPack.fromJson(<String, dynamic>{
  'best_fit': <String, dynamic>{
    'key': 'buffett',
    'name': 'Qualité (style Buffett)',
    'score_pct': 88.0,
  },
  'disclaimer':
      'Grilles mécaniques éducatives, pas l’opinion réelle des investisseurs.',
  'strategies': <Map<String, dynamic>>[
    <String, dynamic>{
      'key': 'graham',
      'name': 'Value (style Graham)',
      'subtitle': 'Décotes',
      'score_pct': 75.0,
      'label': 'Très solide',
      'tone': 'good',
      'passed': 6,
      'neutral': 0,
      'failed': 2,
      'na': 0,
      'total': 8,
      'summary': 'Résumé Graham',
      'criteria': <Map<String, dynamic>>[
        <String, dynamic>{
          'key': 'per',
          'label': 'PER modéré',
          'value': '9,2x',
          'rule': 'PER ≤ 15x',
          'status': 'pass',
          'detail': 'Détail PER',
        },
        <String, dynamic>{
          'key': 'pbr',
          'label': 'PBR faible',
          'value': '3,1x',
          'rule': 'PBR ≤ 1,5x',
          'status': 'fail',
          'detail': 'Détail PBR',
        },
      ],
    },
    <String, dynamic>{
      'key': 'lynch',
      'name': 'GARP (style Lynch)',
      'subtitle': 'GARP',
      'score_pct': 50.0,
      'label': 'Mitigé',
      'tone': 'neutral',
      'passed': 2,
      'neutral': 4,
      'failed': 2,
      'na': 0,
      'total': 8,
      'summary': 'Résumé Lynch',
      'criteria': <Map<String, dynamic>>[
        <String, dynamic>{
          'key': 'peg',
          'label': 'Ratio PEG Lynch',
          'value': '1,2',
          'rule': 'PEG ≤ 1',
          'status': 'neutral',
          'detail': 'Détail PEG',
        },
      ],
    },
  ],
});

void main() {
  setUpAll(() async => initializeDateFormatting('fr_FR'));

  test('treemap binary layout partitions area without overlaps', () {
    final rects = computeBinaryTreemap(<double>[10, 20, 30, 40], 400, 200);
    expect(rects, hasLength(4));
    final totalArea = rects.fold<double>(
      0,
      (acc, r) => acc + r.rect.width * r.rect.height,
    );
    expect((totalArea - 80000).abs(), lessThan(1.0));
    for (var i = 0; i < rects.length; i++) {
      for (var j = i + 1; j < rects.length; j++) {
        final inter = rects[i].rect.intersect(rects[j].rect);
        expect(
          inter.width * inter.height,
          lessThan(0.01),
          reason: 'rect $i and $j overlap',
        );
      }
    }
    // Original weights preserved by original index
    expect(rects[3].weight, closeTo(0.4, 1e-9));
    expect(computeBinaryTreemap(const <double>[], 100, 100), isEmpty);
  });

  testWidgets('HeatmapTreemap tiny tiles never overflow at larger text scale', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(400, 500);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: MediaQuery(
            data: const MediaQueryData(textScaler: TextScaler.linear(1.4)),
            child: HeatmapTreemap(
              height: 110,
              tiles: <HeatmapTileData>[
                for (final w in <double>[900, 300, 40, 5, 2, 1, 800, 120])
                  HeatmapTileData(
                    id: '$w',
                    label: 'NTLC$w',
                    subLabel: '+12,34 %',
                    weight: w,
                    color: const Color(0xFF15803D),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  });

  test('groupStocksBySector groups and sorts by market cap', () {
    final groups = groupStocksBySector(<PalmaresStock>[
      PalmaresStock(symbol: 'A', sector: 'BANK', capitalisation: 100),
      PalmaresStock(symbol: 'B', sector: 'TELE', capitalisation: 500),
      PalmaresStock(symbol: 'C', sector: 'BANK', capitalisation: 200),
      PalmaresStock(symbol: 'D', capitalisation: 50),
    ]);
    expect(groups.map((g) => g.sector).toList(), <String>[
      'TELE',
      'BANK',
      'Autres',
    ]);
    expect(groups[1].stocks.length, 2);
  });

  testWidgets('GuruScorecardCard switches strategy tabs and opens info sheet', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(450, 1100);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: GuruScorecardCard(pack: _guruPack()),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Style d’investisseur'), findsOneWidget);
    expect(find.text('PER modéré'), findsOneWidget);
    expect(find.text('Ratio PEG Lynch'), findsNothing);

    await tester.tap(find.widgetWithText(ChoiceChip, 'Lynch'));
    await tester.pumpAndSettle();
    expect(find.text('Ratio PEG Lynch'), findsOneWidget);
    expect(find.text('PER modéré'), findsNothing);

    await tester.tap(find.byTooltip('Explication : Ratio PEG Lynch'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Détail PEG'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
    'StockCompareScreen renders comparison and asks Kora via chat draft',
    (tester) async {
      tester.view.physicalSize = const Size(430, 950);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      final comparison = StockComparison.fromJson(<String, dynamic>{
        'symbols': <String>['SNTS', 'SLBC'],
        'leader': 'SNTS',
        'conclusion': 'SNTS mène sur plusieurs critères.',
        'disclaimer': 'Informatif.',
        'rows': <Map<String, dynamic>>[
          <String, dynamic>{
            'key': 'per',
            'label': 'PER',
            'section': 'Valorisation',
            'display': <String, String>{'SNTS': '10,0x', 'SLBC': '18,0x'},
            'best_symbol': 'SNTS',
          },
          <String, dynamic>{
            'key': 'roe_pct',
            'label': 'ROE',
            'section': 'Rentabilité & solidité',
            'display': <String, String>{'SNTS': '22,0 %', 'SLBC': '14,0 %'},
            'best_symbol': 'SNTS',
          },
        ],
      });

      final router = GoRouter(
        initialLocation: '/',
        routes: <RouteBase>[
          GoRoute(path: '/', builder: (_, _) => const StockCompareScreen()),
          GoRoute(
            path: '/chat',
            builder: (_, _) => const Scaffold(body: Text('CHAT_SCREEN_MARKER')),
          ),
        ],
      );

      final container = ProviderContainer(
        overrides: <Override>[
          stockCompareProvider.overrideWith((ref, csv) async => comparison),
          palmaresProvider.overrideWith((ref) async => const <PalmaresStock>[]),
        ],
      );
      addTearDown(container.dispose);

      await tester.pumpWidget(
        UncontrolledProviderScope(
          container: container,
          child: MaterialApp.router(routerConfig: router),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('En tête sur les critères : SNTS'), findsOneWidget);
      expect(find.text('PER'), findsOneWidget);
      expect(find.text('10,0x'), findsOneWidget);
      expect(find.text('18,0x'), findsOneWidget);

      await tester.tap(find.text('Demander une analyse à Kora'));
      await tester.pumpAndSettle();
      expect(find.text('CHAT_SCREEN_MARKER'), findsOneWidget);
      expect(container.read(chatDraftProvider), isNotNull);
      expect(container.read(chatDraftProvider), contains('SNTS'));
    },
  );

  testWidgets('StockCompareScreen picker loads stocks asynchronously', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(430, 950);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final comparison = StockComparison.fromJson(<String, dynamic>{
      'symbols': <String>['SNTS', 'SLBC'],
      'rows': <Map<String, dynamic>>[],
    });

    var fetchCount = 0;
    Future<List<PalmaresStock>> loadPalmares() async {
      fetchCount++;
      await Future<void>.delayed(const Duration(milliseconds: 300));
      return const <PalmaresStock>[
        PalmaresStock(symbol: 'SNTS', name: 'Sonatel'),
        PalmaresStock(symbol: 'SLBC', name: 'Solibra'),
        PalmaresStock(symbol: 'BOAC', name: 'BOA Côte d’Ivoire'),
        PalmaresStock(symbol: 'NTLC', name: 'Nestlé Côte d’Ivoire'),
      ];
    }

    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[
          stockCompareProvider.overrideWith((ref, csv) async => comparison),
          palmaresProvider.overrideWith((ref) => loadPalmares()),
        ],
        child: const MaterialApp(home: StockCompareScreen()),
      ),
    );
    await tester.pumpAndSettle();
    expect(fetchCount, 0);

    await tester.tap(find.widgetWithText(ActionChip, 'Ajouter'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 350));

    expect(find.text('Aucun autre titre trouvé.'), findsNothing);
    expect(fetchCount, 1);

    await tester.pumpAndSettle();
    expect(find.widgetWithText(ListTile, 'BOAC'), findsOneWidget);
    expect(find.widgetWithText(ListTile, 'NTLC'), findsOneWidget);
    expect(find.widgetWithText(ListTile, 'SNTS'), findsNothing);

    await tester.tap(find.widgetWithText(ListTile, 'BOAC'));
    await tester.pumpAndSettle();

    expect(find.widgetWithText(InputChip, 'BOAC'), findsOneWidget);
    expect(find.text('Touchez un titre pour le remplacer'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('NotificationsScreen lists items and marks all read', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final repo = _FakeInboxRepo();
    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[
          notificationsRepositoryProvider.overrideWithValue(repo),
        ],
        child: const MaterialApp(home: NotificationsScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Alerte prix SNTS'), findsOneWidget);
    expect(find.text('SNTS'), findsWidgets);

    await tester.tap(find.byTooltip('Tout marquer comme lu'));
    await tester.pumpAndSettle();
    expect(repo.markAllCalls, 1);
    expect(
      find.text('Aucune notification pour le moment.', findRichText: false),
      findsNothing,
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('SgiRankingScreen sorts by rating or min deposit', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(420, 950);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[
          sgiRankingProvider.overrideWith((ref, q) async {
            final items = q.sort == 'min_deposit'
                ? <Map<String, dynamic>>[
                    <String, dynamic>{
                      'rank': 1,
                      'id': 2,
                      'name': 'Beta SGI',
                      'country': 'Sénégal',
                      'rating_5': 4.1,
                      'min_deposit_fcfa': 50000,
                    },
                    <String, dynamic>{
                      'rank': 2,
                      'id': 1,
                      'name': 'Alpha SGI',
                      'country': 'Côte d\'Ivoire',
                      'rating_5': 4.9,
                      'min_deposit_fcfa': 100000,
                    },
                  ]
                : <Map<String, dynamic>>[
                    <String, dynamic>{
                      'rank': 1,
                      'id': 1,
                      'name': 'Alpha SGI',
                      'country': 'Côte d\'Ivoire',
                      'rating_5': 4.9,
                      'min_deposit_fcfa': 100000,
                    },
                    <String, dynamic>{
                      'rank': 2,
                      'id': 2,
                      'name': 'Beta SGI',
                      'country': 'Sénégal',
                      'rating_5': 4.1,
                      'min_deposit_fcfa': 50000,
                    },
                  ];
            return SgiRankingData.fromJson(<String, dynamic>{
              'items': items,
              'countries': <String>['Côte d\'Ivoire', 'Sénégal'],
              'note': 'Note méthodologique.',
              'sort': q.sort,
            });
          }),
        ],
        child: const MaterialApp(home: SgiRankingScreen()),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Alpha SGI'), findsOneWidget);
    expect(find.text('4,90/5'), findsOneWidget);

    await tester.tap(find.text('Petit dépôt initial'));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    final alphaY = tester.getTopLeft(find.text('Alpha SGI')).dy;
    final betaY = tester.getTopLeft(find.text('Beta SGI')).dy;
    expect(betaY, lessThan(alphaY));
  });

  testWidgets(
    'LearnScreen and LearnArticleScreen render guides and takeaways',
    (tester) async {
      tester.view.physicalSize = const Size(400, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      const summary = LearnSummary(
        slug: 'per',
        title: 'Comprendre le PER',
        category: 'Valorisation',
        minutes: 4,
        summary: 'Résumé du PER',
      );
      const article = LearnArticle(
        slug: 'per',
        title: 'Comprendre le PER',
        category: 'Valorisation',
        minutes: 4,
        summary: 'Résumé du PER',
        sections: <LearnSection>[
          LearnSection(
            heading: 'Définition',
            body: 'Le PER compare le cours au bénéfice.',
            bullets: <String>['Exemple 1'],
          ),
        ],
        keyTakeaways: <String>['Comparer au secteur'],
      );

      final router = GoRouter(
        initialLocation: '/',
        routes: <RouteBase>[
          GoRoute(path: '/', builder: (_, _) => const LearnScreen()),
          GoRoute(
            path: '/apprendre/article',
            builder: (_, _) => const LearnArticleScreen(slug: 'per'),
          ),
        ],
      );
      await tester.pumpWidget(
        ProviderScope(
          overrides: <Override>[
            learnListProvider.overrideWith(
              (ref) async => const <LearnSummary>[summary],
            ),
            learnDetailProvider.overrideWith((ref, slug) async => article),
          ],
          child: MaterialApp.router(routerConfig: router),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Comprendre le PER'), findsOneWidget);
      await tester.tap(find.text('Comprendre le PER'));
      await tester.pumpAndSettle();
      expect(find.text('Définition'), findsOneWidget);
      expect(find.text('À retenir'), findsOneWidget);
      expect(find.text('Comparer au secteur'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );
}

class _FakeInboxRepo extends NotificationsRepository {
  _FakeInboxRepo() : super(ApiClient(TokenStorage(MemoryKeyValueStore())));

  int markAllCalls = 0;

  @override
  Future<InboxData> fetch({int limit = 100}) async {
    if (markAllCalls > 0) {
      return const InboxData(items: <InboxNotification>[], unreadCount: 0);
    }
    return InboxData(
      items: <InboxNotification>[
        InboxNotification(
          id: 1,
          kind: 'alert',
          title: 'Alerte prix SNTS',
          body: 'Cours cible atteint : 4 000 F CFA',
          symbol: 'SNTS',
          isRead: false,
          createdAt: DateTime(2026, 12, 29, 10),
        ),
      ],
      unreadCount: 1,
    );
  }

  @override
  Future<void> markAllRead() async {
    markAllCalls++;
  }
}
