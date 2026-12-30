import 'dart:math' as math;

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/format.dart';
import '../../core/ui.dart';
import '../../core/widgets/company_logo.dart';
import 'guru_scorecard_card.dart';
import 'investor_models.dart' show QuoteStats;
import 'stock_detail_models.dart';
import 'stock_detail_providers.dart';
import 'stock_detail_valuation_widgets.dart';
import '../alerts/alerts_screen.dart' show showAlertFormDialog;

/// Fiche investisseur d'un titre : cotation, graphique, score IA, profil,
/// dividendes, actualités et prévision technique. Chaque section se dégrade
/// indépendamment (marché fermé, section en erreur…).
class StockDetailScreen extends ConsumerStatefulWidget {
  const StockDetailScreen({super.key, required this.symbol});

  final String symbol;

  @override
  ConsumerState<StockDetailScreen> createState() => _StockDetailScreenState();
}

class _StockDetailScreenState extends ConsumerState<StockDetailScreen> {
  String _period = '3M';
  final Map<String, GlobalKey> _jumpKeys = <String, GlobalKey>{};

  GlobalKey _keyFor(String id) => _jumpKeys.putIfAbsent(id, GlobalKey.new);

  void _jumpTo(String id) {
    final ctx = _jumpKeys[id]?.currentContext;
    if (ctx != null) {
      Scrollable.ensureVisible(
        ctx,
        duration: const Duration(milliseconds: 300),
        curve: Curves.easeOut,
      );
    }
  }

  Widget _wrapJump(String id, Widget child) =>
      KeyedSubtree(key: _keyFor(id), child: child);

  List<(String, String)> _jumpItems(SymbolDetail d) {
    final items = <(String, String)>[('top', 'Cours')];
    if (d.valuation != null && d.valuation!.hasFairValue) {
      items.add(('valuation', 'Valorisation'));
    }
    if (d.valuation?.guru != null && d.valuation!.guru!.hasData) {
      items.add(('style', 'Style'));
    }
    if (d.valuation != null && d.valuation!.hasKeyIndicators) {
      items.add(('indicateurs', 'Indicateurs'));
    }
    if (d.financials != null && d.financials!.hasData) {
      items.add(('finances', 'Finances'));
    }
    if (d.technicalsDetail != null && d.technicalsDetail!.hasData) {
      items.add(('technique', 'Technique'));
    }
    items.add(('dividendes', 'Dividendes'));
    items.add(('actualites', 'Actualités'));
    return items;
  }

  Future<void> _refresh() async {
    ref.invalidate(stockDetailProvider(widget.symbol));
    ref.invalidate(stockHistoryProvider((widget.symbol, _period)));
  }

