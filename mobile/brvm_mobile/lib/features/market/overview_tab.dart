import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/info_sheet.dart';
import '../../core/ui.dart';
import '../../core/widgets/company_logo.dart';
import '../../core/widgets/sparkline.dart';
import '../../core/widgets/valuation_gauge_bar.dart';
import '../watchlist/watchlist_providers.dart';
import 'investor_models.dart';
import 'investor_providers.dart';

/// Onglet « Aperçu » du Marché : tableau de bord quotidien de l'investisseur
/// (état du marché, ampleur hausse/baisse, sous/surévaluées, 52 semaines,
/// plus actifs, dividendes et simulateurs). Chaque carte se rafraîchit sans
/// effacer le contenu déjà affiché.
class MarketOverviewTab extends ConsumerWidget {
  const MarketOverviewTab({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final ov = ref.watch(marketOverviewProvider);
    return ov.when(
      skipLoadingOnReload: true,
      loading: () => const LoadingView(message: 'Préparation de l’aperçu…'),
      error: (error, _) => ErrorView(
        message: 'Impossible de charger l’aperçu du marché.\n$error',
        onRetry: () => ref.invalidate(marketOverviewProvider),
      ),
      data: (data) => RefreshIndicator(
        onRefresh: () => ref
            .refresh(marketOverviewProvider.future)
            .then<void>((_) {}, onError: (_, _) {}),
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
          children: <Widget>[
            _MarketPulseCard(overview: data),
            const SizedBox(height: 12),
            const _MyWatchlistStrip(),
            if (data.undervalued.isNotEmpty ||
                data.overvalued.isNotEmpty) ...<Widget>[
              const _ValuationTeaserCard(),
              const SizedBox(height: 12),
            ],
            if (data.high52w.isNotEmpty || data.low52w.isNotEmpty) ...<Widget>[
              const _Top52WeekCard(),
              const SizedBox(height: 12),
            ],
            if (data.mostActiveVolume.isNotEmpty ||
                data.mostActiveValue.isNotEmpty) ...<Widget>[
              const _MostActiveCard(),
              const SizedBox(height: 12),
            ],
            if (data.topGainers.isNotEmpty ||
                data.topLosers.isNotEmpty) ...<Widget>[
              const _MoversCard(),
              const SizedBox(height: 12),
            ],
            if (data.dividendTopYields.isNotEmpty ||
                data.dividendUpcoming.isNotEmpty) ...<Widget>[
              const _DividendOverviewCard(),
              const SizedBox(height: 12),
            ],
            const _InvestorToolsCard(),
          ],
        ),
      ),
    );
  }
}

class _CardBox extends StatelessWidget {
  const _CardBox({
    required this.child,
    this.title,
    this.tooltipBody,
    this.trailing,
  });

  final String? title;
  final String? tooltipBody;
  final Widget? trailing;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            if (title != null)
              Row(
                children: <Widget>[
                  Expanded(
                    child: Text(
                      title!,
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  if (tooltipBody != null)
                    IconButton(
                      tooltip: 'Comprendre',
                      visualDensity: VisualDensity.compact,
                      iconSize: 20,
                      icon: Icon(
                        Icons.help_outline,
                        color: theme.colorScheme.muted,
                        size: 20,
                      ),
                      onPressed: () => showInfoSheet(
                        context,
                        title: title!,
                        body: tooltipBody!,
                      ),
                    ),
                  ?trailing,
                ],
              ),
            if (title != null) const SizedBox(height: 8),
            child,
          ],
        ),
      ),
    );
  }
}

class _TogglePills extends StatelessWidget {
  const _TogglePills({
    required this.labels,
    required this.selectedIndex,
    required this.onSelected,
  });

