import 'dart:math' as math;

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/info_sheet.dart';
import '../../core/ui.dart';
import '../chat/chat_providers.dart';
import '../watchlist/watchlist_providers.dart';
import '../portfolio/portfolio_providers.dart';
import 'investor_models.dart';

/// Carte de section cohérente avec le design Kora (bordure, rayon 16, titre).
class InvestorSectionCard extends StatelessWidget {
  const InvestorSectionCard({
    super.key,
    required this.title,
    required this.child,
    this.tooltip,
    this.trailing,
  });

  final String title;
  final Widget child;
  final String? tooltip;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    title,
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w700,
                      color: colors.primary,
                    ),
                  ),
                ),
                if (tooltip != null && tooltip!.isNotEmpty)
                  InkWell(
                    borderRadius: BorderRadius.circular(20),
                    onTap: () =>
                        showInfoSheet(context, title: title, body: tooltip!),
                    child: Padding(
                      padding: const EdgeInsets.all(4),
                      child: Icon(Icons.help_outline,
                          size: 18, color: colors.muted),
                    ),
                  ),
                ?trailing,
              ],
            ),
            const SizedBox(height: 12),
            child,
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// 1. Juste valeur (fair value)
// ---------------------------------------------------------------------------
class ValuationInvestorCard extends StatelessWidget {
  const ValuationInvestorCard({
    super.key,
    required this.symbol,
    required this.pack,
  });

  final String symbol;
  final ValuationPack pack;

  Color _upColor(ColorScheme colors, double? up) {
    if (up == null || up.abs() < 0.01) return colors.muted;
    return up > 0 ? colors.gain : colors.loss;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final upColor = _upColor(colors, pack.upsidePct);
    final pos = (pack.gaugePosition ?? 0.5).clamp(0.0, 1.0).toDouble();

    return InvestorSectionCard(
      title: 'Juste valeur',
      tooltip: pack.tooltipFor('valuation'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: <Widget>[
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text('Estimation de juste valeur',
                        style: theme.textTheme.bodySmall
                            ?.copyWith(color: colors.muted)),
                    const SizedBox(height: 2),
                    Text(
                      formatFcfa(pack.fairValue),
                      style: theme.textTheme.headlineSmall?.copyWith(
                        fontWeight: FontWeight.bold,
                        color: colors.primary,
                        fontFeatures: const <FontFeature>[
                          FontFeature.tabularFigures()
                        ],
                      ),
                    ),
                  ],
                ),
              ),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: <Widget>[
                  Container(
                    padding:
                        const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                    decoration: BoxDecoration(
                      color: upColor.withValues(alpha: 0.13),
                      borderRadius: BorderRadius.circular(999),
                      border:
                          Border.all(color: upColor.withValues(alpha: 0.35)),
                    ),
                    child: Text(
                      pack.label ?? '—',
                      style: theme.textTheme.labelLarge
                          ?.copyWith(color: upColor, fontWeight: FontWeight.w700),
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    'Potentiel : ${formatPercent(pack.upsidePct)}',
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: upColor,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ],
              ),
            ],
          ),
          const SizedBox(height: 16),
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 6),
            child: _GaugeWithMarker(position: pos),
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: <Widget>[
              if (pack.fairValueLow != null && pack.fairValueHigh != null)
                StatChip(
                  label: 'Fourchette estimée',
                  value:
                      '${formatAmount(pack.fairValueLow)}–${formatAmount(pack.fairValueHigh)}',
                ),
              if (pack.marginOfSafetyPct != null)
                StatChip(
                  label: 'Marge de sécurité',
                  value: formatPercent(pack.marginOfSafetyPct),
                ),
              if (pack.confidence != null)
                StatChip(label: 'Confiance modèle', value: pack.confidence!),
              if (pack.costOfEquityPct != null)
                StatChip(
                    label: 'Coût du capital',
                    value: '${formatAmount(pack.costOfEquityPct)} %'),
            ],
          ),
          if (pack.methods.isNotEmpty) ...<Widget>[
            const SizedBox(height: 14),
            Text('Méthodes de valorisation',
                style: theme.textTheme.labelLarge
                    ?.copyWith(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            for (final m in pack.methods)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(m.label,
                              style: theme.textTheme.bodyMedium
                                  ?.copyWith(fontWeight: FontWeight.w600)),
                          if (m.detail != null)
                            Text(m.detail!.replaceAll(' %', '\u00A0%'),
                                style: theme.textTheme.bodySmall
                                    ?.copyWith(color: colors.muted)),
                        ],
                      ),
                    ),
                    const SizedBox(width: 12),
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: <Widget>[
                        Text(formatFcfa(m.value?.roundToDouble()),
                            style: theme.textTheme.bodyMedium?.copyWith(
                              fontWeight: FontWeight.w700,
                              fontFeatures: const <FontFeature>[
                                FontFeature.tabularFigures()
                              ],
                            )),
                        if (m.weight != null)
                          Text('Poids ${formatAmount(m.weight! * 100)} %',
                              style: theme.textTheme.labelSmall
                                  ?.copyWith(color: colors.muted)),
                      ],
                    ),
                  ],
                ),
              ),
          ],
          if (pack.multiples.isNotEmpty) ...<Widget>[
            const SizedBox(height: 6),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                if (pack.multiples['per'] != null)
                  StatChip(
                    label: 'PER',
                    value: '${formatAmount(pack.multiples['per'])}x',
                  ),
                if (pack.multiples['per_sector_median'] != null)
                  StatChip(
                    label: 'PER secteur (médiane)',
                    value:
                        '${formatAmount(pack.multiples['per_sector_median'])}x',
                  ),
                if (pack.multiples['pbr'] != null)
                  StatChip(
                      label: 'PBR',
                      value: '${formatAmount(pack.multiples['pbr'])}x'),
                if (pack.multiples['dividend_yield_pct'] != null)
                  StatChip(
                    label: 'Rendement div.',
                    value:
                        '${formatAmount(pack.multiples['dividend_yield_pct'])} %',
                  ),
                if (pack.multiples['peg'] != null)
                  StatChip(label: 'PEG', value: formatAmount(pack.multiples['peg'])),
                if (pack.multiples['ev_ebitda'] != null)
                  StatChip(
                      label: 'VE / EBITDA',
                      value:
                          '${formatAmount(pack.multiples['ev_ebitda'])}x'),
              ],
            ),
          ],
          if (pack.greenFlags.isNotEmpty || pack.redFlags.isNotEmpty) ...<Widget>[
            const SizedBox(height: 12),
            for (final f in pack.greenFlags.take(3))
              _FlagLine(text: f, positive: true),
            for (final f in pack.redFlags.take(3))
              _FlagLine(text: f, positive: false),
          ],
          const SizedBox(height: 8),
          Text(
            'Estimation indicative (ne garantit aucun objectif de cours).',
            style: theme.textTheme.labelSmall?.copyWith(color: colors.muted),
          ),
          const SizedBox(height: 12),
          SizedBox(
            width: double.infinity,
            child: OutlinedButton.icon(
              icon: const Icon(Icons.auto_awesome_outlined, size: 18),
              label: const Text('Analyser cette valorisation avec Kora'),
              onPressed: () {
                refSafeSetDraft(context, symbol, pack);
              },
            ),
          ),
        ],
      ),
    );
  }

  void refSafeSetDraft(BuildContext context, String sym, ValuationPack p) {
    // L'utilisateur peut aussi pré-remplir via le provider global de brouillon.
    final container = ProviderScope.containerOf(context, listen: false);
    container.read(chatDraftProvider.notifier).state =
        'Est-ce que $sym est sous-évaluée ou surévaluée ? Analyse sa juste valeur, ses multiples et ses principaux risques.';
    context.go('/chat');
  }
}