  @override
  Widget build(BuildContext context) {
    final detail = ref.watch(stockDetailProvider(widget.symbol));
    return Scaffold(
      appBar: KoraAppBar(
        title: Text(widget.symbol),
        actions: <Widget>[
          IconButton(
            key: const Key('compare-symbol-btn'),
            tooltip: 'Comparer ce titre',
            icon: const Icon(Icons.compare_arrows),
            onPressed: () =>
                context.push('/marche/comparer?symbol=${widget.symbol}'),
          ),
          WatchlistStarButton(symbol: widget.symbol),
          IconButton(
            tooltip: 'Créer une alerte',
            icon: const Icon(Icons.notifications_none),
            onPressed: () =>
                showAlertFormDialog(context, initialSymbol: widget.symbol),
          ),
        ],
      ),
      body: detail.when(
        skipLoadingOnReload: true,
        loading: () => const LoadingView(message: 'Chargement des données…'),
        error: (error, _) => ErrorView(
          message:
              'Impossible de charger la fiche de ${widget.symbol}.\n$error',
          onRetry: _refresh,
        ),
        data: (d) => RefreshIndicator(
          onRefresh: _refresh,
          child: CustomScrollView(
            physics: const AlwaysScrollableScrollPhysics(),
            slivers: <Widget>[
              SliverPadding(
                padding: const EdgeInsets.all(16),
                sliver: SliverList(
                  delegate: SliverChildListDelegate(<Widget>[
                    _wrapJump('top', _HeaderCard(detail: d)),
                    const SizedBox(height: 12),
                    _ChartCard(
                      symbol: widget.symbol,
                      period: _period,
                      onPeriodChanged: (p) => setState(() => _period = p),
                    ),
                    if (d.valuation != null &&
                        d.valuation!.hasFairValue) ...<Widget>[
                      const SizedBox(height: 12),
                      _wrapJump(
                        'valuation',
                        ValuationInvestorCard(
                          symbol: d.symbol,
                          pack: d.valuation!,
                        ),
                      ),
                    ],
                    if (d.quoteStats != null) ...<Widget>[
                      const SizedBox(height: 12),
                      _QuoteStatsGridCard(stats: d.quoteStats!),
                    ],
                    const SizedBox(height: 10),
                    SizedBox(
                      height: 46,
                      child: _JumpBar(items: _jumpItems(d), onTap: _jumpTo),
                    ),
                    if (d.valuation?.guru != null &&
                        d.valuation!.guru!.hasData) ...<Widget>[
                      const SizedBox(height: 12),
                      _wrapJump(
                        'style',
                        GuruScorecardCard(pack: d.valuation!.guru!),
                      ),
                    ],
                    if (d.score != null) ...<Widget>[
                      const SizedBox(height: 12),
                      _ScoreCard(score: d.score!),
                    ],
                    if (d.valuation != null &&
                        d.valuation!.sectorComparison.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 12),
                      SectorComparisonCard(
                        symbol: d.symbol,
                        rows: d.valuation!.sectorComparison,
                        tooltip: d.valuation!.tooltipFor('sector_comparison'),
                      ),
                    ],
                    if (d.valuation != null &&
                        d.valuation!.hasKeyIndicators) ...<Widget>[
                      const SizedBox(height: 12),
                      _wrapJump(
                        'indicateurs',
                        KeyIndicatorsCard(
                          indicators: d.valuation!.keyIndicators,
                          tooltip: d.valuation!.tooltipFor('key_indicators'),
                        ),
                      ),
                    ],
                    const SizedBox(height: 12),
                    MyPositionOnStockCard(symbol: d.symbol),
                    if (d.financials != null &&
                        d.financials!.hasData) ...<Widget>[
                      const SizedBox(height: 12),
                      _wrapJump(
                        'finances',
                        FinancialStatementsCard(
                          statements: d.financials!,
                          tooltip: d.valuation?.tooltipFor('finances'),
                        ),
                      ),
                    ],
                    if (d.technicalsDetail != null &&
                        d.technicalsDetail!.hasData) ...<Widget>[
                      const SizedBox(height: 12),
                      _wrapJump(
                        'technique',
                        TechnicalGaugesCard(technicals: d.technicalsDetail!),
                      ),
                    ],
                    if (d.prediction != null) ...<Widget>[
                      const SizedBox(height: 12),
                      _PredictionCard(prediction: d.prediction!),
                    ],
                    const SizedBox(height: 12),
                    if (d.valuation?.dividendDetail != null &&
                        (d.valuation!.dividendDetail!.lastAmount != null ||
                            d
                                .valuation!
                                .dividendDetail!
                                .history
                                .isNotEmpty)) ...<Widget>[
                      DividendAnalyticsCard(
                        detail: d.valuation!.dividendDetail!,
                        tooltip: d.valuation!.tooltipFor('dividends'),
                      ),
                      const SizedBox(height: 12),
                    ],
                    ..._spaced(_profileCards(d)),
                    const SizedBox(height: 12),
                    _wrapJump('dividendes', _DividendsCard(detail: d)),
                    if (d.officialEvents.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 12),
                      _OfficialEventsCard(events: d.officialEvents),
                    ],
                    const SizedBox(height: 12),
                    _wrapJump('actualites', _NewsCard(detail: d)),
                    const SizedBox(height: 24),
                  ]),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// En-tête : symbole, nom, cours, variation et statistiques clés.
class _HeaderCard extends StatelessWidget {
  const _HeaderCard({required this.detail});

  final SymbolDetail detail;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final quote = detail.quote;
    final price =
        quote?.coursActuel ?? quote?.coursVeille ?? detail.history.lastPrice;
    // Marché fermé : pas de cours du jour (on affiche le dernier connu).
    final closed = quote == null || quote.coursActuel == null;

    final base = theme.cardTheme.color ?? colors.surface;
    return Container(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: colors.outlineVariant.withValues(alpha: 0.75),
        ),
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: <Color>[
            Color.alphaBlend(colors.primary.withValues(alpha: 0.10), base),
            base,
          ],
        ),
      ),
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              CompanyLogo(symbol: detail.symbol, size: 52),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      detail.symbol,
                      style: theme.textTheme.headlineSmall?.copyWith(
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                    if (detail.companyName != null) ...<Widget>[
                      const SizedBox(height: 2),
                      Text(
                        detail.companyName!,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: colors.muted,
                        ),
                      ),
                    ],
                  ],
                ),
              ),
              VariationChip(quote?.variationPct),
            ],
          ),
          const SizedBox(height: 12),
          PriceText(price, style: theme.textTheme.headlineSmall),
          if (detail.valuation != null &&
              detail.valuation!.hasFairValue) ...<Widget>[
            const SizedBox(height: 8),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
              decoration: BoxDecoration(
                color: colors.primary.withValues(alpha: 0.10),
                borderRadius: BorderRadius.circular(10),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Icon(Icons.balance_outlined, size: 16, color: colors.primary),
                  const SizedBox(width: 6),
                  Flexible(
                    child: Text(
                      'Juste valeur ${formatAmount(detail.valuation!.fairValue)} F · ${detail.valuation!.label ?? ''}',
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: colors.primary,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  if (detail.valuation!.upsidePct != null) ...<Widget>[
                    const SizedBox(width: 6),
                    Text(
                      formatPercent(detail.valuation!.upsidePct),
                      style: TextStyle(
                        fontSize: 11.5,
                        fontWeight: FontWeight.w800,
                        color: (detail.valuation!.upsidePct ?? 0) >= 0
                            ? colors.gain
                            : colors.loss,
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ],
          if (closed) ...<Widget>[
            const SizedBox(height: 4),
            Text(
              'Marché fermé — dernier cours connu',
              style: theme.textTheme.bodySmall?.copyWith(color: colors.muted),
            ),
          ],
          if (quote != null &&
              (quote.volume != null ||
                  quote.capitalisation != null)) ...<Widget>[
            const SizedBox(height: 16),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                if (quote.volume != null)
                  StatChip(
                    label: 'Volume',
                    value: formatCompactAmount(quote.volume),
                  ),
                if (quote.capitalisation != null)
                  StatChip(
                    label: 'Capitalisation',
                    value: formatCompactFcfa(quote.capitalisation),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

/// Graphique des cours + sélecteur de période. Seul ce bloc se recharge
/// quand on change de période.
class _ChartCard extends ConsumerWidget {
  const _ChartCard({
    required this.symbol,
    required this.period,
    required this.onPeriodChanged,
  });

  final String symbol;
  final String period;
  final ValueChanged<String> onPeriodChanged;

  static const _periods = <String>['1S', '1M', '3M', '6M', 'YTD', '1A', 'MAX'];

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final colors = Theme.of(context).colorScheme;
    final history = ref.watch(stockHistoryProvider((symbol, period)));
    return _CardSection(
      title: 'Cours',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Wrap(
            spacing: 5,
            runSpacing: 8,
            children: <Widget>[
              for (final p in _periods)
                _PeriodChip(
                  label: p,
                  selected: p == period,
                  onTap: () => onPeriodChanged(p),
                ),
            ],
          ),
          const SizedBox(height: 12),
          SizedBox(
            height: 230,
            child: history.when(
              skipLoadingOnReload: true,
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (error, _) => _InlineMessage(
                icon: Icons.cloud_off_outlined,
                text: 'Historique indisponible pour le moment.',
              ),
              data: (h) {
                if (h.error != null || h.points.length < 2) {
                  return const _InlineMessage(
                    icon: Icons.show_chart,
                    text: 'Pas assez de données sur cette période.',
                  );
                }
                final firstP = h.points.first.price;
                final lastP = h.points.last.price;
                final chgPct = (firstP != null && lastP != null && firstP > 0)
                    ? (lastP / firstP - 1) * 100
                    : null;
                final chgColor = chgPct == null || chgPct == 0
                    ? colors.muted
                    : (chgPct > 0 ? colors.gain : colors.loss);
                return Column(
                  children: <Widget>[
                    Align(
                      alignment: Alignment.centerLeft,
                      child: Text(
                        'Évolution sur la période : ${formatPercent(chgPct)}',
                        style: Theme.of(context).textTheme.labelMedium
                            ?.copyWith(
                              color: chgColor,
                              fontWeight: FontWeight.w600,
                            ),
                      ),
                    ),
                    const SizedBox(height: 4),
                    Expanded(
                      child: _PriceChart(points: h.points, period: period),
                    ),
                  ],
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

class _PeriodChip extends StatelessWidget {
  const _PeriodChip({
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final color = selected ? colors.primary : colors.muted;
    return InkWell(
      borderRadius: BorderRadius.circular(999),
      onTap: onTap,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 150),
        padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 6),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(999),
          color: selected
              ? colors.primary.withValues(alpha: 0.16)
              : colors.surfaceContainerHighest.withValues(alpha: 0.5),
          border: Border.all(
            color: selected
                ? colors.primary.withValues(alpha: 0.5)
                : colors.outlineVariant.withValues(alpha: 0.6),
          ),
        ),
        child: Text(
          label,
          style: Theme.of(context).textTheme.labelSmall?.copyWith(
            color: color,
            fontWeight: FontWeight.w700,
            fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
          ),
        ),
      ),
    );
  }
}

class _PriceChart extends StatelessWidget {
  const _PriceChart({required this.points, required this.period});

  final List<PricePoint> points;
  final String period;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final caption = Theme.of(context).textTheme.labelSmall?.copyWith(
      color: colors.muted,
      fontSize: 10,
      fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
    );

    final prices = points.map((p) => p.price!).toList();
    var minY = prices.reduce(math.min);
    var maxY = prices.reduce(math.max);
    final range = maxY - minY;
    final pad = range <= 0 ? math.max(1.0, maxY.abs() * 0.02) : range * 0.08;
    minY -= pad;
    maxY += pad;
    final yInterval = _niceInterval(range <= 0 ? pad * 2 : range);
    if (yInterval > 0) {
      minY = (minY / yInterval).floorToDouble() * yInterval;
      maxY = (maxY / yInterval).ceilToDouble() * yInterval;
      if (maxY - minY < yInterval) maxY = minY + yInterval;
    }

    // Hausse si le dernier cours visible >= au premier, baisse sinon.
    final up = prices.last >= prices.first;
    final lineColor = up ? colors.gain : colors.loss;

    final spots = <FlSpot>[
      for (var i = 0; i < points.length; i++)
        FlSpot(i.toDouble(), points[i].price!),
    ];

    String dateLabel(DateTime d) {
      String two(int v) => v.toString().padLeft(2, '0');
      return switch (period) {
        '1S' => '${two(d.day)}/${two(d.month)}',
        '1M' || '3M' => '${two(d.day)}/${two(d.month)}',
        '6M' || '1A' || 'YTD' => '${two(d.month)}/${two(d.year % 100)}',
        _ => '${d.year}',
      };
    }

    return LineChart(
      LineChartData(
        minX: 0,
        maxX: (points.length - 1).toDouble(),
        minY: minY,
        maxY: maxY,
        gridData: FlGridData(
          show: true,
          drawVerticalLine: false,
          horizontalInterval: yInterval,
          getDrawingHorizontalLine: (value) => FlLine(
            color: colors.outline.withValues(alpha: 0.12),
            strokeWidth: 1,
          ),
        ),
        borderData: FlBorderData(show: false),
        titlesData: FlTitlesData(
          leftTitles: const AxisTitles(
            sideTitles: SideTitles(showTitles: false),
          ),
          topTitles: const AxisTitles(
            sideTitles: SideTitles(showTitles: false),
          ),
          rightTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              minIncluded: false,
              maxIncluded: false,
              reservedSize: 48,
              interval: yInterval,
              getTitlesWidget: (value, meta) => Padding(
                padding: const EdgeInsets.only(left: 4),
                child: Text(
                  formatCompactAmount(value),
                  style: caption,
                  textAlign: TextAlign.left,
                ),
              ),
            ),
          ),
          bottomTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 24,
              interval: math.max(1, (points.length / 4).floor()).toDouble(),
              getTitlesWidget: (value, meta) {
                final i = value.round();
                if (i < 0 || i >= points.length) {
                  return const SizedBox.shrink();
                }
                final d = points[i].date;
                return Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(d == null ? '' : dateLabel(d), style: caption),
                );
              },
            ),
          ),
        ),
        lineTouchData: LineTouchData(
          handleBuiltInTouches: true,
          touchTooltipData: LineTouchTooltipData(
            getTooltipColor: (_) => colors.surfaceContainerHighest,
            getTooltipItems: (touchedSpots) => touchedSpots.map((s) {
              final i = s.x.round();
              final d = (i >= 0 && i < points.length) ? points[i].date : null;
              final date = d == null
                  ? ''
                  : '${d.day.toString().padLeft(2, '0')}/${d.month.toString().padLeft(2, '0')}/${d.year}';
              return LineTooltipItem(
                '${formatFcfa(s.y)}${date.isEmpty ? '' : '\n$date'}',
                TextStyle(
                  color: colors.onSurface,
                  fontWeight: FontWeight.bold,
                  fontSize: 12,
                  fontFeatures: const <FontFeature>[
                    FontFeature.tabularFigures(),
                  ],
                ),
              );
            }).toList(),
          ),
        ),
        lineBarsData: <LineChartBarData>[
          LineChartBarData(
            spots: spots,
            isCurved: true,
            curveSmoothness: 0.22,
            color: lineColor,
            barWidth: 2.4,
            isStrokeCapRound: true,
            dotData: const FlDotData(show: false),
            belowBarData: BarAreaData(
              show: true,
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                colors: <Color>[
                  lineColor.withValues(alpha: 0.28),
                  lineColor.withValues(alpha: 0.02),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// Intervalle « rond » pour l'axe des prix (~3 graduations).
  double _niceInterval(double range) {
    if (range <= 0) return 1;
    final rough = range / 3;
    final exp = (math.log(rough) / math.ln10).floor();
    final base = math.pow(10, exp).toDouble();
    for (final m in const <double>[1, 2, 2.5, 5, 10]) {
      if (base * m >= rough) return base * m;
    }
    return base * 10;
  }
}

/// Score & signal du jour.
class _ScoreCard extends StatelessWidget {
  const _ScoreCard({required this.score});

  final AiScore score;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final value = (score.score ?? 0).clamp(0, 100).toDouble();
    final signal = (score.signal ?? '').trim().toUpperCase();
    // Le moteur renvoie des signaux français (Achat / Accumuler / Neutre / Alléger).
    final isBuy = signal == 'ACHAT' || signal == 'BUY';
    final isAccum = signal == 'ACCUMULER';
    final isReduce =
        signal == 'ALLÉGER' ||
        signal == 'ALLEGER' ||
        signal == 'VENDRE' ||
        signal == 'SELL';
    final signalColor = (isBuy || isAccum)
        ? colors.gain
        : (isReduce ? colors.loss : colors.muted);

    return _CardSection(
      title: 'Score & Signal',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: <Widget>[
              Text(
                formatAmount(value),
                style: theme.textTheme.headlineMedium?.copyWith(
                  fontWeight: FontWeight.bold,
                  color: signalColor,
                  fontFeatures: const <FontFeature>[
                    FontFeature.tabularFigures(),
                  ],
                ),
              ),
              Padding(
                padding: const EdgeInsets.only(left: 4, bottom: 6),
                child: Text(
                  '/ 100',
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: colors.muted,
                  ),
                ),
              ),
              const Spacer(),
              Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: 12,
                  vertical: 6,
                ),
                decoration: BoxDecoration(
                  color: signalColor.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(999),
                  border: Border.all(color: signalColor.withValues(alpha: 0.4)),
                ),
                child: Text(
                  signal.isEmpty ? 'NEUTRE' : signal,
                  style: theme.textTheme.labelMedium?.copyWith(
                    color: signalColor,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          ClipRRect(
            borderRadius: BorderRadius.circular(8),
            child: LinearProgressIndicator(
              value: value / 100,
              minHeight: 8,
              color: signalColor,
              backgroundColor: colors.outline.withValues(alpha: 0.15),
            ),
          ),
          if (score.technicalBlock != null ||
              score.fundamentalBlock != null) ...<Widget>[
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                if (score.technicalBlock != null)
                  StatChip(
                    label: 'Bloc technique',
                    value: formatAmount(score.technicalBlock),
                  ),
                if (score.fundamentalBlock != null)
                  StatChip(
                    label: 'Bloc fondamental',
                    value: formatAmount(score.fundamentalBlock),
                  ),
              ],
            ),
          ],
          if (score.reasons.isNotEmpty) ...<Widget>[
            const SizedBox(height: 10),
            for (final r in score.reasons.take(4))
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 2),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Icon(Icons.chevron_right, size: 16, color: colors.muted),
                    Expanded(child: Text(r, style: theme.textTheme.bodySmall)),
                  ],
                ),
              ),
          ],
          if (score.day != null) ...<Widget>[
            const SizedBox(height: 8),
            Text(
              'Au ${formatDate(score.day)}',
              style: theme.textTheme.bodySmall?.copyWith(color: colors.muted),
            ),
          ],
        ],
      ),
    );
  }
}

/// Cartes de la fiche société : « Profil » (identité, direction,
/// actionnaires), « Fondamentaux » (performance et données de marché) et
/// « Analyse technique » (synthèse des signaux). La liste ne contient que
/// les cartes pertinentes pour les données reçues.
List<Widget> _profileCards(SymbolDetail d) {
  if (d.profileError != null || d.companyProfile.isEmpty) {
    return <Widget>[_ProfileCard(detail: d)];
  }
  final company = d.companyProfile;
  return <Widget>[
    if (company.hasIdentity) _ProfileCard(detail: d),
    if (company.hasFundamentals) _FundamentalsCard(profile: company),
    if (company.technical != null) _TechnicalsCard(summary: company.technical!),
  ];
}

/// Espace les cartes de 12 px (la marge externe reste gérée par l'écran).
List<Widget> _spaced(List<Widget> cards) {
  return <Widget>[
    for (var i = 0; i < cards.length; i++) ...<Widget>[
      if (i > 0) const SizedBox(height: 12),
      cards[i],
    ],
  ];
}

/// Profil : identité de la société, présentation (réécrite par l'IA),
/// direction et actionnaires. Aucune donnée brute (JSON) ni champ interne
/// (source, contact, date de collecte) n'est affiché.
class _ProfileCard extends StatelessWidget {
  const _ProfileCard({required this.detail});

  final SymbolDetail detail;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    if (detail.profileError != null) {
      return _CardSection(
        title: 'Profil',
        child: Text(
          'Profil indisponible pour le moment.',
          style: theme.textTheme.bodyMedium?.copyWith(
            color: theme.colorScheme.muted,
          ),
        ),
      );
    }
    final company = detail.companyProfile;
    if (company.isEmpty || !company.hasIdentity) {
      return _CardSection(
        title: 'Profil',
        child: Text(
          'Aucune information disponible.',
          style: theme.textTheme.bodyMedium?.copyWith(
            color: theme.colorScheme.muted,
          ),
        ),
      );
    }
    return _CardSection(
      title: 'Profil',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          if (company.presentation != null) ...<Widget>[
            Text(
              company.presentation!,
              style: theme.textTheme.bodyMedium?.copyWith(height: 1.5),
            ),
            const SizedBox(height: 6),
            Text(
              "Résumé rédigé par l'IA à partir de données publiques.",
              style: theme.textTheme.labelSmall?.copyWith(
                color: theme.colorScheme.muted,
              ),
            ),
            const SizedBox(height: 12),
          ],
          for (final row in <({String label, String value})>[
            if (company.sectorName != null)
              (label: 'Secteur', value: company.sectorName!),
            if (company.code != null) (label: 'Code', value: company.code!),
            if (company.nombreTitres != null)
              (label: 'Nombre de titres', value: company.nombreTitres!),
            if (company.flottant != null)
              (label: 'Flottant', value: company.flottant!),
            if (company.valorisation != null)
              (label: 'Valorisation', value: company.valorisation!),
          ])
            _LabelValueRow(label: row.label, value: row.value),
          if (company.dirigeants.isNotEmpty) ...<Widget>[
            const _SubSectionTitle('Direction'),
            for (final p in company.dirigeants)
              _LabelValueRow(label: p.role, value: p.name),
          ],
          if (company.shareholders.isNotEmpty) ...<Widget>[
            const _SubSectionTitle('Principaux actionnaires'),
            _ShareholdersTable(shareholders: company.shareholders),
          ],
        ],
      ),
    );
  }
}

/// Fondamentaux : tableau de performance financière, indicateurs de marché,
/// fourchettes de cours et dividendes annuels.
class _FundamentalsCard extends StatelessWidget {
  const _FundamentalsCard({required this.profile});

  final CompanyProfile profile;

  @override
  Widget build(BuildContext context) {
    final market = profile.market;
    final day = market?.day;
    return _CardSection(
      title: 'Fondamentaux',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          if (profile.performance != null) ...<Widget>[
            const _SubSectionTitle('Performance financière', top: 0),
            _PerformanceTable(table: profile.performance!),
          ],
          if (market != null) ...<Widget>[
            const _SubSectionTitle('Indicateurs de marché'),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                if (market.beta1an != null)
                  StatChip(
                    label: 'Bêta (1 an)',
                    value: formatAmount(market.beta1an),
                  ),
                if (market.rsi14 != null)
                  StatChip(
                    label: 'RSI (14 j)',
                    value: formatAmount(market.rsi14),
                  ),
                if (market.capitalEchangePct != null)
                  StatChip(
                    label: 'Capital échangé',
                    value: '${formatAmount(market.capitalEchangePct)} %',
                  ),
                if (market.valorisationMillions != null)
                  StatChip(
                    label: 'Valorisation',
                    value: formatCompactFcfa(
                      market.valorisationMillions! * 1e6,
                    ),
                  ),
              ],
            ),
          ],
          if (day != null) ...<Widget>[
            const _SubSectionTitle('Séance du jour'),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                if (day.open != null)
                  StatChip(label: 'Ouverture', value: formatAmount(day.open)),
                if (day.high != null)
                  StatChip(label: 'Plus haut', value: formatAmount(day.high)),
                if (day.low != null)
                  StatChip(label: 'Plus bas', value: formatAmount(day.low)),
                if (day.volume != null)
                  StatChip(
                    label: 'Volume',
                    value: formatCompactAmount(day.volume),
                  ),
              ],
            ),
          ],
          if (profile.ranges.isNotEmpty) ...<Widget>[
            const _SubSectionTitle('Fourchettes de cours'),
            _RangesTable(ranges: profile.ranges),
          ],
          if (profile.dividendHistory.isNotEmpty) ...<Widget>[
            const _SubSectionTitle('Dividendes par exercice'),
            _DividendYearsTable(dividends: profile.dividendHistory),
          ],
        ],
      ),
    );
  }
}

