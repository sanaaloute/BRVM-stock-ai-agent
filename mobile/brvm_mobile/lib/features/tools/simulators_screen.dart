import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../core/format.dart';
import '../../core/info_sheet.dart';
import '../../core/ui.dart';

/// Une ligne annuelle de la simulation de capitalisation.
class WealthYearRow {
  const WealthYearRow({
    required this.year,
    required this.invested,
    required this.interest,
    required this.total,
  });

  final int year;
  final double invested;
  final double interest;
  final double total;
}

/// Simulation de capitalisation par intérêts composés (versements mensuels de
/// fin de mois + capital de départ), taux annuel nominal à capitalisation
/// mensuelle (r_mensuel = taux / 12). Fonction pure : aucune dépendance réseau.
List<WealthYearRow> simulateWealth({
  required double initialCapital,
  required double monthlyContribution,
  required int years,
  required double annualReturnPct,
}) {
  final y = years.clamp(1, 60);
  final r = (annualReturnPct / 100.0) / 12.0;
  double balance = initialCapital < 0 ? 0 : initialCapital;
  final init = initialCapital < 0 ? 0.0 : initialCapital;
  final monthly = monthlyContribution < 0 ? 0.0 : monthlyContribution;
  final rows = <WealthYearRow>[];
  for (var yr = 1; yr <= y; yr++) {
    for (var m = 0; m < 12; m++) {
      balance = balance * (1 + r) + monthly;
    }
    final invested = init + monthly * 12 * yr;
    rows.add(WealthYearRow(
      year: yr,
      invested: invested,
      interest: balance - invested,
      total: balance,
    ));
  }
  return rows;
}

class DividendIncomeSimulation {
  const DividendIncomeSimulation({
    required this.annualGross,
    required this.annualTax,
    required this.annualNet,
    required this.monthlyNet,
    required this.netYieldPct,
    this.capital,
  });

  final double annualGross;
  final double annualTax;
  final double annualNet;
  final double monthlyNet;
  final double netYieldPct;
  final double? capital;
}

/// Simulation du revenu de dividendes nets d'IRVM (retenue à la source UEMOA,
/// par défaut 12 % indicatif) pour un capital donné.
DividendIncomeSimulation simulateDividendFromCapital({
  required double capital,
  required double grossYieldPct,
  required double taxRatePct,
}) {
  final cap = capital < 0 ? 0.0 : capital;
  final gy = grossYieldPct < 0 ? 0.0 : grossYieldPct;
  final tr = taxRatePct.clamp(0.0, 100.0);
  final gross = cap * gy / 100.0;
  final tax = gross * tr / 100.0;
  final net = gross - tax;
  final netYield = gy * (1 - tr / 100.0);
  return DividendIncomeSimulation(
    annualGross: gross,
    annualTax: tax,
    annualNet: net,
    monthlyNet: net / 12.0,
    netYieldPct: netYield,
    capital: cap,
  );
}

/// Capital nécessaire pour obtenir un revenu mensuel net de dividendes visé.
DividendIncomeSimulation simulateCapitalForMonthlyIncome({
  required double targetMonthlyNetIncome,
  required double grossYieldPct,
  required double taxRatePct,
}) {
  final target = targetMonthlyNetIncome < 0 ? 0.0 : targetMonthlyNetIncome;
  final netAnnualTarget = target * 12.0;
  final gy = grossYieldPct < 0 ? 0.0 : grossYieldPct;
  final tr = taxRatePct.clamp(0.0, 100.0);
  final netYield = gy * (1 - tr / 100.0);
  final capital = netYield > 0 ? netAnnualTarget / (netYield / 100.0) : 0.0;
  return simulateDividendFromCapital(
    capital: capital,
    grossYieldPct: gy,
    taxRatePct: tr,
  );
}

/// Écran regroupant les deux simulateurs de l'investisseur.
class SimulatorsScreen extends StatelessWidget {
  const SimulatorsScreen({super.key, this.initialTab = 'patrimoine'});