class _FlagLine extends StatelessWidget {
  const _FlagLine({required this.text, required this.positive});

  final String text;
  final bool positive;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final c = positive ? colors.gain : colors.loss;
    return Padding(
      padding: const EdgeInsets.only(bottom: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Icon(positive ? Icons.check_circle : Icons.warning_amber_rounded,
              size: 16, color: c),
          const SizedBox(width: 8),
          Expanded(
            child: Text(text,
                style: Theme.of(context).textTheme.bodySmall),
          ),
        ],
      ),
    );
  }
}

class _GaugeWithMarker extends StatelessWidget {
  const _GaugeWithMarker({required this.position});

  final double position;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Column(
      children: <Widget>[
        LayoutBuilder(
          builder: (context, constraints) {
            final w = constraints.maxWidth;
            final x = (position.clamp(0.03, 0.97) * w).clamp(10.0, w - 10);
            return SizedBox(
              height: 24,
              child: Stack(
                clipBehavior: Clip.none,
                children: <Widget>[
                  Positioned(
                    left: 0,
                    right: 0,
                    top: 11,
                    child: Container(
                      height: 10,
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(5),
                        gradient: const LinearGradient(
                          colors: <Color>[
                            Color(0xFFE05252),
                            Color(0xFFF2C94C),
                            Color(0xFF17A66A),
                          ],
                        ),
                      ),
                    ),
                  ),
                  Positioned(
                    left: x - 9,
                    top: 0,
                    child: Column(
                      children: <Widget>[
                        Icon(Icons.arrow_drop_down,
                            size: 22, color: colors.onSurface),
                      ],
                    ),
                  ),
                ],
              ),
            );
          },
        ),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: <Widget>[
            Flexible(
              child: Text('Surévaluée',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.labelSmall
                      ?.copyWith(color: colors.muted, fontSize: 10)),
            ),
            Flexible(
              child: Text('Juste valeur',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.labelSmall
                      ?.copyWith(color: colors.muted, fontSize: 10)),
            ),
            Flexible(
              child: Text('Sous-évaluée',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.labelSmall
                      ?.copyWith(color: colors.muted, fontSize: 10)),
            ),
          ],
        ),
      ],
    );
  }
}

// ---------------------------------------------------------------------------
// 2. Face au secteur
// ---------------------------------------------------------------------------
class SectorComparisonCard extends StatelessWidget {
  const SectorComparisonCard({
    super.key,
    required this.symbol,
    required this.rows,
    this.tooltip,
  });

  final String symbol;
  final List<SectorComparisonRow> rows;
  final String? tooltip;