/// Analyse technique : synthèse des signaux détectés (comptages par groupe
/// et direction dominante). Les textes détaillés, repris d'une source
/// externe, ne sont volontairement pas affichés.
class _TechnicalsCard extends StatelessWidget {
  const _TechnicalsCard({required this.summary});

  final TechnicalSummary summary;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return _CardSection(
      title: 'Analyse technique',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          _LabelValueRow(
            label: 'Lecture globale',
            value: _majorityLabel(summary.majority),
            valueColor: _majorityColor(summary.majority, colors),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: <Widget>[
              _SignalCountChip(
                count: summary.up,
                singular: 'haussier',
                color: colors.gain,
              ),
              _SignalCountChip(
                count: summary.down,
                singular: 'baissier',
                color: colors.loss,
              ),
              _SignalCountChip(
                count: summary.neutral,
                singular: 'neutre',
                color: colors.muted,
              ),
            ],
          ),
          if (summary.groups.isNotEmpty) ...<Widget>[
            const _SubSectionTitle('Par famille de signaux'),
            for (final g in summary.groups)
              _LabelValueRow(
                label: g.label,
                value:
                    '${_majorityLabel(g.majority)} · ${g.majorityCount}/${g.total}',
                valueColor: _majorityColor(g.majority, colors),
              ),
          ],
          const SizedBox(height: 10),
          Text(
            'Synthèse calculée à partir des signaux techniques détectés.',
            style: theme.textTheme.labelSmall?.copyWith(color: colors.muted),
          ),
        ],
      ),
    );
  }

  static String _majorityLabel(String majority) {
    return switch (majority) {
      'up' => 'Haussier',
      'down' => 'Baissier',
      _ => 'Neutre',
    };
  }

  static Color _majorityColor(String majority, ColorScheme colors) {
    return switch (majority) {
      'up' => colors.gain,
      'down' => colors.loss,
      _ => colors.muted,
    };
  }
}

