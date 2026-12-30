import 'package:brvm_mobile/features/tools/simulators_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';

void main() {
  setUpAll(() async => initializeDateFormatting('fr_FR'));

  group('simulateWealth (intérêts composés)', () {
    test('capitalisation pure à taux nul : somme simple des versements', () {
      final rows = simulateWealth(
        initialCapital: 1000000,
        monthlyContribution: 10000,
        years: 10,
        annualReturnPct: 0,
      );
      expect(rows.length, 10);
      expect(rows.last.invested, closeTo(2200000, 0.01));
      expect(rows.last.total, closeTo(2200000, 0.01));
      expect(rows.last.interest, closeTo(0, 0.01));
    });

    test('correspond à la formule fermée de l’annuité mensuelle à 12 %', () {
      const monthly = 100000.0;
      const r = 0.01; // 12 % / 12
      const months = 120;
      final expectedFv =
          monthly * ((powOnePlus(r, months) - 1) / r); // FV de versements en fin de mois
      final rows = simulateWealth(
        initialCapital: 0,
        monthlyContribution: monthly,
        years: 10,
        annualReturnPct: 12,
      );
      expect(rows.last.total, closeTo(expectedFv, 1.0));
      expect(rows.last.interest, closeTo(rows.last.total - 12000000, 0.01));
    });

    test('capital de départ composé correctement', () {
      final rows = simulateWealth(
        initialCapital: 1000000,
        monthlyContribution: 0,
        years: 1,
        annualReturnPct: 12,
      );
      // (1+0.01)^12 = 1.126825...
      expect(rows.first.total, closeTo(1126825.03, 1.0));
    });
  });

  group('simulateur dividendes', () {
    test('aller-retour capital ↔ revenu net mensuel cohérent', () {
      final cap = simulateCapitalForMonthlyIncome(
        targetMonthlyNetIncome: 100000,
        grossYieldPct: 8,
        taxRatePct: 12.5, // net yield = 8 * (1 - 0.125) = 7 %
      );
      expect(cap.netYieldPct, closeTo(7.0, 1e-9));
      final roundTrip = simulateDividendFromCapital(
        capital: cap.capital!,
        grossYieldPct: 8,
        taxRatePct: 12.5,
      );
      expect(roundTrip.monthlyNet, closeTo(100000, 0.01));
      expect(cap.annualGross - cap.annualTax - cap.annualNet, closeTo(0, 1e-6));
    });

    test('taux nul de dividende gère le zéro sans division par zéro', () {
      final r = simulateCapitalForMonthlyIncome(
        targetMonthlyNetIncome: 100000,
        grossYieldPct: 0,
        taxRatePct: 12,
      );
      expect(r.capital, 0);
      expect(r.monthlyNet, 0);
    });
  });

  testWidgets('SimulatorsScreen : onglets, presets et mise à jour sans exception',
      (tester) async {
    await tester.pumpWidget(const MaterialApp(home: SimulatorsScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Simulateurs'), findsOneWidget);
    expect(find.text('Paramètres de simulation'), findsOneWidget);

    await tester.tap(find.text('Prudent 4 %'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Dividendes'));
    await tester.pumpAndSettle();
    expect(find.text('Hypothèses'), findsOneWidget);

    await tester.tap(find.text('Depuis mon capital'));
    await tester.pumpAndSettle();
    expect(find.text('Revenu net mensuel estimé'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}

double powOnePlus(double r, int n) {
  double result = 1.0;
  for (var i = 0; i < n; i++) {
    result *= (1 + r);
  }
  return result;
}
