import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/format.dart';
import '../../core/info_sheet.dart';
import '../../core/ui.dart';
import '../../core/widgets/treemap.dart';
import 'portfolio_models.dart';
import 'portfolio_providers.dart' show hidePortfolioAmountsProvider;
import 'portfolio_pro_models.dart';
import 'portfolio_pro_providers.dart';

String _m(double? v, bool hidden, {bool signed = false}) {
  if (v == null) return '—';
  if (hidden) return '••••••';
  return signed ? formatSignedFcfa(v) : formatFcfa(v);
}

Color _signedColor(ColorScheme c, double v) =>
    v > 0.005 ? c.gain : (v < -0.005 ? c.loss : c.muted);

// ---------------------------------------------------------------------------
// Tab 1 — Analyse IA du portefeuille
// ---------------------------------------------------------------------------
class PortfolioAiScoreTab extends ConsumerWidget {
  const PortfolioAiScoreTab({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final ov = ref.watch(portfolioProOverviewProvider);
    return ov.when(
      skipLoadingOnReload: true,
      loading: () =>
          const LoadingView(message: 'Calcul du score du portefeuille…'),
      error: (_, _) => ErrorView(
        message: 'Score du portefeuille indisponible.',
        onRetry: () => ref.invalidate(portfolioProOverviewProvider),
      ),
      data: (data) {
        final theme = Theme.of(context);
        final colors = theme.colorScheme;
        final ai = data.aiScore;
        final toneColor = switch (ai.tone) {
          'good' => colors.gain,
          'ok' => colors.primary,
          'bad' => colors.loss,
          _ => colors.muted,
        };
        return RefreshIndicator(
          onRefresh: () async => ref.invalidate(portfolioProOverviewProvider),
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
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
                            child: Text(
                              'Score IA du portefeuille',
                              style: theme.textTheme.titleMedium?.copyWith(
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                          ),
                          IconButton(
                            tooltip: 'Méthode et limites',
                            icon: Icon(
                              Icons.info_outline,
                              size: 20,
                              color: colors.muted,
                            ),
                            onPressed: () => showInfoSheet(
                              context,
                              title: 'Score IA : méthode et limites',
                              body: ai.methodologyNote,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 12),
                      Center(
                        child: Column(
                          children: <Widget>[
                            Text(
                              ai.hasScore ? ai.score!.toStringAsFixed(0) : '—',
                              style: theme.textTheme.displaySmall?.copyWith(
                                fontWeight: FontWeight.w800,
                                color: toneColor,
                              ),
                            ),
                            Text(
                              '/ 100',
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: colors.muted,
                              ),
                            ),
                            const SizedBox(height: 8),
                            Container(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 12,
                                vertical: 5,
                              ),
                              decoration: BoxDecoration(
                                color: toneColor.withValues(alpha: 0.13),
                                borderRadius: BorderRadius.circular(99),
                              ),
                              child: Text(
                                ai.label,
                                style: TextStyle(
                                  color: toneColor,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                      if (ai.hasScore) ...<Widget>[
                        const SizedBox(height: 14),
                        ClipRRect(
                          borderRadius: BorderRadius.circular(8),
                          child: LinearProgressIndicator(
                            value: (ai.score! / 100).clamp(0.0, 1.0),
                            minHeight: 8,
                            color: toneColor,
                            backgroundColor: colors.outline.withValues(
                              alpha: 0.15,
                            ),
                          ),
                        ),
                        const SizedBox(height: 18),
                        Text(
                          'Catégories',
                          style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        const SizedBox(height: 10),
                        for (final c in ai.categories)
                          Padding(
                            padding: const EdgeInsets.only(bottom: 14),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                Row(
                                  children: <Widget>[
                                    Expanded(
                                      child: Text(
                                        c.label,
                                        style: theme.textTheme.bodyMedium
                                            ?.copyWith(
                                              fontWeight: FontWeight.w600,
                                            ),
                                      ),
                                    ),
                                    Text(
                                      '${c.score.toStringAsFixed(1).replaceAll('.', ',')} / 25',
                                      style: const TextStyle(
                                        fontWeight: FontWeight.w700,
                                        fontSize: 12.5,
                                      ),
                                    ),
                                  ],
                                ),
                                const SizedBox(height: 6),
                                ClipRRect(
                                  borderRadius: BorderRadius.circular(6),
                                  child: LinearProgressIndicator(
                                    value: (c.score / c.max).clamp(0.0, 1.0),
                                    minHeight: 6,
                                    color: c.score / c.max >= 0.6
                                        ? colors.gain
                                        : (c.score / c.max >= 0.4
                                              ? colors.primary
                                              : colors.loss),
                                    backgroundColor: colors.outline.withValues(
                                      alpha: 0.12,
                                    ),
                                  ),
                                ),
                                if (c.comment.isNotEmpty) ...<Widget>[
                                  const SizedBox(height: 4),
                                  Text(
                                    c.comment,
                                    style: theme.textTheme.labelSmall?.copyWith(
                                      color: colors.muted,
                                    ),
                                  ),
                                ],
                              ],
                            ),
                          ),
                      ],
                    ],
                  ),
                ),
              ),
              if (ai.strengths.isNotEmpty) ...<Widget>[
                const SizedBox(height: 12),
                Card(
                  margin: EdgeInsets.zero,
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          'Points forts',
                          style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w700,
                            color: colors.gain,
                          ),
                        ),
                        const SizedBox(height: 8),
                        for (final s in ai.strengths)
                          Padding(
                            padding: const EdgeInsets.symmetric(vertical: 3),
                            child: Row(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                Icon(
                                  Icons.check_circle_outline,
                                  size: 17,
                                  color: colors.gain,
                                ),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: Text(
                                    s,
                                    style: theme.textTheme.bodySmall?.copyWith(
                                      height: 1.4,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
              ],
              if (ai.improvements.isNotEmpty) ...<Widget>[
                const SizedBox(height: 12),
                Card(
                  margin: EdgeInsets.zero,
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          'Axes d’amélioration',
                          style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        const SizedBox(height: 8),
                        for (final s in ai.improvements)
                          Padding(
                            padding: const EdgeInsets.symmetric(vertical: 3),
                            child: Row(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                Icon(
                                  Icons.arrow_forward,
                                  size: 16,
                                  color: colors.secondary,
                                ),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: Text(
                                    s,
                                    style: theme.textTheme.bodySmall?.copyWith(
                                      height: 1.4,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
              ],
            ],
          ),
        );
      },
    );
  }
}

// ---------------------------------------------------------------------------
// Tab 2 — Performance (« D'où vient le gain »), Brut/Net, Heatmap & Bilans
// ---------------------------------------------------------------------------
class PortfolioPerformanceTab extends ConsumerStatefulWidget {
  const PortfolioPerformanceTab({super.key});

  @override
  ConsumerState<PortfolioPerformanceTab> createState() =>
      _PortfolioPerformanceTabState();
}

class _PortfolioPerformanceTabState
    extends ConsumerState<PortfolioPerformanceTab> {
  bool _net = false;

  @override
  Widget build(BuildContext context) {
    final hidden = ref.watch(hidePortfolioAmountsProvider);
    final ov = ref.watch(portfolioProOverviewProvider);
    return ov.when(
      skipLoadingOnReload: true,
      loading: () => const LoadingView(message: 'Calcul de la performance…'),
      error: (_, _) => ErrorView(
        message: 'Décomposition de performance indisponible.',
        onRetry: () => ref.invalidate(portfolioProOverviewProvider),
      ),
      data: (data) {
        final theme = Theme.of(context);
        final colors = theme.colorScheme;
        final bundle = data.performance;
        final b = _net ? bundle.net : bundle.gross;
        final gainColor = _signedColor(colors, b.totalGain);
        return RefreshIndicator(
          onRefresh: () async => ref.invalidate(portfolioProOverviewProvider),
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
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
                            child: Text(
                              'Rendement',
                              style: theme.textTheme.titleMedium?.copyWith(
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                          ),
                          SegmentedButton<bool>(
                            showSelectedIcon: false,
                            segments: const <ButtonSegment<bool>>[
                              ButtonSegment(value: false, label: Text('Brut')),
                              ButtonSegment(value: true, label: Text('Net')),
                            ],
                            selected: <bool>{_net},
                            onSelectionChanged: (s) =>
                                setState(() => _net = s.first),
                          ),
                        ],
                      ),
                      const SizedBox(height: 14),
                      Text(
                        'Gain total',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: colors.muted,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Wrap(
                        spacing: 10,
                        runSpacing: 6,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: <Widget>[
                          Text(
                            _m(b.totalGain, hidden, signed: true),
                            style: theme.textTheme.headlineSmall?.copyWith(
                              fontWeight: FontWeight.w800,
                              color: gainColor,
                            ),
                          ),
                          if (b.totalGainPct != null)
                            Container(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 8,
                                vertical: 4,
                              ),
                              decoration: BoxDecoration(
                                color: gainColor.withValues(alpha: 0.12),
                                borderRadius: BorderRadius.circular(8),
                              ),
                              child: Text(
                                formatPercent(b.totalGainPct),
                                style: TextStyle(
                                  fontWeight: FontWeight.w700,
                                  color: gainColor,
                                  fontSize: 12,
                                ),
                              ),
                            ),
                        ],
                      ),
                      const SizedBox(height: 18),
                      Row(
                        children: <Widget>[
                          Expanded(
                            child: Text(
                              'D’où vient le gain',
                              style: theme.textTheme.titleSmall?.copyWith(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          IconButton(
                            tooltip: 'Comprendre cette décomposition',
                            icon: Icon(
                              Icons.info_outline,
                              size: 18,
                              color: colors.muted,
                            ),
                            onPressed: () => showInfoSheet(
                              context,
                              title: 'D’où vient le gain ?',
                              body:
                                  'Plus-value latente : écart entre valeur actuelle et coût des titres encore détenus.\nPlus-value réalisée : gain/perte effectivement encaissé sur vos ventes (méthode FIFO sur les lots vendus).\nDividendes perçus : somme des dividendes enregistrés ou importés (montants saisis nets par défaut).\n\n${_net ? bundle.netNote : "Vue brute : avant estimation des frais de liquidation de sortie."}',
                            ),
                          ),
                        ],
                      ),
                      _amountLine(
                        context,
                        'Plus-value latente',
                        _m(b.unrealizedPl, hidden, signed: true),
                        _signedColor(colors, b.unrealizedPl),
                      ),
                      _amountLine(
                        context,
                        'Plus-value réalisée',
                        _m(b.realizedPl, hidden, signed: true),
                        _signedColor(colors, b.realizedPl),
                      ),
                      _amountLine(
                        context,
                        'Dividendes perçus',
                        _m(b.dividendsReceived, hidden),
                        colors.onSurface,
                      ),
                      Divider(
                        color: colors.outlineVariant.withValues(alpha: 0.6),
                      ),
                      _amountLine(
                        context,
                        'Rendement annualisé (XIRR)',
                        b.annualizedReturnPct == null
                            ? '—'
                            : formatPercent(b.annualizedReturnPct),
                        b.annualizedReturnPct == null
                            ? colors.muted
                            : _signedColor(colors, b.annualizedReturnPct!),
                        trailingInfo: () => showInfoSheet(
                          context,
                          title: 'Rendement annualisé',
                          body: bundle.annualizedNote,
                        ),
                      ),
                      if (bundle.realizedEstimated || _net) ...<Widget>[
                        const SizedBox(height: 8),
                        Text(
                          bundle.realizedEstimated
                              ? 'Certaines plus-values réalisées d\'anciens imports SGI sont estimées par FIFO à partir des transactions importées.'
                              : bundle.netNote,
                          style: theme.textTheme.labelSmall?.copyWith(
                            color: colors.muted,
                            height: 1.35,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 12),
              _PortfolioHeatmapCard(positions: data.positions, hidden: hidden),
              const SizedBox(height: 12),
              _BilansCard(bilans: data.bilans, hidden: hidden),
            ],
          ),
        );
      },
    );
  }

  Widget _amountLine(
    BuildContext context,
    String label,
    String value,
    Color valueColor, {
    VoidCallback? trailingInfo,
  }) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 7),
      child: Row(
        children: <Widget>[
          Expanded(
            child: Text(label, style: Theme.of(context).textTheme.bodyMedium),
          ),
          Text(
            value,
            style: TextStyle(fontWeight: FontWeight.w700, color: valueColor),
          ),
          if (trailingInfo != null)
            IconButton(
              tooltip: 'Explication',
              visualDensity: VisualDensity.compact,
              iconSize: 16,
              icon: Icon(
                Icons.info_outline,
                color: Theme.of(context).colorScheme.muted,
              ),
              onPressed: trailingInfo,
            )
          else
            const SizedBox(width: 8),
        ],
      ),
    );
  }
}

class _PortfolioHeatmapCard extends StatelessWidget {
  const _PortfolioHeatmapCard({required this.positions, required this.hidden});

  final List<Position> positions;
  final bool hidden;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              'Heatmap du portefeuille',
              style: Theme.of(
                context,
              ).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 4),
            Text(
              'Taille = valeur de la ligne · couleur = gain/perte latent(e)',
              style: TextStyle(fontSize: 11.5, color: colors.muted),
            ),
            const SizedBox(height: 12),
            if (positions.isEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 20),
                child: Text(
                  'Ajoutez des positions pour afficher la heatmap de vos titres.',
                  style: TextStyle(color: colors.muted, fontSize: 12.5),
                ),
              )
            else
              HeatmapTreemap(
                height: 230,
                tiles: <HeatmapTileData>[
                  for (final p in positions)
                    HeatmapTileData(
                      id: p.symbol,
                      label: p.symbol,
                      subLabel: p.gainLossPct == null
                          ? ''
                          : formatPercent(p.gainLossPct),
                      weight:
                          (p.currentValueFcfa ?? p.totalCost ?? 1.0).abs() < 1
                          ? 1.0
                          : (p.currentValueFcfa ?? p.totalCost ?? 1.0).abs(),
                      color: heatmapDivergingColor(
                        colors,
                        p.gainLossPct,
                        scale: 20.0,
                      ),
                    ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

class _BilansCard extends StatelessWidget {
  const _BilansCard({required this.bilans, required this.hidden});

  final List<BilanMonthModel> bilans;
  final bool hidden;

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
                    'Bilans mensuels',
                    style: theme.textTheme.titleMedium?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Méthode des bilans',
                  visualDensity: VisualDensity.compact,
                  icon: Icon(Icons.info_outline, size: 18, color: colors.muted),
                  onPressed: () => showInfoSheet(
                    context,
                    title: 'Bilans mensuels',
                    body:
                        'Chaque bilan valorise vos lignes de position aux derniers cours de clôture locaux connus à la fin du mois. La variation du mois tient compte des dépôts et retraits nets enregistrés sur le mois. Quand aucun cours local n’est disponible à cette date, le prix de revient est utilisé pour éviter une fausse perte.',
                  ),
                ),
              ],
            ),
            if (bilans.isEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 12),
                child: Text(
                  'Aucun bilan disponible pour le moment.',
                  style: TextStyle(color: colors.muted, fontSize: 12.5),
                ),
              )
            else
              for (final m in bilans.take(8))
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 7),
                  child: Row(
                    children: <Widget>[
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              m.label,
                              style: theme.textTheme.bodyMedium?.copyWith(
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                            Text(
                              'Fin : ${_m(m.endValue, hidden)}',
                              style: theme.textTheme.labelSmall?.copyWith(
                                color: colors.muted,
                              ),
                            ),
                          ],
                        ),
                      ),
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.end,
                        children: <Widget>[
                          Text(
                            _m(m.changeFcfa, hidden, signed: true),
                            style: TextStyle(
                              fontWeight: FontWeight.w700,
                              color: _signedColor(colors, m.changeFcfa),
                              fontSize: 13,
                            ),
                          ),
                          Text(
                            m.changePct == null
                                ? ''
                                : formatPercent(m.changePct),
                            style: TextStyle(
                              fontSize: 11,
                              color: _signedColor(colors, m.changePct ?? 0),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// Tab 3 — Objectif (« Donnez un cap à votre portefeuille »)
// ---------------------------------------------------------------------------
class PortfolioGoalTab extends ConsumerWidget {
  const PortfolioGoalTab({super.key});

  Future<void> _openGoalDialog(
    BuildContext context,
    WidgetRef ref,
    PortfolioGoalModel existing,
  ) async {
    final res = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (ctx) => _GoalDialog(existing: existing),
    );
    if (res == null) return;
    final err = await ref
        .read(portfolioProRepositoryProvider)
        .saveGoal(
          account: ref.read(portfolioProSelectedAccountProvider) ?? 'Principal',
          goalType: res['goal_type'] as String,
          targetAmount: res['target_amount'] as double?,
          targetDate: res['target_date'] as String?,
          expectedReturnPct: res['expected_return_pct'] as double,
        );
    if (!context.mounted) return;
    if (err != null) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
      return;
    }
    invalidatePortfolioPro(ref);
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(const SnackBar(content: Text('Objectif mis à jour.')));
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final hidden = ref.watch(hidePortfolioAmountsProvider);
    final ov = ref.watch(portfolioProOverviewProvider);
    return ov.when(
      skipLoadingOnReload: true,
      loading: () =>
          const LoadingView(message: 'Chargement de votre objectif…'),
      error: (_, _) => ErrorView(
        message: 'Objectif indisponible.',
        onRetry: () => ref.invalidate(portfolioProOverviewProvider),
      ),
      data: (data) {
        final theme = Theme.of(context);
        final colors = theme.colorScheme;
        final g = data.goal;
        return ListView(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
          children: <Widget>[
            Card(
              margin: EdgeInsets.zero,
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: g.hasGoal
                    ? Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Row(
                            children: <Widget>[
                              Icon(Icons.flag_outlined, color: colors.primary),
                              const SizedBox(width: 8),
                              Expanded(
                                child: Text(
                                  g.isDividendGoal
                                      ? 'Objectif de revenu en dividendes'
                                      : 'Objectif de capital',
                                  style: theme.textTheme.titleMedium?.copyWith(
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 20),
                          Text(
                            '${(g.progressPct ?? 0).toStringAsFixed(1).replaceAll('.', ',')} % atteints',
                            style: theme.textTheme.headlineSmall?.copyWith(
                              fontWeight: FontWeight.w800,
                              color: colors.primary,
                            ),
                          ),
                          const SizedBox(height: 10),
                          ClipRRect(
                            borderRadius: BorderRadius.circular(8),
                            child: LinearProgressIndicator(
                              value: ((g.progressPct ?? 0) / 100).clamp(
                                0.0,
                                1.0,
                              ),
                              minHeight: 10,
                              backgroundColor: colors.outline.withValues(
                                alpha: 0.15,
                              ),
                            ),
                          ),
                          const SizedBox(height: 18),
                          _kv(context, 'Actuel', _m(g.currentValue, hidden)),
                          _kv(
                            context,
                            'Cible',
                            _m(g.targetAmount, hidden) +
                                (g.isDividendGoal ? ' / an' : ''),
                          ),
                          if (g.targetDate.isNotEmpty)
                            _kv(
                              context,
                              'Échéance visée',
                              formatDate(DateTime.tryParse(g.targetDate)),
                            ),
                          _kv(
                            context,
                            'Reste à atteindre',
                            _m(g.remainingFcfa, hidden),
                          ),
                          Divider(
                            height: 24,
                            color: colors.outlineVariant.withValues(alpha: 0.6),
                          ),
                          if (g.isDividendGoal)
                            _kv(
                              context,
                              'Capital supplémentaire estimé',
                              _m(g.additionalCapitalNeeded, hidden),
                            )
                          else
                            _kv(
                              context,
                              'Versement mensuel requis (estimé)',
                              g.requiredMonthlyContribution != null
                                  ? _m(g.requiredMonthlyContribution, hidden)
                                  : '—',
                            ),
                          if (g.isDividendGoal) ...<Widget>[
                            const SizedBox(height: 8),
                            Text(
                              'Capital estimé au rendement de référence de ${g.referenceYieldPct ?? 5} % (rendement actuel du portefeuille ou médiane indicative). Réinvestir les dividendes accélère l\'effet de capitalisation.',
                              style: TextStyle(
                                fontSize: 11.5,
                                color: colors.muted,
                                height: 1.4,
                              ),
                            ),
                          ] else if (g.requiredMonthlyContribution !=
                              null) ...<Widget>[
                            const SizedBox(height: 8),
                            Text(
                              'Hypothèse de rendement annualisé : ${g.expectedReturnPct.toStringAsFixed(1).replaceAll('.', ',')} % (modifiable). Calcul indicatif, non garanti.',
                              style: TextStyle(
                                fontSize: 11.5,
                                color: colors.muted,
                                height: 1.4,
                              ),
                            ),
                          ],
                          const SizedBox(height: 20),
                          Row(
                            children: <Widget>[
                              Expanded(
                                child: FilledButton.tonalIcon(
                                  onPressed: () =>
                                      _openGoalDialog(context, ref, g),
                                  icon: const Icon(
                                    Icons.edit_outlined,
                                    size: 18,
                                  ),
                                  label: const Text('Modifier'),
                                ),
                              ),
                              const SizedBox(width: 10),
                              OutlinedButton(
                                onPressed: () async {
                                  final err = await ref
                                      .read(portfolioProRepositoryProvider)
                                      .saveGoal(
                                        account:
                                            ref.read(
                                              portfolioProSelectedAccountProvider,
                                            ) ??
                                            'Principal',
                                        targetAmount: null,
                                      );
                                  if (!context.mounted) return;
                                  if (err != null) {
                                    ScaffoldMessenger.of(context).showSnackBar(
                                      SnackBar(content: Text(err)),
                                    );
                                  } else {
                                    invalidatePortfolioPro(ref);
                                  }
                                },
                                child: const Text('Supprimer'),
                              ),
                            ],
                          ),
                        ],
                      )
                    : Column(
                        children: <Widget>[
                          Icon(
                            Icons.flag_outlined,
                            size: 56,
                            color: colors.onSurface,
                          ),
                          const SizedBox(height: 16),
                          Text(
                            'Donnez un cap à votre portefeuille',
                            style: theme.textTheme.titleLarge?.copyWith(
                              fontWeight: FontWeight.w800,
                            ),
                            textAlign: TextAlign.center,
                          ),
                          const SizedBox(height: 8),
                          Text(
                            'Un projet à financer ou des dividendes à percevoir : définissez votre objectif et voyez où vous en êtes.',
                            textAlign: TextAlign.center,
                            style: theme.textTheme.bodyMedium?.copyWith(
                              color: colors.muted,
                              height: 1.45,
                            ),
                          ),
                          const SizedBox(height: 20),
                          SizedBox(
                            width: double.infinity,
                            child: FilledButton(
                              onPressed: () => _openGoalDialog(context, ref, g),
                              child: const Text('Créer un objectif'),
                            ),
                          ),
                        ],
                      ),
              ),
            ),
          ],
        );
      },
    );
  }

  Widget _kv(BuildContext context, String label, String value) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 4),
    child: Row(
      children: <Widget>[
        Expanded(
          child: Text(
            label,
            style: TextStyle(color: Theme.of(context).colorScheme.muted),
          ),
        ),
        Text(value, style: const TextStyle(fontWeight: FontWeight.w700)),
      ],
    ),
  );
}

class _GoalDialog extends StatefulWidget {
  const _GoalDialog({required this.existing});

  final PortfolioGoalModel existing;

  @override
  State<_GoalDialog> createState() => _GoalDialogState();
}

class _GoalDialogState extends State<_GoalDialog> {
  late String _type;
  late final TextEditingController _amount;
  late final TextEditingController _date;
  late final TextEditingController _erp;
  String? _error;

  @override
  void initState() {
    super.initState();
    _type = widget.existing.goalType;
    _amount = TextEditingController(
      text: widget.existing.targetAmount != null
          ? widget.existing.targetAmount!.toStringAsFixed(0)
          : '',
    );
    _date = TextEditingController(text: widget.existing.targetDate);
    _erp = TextEditingController(
      text: widget.existing.expectedReturnPct.toStringAsFixed(0),
    );
  }

  @override
  void dispose() {
    _amount.dispose();
    _date.dispose();
    _erp.dispose();
    super.dispose();
  }

  double _parse(String s) =>
      double.tryParse(
        s.replaceAll(RegExp(r'[\s ]'), '').replaceAll(',', '.'),
      ) ??
      -1;

  void _submit() {
    final amt = _parse(_amount.text);
    if (amt <= 0) {
      setState(() => _error = 'Indiquez un montant cible positif.');
      return;
    }
    final dt = _date.text.trim();
    if (dt.isNotEmpty && !RegExp(r'^\d{4}-\d{2}-\d{2}$').hasMatch(dt)) {
      setState(() => _error = 'Date au format AAAA-MM-JJ (ou champ vide).');
      return;
    }
    Navigator.of(context).pop(<String, dynamic>{
      'goal_type': _type,
      'target_amount': amt,
      'target_date': dt,
      'expected_return_pct': _parse(_erp.text) > 0 ? _parse(_erp.text) : 8.0,
    });
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Définir mon objectif'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            SegmentedButton<String>(
              showSelectedIcon: false,
              segments: const <ButtonSegment<String>>[
                ButtonSegment(value: 'capital', label: Text('Capital')),
                ButtonSegment(value: 'dividend', label: Text('Dividendes/an')),
              ],
              selected: <String>{_type},
              onSelectionChanged: (s) => setState(() => _type = s.first),
            ),
            const SizedBox(height: 12),
            TextField(
              key: const Key('goal-amount'),
              controller: _amount,
              keyboardType: TextInputType.number,
              decoration: InputDecoration(
                labelText: _type == 'dividend'
                    ? 'Dividendes annuels visés (FCFA)'
                    : 'Capital cible (FCFA)',
                isDense: true,
              ),
            ),
            if (_type == 'capital') ...<Widget>[
              const SizedBox(height: 10),
              TextField(
                controller: _date,
                decoration: const InputDecoration(
                  labelText: 'Date cible (AAAA-MM-JJ, facultatif)',
                  hintText: '2029-12-31',
                  isDense: true,
                ),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: _erp,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(
                  labelText: 'Rendement annuel supposé (%)',
                  isDense: true,
                ),
              ),
            ],
            if (_error != null) ...<Widget>[
              const SizedBox(height: 10),
              Text(
                _error!,
                style: TextStyle(
                  color: Theme.of(context).colorScheme.loss,
                  fontSize: 12,
                ),
              ),
            ],
          ],
        ),
      ),
      actions: <Widget>[
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Annuler'),
        ),
        FilledButton(
          style: FilledButton.styleFrom(minimumSize: const Size(64, 44)),
          onPressed: _submit,
          child: const Text('Enregistrer'),
        ),
      ],
    );
  }
}