class _SignalCountChip extends StatelessWidget {
  const _SignalCountChip({
    required this.count,
    required this.singular,
    required this.color,
  });

  final int count;
  final String singular;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final label = count > 1 ? '${singular}s' : singular;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: color.withValues(alpha: 0.35)),
      ),
      child: Text(
        '$count $label',
        style: Theme.of(context).textTheme.labelSmall?.copyWith(
          color: color,
          fontWeight: FontWeight.w700,
          fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
        ),
      ),
    );
  }
}

/// Ligne libellé/valeur utilisée dans les cartes de la fiche.
class _LabelValueRow extends StatelessWidget {
  const _LabelValueRow({
    required this.label,
    required this.value,
    this.valueColor,
  });

  final String label;
  final String value;
  final Color? valueColor;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Expanded(
            flex: 2,
            child: Text(
              label,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.muted,
              ),
            ),
          ),
          Expanded(
            flex: 3,
            child: Text(
              value,
              style: theme.textTheme.bodyMedium?.copyWith(color: valueColor),
            ),
          ),
        ],
      ),
    );
  }
}

/// Titre de sous-section à l'intérieur d'une carte.
class _SubSectionTitle extends StatelessWidget {
  const _SubSectionTitle(this.text, {this.top = 14});

  final String text;
  final double top;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: EdgeInsets.only(top: top, bottom: 8),
      child: Text(
        text,
        style: theme.textTheme.labelMedium?.copyWith(
          color: theme.colorScheme.muted,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }
}

/// Style commun des tableaux de la fiche : liserés horizontaux discrets.
class _FicheTable extends StatelessWidget {
  const _FicheTable({
    required this.columnWidths,
    required this.headers,
    required this.rows,
    this.numericColumns = const <int>{},
  });