  String _fmt(double? v, String unit) {
    if (v == null) return '—';
    if (unit == 'x') return '${formatAmount(v)}x';
    if (unit == '%') return '${formatAmount(v)} %';
    return formatAmount(v);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final sectorSubtitle = rows.isNotEmpty ? (rows.first.sectorLabel ?? '') : '';

    return InvestorSectionCard(
      title: 'Face au secteur',
      tooltip: tooltip,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          if (sectorSubtitle.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Text(sectorSubtitle,
                  style:
                      theme.textTheme.bodySmall?.copyWith(color: colors.muted)),
            ),
          Row(
            children: <Widget>[
              Expanded(
                flex: 5,
                child: Text('Indicateur',
                    style: theme.textTheme.labelSmall
                        ?.copyWith(color: colors.muted)),
              ),
              Expanded(
                flex: 3,
                child: Text(symbol,
                    textAlign: TextAlign.right,
                    style: theme.textTheme.labelSmall?.copyWith(
                        color: colors.onSurface,
                        fontWeight: FontWeight.w700)),
              ),
              Expanded(
                flex: 3,
                child: Text('Médiane',
                    textAlign: TextAlign.right,
                    style: theme.textTheme.labelSmall
                        ?.copyWith(color: colors.muted)),
              ),
              SizedBox(
                width: 42,
                child: Text('Rang',
                    textAlign: TextAlign.right,
                    style: theme.textTheme.labelSmall
                        ?.copyWith(color: colors.muted)),
              ),
            ],
          ),
          const Divider(height: 16),
          for (final r in rows)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Row(
                children: <Widget>[
                  Expanded(
                    flex: 5,
                    child: Row(
                      children: <Widget>[
                        Flexible(
                          child: Text(r.label,
                              style: theme.textTheme.bodySmall
                                  ?.copyWith(color: colors.onSurface)),
                        ),
                        if (r.tooltip != null)
                          InkWell(
                            borderRadius: BorderRadius.circular(16),
                            onTap: () => showInfoSheet(
                                context, title: r.label, body: r.tooltip!),
                            child: Padding(
                              padding: const EdgeInsets.only(left: 4),
                              child: Icon(Icons.info_outline,
                                  size: 14, color: colors.muted),
                            ),
                          ),
                      ],
                    ),
                  ),
                  Expanded(
                    flex: 3,
                    child: Text(
                      _fmt(r.value, r.unit),
                      textAlign: TextAlign.right,
                      style: theme.textTheme.bodySmall?.copyWith(
                        fontWeight: FontWeight.w700,
                        color: r.betterThanMedian == true
                            ? colors.gain
                            : (r.betterThanMedian == false
                                ? colors.loss
                                : colors.onSurface),
                        fontFeatures: const <FontFeature>[
                          FontFeature.tabularFigures()
                        ],
                      ),
                    ),
                  ),
                  Expanded(
                    flex: 3,
                    child: Text(
                      _fmt(r.median, r.unit),
                      textAlign: TextAlign.right,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: colors.muted,
                        fontFeatures: const <FontFeature>[
                          FontFeature.tabularFigures()
                        ],
                      ),
                    ),
                  ),
                  SizedBox(
                    width: 42,
                    child: Text(
                      r.rank ?? '—',
                      textAlign: TextAlign.right,
                      style: theme.textTheme.labelMedium
                          ?.copyWith(fontWeight: FontWeight.w600),
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// 3. Indicateurs clés (20 indicateurs avec statut vert/gris/rouge + filtres)
// ---------------------------------------------------------------------------
class KeyIndicatorsCard extends StatefulWidget {
  const KeyIndicatorsCard({
    super.key,
    required this.indicators,
    this.tooltip,
  });

  final List<KeyIndicator> indicators;
  final String? tooltip;

  @override
  State<KeyIndicatorsCard> createState() => _KeyIndicatorsCardState();
}

class _KeyIndicatorsCardState extends State<KeyIndicatorsCard> {
  String _category = 'all';

  static const _cats = <String, String>{
    'all': 'Tous',
    'growth': 'Croissance',
    'profitability': 'Rentabilité',
    'valuation': 'Valorisation',
    'returns': 'Dividendes',
    'risk': 'Solidité',
  };

  Widget _statusIcon(String status, ColorScheme colors) {
    switch (status) {
      case 'good':
        return Icon(Icons.check_circle, size: 18, color: colors.gain);
      case 'neutral':
        return Icon(Icons.check_circle, size: 18, color: colors.muted);
      case 'bad':
        return Icon(Icons.cancel, size: 18, color: colors.loss);
      default:
        return Icon(Icons.remove_circle_outline,
            size: 18, color: colors.muted);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final filtered = _category == 'all'
        ? widget.indicators
        : widget.indicators
            .where((i) => i.category == _category)
            .toList();

    return InvestorSectionCard(
      title: 'Indicateurs clés',
      tooltip: widget.tooltip,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: <Widget>[
              for (final entry in _cats.entries)
                ChoiceChip(
                  label: Text(entry.value,
                      style: const TextStyle(fontSize: 11.5)),
                  showCheckmark: false,
                  visualDensity: VisualDensity.compact,
                  selected: _category == entry.key,
                  onSelected: (_) =>
                      setState(() => _category = entry.key),
                ),
            ],
          ),
          const SizedBox(height: 12),
          for (final item in filtered)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Row(
                children: <Widget>[
                  _statusIcon(item.status, colors),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Row(
                      children: <Widget>[
                        Flexible(
                          child: Text(item.label,
                              style: theme.textTheme.bodyMedium),
                        ),
                        if (item.tooltip != null)
                          InkWell(
                            borderRadius: BorderRadius.circular(20),
                            onTap: () => showInfoSheet(
                                context,
                                title: item.label,
                                body: item.tooltip!),
                            child: Padding(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: 5, vertical: 4),
                              child: Icon(Icons.info_outline,
                                  size: 15, color: colors.muted),
                            ),
                          ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  Flexible(
                    child: Text(
                      item.display,
                      textAlign: TextAlign.right,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                        fontFeatures: const <FontFeature>[
                          FontFeature.tabularFigures()
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
          const Divider(height: 24),
          Wrap(
            spacing: 16,
            runSpacing: 6,
            children: <Widget>[
              _LegendItem(
                  icon: Icons.check_circle,
                  color: colors.gain,
                  label: 'C’est bon'),
              _LegendItem(
                  icon: Icons.check_circle,
                  color: colors.muted,
                  label: 'C’est neutre'),
              _LegendItem(
                  icon: Icons.cancel, color: colors.loss, label: 'C’est mauvais'),
            ],
          ),
        ],
      ),
    );
  }
}

class _LegendItem extends StatelessWidget {
  const _LegendItem({
    required this.icon,
    required this.color,
    required this.label,
  });

  final IconData icon;
  final Color color;
  final String label;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Icon(icon, size: 14, color: color),
        const SizedBox(width: 5),
        Text(label,
            style: Theme.of(context)
                .textTheme
                .labelSmall
                ?.copyWith(color: Theme.of(context).colorScheme.muted)),
      ],
    );
  }
}

// ---------------------------------------------------------------------------
// 4. Comptes financiers (tableau à colonne libellés fixe + graphique 5 ans)
// ---------------------------------------------------------------------------
class FinancialStatementsCard extends StatefulWidget {
  const FinancialStatementsCard({
    super.key,
    required this.statements,
    this.tooltip,
  });

  final FinancialStatements statements;
  final String? tooltip;

  @override
  State<FinancialStatementsCard> createState() =>
      _FinancialStatementsCardState();
}

class _FinancialStatementsCardState extends State<FinancialStatementsCard> {
  bool _balanceTab = false;

  String _fmtCell(double? v, String kind) {
    if (v == null) return '—';
    switch (kind) {
      case 'money':
        return formatAmount(v.roundToDouble());
      case 'pct':
        return '${formatAmount(v)} %';
      case 'per_share':
        return formatAmount(v);
      case 'multiple':
        return '${formatAmount(v)}x';
      default:
        return formatAmount(v);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final fs = widget.statements;
    final showBalance = _balanceTab && fs.hasBalanceSheet;
    final years = showBalance ? fs.balanceYears : fs.incomeYears;
    final rows = showBalance ? fs.balanceRows : fs.incomeRows;

    return InvestorSectionCard(
      title: 'Comptes financiers',
      tooltip: widget.tooltip,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Wrap(
            spacing: 8,
            children: <Widget>[
              ChoiceChip(
                label: const Text('Compte de résultat'),
                showCheckmark: false,
                selected: !showBalance,
                onSelected: (_) => setState(() => _balanceTab = false),
              ),
              if (fs.hasBalanceSheet)
                ChoiceChip(
                  label: const Text('Bilan & ratios'),
                  showCheckmark: false,
                  selected: showBalance,
                  onSelected: (_) => setState(() => _balanceTab = true),
                ),
            ],
          ),
          if (!_balanceTab) ...<Widget>[
            const SizedBox(height: 14),
            _IncomeBarChart(rows: fs.incomeRows, years: fs.incomeYears),
            const SizedBox(height: 6),
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: <Widget>[
                Icon(Icons.square, size: 11, color: colors.primary),
                const SizedBox(width: 4),
                const Text('CA', style: TextStyle(fontSize: 11)),
                const SizedBox(width: 14),
                Icon(Icons.square, size: 11, color: colors.secondary),
                const SizedBox(width: 4),
                const Text('Résultat net',
                    style: TextStyle(fontSize: 11)),
              ],
            ),
          ],
          const SizedBox(height: 14),
          Text(
            'Montants en ${fs.unit} (millions FCFA) sauf BPA/dividende (FCFA) et %. '
            'Glisser le tableau pour voir toutes les années.',
            style: theme.textTheme.labelSmall?.copyWith(color: colors.muted),
          ),
          const SizedBox(height: 10),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              SizedBox(
                width: 118,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    _tableHeaderCell('Ligne'),
                    for (final r in rows) _rowLabelCell(r.label),
                  ],
                ),
              ),
              Expanded(
                child: SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Row(
                        children: <Widget>[
                          for (final y in years) _tableYearHeaderCell(y),
                        ],
                      ),
                      for (final r in rows)
                        Row(
                          children: <Widget>[
                            for (final y in years)
                              _tableValueCell(_fmtCell(r.values[y], r.kind)),
                          ],
                        ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _tableHeaderCell(String t) => Container(
        height: 38,
        alignment: Alignment.centerLeft,
        padding: const EdgeInsets.only(right: 8),
        decoration: BoxDecoration(
          border: Border(
              bottom: BorderSide(
                  color: Theme.of(context).colorScheme.outlineVariant)),
        ),
        child: Text(t,
            style: Theme.of(context)
                .textTheme
                .labelMedium
                ?.copyWith(fontWeight: FontWeight.w700)),
      );

  Widget _rowLabelCell(String label) => Container(
        height: 40,
        alignment: Alignment.centerLeft,
        padding: const EdgeInsets.only(right: 8),
        child: Text(label,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: Theme.of(context).textTheme.bodySmall),
      );

  Widget _tableYearHeaderCell(String y) => Container(
        width: 74,
        height: 38,
        alignment: Alignment.centerRight,
        padding: const EdgeInsets.only(right: 6),
        decoration: BoxDecoration(
          border: Border(
              bottom: BorderSide(
                  color: Theme.of(context).colorScheme.outlineVariant)),
        ),
        child: Text(y,
            style: Theme.of(context)
                .textTheme
                .labelMedium
                ?.copyWith(fontWeight: FontWeight.w700)),
      );

  Widget _tableValueCell(String text) => Container(
        width: 74,
        height: 40,
        alignment: Alignment.centerRight,
        padding: const EdgeInsets.only(right: 6),
        child: Text(text,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  fontFeatures: const <FontFeature>[
                    FontFeature.tabularFigures()
                  ],
                )),
      );
}

class _IncomeBarChart extends StatelessWidget {
  const _IncomeBarChart({required this.rows, required this.years});

  final List<FinancialRow> rows;
  final List<String> years;

  double? _val(String key, String y) {
    for (final r in rows) {
      if (r.key == key) return r.values[y];
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    if (years.length < 2) return const SizedBox.shrink();
    final revs = <double>[for (final y in years) _val('revenue', y) ?? 0];
    final nis = <double>[for (final y in years) _val('net_income', y) ?? 0];
    final maxY = [...revs, ...nis].fold<double>(0, (a, b) => math.max(a, b));
    if (maxY <= 0) return const SizedBox.shrink();

    return SizedBox(
      height: 165,
      child: BarChart(
        BarChartData(
          maxY: maxY * 1.15,
          gridData: const FlGridData(show: false),
          borderData: FlBorderData(show: false),
          titlesData: FlTitlesData(
            leftTitles:
                const AxisTitles(sideTitles: SideTitles(showTitles: false)),
            rightTitles:
                const AxisTitles(sideTitles: SideTitles(showTitles: false)),
            topTitles:
                const AxisTitles(sideTitles: SideTitles(showTitles: false)),
            bottomTitles: AxisTitles(
              sideTitles: SideTitles(
                showTitles: true,
                reservedSize: 24,
                getTitlesWidget: (value, meta) {
                  final i = value.round();
                  if (i < 0 || i >= years.length) {
                    return const SizedBox.shrink();
                  }
                  return Padding(
                    padding: const EdgeInsets.only(top: 6),
                    child: Text(years[i],
                        style: TextStyle(fontSize: 10, color: colors.muted)),
                  );
                },
              ),
            ),
          ),
          barGroups: <BarChartGroupData>[
            for (var i = 0; i < years.length; i++)
              BarChartGroupData(
                x: i,
                barsSpace: 4,
                barRods: <BarChartRodData>[
                  BarChartRodData(
                    toY: math.max(0, revs[i]),
                    color: colors.primary,
                    width: 13,
                    borderRadius: BorderRadius.circular(3),
                  ),
                  BarChartRodData(
                    toY: math.max(0, nis[i]),
                    color: colors.secondary,
                    width: 13,
                    borderRadius: BorderRadius.circular(3),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// 5. Technique détaillée : 3 jauges 5 zones + tableaux dépliables
// ---------------------------------------------------------------------------
class TechnicalGaugesCard extends StatelessWidget {
  const TechnicalGaugesCard({
    super.key,
    required this.technicals,
  });

  final TechnicalsDetail technicals;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final summary = technicals.gauges['summary'];
    final ma = technicals.gauges['moving_averages'];
    final osc = technicals.gauges['oscillators'];

    Color zoneColor(String label) {
      final l = label.toLowerCase();
      if (l.contains('fortement haussier')) return colors.gain;
      if (l.contains('haussier')) return colors.gain;
      if (l.contains('baissier')) return colors.loss;
      return colors.muted;
    }

    return InvestorSectionCard(
      title: 'Signaux techniques détaillés',
      tooltip:
          'Trois lectures agrégées sur les clôtures quotidiennes : Résumé global, Moyennes mobiles (15 '
          'indicateurs : SMA/EMA 10 à 200, VWMA, Hull, Ichimoku) et Oscillateurs (RSI, stochastique, MACD, '
          'CCI, ADX…). L’aiguille se place sur 5 zones de fortement baissier à fortement haussier. '
          'L’ATR mesure la volatilité en FCFA, utile pour calibrer un stop.',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          if (summary != null)
            Column(
              children: <Widget>[
                Center(child: SemicircleGauge(position: summary.position)),
                Text(summary.label,
                    style: theme.textTheme.titleSmall?.copyWith(
                      color: zoneColor(summary.label),
                      fontWeight: FontWeight.w800,
                    )),
                const Text('Résumé technique',
                    style: TextStyle(fontSize: 11)),
                const SizedBox(height: 8),
                _GaugeCounts(gauge: summary),
              ],
            ),
          if (ma != null || osc != null) ...<Widget>[
            const SizedBox(height: 16),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                if (ma != null)
                  Expanded(
                    child: Column(
                      children: <Widget>[
                        SemicircleGauge(position: ma.position, size: 130),
                        Text('Moy. mobiles',
                            style: theme.textTheme.labelMedium
                                ?.copyWith(fontWeight: FontWeight.w600)),
                        Text(ma.label,
                            textAlign: TextAlign.center,
                            style: theme.textTheme.labelSmall?.copyWith(
                              color: zoneColor(ma.label),
                              fontWeight: FontWeight.w700,
                            )),
                        const SizedBox(height: 6),
                        _GaugeCounts(gauge: ma, compact: true),
                      ],
                    ),
                  ),
                if (osc != null)
                  Expanded(
                    child: Column(
                      children: <Widget>[
                        SemicircleGauge(position: osc.position, size: 130),
                        Text('Oscillateurs',
                            style: theme.textTheme.labelMedium
                                ?.copyWith(fontWeight: FontWeight.w600)),
                        Text(osc.label,
                            textAlign: TextAlign.center,
                            style: theme.textTheme.labelSmall?.copyWith(
                              color: zoneColor(osc.label),
                              fontWeight: FontWeight.w700,
                            )),
                        const SizedBox(height: 6),
                        _GaugeCounts(gauge: osc, compact: true),
                      ],
                    ),
                  ),
              ],
            ),
          ],
          const SizedBox(height: 8),
          Theme(
            data: theme.copyWith(dividerColor: Colors.transparent),
            child: ExpansionTile(
              tilePadding: EdgeInsets.zero,
              dense: true,
              title: Text('Moyennes mobiles (${technicals.movingAverages.length})',
                  style: theme.textTheme.bodyMedium
                      ?.copyWith(fontWeight: FontWeight.w600)),
              children: <Widget>[
                for (final m in technicals.movingAverages) _IndRow(
                  label: m.label,
                  value: m.value != null ? formatAmount(m.value) : '—',
                  action: m.action,
                ),
              ],
            ),
          ),
          Theme(
            data: theme.copyWith(dividerColor: Colors.transparent),
            child: ExpansionTile(
              tilePadding: EdgeInsets.zero,
              dense: true,
              title: Text(
                  'Oscillateurs (${technicals.oscillators.where((o) => o.key != 'atr_14').length})',
                  style: theme.textTheme.bodyMedium
                      ?.copyWith(fontWeight: FontWeight.w600)),
              children: <Widget>[
                for (final o in technicals.oscillators.where((o) => o.key != 'atr_14'))
                  _IndRow(
                    label: o.label,
                    value: o.display ?? (o.value != null ? formatAmount(o.value) : '—'),
                    action: o.action,
                  ),
                for (final o in technicals.oscillators.where((o) => o.key == 'atr_14'))
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 6),
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: <Widget>[
                        Expanded(child: Text('Volatilité ATR (14)', style: theme.textTheme.bodySmall)),
                        Flexible(child: Text(o.display ?? '—',
                            textAlign: TextAlign.right,
                            style: theme.textTheme.bodySmall
                                ?.copyWith(fontWeight: FontWeight.w600))),
                      ],
                    ),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _IndRow extends StatelessWidget {
  const _IndRow({
    required this.label,
    required this.value,
    required this.action,
  });

  final String label;
  final String value;
  final String action;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final c = action == 'Haussier'
        ? colors.gain
        : (action == 'Baissier' ? colors.loss : colors.muted);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        children: <Widget>[
          Expanded(
            flex: 6,
            child: Text(label, style: Theme.of(context).textTheme.bodySmall),
          ),
          Expanded(
            flex: 3,
            child: Text(value,
                textAlign: TextAlign.right,
                style: Theme.of(context)
                    .textTheme
                    .bodySmall
                    ?.copyWith(fontFeatures: const <FontFeature>[FontFeature.tabularFigures()])),
          ),
          Expanded(
            flex: 3,
            child: Text(action,
                textAlign: TextAlign.right,
                style: Theme.of(context)
                    .textTheme
                    .bodySmall
                    ?.copyWith(color: c, fontWeight: FontWeight.w600)),
          ),
        ],
      ),
    );
  }
}

class _GaugeCounts extends StatelessWidget {
  const _GaugeCounts({required this.gauge, this.compact = false});

  final GaugeInfo gauge;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Container(
      padding: EdgeInsets.symmetric(
          horizontal: compact ? 8 : 20, vertical: 8),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: colors.outlineVariant.withValues(alpha: 0.7)),
      ),
      child: FittedBox(
        fit: BoxFit.scaleDown,
        child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceAround,
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          _c('Baiss.', gauge.down, colors.loss),
          SizedBox(width: compact ? 8 : 22),
          _c('Neutre', gauge.neutral, colors.muted),
          SizedBox(width: compact ? 8 : 22),
          _c('Hauss.', gauge.up, colors.gain),
        ],
      ),
      ),
    );
  }

  Widget _c(String label, int n, Color color) {
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Text('$n',
            style: TextStyle(
                color: color,
                fontWeight: FontWeight.w800,
                fontSize: compact ? 13 : 16)),
        Text(label, style: TextStyle(fontSize: compact ? 9 : 10, color: color)),
      ],
    );
  }
}

/// Jauge semi-circulaire 5 zones (aiguille pilotée par position 0..1).
class SemicircleGauge extends StatelessWidget {
  const SemicircleGauge({
    super.key,
    required this.position,
    this.size = 200,
  });

  final double position;
  final double size;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: size,
      height: size * 0.56,
      child: CustomPaint(
        painter: _SemicircleGaugePainter(
          position: position.clamp(0.0, 1.0),
          needleColor: Theme.of(context).colorScheme.onSurface,
        ),
      ),
    );
  }
}

class _SemicircleGaugePainter extends CustomPainter {
  _SemicircleGaugePainter({
    required this.position,
    required this.needleColor,
  });

  final double position;
  final Color needleColor;

  static const _zoneColors = <Color>[
    Color(0xFFA61C3C), // fortement baissier
    Color(0xFFE5486B), // baissier
    Color(0xFF9AA3AE), // neutre
    Color(0xFF19A974), // haussier
    Color(0xFF0E7A46), // fortement haussier
  ];

  @override
  void paint(Canvas canvas, Size size) {
    final strokeW = size.width * 0.085;
    final center = Offset(size.width / 2, size.height - strokeW * 0.55);
    final radius = size.width / 2 - strokeW * 0.7;
    final rect = Rect.fromCircle(center: center, radius: radius);
    const gap = 0.035;
    const segSweep = math.pi / 5;

    for (var i = 0; i < 5; i++) {
      final paint = Paint()
        ..color = _zoneColors[i]
        ..style = PaintingStyle.stroke
        ..strokeWidth = strokeW
        ..strokeCap = StrokeCap.butt;
      final start = math.pi + i * segSweep + gap / 2;
      canvas.drawArc(rect, start, segSweep - gap, false, paint);
    }

    // Needle
    final pos = position.clamp(0.02, 0.98);
    final angle = math.pi + pos * math.pi;
    final tip = Offset(
      center.dx + math.cos(angle) * (radius - strokeW * 0.6),
      center.dy + math.sin(angle) * (radius - strokeW * 0.6),
    );
    final needlePaint = Paint()
      ..color = needleColor
      ..strokeWidth = math.max(2.0, size.width * 0.016)
      ..strokeCap = StrokeCap.round;
    canvas.drawLine(center, tip, needlePaint);
    canvas.drawCircle(center, strokeW * 0.42, Paint()..color = needleColor);
    canvas.drawCircle(
        center,
        strokeW * 0.18,
        Paint()..color = const Color(0xFFFFFFFF).withValues(alpha: 0.9));
  }

  @override
  bool shouldRepaint(_SemicircleGaugePainter oldDelegate) =>
      oldDelegate.position != position ||
      oldDelegate.needleColor != needleColor;
}

// ---------------------------------------------------------------------------
// 6. Analyse des dividendes
// ---------------------------------------------------------------------------
class DividendAnalyticsCard extends StatelessWidget {
  const DividendAnalyticsCard({
    super.key,
    required this.detail,
    this.tooltip,
  });

  final DividendDetail detail;
  final String? tooltip;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final hist = detail.history.where((h) => h.amount != null).toList().reversed.toList();

    return InvestorSectionCard(
      title: 'Analyse des dividendes',
      tooltip: tooltip,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          _KV(label: 'Exercice fiscal', value: '${detail.fiscalYear ?? '—'}'),
          _KV(
            label: 'Dividende par action',
            value: formatFcfa(detail.lastAmount),
            bold: true,
          ),
          if (detail.exDate != null)
            _KV(label: 'Date ex-dividende', value: detail.exDate!),
          if (detail.paymentDate != null)
            _KV(label: 'Date de paiement', value: detail.paymentDate!),
          _KV(
            label: 'Rendement au cours actuel',
            value: detail.yieldCurrentPct != null
                ? formatPercent(detail.yieldCurrentPct)
                : '—',
            color: colors.gain,
          ),
          if (detail.avgYield5yPct != null)
            _KV(
              label: 'Rendement moyen (5 ans)',
              value: '${formatAmount(detail.avgYield5yPct)} %',
            ),
          if (detail.payoutRatioPct != null)
            _KV(
              label: 'Taux de distribution (payout)',
              value: '${formatAmount(detail.payoutRatioPct)} %',
            ),
          if (detail.cagr3yPct != null)
            _KV(
              label: 'Croissance du dividende (3 ans)',
              value: formatPercent(detail.cagr3yPct),
              color: (detail.cagr3yPct ?? 0) >= 0 ? colors.gain : colors.loss,
            ),
          if (detail.neverCut != null)
            _KV(
              label: 'Régularité du dividende',
              value: detail.neverCut! ? 'Jamais réduit (historique)' : 'Réduit au moins 1 fois',
              color: detail.neverCut! ? colors.gain : colors.muted,
            ),
          if (hist.length >= 2) ...<Widget>[
            const SizedBox(height: 16),
            Text('Dividende par action par exercice (FCFA)',
                style: theme.textTheme.labelMedium
                    ?.copyWith(fontWeight: FontWeight.w600)),
            const SizedBox(height: 8),
            SizedBox(
              height: 150,
              child: _DividendBarChart(points: hist),
            ),
          ],
          if (detail.projectedNextAmount != null) ...<Widget>[
            const SizedBox(height: 12),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: colors.tertiary.withValues(alpha: 0.08),
                borderRadius: BorderRadius.circular(10),
              ),
              child: Text(
                'Estimation modèle prochain dividende : ${formatFcfa(detail.projectedNextAmount)} '
                '(${formatPercent(detail.projectedNextYieldPct)}) — projection non officielle.',
                style: theme.textTheme.bodySmall?.copyWith(color: colors.muted),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _KV extends StatelessWidget {
  const _KV({
    required this.label,
    required this.value,
    this.bold = false,
    this.color,
  });

  final String label;
  final String value;
  final bool bold;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(
        children: <Widget>[
          Expanded(
            child: Text(label,
                style: Theme.of(context)
                    .textTheme
                    .bodySmall
                    ?.copyWith(color: colors.muted)),
          ),
          Flexible(
            child: Text(value,
                textAlign: TextAlign.right,
                style: Theme.of(context).textTheme.bodySmall?.copyWith(
                      fontWeight: bold ? FontWeight.w700 : FontWeight.w600,
                      color: color ?? Theme.of(context).colorScheme.onSurface,
                    )),
          ),
        ],
      ),
    );
  }
}

class _DividendBarChart extends StatelessWidget {
  const _DividendBarChart({required this.points});

  final List<DividendYearPoint> points;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final maxY = points.fold<double>(
        0, (a, b) => math.max(a, b.amount ?? 0));
    if (maxY <= 0) return const SizedBox.shrink();
    return BarChart(
      BarChartData(
        maxY: maxY * 1.15,
        gridData: const FlGridData(show: false),
        borderData: FlBorderData(show: false),
        titlesData: FlTitlesData(
          leftTitles:
              const AxisTitles(sideTitles: SideTitles(showTitles: false)),
          rightTitles:
              const AxisTitles(sideTitles: SideTitles(showTitles: false)),
          topTitles:
              const AxisTitles(sideTitles: SideTitles(showTitles: false)),
          bottomTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 24,
              getTitlesWidget: (value, meta) {
                final i = value.round();
                if (i < 0 || i >= points.length) {
                  return const SizedBox.shrink();
                }
                return Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text('${points[i].year ?? ''}',
                      style:
                          TextStyle(fontSize: 10, color: colors.muted)),
                );
              },
            ),
          ),
        ),
        barGroups: <BarChartGroupData>[
          for (var i = 0; i < points.length; i++)
            BarChartGroupData(
              x: i,
              barRods: <BarChartRodData>[
                BarChartRodData(
                  toY: (points[i].amount ?? 0).clamp(0.0, maxY * 1.1),
                  color: colors.tertiary,
                  width: 22,
                  borderRadius: BorderRadius.circular(4),
                ),
              ],
            ),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// 7. Ma position sur ce titre (extrait du portefeuille de l'utilisateur)
// ---------------------------------------------------------------------------
class MyPositionOnStockCard extends ConsumerWidget {
  const MyPositionOnStockCard({super.key, required this.symbol});

  final String symbol;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final asyncPf = ref.watch(portfolioProvider);
    final data = asyncPf.valueOrNull;
    if (data == null) return const SizedBox.shrink();
    final matching =
        data.positions.where((p) => p.symbol == symbol).toList();
    if (matching.isEmpty) return const SizedBox.shrink();

    final qty = matching.fold<double>(
        0, (s, p) => s + (p.quantity ?? 0));
    final cost = matching.fold<double>(
        0, (s, p) => s + (p.totalCost ?? 0));
    final value = matching.fold<double>(
        0, (s, p) => s + (p.currentValueFcfa ?? p.totalCost ?? 0));
    final gain = value - cost;
    final gainPct = cost > 0 ? (gain / cost * 100.0) : null;
    final avgBuy = qty > 0 ? cost / qty : null;
    final dividends = data.dividends
        .where((d) => d.symbol == symbol)
        .fold<double>(0, (s, d) => s + (d.amount ?? 0));
    final colors = Theme.of(context).colorScheme;
    final gColor = gain > 0 ? colors.gain : (gain < 0 ? colors.loss : colors.muted);

    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: InvestorSectionCard(
        title: 'Ma position sur ce titre',
        trailing: TextButton(
          onPressed: () => context.go('/portefeuille'),
          child: const Text('Portefeuille'),
        ),
        child: Column(
          children: <Widget>[
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                StatChip(label: 'Quantité', value: formatAmount(qty)),
                StatChip(label: 'PRU moyen', value: formatFcfa(avgBuy)),
                StatChip(label: 'Valeur détenue', value: formatFcfa(value)),
                StatChip(label: 'Dividendes perçus', value: formatFcfa(dividends)),
              ],
            ),
            const SizedBox(height: 10),
            Wrap(
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              spacing: 8,
              runSpacing: 4,
              children: <Widget>[
                Text('Plus/moins-value latente',
                    style: Theme.of(context).textTheme.bodySmall),
                Text(
                  '${formatSignedFcfa(gain)} (${formatPercent(gainPct)})',
                  style: TextStyle(color: gColor, fontWeight: FontWeight.w700),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}


/// Étoile watchlist dans l'AppBar de la fiche titre (toggle optimiste géré par le notifier).
class WatchlistStarButton extends ConsumerWidget {
  const WatchlistStarButton({super.key, required this.symbol});

  final String symbol;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final watched = ref.watch(watchlistProvider).valueOrNull
            ?.any((e) => e.symbol == symbol) ??
        false;
    final colors = Theme.of(context).colorScheme;
    return IconButton(
      tooltip: watched ? 'Retirer de la liste de suivi' : 'Suivre ce titre',
      icon: Icon(
        watched ? Icons.star : Icons.star_outline,
        color: watched ? colors.secondary : null,
      ),
      onPressed: () async {
        final notifier = ref.read(watchlistProvider.notifier);
        try {
          if (watched) {
            await notifier.remove(symbol);
          } else {
            await notifier.add(symbol);
          }
        } catch (_) {
          // Erreur réseau déjà signalée par l'état du provider
        }
      },
    );
  }
}