// ---------------------------------------------------------------------------
// Tab 4 — Transactions unifiées (Achat, Vente, Dividende, Dépôt, Retrait)
// ---------------------------------------------------------------------------
class PortfolioTransactionsTab extends ConsumerStatefulWidget {
  const PortfolioTransactionsTab({super.key});

  @override
  ConsumerState<PortfolioTransactionsTab> createState() =>
      _PortfolioTransactionsTabState();
}

class _PortfolioTransactionsTabState
    extends ConsumerState<PortfolioTransactionsTab> {
  String _filter = 'all';

  Future<void> _openCreateDialog() async {
    final ok = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (ctx) => const _TransactionSheet(),
    );
    if (ok == true && mounted) {
      invalidatePortfolioPro(ref);
    }
  }

  Future<void> _delete(LedgerTransaction t) async {
    final confirm = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Supprimer cette opération ?'),
        content: Text(
          '${t.typeLabel}${t.symbol != null ? ' sur ${t.symbol}' : ''} du ${formatDate(DateTime.tryParse(t.txDate))}.',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Supprimer'),
          ),
        ],
      ),
    );
    if (confirm != true || !mounted) return;
    final err = await ref
        .read(portfolioProRepositoryProvider)
        .deleteTransaction(t.id!);
    if (!mounted) return;
    if (err != null) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
    } else {
      invalidatePortfolioPro(ref);
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('Opération supprimée.')));
    }
  }

  @override
  Widget build(BuildContext context) {
    final hidden = ref.watch(hidePortfolioAmountsProvider);
    final ov = ref.watch(portfolioProOverviewProvider);
    return ov.when(
      skipLoadingOnReload: true,
      loading: () => const LoadingView(message: 'Chargement des opérations…'),
      error: (_, _) => ErrorView(
        message: 'Historique des transactions indisponible.',
        onRetry: () => ref.invalidate(portfolioProOverviewProvider),
      ),
      data: (data) {
        final theme = Theme.of(context);
        final colors = theme.colorScheme;
        final filtered = data.transactions.where((t) {
          if (_filter == 'all') return true;
          if (_filter == 'cash') {
            return t.side == 'deposit' || t.side == 'withdrawal';
          }
          return t.side == _filter;
        }).toList();
        return Column(
          children: <Widget>[
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 10, 16, 4),
              child: Row(
                children: <Widget>[
                  Expanded(
                    child: SingleChildScrollView(
                      scrollDirection: Axis.horizontal,
                      child: Row(
                        children: <Widget>[
                          for (final f in const <(String, String)>[
                            ('all', 'Tout'),
                            ('buy', 'Achats'),
                            ('sell', 'Ventes'),
                            ('dividend', 'Dividendes'),
                            ('cash', 'Dépôts/Retraits'),
                          ])
                            Padding(
                              padding: const EdgeInsets.only(right: 6),
                              child: ChoiceChip(
                                label: Text(f.$2),
                                selected: _filter == f.$1,
                                showCheckmark: false,
                                onSelected: (_) =>
                                    setState(() => _filter = f.$1),
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  FilledButton.tonalIcon(
                    key: const Key('add-transaction-btn'),
                    style: FilledButton.styleFrom(
                      minimumSize: const Size(72, 44),
                      padding: const EdgeInsets.symmetric(horizontal: 12),
                    ),
                    onPressed: _openCreateDialog,
                    icon: const Icon(Icons.add, size: 18),
                    label: const Text('Ajouter'),
                  ),
                ],
              ),
            ),
            Expanded(
              child: filtered.isEmpty
                  ? const EmptyView(
                      message: 'Aucune opération pour ce filtre.',
                      icon: Icons.receipt_long_outlined,
                    )
                  : ListView.separated(
                      padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
                      itemCount: filtered.length,
                      separatorBuilder: (_, _) => const SizedBox(height: 8),
                      itemBuilder: (_, i) {
                        final t = filtered[i];
                        final (icon, color) = switch (t.side) {
                          'buy' => (
                            Icons.shopping_cart_outlined,
                            colors.primary,
                          ),
                          'sell' => (Icons.sell_outlined, colors.secondary),
                          'dividend' => (Icons.payments_outlined, colors.gain),
                          'deposit' => (Icons.arrow_downward, colors.gain),
                          _ => (Icons.arrow_upward, colors.loss),
                        };
                        final amountText = _m(t.amount, hidden);
                        return Card(
                          margin: EdgeInsets.zero,
                          child: ListTile(
                            dense: true,
                            leading: CircleAvatar(
                              radius: 18,
                              backgroundColor: color.withValues(alpha: 0.12),
                              child: Icon(icon, size: 18, color: color),
                            ),
                            title: Text(
                              '${t.typeLabel}${t.symbol != null ? ' · ${t.symbol}' : ''}',
                              style: theme.textTheme.bodyMedium?.copyWith(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            subtitle: Text(
                              '${formatDate(DateTime.tryParse(t.txDate))}'
                              '${t.quantity > 0 ? ' · ${t.quantity.toStringAsFixed(t.quantity % 1 == 0 ? 0 : 2)} titres @ ${formatAmount(t.price)}' : ''}'
                              '${t.sgi.isNotEmpty && t.sgi != 'Non affecté' ? ' · ${t.sgi}' : ''}',
                              style: theme.textTheme.labelSmall?.copyWith(
                                color: colors.muted,
                              ),
                            ),
                            trailing: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: <Widget>[
                                Column(
                                  mainAxisAlignment: MainAxisAlignment.center,
                                  crossAxisAlignment: CrossAxisAlignment.end,
                                  children: <Widget>[
                                    Text(
                                      amountText,
                                      style: TextStyle(
                                        fontWeight: FontWeight.w700,
                                        color:
                                            t.side == 'sell' ||
                                                t.side == 'dividend'
                                            ? colors.gain
                                            : colors.onSurface,
                                      ),
                                    ),
                                    if (t.side == 'sell' &&
                                        t.realizedPl != null)
                                      Text(
                                        'PV : ${_m(t.realizedPl, hidden, signed: true)}',
                                        style: TextStyle(
                                          fontSize: 10.5,
                                          color: _signedColor(
                                            colors,
                                            t.realizedPl!,
                                          ),
                                          fontWeight: FontWeight.w600,
                                        ),
                                      ),
                                  ],
                                ),
                                if (t.deletable)
                                  IconButton(
                                    tooltip: 'Supprimer l’opération',
                                    visualDensity: VisualDensity.compact,
                                    iconSize: 18,
                                    icon: Icon(
                                      Icons.close,
                                      color: colors.muted,
                                      size: 18,
                                    ),
                                    onPressed: () => _delete(t),
                                  ),
                              ],
                            ),
                          ),
                        );
                      },
                    ),
            ),
          ],
        );
      },
    );
  }
}

class _TransactionSheet extends ConsumerStatefulWidget {
  const _TransactionSheet();

  @override
  ConsumerState<_TransactionSheet> createState() => _TransactionSheetState();
}

class _TransactionSheetState extends ConsumerState<_TransactionSheet> {
  String _side = 'buy';
  final _symbol = TextEditingController(text: 'NTLC');
  final _qty = TextEditingController();
  final _price = TextEditingController();
  final _amount = TextEditingController();
  final _fees = TextEditingController(text: '0');
  final _date = TextEditingController(
    text: DateTime.now().toIso8601String().substring(0, 10),
  );
  final _sgi = TextEditingController();
  late final TextEditingController _account = TextEditingController(
    text: ref.read(portfolioProSelectedAccountProvider) ?? 'Principal',
  );
  bool _saving = false;
  String? _error;

  @override
  void dispose() {
    _symbol.dispose();
    _qty.dispose();
    _price.dispose();
    _amount.dispose();
    _fees.dispose();
    _date.dispose();
    _sgi.dispose();
    _account.dispose();
    super.dispose();
  }

  double _num(String s) =>
      double.tryParse(
        s.replaceAll(RegExp(r'[\s ]'), '').replaceAll(',', '.'),
      ) ??
      0.0;

  Future<void> _submit() async {
    setState(() {
      _error = null;
      _saving = true;
    });
    final body = <String, dynamic>{
      'side': _side,
      'tx_date': _date.text.trim(),
      'fees': _num(_fees.text),
      'portfolio_name': _account.text.trim().isEmpty
          ? 'Principal'
          : _account.text.trim(),
      'sgi': _sgi.text.trim().isEmpty ? null : _sgi.text.trim(),
    };
    if (_side == 'buy' || _side == 'sell' || _side == 'dividend') {
      body['symbol'] = _symbol.text.trim().toUpperCase();
    }
    if (_side == 'buy' || _side == 'sell') {
      body['quantity'] = _num(_qty.text);
      body['price'] = _num(_price.text);
    } else {
      body['amount'] = _num(_amount.text);
    }
    try {
      final res = await ref
          .read(portfolioProRepositoryProvider)
          .createTransaction(body);
      if (!mounted) return;
      setState(() => _saving = false);
      if (res['error'] != null) {
        setState(() => _error = res['error'].toString());
        return;
      }
      Navigator.of(context).pop(true);
    } on StateError catch (e) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = e.message;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = 'Impossible d’enregistrer cette opération.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final needsSymbol =
        _side == 'buy' || _side == 'sell' || _side == 'dividend';
    final needsQtyPrice = _side == 'buy' || _side == 'sell';
    return SafeArea(
      child: Padding(
        padding: EdgeInsets.fromLTRB(
          20,
          0,
          20,
          20 + MediaQuery.of(context).viewInsets.bottom,
        ),
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                'Nouvelle transaction',
                style: Theme.of(
                  context,
                ).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w800),
              ),
              const SizedBox(height: 4),
              Text(
                'Achat, vente, dividende, dépôt ou retrait de liquidités',
                style: TextStyle(color: colors.muted, fontSize: 12.5),
              ),
              const SizedBox(height: 12),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: <Widget>[
                  for (final s in const <(String, String)>[
                    ('buy', 'Achat'),
                    ('sell', 'Vente'),
                    ('dividend', 'Dividende'),
                    ('deposit', 'Dépôt'),
                    ('withdrawal', 'Retrait'),
                  ])
                    ChoiceChip(
                      label: Text(s.$2),
                      selected: _side == s.$1,
                      showCheckmark: false,
                      onSelected: (_) => setState(() => _side = s.$1),
                    ),
                ],
              ),
              const SizedBox(height: 12),
              if (needsSymbol)
                TextField(
                  key: const Key('tx-symbol'),
                  controller: _symbol,
                  textCapitalization: TextCapitalization.characters,
                  decoration: const InputDecoration(
                    labelText: 'Symbole BRVM (ex. NTLC, SNTS)',
                    isDense: true,
                  ),
                ),
              if (needsQtyPrice) ...<Widget>[
                const SizedBox(height: 10),
                Row(
                  children: <Widget>[
                    Expanded(
                      child: TextField(
                        key: const Key('tx-qty'),
                        controller: _qty,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'Quantité',
                          isDense: true,
                        ),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: TextField(
                        key: const Key('tx-price'),
                        controller: _price,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: 'Prix unitaire (FCFA)',
                          isDense: true,
                        ),
                      ),
                    ),
                  ],
                ),
              ],
              if (!needsQtyPrice) ...<Widget>[
                const SizedBox(height: 10),
                TextField(
                  key: const Key('tx-amount'),
                  controller: _amount,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'Montant (FCFA)',
                    isDense: true,
                  ),
                ),
              ],
              const SizedBox(height: 10),
              TextField(
                controller: _date,
                decoration: const InputDecoration(
                  labelText: 'Date (AAAA-MM-JJ)',
                  isDense: true,
                ),
              ),
              if (needsSymbol || needsQtyPrice) ...<Widget>[
                const SizedBox(height: 10),
                Row(
                  children: <Widget>[
                    Expanded(
                      child: TextField(
                        controller: _sgi,
                        decoration: const InputDecoration(
                          labelText: 'SGI (facultatif)',
                          isDense: true,
                        ),
                      ),
                    ),
                    if (needsQtyPrice) ...<Widget>[
                      const SizedBox(width: 10),
                      Expanded(
                        child: TextField(
                          controller: _fees,
                          keyboardType: TextInputType.number,
                          decoration: const InputDecoration(
                            labelText: 'Frais (FCFA)',
                            isDense: true,
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
              ],
              const SizedBox(height: 10),
              TextField(
                controller: _account,
                decoration: const InputDecoration(
                  labelText:
                      'Portefeuille (ex. Principal ou nom d’un portefeuille de simulation)',
                  isDense: true,
                ),
              ),
              if (_error != null) ...<Widget>[
                const SizedBox(height: 12),
                Text(
                  _error!,
                  style: TextStyle(color: colors.loss, fontSize: 12),
                ),
              ],
              const SizedBox(height: 18),
              Row(
                children: <Widget>[
                  Expanded(
                    child: OutlinedButton(
                      onPressed: _saving
                          ? null
                          : () => Navigator.of(context).pop(false),
                      child: const Text('Annuler'),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: FilledButton(
                      onPressed: _saving ? null : _submit,
                      child: _saving
                          ? const SizedBox(
                              width: 18,
                              height: 18,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Text('Enregistrer'),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Sélecteur « Tous les portefeuilles / compte / portefeuille virtuel » + création
/// et suppression d'un portefeuille, partagé par les 4 nouveaux onglets Pro.
class ProPortfolioTabScaffold extends StatelessWidget {
  const ProPortfolioTabScaffold({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: <Widget>[
        const Padding(
          padding: EdgeInsets.fromLTRB(12, 8, 12, 0),
          child: PortfolioAccountSwitcher(),
        ),
        Expanded(child: child),
      ],
    );
  }
}

class PortfolioAccountSwitcher extends ConsumerWidget {
  const PortfolioAccountSwitcher({super.key});

  Future<void> _createAccount(BuildContext context, WidgetRef ref) async {
    final res = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (ctx) => const _NewPortfolioAccountDialog(),
    );
    if (res == null || !context.mounted) return;
    final err = await ref
        .read(portfolioProRepositoryProvider)
        .createAccount(
          res['name'] as String,
          isVirtual: res['is_virtual'] as bool,
        );
    if (!context.mounted) return;
    if (err != null) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
      return;
    }
    final name = res['name'] as String;
    ref.read(portfolioProSelectedAccountProvider.notifier).state = name;
    invalidatePortfolioPro(ref);
  }

  Future<void> _deleteCurrent(
    BuildContext context,
    WidgetRef ref,
    String name,
  ) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Supprimer ce portefeuille ?'),
        content: Text(
          '« $name » ainsi que ses lignes, opérations et dividendes seront supprimés. Cette action est définitive.',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Supprimer'),
          ),
        ],
      ),
    );
    if (ok != true || !context.mounted) return;
    final err = await ref
        .read(portfolioProRepositoryProvider)
        .deleteAccount(name);
    if (!context.mounted) return;
    if (err != null) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
    } else {
      ref.read(portfolioProSelectedAccountProvider.notifier).state = null;
      invalidatePortfolioPro(ref);
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final accounts =
        ref.watch(portfolioProOverviewProvider).valueOrNull?.accounts ??
        const <PortfolioAccountItem>[];
    final selected = ref.watch(portfolioProSelectedAccountProvider);
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.only(right: 6),
            child: ChoiceChip(
              label: const Text('Tous'),
              selected: selected == null,
              showCheckmark: false,
              onSelected: (_) {
                ref.read(portfolioProSelectedAccountProvider.notifier).state =
                    null;
                ref.invalidate(portfolioProOverviewProvider);
              },
            ),
          ),
          for (final a in accounts) ...<Widget>[
            Padding(
              padding: const EdgeInsets.only(right: 6),
              child: ChoiceChip(
                avatar: a.isVirtual
                    ? const Icon(Icons.science_outlined, size: 15)
                    : null,
                label: Text(a.name, overflow: TextOverflow.ellipsis),
                selected: selected == a.name,
                showCheckmark: false,
                onSelected: (_) {
                  ref.read(portfolioProSelectedAccountProvider.notifier).state =
                      a.name;
                  ref.invalidate(portfolioProOverviewProvider);
                },
              ),
            ),
          ],
          Padding(
            padding: const EdgeInsets.only(right: 6),
            child: ActionChip(
              key: const Key('new-portfolio-account-chip'),
              avatar: const Icon(Icons.add, size: 16),
              label: const Text('Portefeuille'),
              visualDensity: VisualDensity.compact,
              onPressed: () => _createAccount(context, ref),
            ),
          ),
          if (selected != null && selected != 'Principal')
            IconButton(
              tooltip: 'Supprimer ce portefeuille',
              visualDensity: VisualDensity.compact,
              iconSize: 18,
              icon: Icon(
                Icons.delete_outline,
                color: Theme.of(context).colorScheme.error,
              ),
              onPressed: () => _deleteCurrent(context, ref, selected),
            ),
        ],
      ),
    );
  }
}

class _NewPortfolioAccountDialog extends StatefulWidget {
  const _NewPortfolioAccountDialog();

  @override
  State<_NewPortfolioAccountDialog> createState() =>
      _NewPortfolioAccountDialogState();
}

class _NewPortfolioAccountDialogState
    extends State<_NewPortfolioAccountDialog> {
  final _name = TextEditingController();
  bool _virtual = true;

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Créer un portefeuille'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          TextField(
            key: const Key('new-account-name'),
            controller: _name,
            decoration: const InputDecoration(
              labelText: 'Nom (ex. Simulation retraite, Compte SGI 2)',
            ),
          ),
          const SizedBox(height: 12),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Portefeuille de simulation'),
            subtitle: const Text(
              'Pour tester une stratégie sans mélanger vos positions réelles',
            ),
            value: _virtual,
            onChanged: (v) => setState(() => _virtual = v),
          ),
        ],
      ),
      actions: <Widget>[
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Annuler'),
        ),
        FilledButton(
          onPressed: () {
            final n = _name.text.trim();
            if (n.isEmpty) return;
            Navigator.of(
              context,
            ).pop(<String, dynamic>{'name': n, 'is_virtual': _virtual});
          },
          child: const Text('Créer'),
        ),
      ],
    );
  }
}