  final Map<int, TableColumnWidth> columnWidths;

  /// Libellés d'en-tête (chaîne vide = cellule muette, ex. colonne métrique).
  final List<String> headers;

  /// Cellules déjà rendues en texte brut ; `—` si absente.
  final List<List<String>> rows;

  /// Colonnes alignées à droite (chiffres).
  final Set<int> numericColumns;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final headerStyle = theme.textTheme.labelSmall?.copyWith(
      color: colors.muted,
      fontWeight: FontWeight.w700,
    );
    final cellStyle = theme.textTheme.bodySmall?.copyWith(
      fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
    );
    final borderSide = BorderSide(
      color: colors.outline.withValues(alpha: 0.15),
    );

    Widget cell(String text, int column, {required bool header}) {
      final align = numericColumns.contains(column)
          ? TextAlign.right
          : TextAlign.left;
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 7, horizontal: 6),
        child: Text(
          text,
          textAlign: align,
          style: header ? headerStyle : cellStyle,
        ),
      );
    }

    return Table(
      columnWidths: columnWidths,
      defaultVerticalAlignment: TableCellVerticalAlignment.middle,
      border: TableBorder(
        top: borderSide,
        bottom: borderSide,
        horizontalInside: borderSide,
      ),
      children: <TableRow>[
        TableRow(
          children: <Widget>[
            for (var c = 0; c < headers.length; c++)
              cell(headers[c], c, header: true),
          ],
        ),
        for (final row in rows)
          TableRow(
            children: <Widget>[
              for (var c = 0; c < row.length; c++)
                cell(row[c], c, header: false),
            ],
          ),
      ],
    );
  }
}

