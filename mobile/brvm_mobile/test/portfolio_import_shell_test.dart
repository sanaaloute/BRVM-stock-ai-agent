import 'package:brvm_mobile/app.dart';
import 'package:brvm_mobile/core/api_client.dart';
import 'package:brvm_mobile/core/token_storage.dart';
import 'package:brvm_mobile/features/market/market_models.dart';
import 'package:brvm_mobile/features/market/market_providers.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_import_screen.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_models.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_providers.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_screen.dart';
import 'package:brvm_mobile/features/updates/app_update_providers.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

class _FakePortfolioRepository extends PortfolioRepository {
  _FakePortfolioRepository()
      : super(ApiClient(TokenStorage(MemoryKeyValueStore())));

  @override
  Future<PortfolioData> get({String? sgi}) async =>
      PortfolioData.fromJson(const <String, dynamic>{
        'summary': <String, dynamic>{'positions_count': 0},
        'positions': <Map<String, dynamic>>[],
        'sgi_breakdown': <Map<String, dynamic>>[],
      });

  @override
  Future<List<PortfolioHistoryPoint>> getHistory(
    int days, {
    String? sgi,
  }) async =>
      <PortfolioHistoryPoint>[];
}

/// Régression : l'assistant d'import plantait la mise en page (FilledButton à
/// largeur minimale infinie dans une Row → RenderBox jamais posée → bouton
/// retour inerte et écran superposé à la barre de statut).
void main() {
  testWidgets('import screen in shell: layout intact and back button works', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(412, 915);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);

    final router = GoRouter(
      initialLocation: '/portefeuille',
      routes: <RouteBase>[
        StatefulShellRoute.indexedStack(
          builder: (context, state, navigationShell) =>
              HomeShell(navigationShell: navigationShell),
          branches: <StatefulShellBranch>[
            for (final path in <String>[
              '/chat',
              '/marche',
              '/portefeuille',
              '/alertes',
              '/moi',
            ])
              StatefulShellBranch(
                routes: <RouteBase>[
                  if (path == '/portefeuille') ...<RouteBase>[
                    GoRoute(
                      path: '/portefeuille',
                      builder: (_, _) => const PortfolioScreen(),
                    ),
                    GoRoute(
                      path: '/portefeuille/importer',
                      builder: (_, _) => const PortfolioImportScreen(),
                    ),
                  ] else
                    GoRoute(
                      path: path,
                      builder: (_, _) =>
                          const Scaffold(body: Text('placeholder')),
                    ),
                ],
              ),
          ],
        ),
      ],
    );
    addTearDown(router.dispose);

    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[
          portfolioRepositoryProvider
              .overrideWithValue(_FakePortfolioRepository()),
          allSymbolsProvider.overrideWithValue(
            const AsyncData<List<String>>(<String>[]),
          ),
          brokersProvider.overrideWith((ref) async => <BrokerEntry>[]),
          availableUpdateProvider.overrideWith((ref) async => null),
        ],
        child: MediaQuery(
          // Barre de statut simulée (découpe caméra de l'émulateur).
          data: const MediaQueryData(
            viewPadding: EdgeInsets.only(top: 40),
            padding: EdgeInsets.only(top: 40),
          ),
          child: MaterialApp.router(routerConfig: router),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Ouvre l'assistant d'import depuis l'AppBar du portefeuille.
    await tester.tap(find.byIcon(Icons.upload_file));
    await tester.pumpAndSettle();

    expect(find.text('Importer un document SGI'), findsOneWidget);
    final titleTop = tester.getTopLeft(find.text('Importer un document SGI')).dy;
    final stepTextTop = tester.getTopLeft(find.textContaining('Étape 1/3')).dy;
    // L'en-tête d'étape est SOUS le titre, jamais superposé à la barre de
    // statut ; et la mise en page ne lève aucune exception.
    expect(stepTextTop, greaterThan(titleTop));
    expect(tester.takeException(), isNull);

    // Bouton retour de l'AppBar → retour au portefeuille.
    await tester.tap(find.byTooltip('Back'));
    await tester.pumpAndSettle();
    expect(find.text('Importer un document SGI'), findsNothing);
    expect(find.byIcon(Icons.upload_file), findsOneWidget);
  });
}