  final List<String> labels;
  final int selectedIndex;
  final ValueChanged<int> onSelected;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Row(
        children: <Widget>[
          for (var i = 0; i < labels.length; i++) ...<Widget>[
            if (i > 0) const SizedBox(width: 8),
            Expanded(
              child: InkWell(
                borderRadius: BorderRadius.circular(10),
                onTap: () => onSelected(i),
                child: Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 8,
                  ),
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    color: selectedIndex == i
                        ? colors.primary.withValues(alpha: 0.12)
                        : colors.surfaceContainerHighest.withValues(alpha: 0.5),
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(
                      color: selectedIndex == i
                          ? colors.primary.withValues(alpha: 0.55)
                          : Colors.transparent,
                    ),
                  ),
                  child: Text(
                    labels[i],
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.labelLarge?.copyWith(
                      color: selectedIndex == i ? colors.primary : colors.muted,
                      fontWeight: selectedIndex == i
                          ? FontWeight.w700
                          : FontWeight.w500,
                    ),
                  ),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _MarketPulseCard extends StatelessWidget {
  const _MarketPulseCard({required this.overview});

  final MarketOverview overview;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final o = overview;
    final upFrac = (o.up + o.down + o.flat) > 0
        ? o.up / (o.up + o.down + o.flat)
        : 0.0;
    final flatFrac = (o.up + o.down + o.flat) > 0
        ? o.flat / (o.up + o.down + o.flat)
        : 0.0;

    return Card(
      margin: EdgeInsets.zero,
      child: Container(
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(16),
          gradient: LinearGradient(
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
            colors: <Color>[
              Color.alphaBlend(
                (o.isOpen ? colors.gain : colors.primary).withValues(
                  alpha: 0.10,
                ),
                colors.surface,
              ),
              colors.surface,
            ],
          ),
        ),
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              children: <Widget>[
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 6,
                  ),
                  decoration: BoxDecoration(
                    color: (o.isOpen ? colors.gain : colors.muted).withValues(
                      alpha: 0.14,
                    ),
                    borderRadius: BorderRadius.circular(999),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: <Widget>[
                      Icon(
                        Icons.circle,
                        size: 8,
                        color: o.isOpen ? colors.gain : colors.muted,
                      ),
                      const SizedBox(width: 6),
                      Text(
                        o.statusLabel,
                        style: theme.textTheme.labelMedium?.copyWith(
                          color: o.isOpen ? colors.gain : colors.muted,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ],
                  ),
                ),
                const Spacer(),
                IconButton(
                  tooltip: 'Infos marché',
                  visualDensity: VisualDensity.compact,
                  icon: Icon(Icons.help_outline, size: 20, color: colors.muted),
                  onPressed: () => showInfoSheet(
                    context,
                    title: 'Lecture rapide du marché',
                    body:
                        o.note ??
                        'La BRVM cote du lundi au vendredi de 9h à 15h (GMT). '
                            'Hors séance, les cours affichés sont les dernières clôtures publiées. '
                            'La barre de breadth résume la part de titres en hausse, stables et en baisse.',
                  ),
                ),
              ],
            ),
            if (o.note != null) ...<Widget>[
              const SizedBox(height: 4),
              Text(
                o.note!,
                style: theme.textTheme.bodySmall?.copyWith(color: colors.muted),
              ),
            ],
            const SizedBox(height: 14),
            Row(
              children: <Widget>[
                Expanded(
                  child: _BreadthStat(
                    label: 'En hausse',
                    value: '${o.up}',
                    color: colors.gain,
                  ),
                ),
                Expanded(
                  child: _BreadthStat(
                    label: 'Stables',
                    value: '${o.flat}',
                    color: colors.muted,
                  ),
                ),
                Expanded(
                  child: _BreadthStat(
                    label: 'En baisse',
                    value: '${o.down}',
                    color: colors.loss,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            ClipRRect(
              borderRadius: BorderRadius.circular(6),
              child: SizedBox(
                height: 10,
                child: Row(
                  children: <Widget>[
                    Expanded(
                      flex: (upFrac * 1000).round().clamp(1, 1000),
                      child: Container(color: colors.gain),
                    ),
                    if (o.flat > 0)
                      Expanded(
                        flex: (flatFrac * 1000).round().clamp(1, 1000),
                        child: Container(
                          color: colors.muted.withValues(alpha: 0.35),
                        ),
                      ),
                    Expanded(
                      flex: (1000 - upFrac * 1000 - flatFrac * 1000)
                          .round()
                          .clamp(1, 1000),
                      child: Container(color: colors.loss),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 14),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                if (o.totalVolume != null)
                  StatChip(
                    label: 'Volume échangé',
                    value: formatCompactAmount(o.totalVolume),
                  ),
                if (o.totalValueFcfa != null)
                  StatChip(
                    label: 'Valeur échangée',
                    value: formatCompactFcfa(o.totalValueFcfa),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _BreadthStat extends StatelessWidget {
  const _BreadthStat({
    required this.label,
    required this.value,
    required this.color,
  });

  final String label;
  final String value;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          label,
          style: Theme.of(context).textTheme.bodySmall?.copyWith(
            color: Theme.of(context).colorScheme.muted,
          ),
        ),
        const SizedBox(height: 2),
        Text(
          value,
          style: Theme.of(context).textTheme.headlineSmall?.copyWith(
            color: color,
            fontWeight: FontWeight.bold,
            fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
          ),
        ),
      ],
    );
  }
}

class _MyWatchlistStrip extends ConsumerWidget {
  const _MyWatchlistStrip();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final items = ref.watch(watchlistProvider).valueOrNull;
    if (items == null || items.isEmpty) return const SizedBox.shrink();
    final colors = Theme.of(context).colorScheme;
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              'Mes suivis',
              style: Theme.of(
                context,
              ).textTheme.labelLarge?.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 8),
            SizedBox(
              height: 38,
              child: ListView.separated(
                scrollDirection: Axis.horizontal,
                itemCount: items.length,
                separatorBuilder: (_, _) => const SizedBox(width: 8),
                itemBuilder: (_, i) {
                  final e = items[i];
                  final v = e.variationPct;
                  return ActionChip(
                    avatar: Icon(
                      Icons.circle,
                      size: 7,
                      color: v == null || v == 0
                          ? colors.muted
                          : (v > 0 ? colors.gain : colors.loss),
                    ),
                    label: Text(e.symbol),
                    onPressed: () => context.push('/marche/symbol/${e.symbol}'),
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ValuationTeaserCard extends ConsumerStatefulWidget {
  const _ValuationTeaserCard();

  @override
  ConsumerState<_ValuationTeaserCard> createState() =>
      _ValuationTeaserCardState();
}

class _ValuationTeaserCardState extends ConsumerState<_ValuationTeaserCard> {
  int _index = 0;

  static const _tooltipUnder =
      'Pépites décotées et titres surcotés : repérez les actions potentiellement mal valorisées par le marché. '
      'Le pourcentage indique l’écart entre la juste valeur estimée par notre modèle (3 méthodes fondamentales) '
      'et le dernier cours connu : positif = sous-évaluée, négatif = surévaluée. Touchez un titre pour le détail complet.';

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final ov = ref.watch(marketOverviewProvider).valueOrNull;
    if (ov == null) return const SizedBox.shrink();
    final list = _index == 0 ? ov.undervalued : ov.overvalued;
    final title = _index == 0 ? 'Sous-évaluées' : 'Surévaluées';

    return _CardBox(
      title: title,
      tooltipBody: _tooltipUnder,
      trailing: TextButton(
        onPressed: () => context.push(
          '/marche/valorisation?filter=${_index == 0 ? 'undervalued' : 'overvalued'}',
        ),
        child: const Text('Voir plus'),
      ),
      child: Column(
        children: <Widget>[
          _TogglePills(
            labels: const <String>['Sous-évaluées', 'Surévaluées'],
            selectedIndex: _index,
            onSelected: (i) => setState(() => _index = i),
          ),
          if (list.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 18),
              child: Text(
                'Aucun titre dans cette catégorie pour le moment.',
                style: TextStyle(color: colors.muted),
              ),
            )
          else
            for (final item in list.take(5)) _ValuationTeaserRow(brief: item),
        ],
      ),
    );
  }
}

class _ValuationTeaserRow extends StatelessWidget {
  const _ValuationTeaserRow({required this.brief});

  final ValuationBrief brief;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final up = brief.upsidePct;
    final color = up == null || up == 0
        ? colors.muted
        : (up > 0 ? colors.gain : colors.loss);

    return InkWell(
      borderRadius: BorderRadius.circular(10),
      onTap: () => context.push('/marche/symbol/${brief.symbol}'),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Row(
          children: <Widget>[
            CompanyLogo(symbol: brief.symbol, size: 36),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    brief.symbol,
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  if (brief.name != null)
                    Text(
                      brief.name!,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: colors.muted,
                      ),
                    ),
                ],
              ),
            ),
            const SizedBox(width: 8),
            SizedBox(
              width: 126,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: <Widget>[
                  Text(
                    formatPercent(up),
                    style: theme.textTheme.titleSmall?.copyWith(
                      color: color,
                      fontWeight: FontWeight.w800,
                      fontFeatures: const <FontFeature>[
                        FontFeature.tabularFigures(),
                      ],
                    ),
                  ),
                  const SizedBox(height: 3),
                  ValuationGaugeBar(
                    position: brief.gaugePosition,
                    width: 110,
                    height: 6,
                  ),
                  const SizedBox(height: 3),
                  Text(
                    (brief.label ?? '').toLowerCase(),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: color,
                      fontSize: 10,
                    ),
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

class _Top52WeekCard extends ConsumerStatefulWidget {
  const _Top52WeekCard();

  @override
  ConsumerState<_Top52WeekCard> createState() => _Top52WeekCardState();
}

class _Top52WeekCardState extends ConsumerState<_Top52WeekCard> {
  int _index = 0;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final ov = ref.watch(marketOverviewProvider).valueOrNull;
    if (ov == null) return const SizedBox.shrink();
    final list = _index == 0 ? ov.high52w : ov.low52w;

    return _CardBox(
      title: 'Top 52 semaines',
      tooltipBody:
          'Titres les plus proches de leur plus haut (ou plus bas) sur 52 semaines. '
          'Les actions qui franchissent leur plus haut annuel attirent les investisseurs de momentum ; '
          'celles proches de leur plus bas peuvent signaler une décote à étudier (ou un titre fragile).',
      child: Column(
        children: <Widget>[
          _TogglePills(
            labels: const <String>['Plus haut', 'Plus bas'],
            selectedIndex: _index,
            onSelected: (i) => setState(() => _index = i),
          ),
          if (list.isEmpty)
            Padding(
              padding: const EdgeInsets.all(12),
              child: Text(
                'Données historiques indisponibles.',
                style: TextStyle(color: colors.muted),
              ),
            )
          else
            for (final item in list)
              InkWell(
                borderRadius: BorderRadius.circular(10),
                onTap: () => context.push('/marche/symbol/${item.symbol}'),
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 8),
                  child: Row(
                    children: <Widget>[
                      CompanyLogo(symbol: item.symbol, size: 36),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              item.symbol,
                              style: Theme.of(context).textTheme.titleSmall
                                  ?.copyWith(fontWeight: FontWeight.w700),
                            ),
                            Text(
                              _index == 0
                                  ? 'Plus haut 52s : ${formatAmount(item.week52High)}'
                                  : 'Plus bas 52s : ${formatAmount(item.week52Low)}',
                              style: Theme.of(context).textTheme.bodySmall
                                  ?.copyWith(color: colors.muted),
                            ),
                          ],
                        ),
                      ),
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.end,
                        children: <Widget>[
                          PriceText(
                            item.price,
                            style: Theme.of(context).textTheme.titleSmall,
                          ),
                          const SizedBox(height: 2),
                          VariationChip(item.variationPct),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
        ],
      ),
    );
  }
}

class _MostActiveCard extends ConsumerStatefulWidget {
  const _MostActiveCard();

  @override
  ConsumerState<_MostActiveCard> createState() => _MostActiveCardState();
}

class _MostActiveCardState extends ConsumerState<_MostActiveCard> {
  int _index = 0;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final ov = ref.watch(marketOverviewProvider).valueOrNull;
    if (ov == null) return const SizedBox.shrink();
    final list = _index == 0 ? ov.mostActiveVolume : ov.mostActiveValue;

    return _CardBox(
      title: 'Plus actifs du jour',
      tooltipBody:
          'Les titres les plus échangés de la séance, classés par volume (nombre d’actions échangées) '
          'ou par valeur (montant total en FCFA). La liquidité compte : un titre très actif est plus facile '
          'à acheter ou vendre sans faire bouger son cours.',
      child: Column(
        children: <Widget>[
          _TogglePills(
            labels: const <String>['Volume', 'Valeur'],
            selectedIndex: _index,
            onSelected: (i) => setState(() => _index = i),
          ),
          if (list.isEmpty)
            Padding(
              padding: const EdgeInsets.all(12),
              child: Text(
                'Aucune transaction récente.',
                style: TextStyle(color: colors.muted),
              ),
            )
          else
            for (final item in list)
              InkWell(
                borderRadius: BorderRadius.circular(10),
                onTap: () => context.push('/marche/symbol/${item.symbol}'),
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 8),
                  child: Row(
                    children: <Widget>[
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Text(
                              item.symbol,
                              style: Theme.of(context).textTheme.titleSmall
                                  ?.copyWith(fontWeight: FontWeight.w700),
                            ),
                            Text(
                              _index == 0
                                  ? 'Vol. ${formatCompactAmount(item.volume)}'
                                  : formatCompactFcfa(item.valueFcfa),
                              style: Theme.of(context).textTheme.bodySmall
                                  ?.copyWith(color: colors.muted),
                            ),
                          ],
                        ),
                      ),
                      if (item.history.length >= 2) ...<Widget>[
                        SparklineChart(
                          points: item.history,
                          variation: item.variationPct,
                        ),
                        const SizedBox(width: 8),
                      ],
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.end,
                        children: <Widget>[
                          PriceText(
                            item.price,
                            style: Theme.of(context).textTheme.titleSmall,
                          ),
                          const SizedBox(height: 2),
                          Text(
                            formatPercent(item.variationPct),
                            style: Theme.of(context).textTheme.labelSmall
                                ?.copyWith(
                                  color: (item.variationPct ?? 0) >= 0
                                      ? colors.gain
                                      : colors.loss,
                                  fontWeight: FontWeight.w600,
                                ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
        ],
      ),
    );
  }
}

class _MoversCard extends ConsumerStatefulWidget {
  const _MoversCard();

  @override
  ConsumerState<_MoversCard> createState() => _MoversCardState();
}

class _MoversCardState extends ConsumerState<_MoversCard> {
  int _index = 0;

  @override
  Widget build(BuildContext context) {
    final ov = ref.watch(marketOverviewProvider).valueOrNull;
    if (ov == null) return const SizedBox.shrink();
    final list = _index == 0 ? ov.topGainers : ov.topLosers;

    return _CardBox(
      title: _index == 0 ? 'Plus fortes hausses' : 'Plus fortes baisses',
      tooltipBody:
          'Les plus fortes variations de la séance. Une hausse brutale s’accompagne parfois d’un '
          'surachat : croisez toujours avec la valorisation (PER, juste valeur) avant de suivre le mouvement.',
      child: Column(
        children: <Widget>[
          _TogglePills(
            labels: const <String>['En hausse', 'En baisse'],
            selectedIndex: _index,
            onSelected: (i) => setState(() => _index = i),
          ),
          for (final item in list)
            ListTile(
              contentPadding: EdgeInsets.zero,
              dense: true,
              onTap: () => context.push('/marche/symbol/${item.symbol}'),
              leading: CompanyLogo(symbol: item.symbol, size: 34),
              title: Text(
                item.symbol,
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
              subtitle: Text(
                item.name ?? '',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
              trailing: Row(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  if (item.history.length >= 2) ...<Widget>[
                    SparklineChart(
                      points: item.history,
                      variation: item.variationPct,
                    ),
                    const SizedBox(width: 8),
                  ],
                  VariationChip(item.variationPct),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class _DividendOverviewCard extends ConsumerStatefulWidget {
  const _DividendOverviewCard();

  @override
  ConsumerState<_DividendOverviewCard> createState() =>
      _DividendOverviewCardState();
}

class _DividendOverviewCardState extends ConsumerState<_DividendOverviewCard> {
  int _index = 0;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final ov = ref.watch(marketOverviewProvider).valueOrNull;
    if (ov == null) return const SizedBox.shrink();

    return _CardBox(
      title: 'Dividendes',
      tooltipBody:
          'La BRVM est un marché de rendement : les dividendes représentent une part importante '
          'de la performance totale. « Meilleurs rendements » classe les titres par dividende rapporté '
          'au cours ; « Calendrier » rappelle les dates ex-dividende et de paiement publiées.',
      trailing: TextButton(
        onPressed: () => context.push('/marche/dividendes'),
        child: const Text('Voir plus'),
      ),
      child: Column(
        children: <Widget>[
          _TogglePills(
            labels: const <String>['Meilleurs rendements', 'Calendrier'],
            selectedIndex: _index,
            onSelected: (i) => setState(() => _index = i),
          ),
          if (_index == 0)
            for (final d in ov.dividendTopYields.take(5))
              ListTile(
                contentPadding: EdgeInsets.zero,
                dense: true,
                onTap: d.symbol != null
                    ? () => context.push('/marche/symbol/${d.symbol}')
                    : null,
                title: Text(
                  d.symbol ?? d.name ?? '—',
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
                subtitle: Text(
                  d.name ?? '',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
                trailing: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: <Widget>[
                    Text(
                      formatPercent(d.dividendYieldPct),
                      style: TextStyle(
                        color: colors.gain,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    if (d.dividendPerShare != null)
                      Text(
                        formatFcfa(d.dividendPerShare),
                        style: TextStyle(fontSize: 11, color: colors.muted),
                      ),
                  ],
                ),
              )
          else if (ov.dividendUpcoming.isEmpty)
            Padding(
              padding: const EdgeInsets.all(12),
              child: Text(
                'Aucun paiement de dividende annoncé actuellement.',
                style: TextStyle(color: colors.muted),
              ),
            )
          else
            for (final d in ov.dividendUpcoming.take(5))
              ListTile(
                contentPadding: EdgeInsets.zero,
                dense: true,
                onTap: d.symbol != null
                    ? () => context.push('/marche/symbol/${d.symbol}')
                    : null,
                title: Text(
                  d.symbol ?? d.name ?? '—',
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
                subtitle: Text(
                  <String>[
                    if (d.statusLabel != null) d.statusLabel!,
                    if (d.dividendPerShare != null)
                      formatFcfa(d.dividendPerShare),
                    if (d.exDate != null) 'Ex-div. ${d.exDate}',
                    if (d.paymentDate != null) 'Paiement ${d.paymentDate}',
                  ].join(' · '),
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
                trailing: Text(
                  formatPercent(d.dividendYieldPct),
                  style: TextStyle(color: colors.primary),
                ),
              ),
        ],
      ),
    );
  }
}

class _InvestorToolsCard extends StatelessWidget {
  const _InvestorToolsCard();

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
              'Outils de l’investisseur',
              style: Theme.of(
                context,
              ).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 12),
            Row(
              children: <Widget>[
                Expanded(
                  child: InkWell(
                    borderRadius: BorderRadius.circular(14),
                    onTap: () =>
                        context.push('/outils/simulateurs?tab=patrimoine'),
                    child: Container(
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: colors.primary.withValues(alpha: 0.08),
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(
                          color: colors.primary.withValues(alpha: 0.25),
                        ),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Icon(Icons.trending_up, color: colors.primary),
                          const SizedBox(height: 8),
                          const Text(
                            'Simulateur de patrimoine',
                            style: TextStyle(fontWeight: FontWeight.w700),
                          ),
                          Text(
                            'Intérêts composés & versements',
                            style: TextStyle(fontSize: 11, color: colors.muted),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: InkWell(
                    borderRadius: BorderRadius.circular(14),
                    onTap: () =>
                        context.push('/outils/simulateurs?tab=dividendes'),
                    child: Container(
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: colors.secondary.withValues(alpha: 0.10),
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(
                          color: colors.secondary.withValues(alpha: 0.3),
                        ),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Icon(
                            Icons.payments_outlined,
                            color: colors.secondary,
                          ),
                          const SizedBox(height: 8),
                          const Text(
                            'Revenu de dividendes',
                            style: TextStyle(fontWeight: FontWeight.w700),
                          ),
                          Text(
                            'Capital visé & IRVM',
                            style: TextStyle(fontSize: 11, color: colors.muted),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Row(
              children: <Widget>[
                Expanded(
                  child: _MiniToolTile(
                    icon: Icons.compare_arrows,
                    title: 'Comparer des actions',
                    subtitle: 'Face à face jusqu’à 3 titres',
                    onTap: () => context.push('/marche/comparer'),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: _MiniToolTile(
                    icon: Icons.grid_view_outlined,
                    title: 'Heatmap du marché',
                    subtitle: 'Capitalisations & variations',
                    onTap: () => context.push('/marche/heatmap'),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Row(
              children: <Widget>[
                Expanded(
                  child: _MiniToolTile(
                    icon: Icons.emoji_events_outlined,
                    title: 'Classement des SGI',
                    subtitle: 'Notes & dépôts minimum',
                    onTap: () => context.push('/sgi/classement'),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: _MiniToolTile(
                    icon: Icons.school_outlined,
                    title: 'Apprendre la BRVM',
                    subtitle: 'Guides de l’investisseur',
                    onTap: () => context.push('/apprendre'),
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

class _MiniToolTile extends StatelessWidget {
  const _MiniToolTile({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return InkWell(
      borderRadius: BorderRadius.circular(14),
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: colors.surfaceContainerHighest.withValues(alpha: 0.45),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(
            color: colors.outlineVariant.withValues(alpha: 0.6),
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Icon(icon, color: colors.primary, size: 22),
            const SizedBox(height: 8),
            Text(
              title,
              style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
            ),
            Text(subtitle, style: TextStyle(fontSize: 11, color: colors.muted)),
          ],
        ),
      ),
    );
  }
}