/// Actionnaires : nom + part en pourcentage.
class _ShareholdersTable extends StatelessWidget {
  const _ShareholdersTable({required this.shareholders});

  final List<Shareholder> shareholders;

  @override
  Widget build(BuildContext context) {
    return _FicheTable(
      columnWidths: const <int, TableColumnWidth>{
        0: FlexColumnWidth(3),
        1: FlexColumnWidth(1),
      },
      headers: const <String>['Actionnaire', 'Part'],
      numericColumns: const <int>{1},
      rows: <List<String>>[
        for (final s in shareholders)
          <String>[
            s.name ?? '—',
            s.pct == null
                ? '—'
                : (s.pct!.contains('%') ? s.pct! : '${s.pct} %'),
          ],
      ],
    );
  }
}

/// Performance financière : métriques en lignes, années en colonnes ; le
/// tableau défile horizontalement si les années débordent.
class _PerformanceTable extends StatelessWidget {
  const _PerformanceTable({required this.table});

  final PerformanceTable table;

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: _FicheTable(
        columnWidths: <int, TableColumnWidth>{
          0: const FixedColumnWidth(150),
          for (var i = 1; i <= table.years.length; i++)
            i: const FixedColumnWidth(78),
        },
        headers: <String>['', ...table.years],
        numericColumns: <int>{for (var i = 1; i <= table.years.length; i++) i},
        rows: <List<String>>[
          for (final row in table.rows)
            <String>[
              row.label,
              for (final year in table.years) row.byYear[year] ?? '—',
            ],
        ],
      ),
    );
  }
}

/// Fourchettes de cours par période, variation colorée.
class _RangesTable extends StatelessWidget {
  const _RangesTable({required this.ranges});

  final List<PriceRange> ranges;

  @override
  Widget build(BuildContext context) {
    return _FicheTable(
      columnWidths: const <int, TableColumnWidth>{
        0: FlexColumnWidth(2),
        1: FlexColumnWidth(1),
        2: FlexColumnWidth(1),
        3: FlexColumnWidth(1),
      },
      headers: const <String>['Période', 'Plus haut', 'Plus bas', 'Var.'],
      numericColumns: const <int>{1, 2, 3},
      rows: <List<String>>[
        for (final r in ranges)
          <String>[
            r.label,
            formatAmount(r.high),
            formatAmount(r.low),
            formatPercent(r.variationPct),
          ],
      ],
    );
  }
}

