import 'package:brvm_mobile/features/market/dividends_screen.dart';
import 'package:brvm_mobile/features/market/investor_providers.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';

void main() {
  setUpAll(() async => initializeDateFormatting('fr_FR'));

  testWidgets('Calendrier dividendes : statuts, en-tête exercice et non payeurs',
      (tester) async {
    tester.view.physicalSize = const Size(430, 932);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[
          dividendCalendarProvider.overrideWith((ref) async => <String, dynamic>{
                'meta': <String, dynamic>{
                  'fiscal_year': 2025,
                  'payment_year': 2026,
                  'net_of_tax': true,
                },
                'upcoming': <Map<String, dynamic>>[
                  {
                    'symbol': 'PRSC',
                    'company': 'Tractafric',
                    'dividend_per_share': 183.92,
                    'dividend_yield_pct': 5.39,
                    'ex_dividende': '10 juin',
                    'date_paiement': '12 juin',
                    'status': 'upcoming',
                    'status_label': 'À venir',
                  },
                  {
                    'symbol': 'SNTS',
                    'company': 'SONATEL',
                    'dividend_per_share': 174.0,
                    'dividend_yield_pct': 4.36,
                    'ex_dividende': '22 mai',
                    'date_paiement': '26 mai',
                    'status': 'paid',
                    'status_label': 'Versé',
                  },
                ],
                'top_yields': <Map<String, dynamic>>[
                  {
                    'symbol': 'SPHC',
                    'name': 'SAPH',
                    'dividend_per_share': 430.32,
                    'dividend_yield_pct': 5.7,
                    'avg_yield_5y_pct': 6.1,
                  },
                ],
                'non_payeurs': <String>['BOA NIGER', 'SETAO'],
                'non_annonces': <String>['SICOR'],
              }),
        ],
        child: const MaterialApp(
          locale: Locale('fr', 'FR'),
          localizationsDelegates: <LocalizationsDelegate<dynamic>>[
            GlobalMaterialLocalizations.delegate,
            GlobalWidgetsLocalizations.delegate,
            GlobalCupertinoLocalizations.delegate,
          ],
          home: DividendCalendarScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Dividendes de l’exercice 2025 versés en 2026'), findsOneWidget);
    expect(find.text('À venir'), findsOneWidget);
    expect(find.text('Versé'), findsOneWidget);
    expect(tester.getTopLeft(find.text('Tractafric')).dy,
        lessThan(tester.getTopLeft(find.text('SONATEL')).dy));
    expect(find.text('174 FCFA'), findsOneWidget);
    expect(find.text('183,92 FCFA'), findsOneWidget);
    expect(find.textContaining('1 740'), findsNothing);

    await tester.tap(find.text('Sociétés sans dividende cette année'));
    await tester.pumpAndSettle();
    expect(find.text('BOA NIGER, SETAO'), findsOneWidget);
    expect(find.text('SICOR'), findsOneWidget);

    await tester.tap(find.text('Meilleurs rendements'));
    await tester.pumpAndSettle();
    expect(find.text('SPHC'), findsOneWidget);
    expect(find.textContaining('Moy. 5 ans'), findsOneWidget);
  });
}