  final String initialTab;

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 2,
      initialIndex: initialTab == 'dividendes' ? 1 : 0,
      child: Scaffold(
        appBar: const KoraAppBar(
          title: Text('Simulateurs'),
          bottom: TabBar(
            tabs: <Widget>[
              Tab(text: 'Patrimoine'),
              Tab(text: 'Dividendes'),
            ],
          ),
        ),
        body: const TabBarView(
          children: <Widget>[
            _WealthSimulatorTab(),
            _DividendSimulatorTab(),
          ],
        ),
      ),
    );
  }
}

class _WealthSimulatorTab extends StatefulWidget {
  const _WealthSimulatorTab();

  @override
  State<_WealthSimulatorTab> createState() => _WealthSimulatorTabState();
}

class _WealthSimulatorTabState extends State<_WealthSimulatorTab> {
  final _initialCtrl = TextEditingController(text: '500000');
  final _monthlyCtrl = TextEditingController(text: '50000');
  double _years = 20;
  double _returnPct = 8;

  @override
  void dispose() {
    _initialCtrl.dispose();
    _monthlyCtrl.dispose();
    super.dispose();
  }

  double _num(TextEditingController c) =>
      double.tryParse(c.text.replaceAll(' ', '').replaceAll(',', '.')) ?? 0;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final years = _years.round();
    final rows = simulateWealth(
      initialCapital: _num(_initialCtrl),
      monthlyContribution: _num(_monthlyCtrl),
      years: years,
      annualReturnPct: _returnPct,
    );
    final last = rows.last;
    final gainShare = last.total > 0 ? (last.interest / last.total) * 100.0 : 0.0;
    final chartRows = _sampleChartRows(rows);

    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        Card(
          margin: EdgeInsets.zero,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Row(
                  children: <Widget>[
                    Expanded(
                      child: Text('Paramètres de simulation',
                          style: theme.textTheme.titleSmall
                              ?.copyWith(fontWeight: FontWeight.w700)),
                    ),
                    IconButton(
                      tooltip: 'Comprendre la simulation',
                      icon: Icon(Icons.help_outline, color: colors.muted),
                      onPressed: () => showInfoSheet(
                        context,
                        title: 'Simulateur d’intérêts composés',
                        body:
                            'Le calcul capitalise chaque mois au taux annuel divisé par 12, '
                            'avec ajout du versement mensuel en fin de mois. '
                            'Il illustre l’effet boule de neige des intérêts composés et du '
                            'versement programmé (DCA). Simulation mathématique indicative : '
                            'elle ne prédit pas la performance d’un portefeuille réel et ignore '
                            'les frais, la fiscalité et la volatilité du marché.',
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: _initialCtrl,
                  keyboardType: TextInputType.number,
                  inputFormatters: <TextInputFormatter>[
                    FilteringTextInputFormatter.digitsOnly,
                  ],
                  decoration: const InputDecoration(
                    labelText: 'Capital de départ (FCFA)',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                  onChanged: (_) => setState(() {}),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _monthlyCtrl,
                  keyboardType: TextInputType.number,
                  inputFormatters: <TextInputFormatter>[
                    FilteringTextInputFormatter.digitsOnly,
                  ],
                  decoration: const InputDecoration(
                    labelText: 'Versement mensuel (FCFA)',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                  onChanged: (_) => setState(() {}),
                ),
                const SizedBox(height: 12),
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: <Widget>[
                    Text('Durée de placement', style: theme.textTheme.bodyMedium),
                    Text('$years ans',
                        style: theme.textTheme.titleSmall
                            ?.copyWith(fontWeight: FontWeight.w700)),
                  ],
                ),
                Slider(
                  min: 1,
                  max: 50,
                  divisions: 49,
                  value: _years,
                  label: '$years ans',
                  onChanged: (v) => setState(() => _years = v),
                ),
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: <Widget>[
                    Text('Rendement annuel supposé', style: theme.textTheme.bodyMedium),
                    Text('${formatAmount(_returnPct)} %',
                        style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w700, color: colors.primary)),
                  ],
                ),
                Slider(
                  min: 0,
                  max: 25,
                  divisions: 50,
                  value: _returnPct,
                  label: '${formatAmount(_returnPct)} %',
                  onChanged: (v) => setState(() => _returnPct = v),
                ),
                Wrap(
                  spacing: 6,
                  children: <Widget>[
                    for (final preset in const <(String, double)>[
                      ('Prudent 4 %', 4),
                      ('Équilibré 8 %', 8),
                      ('Dynamique 12 %', 12),
                    ])
                      ChoiceChip(
                        label: Text(preset.$1,
                            style: const TextStyle(fontSize: 11.5)),
                        showCheckmark: false,
                        selected: (_returnPct - preset.$2).abs() < 0.01,
                        onSelected: (_) =>
                            setState(() => _returnPct = preset.$2),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        Card(
          margin: EdgeInsets.zero,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text('Dans $years ans, votre capital simulé',
                    style: theme.textTheme.bodyMedium
                        ?.copyWith(color: colors.muted)),
                const SizedBox(height: 4),
                Text(formatFcfa(last.total.roundToDouble()),
                    style: theme.textTheme.headlineSmall?.copyWith(
                        fontWeight: FontWeight.bold, color: colors.primary)),
                const SizedBox(height: 8),
                Text(
                  'Dont ${formatSignedFcfa(last.interest.roundToDouble())} d’intérêts cumulés '
                  '(${formatAmount(gainShare)} % du total)',
                  style: TextStyle(color: colors.gain, fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 14),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    StatChip(
                        label: 'Total versé',
                        value: formatCompactFcfa(last.invested)),
                    StatChip(
                        label: 'Gains composés',
                        value: formatCompactFcfa(last.interest)),
                  ],
                ),
                const SizedBox(height: 16),
                SizedBox(
                  height: 200,
                  child: BarChart(
                    BarChartData(
                      gridData: const FlGridData(show: false),
                      borderData: FlBorderData(show: false),
                      titlesData: FlTitlesData(
                        leftTitles: const AxisTitles(
                            sideTitles: SideTitles(showTitles: false)),
                        rightTitles: const AxisTitles(
                            sideTitles: SideTitles(showTitles: false)),
                        topTitles: const AxisTitles(
                            sideTitles: SideTitles(showTitles: false)),
                        bottomTitles: AxisTitles(
                          sideTitles: SideTitles(
                            showTitles: true,
                            reservedSize: 24,
                            getTitlesWidget: (value, meta) {
                              final i = value.round();
                              if (i < 0 || i >= chartRows.length) {
                                return const SizedBox.shrink();
                              }
                              return Padding(
                                padding: const EdgeInsets.only(top: 4),
                                child: Text('${chartRows[i].year} a',
                                    style: TextStyle(
                                        fontSize: 10, color: colors.muted)),
                              );
                            },
                          ),
                        ),
                      ),
                      barGroups: <BarChartGroupData>[
                        for (var i = 0; i < chartRows.length; i++)
                          BarChartGroupData(
                            x: i,
                            barRods: <BarChartRodData>[
                              BarChartRodData(
                                toY: chartRows[i].total < 0
                                    ? 0
                                    : chartRows[i].total,
                                color: colors.primary,
                                width: 14,
                                borderRadius: BorderRadius.circular(3),
                              ),
                            ],
                          ),
                      ],
                    ),
                  ),
                ),
                Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: <Widget>[
                    Icon(Icons.square, size: 10, color: colors.primary),
                    const SizedBox(width: 4),
                    Text('Patrimoine estimé (horizon en années)',
                        style: theme.textTheme.labelSmall
                            ?.copyWith(color: colors.muted)),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        Card(
          margin: EdgeInsets.zero,
          child: Theme(
            data: theme.copyWith(dividerColor: Colors.transparent),
            child: ExpansionTile(
              initiallyExpanded: true,
              title: const Text('Détail année par année',
                  style: TextStyle(fontWeight: FontWeight.w600)),
              children: <Widget>[
                Padding(
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
                  child: Column(
                    children: <Widget>[
                      Row(
                        children: <Widget>[
                          Expanded(flex: 2, child: Text('Année', style: _thStyle)),
                          Expanded(flex: 3, child: Text('Versé', textAlign: TextAlign.right, style: _thStyle)),
                          Expanded(flex: 3, child: Text('Intérêts', textAlign: TextAlign.right, style: _thStyle)),
                          Expanded(flex: 3, child: Text('Total', textAlign: TextAlign.right, style: _thStyle)),
                        ],
                      ),
                      const Divider(),
                      for (final r in rows)
                        Padding(
                          padding: const EdgeInsets.symmetric(vertical: 4),
                          child: Row(
                            children: <Widget>[
                              Expanded(flex: 2, child: Text('${r.year}', style: _tdStyle)),
                              Expanded(flex: 3, child: Text(formatCompactAmount(r.invested), textAlign: TextAlign.right, style: _tdStyle)),
                              Expanded(flex: 3, child: Text(formatCompactAmount(r.interest), textAlign: TextAlign.right, style: _tdStyle)),
                              Expanded(flex: 3, child: Text(formatCompactAmount(r.total), textAlign: TextAlign.right, style: _tdStyle?.copyWith(fontWeight: FontWeight.w600))),
                            ],
                          ),
                        ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        Text(
          'Simulation purement indicative (hors frais SGI, impôts et volatilité). '
          'Un rendement passé ou supposé ne préjuge pas des rendements futurs.',
          style: theme.textTheme.bodySmall?.copyWith(color: colors.muted),
        ),
      ],
    );
  }

  TextStyle? get _thStyle => const TextStyle(fontWeight: FontWeight.w700, fontSize: 12);
  TextStyle? get _tdStyle => const TextStyle(fontSize: 12);

  List<WealthYearRow> _sampleChartRows(List<WealthYearRow> rows) {
    if (rows.length <= 10) return rows;
    final out = <WealthYearRow>[];
    final step = rows.length / 10;
    for (var i = 0; i < 10; i++) {
      out.add(rows[(i * step).floor()]);
    }
    out.add(rows.last);
    return out;
  }
}

class _DividendSimulatorTab extends StatefulWidget {
  const _DividendSimulatorTab();

  @override
  State<_DividendSimulatorTab> createState() => _DividendSimulatorTabState();
}

class _DividendSimulatorTabState extends State<_DividendSimulatorTab> {
  final _incomeCtrl = TextEditingController(text: '100000');
  final _capitalCtrl = TextEditingController(text: '5000000');
  double _yieldPct = 6.0;
  double _taxPct = 12.0;
  bool _incomeMode = true;

  @override
  void dispose() {
    _incomeCtrl.dispose();
    _capitalCtrl.dispose();
    super.dispose();
  }

  double _num(TextEditingController c) =>
      double.tryParse(c.text.replaceAll(' ', '').replaceAll(',', '.')) ?? 0;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;

    final result = _incomeMode
        ? simulateCapitalForMonthlyIncome(
            targetMonthlyNetIncome: _num(_incomeCtrl),
            grossYieldPct: _yieldPct,
            taxRatePct: _taxPct,
          )
        : simulateDividendFromCapital(
            capital: _num(_capitalCtrl),
            grossYieldPct: _yieldPct,
            taxRatePct: _taxPct,
          );

    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        SegmentedButton<bool>(
          showSelectedIcon: false,
          segments: const <ButtonSegment<bool>>[
            ButtonSegment<bool>(
              value: true,
              label: Text('Objectif de revenu'),
              icon: Icon(Icons.flag_outlined),
            ),
            ButtonSegment<bool>(
              value: false,
              label: Text('Depuis mon capital'),
              icon: Icon(Icons.account_balance_outlined),
            ),
          ],
          selected: <bool>{_incomeMode},
          onSelectionChanged: (s) => setState(() => _incomeMode = s.first),
        ),
        const SizedBox(height: 16),
        Card(
          margin: EdgeInsets.zero,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Row(
                  children: <Widget>[
                    Expanded(
                      child: Text('Hypothèses',
                          style: theme.textTheme.titleSmall
                              ?.copyWith(fontWeight: FontWeight.w700)),
                    ),
                    IconButton(
                      tooltip: 'Informations fiscales',
                      icon: Icon(Icons.help_outline, color: colors.muted),
                      onPressed: () => showInfoSheet(
                        context,
                        title: 'Rendement brut et retenue à la source',
                        body:
                            'Les dividendes distribués en zone UEMOA sont en principe soumis à une '
                            'retenue à la source (IRVM). Le taux de 12 % pré-rempli est indicatif : '
                            'le taux applicable peut varier selon le pays, la convention fiscale ou '
                            'la situation de l’investisseur. Vérifiez auprès de votre SGI. '
                            'Les montants calculés ici sont indicatifs et hors frais de courtage.',
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                if (_incomeMode)
                  TextField(
                    controller: _incomeCtrl,
                    keyboardType: TextInputType.number,
                    inputFormatters: <TextInputFormatter>[
                      FilteringTextInputFormatter.digitsOnly,
                    ],
                    decoration: const InputDecoration(
                      labelText: 'Revenu mensuel net souhaité (FCFA)',
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                    onChanged: (_) => setState(() {}),
                  )
                else
                  TextField(
                    controller: _capitalCtrl,
                    keyboardType: TextInputType.number,
                    inputFormatters: <TextInputFormatter>[
                      FilteringTextInputFormatter.digitsOnly,
                    ],
                    decoration: const InputDecoration(
                      labelText: 'Capital investi (FCFA)',
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                    onChanged: (_) => setState(() {}),
                  ),
                const SizedBox(height: 12),
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: <Widget>[
                    Text('Rendement brut du dividende', style: theme.textTheme.bodyMedium),
                    Text('${formatAmount(_yieldPct)} %',
                        style: theme.textTheme.titleSmall
                            ?.copyWith(fontWeight: FontWeight.w700)),
                  ],
                ),
                Slider(
                  min: 1,
                  max: 15,
                  divisions: 28,
                  value: _yieldPct,
                  label: '${formatAmount(_yieldPct)} %',
                  onChanged: (v) => setState(() => _yieldPct = v),
                ),
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: <Widget>[
                    Text('Retenue fiscale indicative (IRVM)', style: theme.textTheme.bodyMedium),
                    Text('${formatAmount(_taxPct)} %',
                        style: theme.textTheme.titleSmall
                            ?.copyWith(fontWeight: FontWeight.w700)),
                  ],
                ),
                Slider(
                  min: 0,
                  max: 30,
                  divisions: 30,
                  value: _taxPct,
                  label: '${formatAmount(_taxPct)} %',
                  onChanged: (v) => setState(() => _taxPct = v),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        Card(
          margin: EdgeInsets.zero,
          child: Container(
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(16),
              gradient: LinearGradient(
                colors: <Color>[
                  colors.secondary.withValues(alpha: 0.14),
                  colors.surface,
                ],
              ),
            ),
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  _incomeMode
                      ? 'Capital à investir (estimation)'
                      : 'Revenu net mensuel estimé',
                  style: theme.textTheme.bodyMedium
                      ?.copyWith(color: colors.muted),
                ),
                const SizedBox(height: 6),
                Text(
                  formatFcfa(
                      (_incomeMode ? result.capital : result.monthlyNet)
                          ?.roundToDouble()),
                  style: theme.textTheme.headlineMedium?.copyWith(
                    fontWeight: FontWeight.bold,
                    color: colors.primary,
                  ),
                ),
                const SizedBox(height: 16),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    StatChip(
                        label: 'Rendement net',
                        value:
                            '${formatAmount(result.netYieldPct)} %'),
                    StatChip(
                        label: 'Dividende net annuel',
                        value: formatCompactFcfa(
                            result.annualNet.roundToDouble())),
                    StatChip(
                        label: 'Retenue annuelle',
                        value: formatCompactFcfa(
                            result.annualTax.roundToDouble())),
                  ],
                ),
                const SizedBox(height: 12),
                Text(
                  'Rendement brut saisi : ${formatAmount(_yieldPct)} % — revenu net annuel : '
                  '${formatFcfa(result.annualNet.roundToDouble())}.',
                  style: theme.textTheme.bodySmall
                      ?.copyWith(color: colors.muted),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        Text(
          'Simulation indicative à titre purement pédagogique. Le taux de retenue et les '
          'dividendes distribués dépendent des sociétés, de la fiscalité applicable et de votre SGI.',
          style: theme.textTheme.bodySmall?.copyWith(color: colors.muted),
        ),
      ],
    );
  }
}