/// Dividendes annuels (montant + rendement).
class _DividendYearsTable extends StatelessWidget {
  const _DividendYearsTable({required this.dividends});

  final List<DividendYear> dividends;

  @override
  Widget build(BuildContext context) {
    return _FicheTable(
      columnWidths: const <int, TableColumnWidth>{
        0: FlexColumnWidth(1),
        1: FlexColumnWidth(1),
        2: FlexColumnWidth(1),
      },
      headers: const <String>['Année', 'Dividende (FCFA)', 'Rendement'],
      numericColumns: const <int>{1, 2},
      rows: <List<String>>[
        for (final d in dividends)
          <String>[
            d.year?.toString() ?? '—',
            formatAmount(d.montant),
            d.rendementPct == null ? '—' : '${formatAmount(d.rendementPct)} %',
          ],
      ],
    );
  }
}

/// Libellés des dividendes versés.
class _DividendsCard extends StatelessWidget {
  const _DividendsCard({required this.detail});

  final SymbolDetail detail;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    Widget body;
    if (detail.dividendsError != null) {
      body = Text(
        'Dividendes indisponibles pour le moment.',
        style: theme.textTheme.bodyMedium?.copyWith(
          color: theme.colorScheme.muted,
        ),
      );
    } else if (detail.dividends.isEmpty) {
      body = Text(
        'Aucun dividende récent.',
        style: theme.textTheme.bodyMedium?.copyWith(
          color: theme.colorScheme.muted,
        ),
      );
    } else {
      body = Column(
        children: <Widget>[
          for (final item in detail.dividends)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          item.symbol ?? item.company ?? 'Dividende',
                          style: theme.textTheme.bodyMedium?.copyWith(
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          <String>[
                            if (item.statusLabel != null) item.statusLabel!,
                            if (item.rendement != null)
                              'Rendement ${formatPercent(item.rendement)}',
                            if (item.exDividende != null)
                              'Ex-dividende ${item.exDividende}',
                            if (item.datePaiement != null)
                              'Paiement ${item.datePaiement}',
                          ].join(' · '),
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: theme.colorScheme.muted,
                          ),
                        ),
                      ],
                    ),
                  ),
                  Text(
                    formatFcfa(item.dividende),
                    style: theme.textTheme.bodyMedium?.copyWith(
                      fontWeight: FontWeight.bold,
                      fontFeatures: const <FontFeature>[
                        FontFeature.tabularFigures(),
                      ],
                    ),
                  ),
                ],
              ),
            ),
        ],
      );
    }
    return _CardSection(title: 'Dividendes', child: body);
  }
}

/// Annonces officielles BRVM du titre (convocations AG, fractionnements, avis).
class _OfficialEventsCard extends StatelessWidget {
  const _OfficialEventsCard({required this.events});

  final List<StockNewsItem> events;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return _CardSection(
      title: 'Annonces officielles',
      child: Column(
        children: <Widget>[
          for (final e in events.take(8))
            ListTile(
              contentPadding: EdgeInsets.zero,
              dense: true,
              leading: Icon(Icons.picture_as_pdf_outlined, color: colors.error),
              title: Text(
                e.title ?? 'Annonce',
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
              ),
              subtitle: e.date != null ? Text(e.date!) : null,
              onTap: e.url == null
                  ? null
                  : () async {
                      final uri = Uri.tryParse(e.url!);
                      if (uri == null) return;
                      try {
                        await launchUrl(
                          uri,
                          mode: LaunchMode.externalApplication,
                        );
                      } catch (_) {}
                    },
            ),
        ],
      ),
    );
  }
}

/// Actualités du titre (ouverture du lien dans le navigateur).
class _NewsCard extends StatelessWidget {
  const _NewsCard({required this.detail});

  final SymbolDetail detail;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    Widget body;
    if (detail.newsError != null) {
      body = Text(
        'Actualités indisponibles pour le moment.',
        style: theme.textTheme.bodyMedium?.copyWith(
          color: theme.colorScheme.muted,
        ),
      );
    } else if (detail.news.isEmpty) {
      body = Text(
        'Aucune actualité récente.',
        style: theme.textTheme.bodyMedium?.copyWith(
          color: theme.colorScheme.muted,
        ),
      );
    } else {
      body = Column(
        children: <Widget>[
          for (final item in detail.news)
            InkWell(
              borderRadius: BorderRadius.circular(10),
              onTap: item.url != null
                  ? () => _openUrl(context, item.url!)
                  : null,
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          if (item.date != null)
                            Text(
                              item.date!,
                              style: theme.textTheme.labelSmall?.copyWith(
                                color: theme.colorScheme.muted,
                              ),
                            ),
                          Text(
                            item.title ?? 'Actualité',
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: theme.textTheme.bodyMedium,
                          ),
                          if (item.snippet != null) ...<Widget>[
                            const SizedBox(height: 2),
                            Text(
                              item.snippet!,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: theme.colorScheme.muted,
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                    if (item.url != null)
                      Padding(
                        padding: const EdgeInsets.only(left: 8),
                        child: Icon(
                          Icons.open_in_new,
                          size: 16,
                          color: theme.colorScheme.muted,
                        ),
                      ),
                  ],
                ),
              ),
            ),
        ],
      );
    }
    return _CardSection(title: 'Actualités', child: body);
  }

  Future<void> _openUrl(BuildContext context, String raw) async {
    final url = Uri.tryParse(raw);
    if (url == null) return;
    try {
      await launchUrl(url, mode: LaunchMode.externalApplication);
    } catch (_) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Impossible d’ouvrir le lien.')),
        );
      }
    }
  }
}

/// Prévision technique (IA) : tendance, confiance, configuration.
class _PredictionCard extends StatelessWidget {
  const _PredictionCard({required this.prediction});

  final PredictionInfo prediction;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final trend = prediction.trend;
    final trendText = trend?.toUpperCase() ?? '—';
    final trendColor = _trendColor(trend, colors);
    final confidence = prediction.confidence;
    final confidenceText = confidence == null
        ? null
        : confidence <= 1
        ? formatPercent(confidence * 100)
        : formatPercent(confidence);

    return _CardSection(
      title: 'Prévision technique',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: <Widget>[
              Expanded(
                child: _InfoRow(
                  label: 'Tendance',
                  value: trendText,
                  valueColor: trendColor,
                ),
              ),
              if (confidenceText != null)
                _InfoRow(
                  label: 'Confiance',
                  value: confidenceText,
                  alignEnd: true,
                ),
            ],
          ),
          if (prediction.technicalConfig != null) ...<Widget>[
            const SizedBox(height: 12),
            Text(
              prediction.technicalConfig!,
              style: theme.textTheme.bodySmall?.copyWith(
                color: colors.muted,
                height: 1.5,
              ),
            ),
          ],
        ],
      ),
    );
  }

  Color _trendColor(String? trend, ColorScheme colors) {
    if (trend == null) return colors.muted;
    final t = trend.toUpperCase();
    if (t.contains('HAUSSE') ||
        t.contains('UP') ||
        t.contains('BULLISH') ||
        t.contains('RISE')) {
      return colors.gain;
    }
    if (t.contains('BAISSE') ||
        t.contains('DOWN') ||
        t.contains('BEARISH') ||
        t.contains('FALL')) {
      return colors.loss;
    }
    return colors.muted;
  }
}

class _InfoRow extends StatelessWidget {
  const _InfoRow({
    required this.label,
    required this.value,
    this.valueColor,
    this.alignEnd = false,
  });

  final String label;
  final String value;
  final Color? valueColor;
  final bool alignEnd;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: alignEnd
          ? CrossAxisAlignment.end
          : CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          label,
          style: theme.textTheme.bodySmall?.copyWith(
            color: theme.colorScheme.muted,
          ),
        ),
        const SizedBox(height: 2),
        Text(
          value,
          style: theme.textTheme.titleMedium?.copyWith(
            fontWeight: FontWeight.bold,
            color: valueColor,
            fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
          ),
        ),
      ],
    );
  }
}

/// Carte de section standard : titre + contenu, marge basse gérée par
/// l'écran.
class _CardSection extends StatelessWidget {
  const _CardSection({required this.title, required this.child});

  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              title,
              style: theme.textTheme.titleSmall?.copyWith(
                fontWeight: FontWeight.w700,
                color: theme.colorScheme.primary,
              ),
            ),
            const SizedBox(height: 12),
            child,
          ],
        ),
      ),
    );
  }
}

class _InlineMessage extends StatelessWidget {
  const _InlineMessage({required this.icon, required this.text});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Icon(icon, size: 32, color: colors.muted),
          const SizedBox(height: 8),
          Text(
            text,
            textAlign: TextAlign.center,
            style: Theme.of(
              context,
            ).textTheme.bodySmall?.copyWith(color: colors.muted),
          ),
        ],
      ),
    );
  }
}

/// Barre d'accès rapide aux sections de la fiche (pilules « ActionChip » dans
/// l'AppBar, sans ajouter de TabBar ni casser la liste continue de cartes).
class _JumpBar extends StatelessWidget implements PreferredSizeWidget {
  const _JumpBar({required this.items, required this.onTap});

  final List<(String, String)> items;
  final ValueChanged<String> onTap;

  @override
  Size get preferredSize => const Size.fromHeight(42);

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 42,
      child: ListView.separated(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.fromLTRB(12, 2, 12, 6),
        itemCount: items.length,
        separatorBuilder: (_, _) => const SizedBox(width: 6),
        itemBuilder: (context, i) {
          final (id, label) = items[i];
          return ActionChip(
            label: Text(label, style: const TextStyle(fontSize: 11.5)),
            visualDensity: VisualDensity.compact,
            padding: EdgeInsets.zero,
            onPressed: () => onTap(id),
          );
        },
      ),
    );
  }
}

/// Grille de cotation 3×3 (ouverture, haut, bas, volume, capitalisation, PER,
/// plus haut/plus bas 52 semaines, volume moyen 20 jours) façon terminal.
class _QuoteStatsGridCard extends StatelessWidget {
  const _QuoteStatsGridCard({required this.stats});

  final QuoteStats stats;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    String num(double? v) => v == null ? '—' : formatAmount(v);
    final rows = <List<(String, String)>>[
      <(String, String)>[
        ('Ouv.', num(stats.open)),
        (
          'Vol.',
          stats.volume == null ? '—' : formatCompactAmount(stats.volume),
        ),
        ('52s H', num(stats.week52High)),
      ],
      <(String, String)>[
        ('Haut', num(stats.high)),
        ('Cap.', formatCompactFcfa(stats.capitalisation)),
        ('52s B', num(stats.week52Low)),
      ],
      <(String, String)>[
        ('Bas', num(stats.low)),
        ('PER', stats.per == null ? '—' : '${formatAmount(stats.per)}x'),
        (
          'V.m(20)',
          stats.avgVolume20d == null
              ? '—'
              : formatCompactAmount(stats.avgVolume20d),
        ),
      ],
    ];
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 12),
        child: Column(
          children: <Widget>[
            for (var r = 0; r < rows.length; r++) ...<Widget>[
              if (r > 0)
                Divider(
                  height: 1,
                  color: colors.outlineVariant.withValues(alpha: 0.5),
                ),
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 7),
                child: Row(
                  children: <Widget>[
                    for (final cell in rows[r])
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              cell.$1,
                              style: theme.textTheme.labelSmall?.copyWith(
                                color: colors.muted,
                              ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              cell.$2,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: theme.textTheme.bodyMedium?.copyWith(
                                fontWeight: FontWeight.w700,
                                fontFeatures: const <FontFeature>[
                                  FontFeature.tabularFigures(),
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
