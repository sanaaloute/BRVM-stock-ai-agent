import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/info_sheet.dart';
import '../../core/ui.dart';
import '../../core/widgets/company_logo.dart';
import '../../core/widgets/valuation_gauge_bar.dart';
import 'investor_models.dart';
import 'investor_providers.dart';

/// Classement complet des justes valeurs & valorisations BRVM (« Voir plus »
/// des cartes Sous/Surévaluées — ouvert à tous, sans paywall sur les titres).
class ValuationScreenerScreen extends ConsumerStatefulWidget {
  const ValuationScreenerScreen({
    super.key,
    this.initialFilter = 'all',
    this.initialSort = 'upside',
  });

  final String initialFilter;
  final String initialSort;

  @override
  ConsumerState<ValuationScreenerScreen> createState() =>
      _ValuationScreenerScreenState();
}

class _ValuationScreenerScreenState
    extends ConsumerState<ValuationScreenerScreen> {
  late String _filter;
  late String _sort;
  final _searchController = TextEditingController();
  String _query = '';

  @override
  void initState() {
    super.initState();
    const validFilters = <String>{'all', 'undervalued', 'overvalued', 'high_yield'};
    const validSorts = <String>{'upside', 'per', 'pbr', 'yield', 'roe', 'health'};
    _filter =
        validFilters.contains(widget.initialFilter) ? widget.initialFilter : 'all';
    _sort = validSorts.contains(widget.initialSort) ? widget.initialSort : 'upside';

  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final async = ref.watch(valuationScreenerProvider((_sort, _filter)));

    return Scaffold(
      appBar: KoraAppBar(
        title: const Text('Justes valeurs & valorisation'),
        actions: <Widget>[
          IconButton(
            tooltip: 'Méthodologie',
            icon: const Icon(Icons.help_outline),
            onPressed: () => showInfoSheet(
              context,
              title: 'Comment lire ce classement ?',
              body:
                  'La juste valeur combine trois méthodes fondamentales : dividendes actualisés '
                  '(DDM + capitalisation au rendement), multiple de bénéfices (PER justifié) et '
                  'PBR justifié par le ROE. Chaque méthode est pondérée selon les données disponibles.\n\n'
                  '• Potentiel : (juste valeur − cours) / cours.\n'
                  '• PER / PBR : triés du plus bas au plus haut (valeurs aberrantes écartées en tête).\n'
                  '• Rendement : dividende par action / cours.\n'
                  '• Confiance (élevée/moyenne/limitée) reflète la convergence des méthodes.\n\n'
                  'Ces estimations sont indicatives et ne garantissent aucune performance.',
            ),
          ),
        ],
      ),
      body: Column(
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 0),
            child: TextField(
              controller: _searchController,
              onChanged: (v) => setState(() => _query = v.trim()),
              decoration: InputDecoration(
                isDense: true,
                hintText: 'Rechercher un symbole ou une société…',
                prefixIcon: const Icon(Icons.search),
                suffixIcon: _query.isEmpty
                    ? null
                    : IconButton(
                        icon: const Icon(Icons.clear, size: 18),
                        onPressed: () {
                          _searchController.clear();
                          setState(() => _query = '');
                        },
                      ),
              ),
            ),
          ),
          SizedBox(
            height: 50,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              children: <Widget>[
                for (final f in const <(String, String)>[
                  ('all', 'Toutes'),
                  ('undervalued', 'Sous-évaluées'),
                  ('overvalued', 'Surévaluées'),
                  ('high_yield', 'Haut rendement'),
                ])
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: ChoiceChip(
                      label: Text(f.$2),
                      showCheckmark: false,
                      selected: _filter == f.$1,
                      onSelected: (_) => setState(() => _filter = f.$1),
                    ),
                  ),
              ],
            ),
          ),
          SizedBox(
            height: 42,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: 16),
              children: <Widget>[
                for (final s in const <(String, String)>[
                  ('upside', 'Potentiel ↓'),
                  ('per', 'PER croissant'),
                  ('pbr', 'PBR croissant'),
                  ('yield', 'Rendement'),
                  ('roe', 'ROE'),
                  ('health', 'Santé fondam.'),
                ])
                  Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: FilterChip(
                      label: Text(s.$2,
                          style: TextStyle(
                              fontSize: 11.5,
                              color: _sort == s.$1 ? colors.primary : null)),
                      showCheckmark: false,
                      selected: _sort == s.$1,
                      onSelected: (_) => setState(() => _sort = s.$1),
                    ),
                  ),
              ],
            ),
          ),
          Expanded(
            child: async.when(
              skipLoadingOnReload: true,
              loading: () => const LoadingView(message: 'Calcul des justes valeurs…'),
              error: (e, _) => ErrorView(
                message: 'Impossible de charger le classement.\n$e',
                onRetry: () =>
                    ref.invalidate(valuationScreenerProvider((_sort, _filter))),
              ),
              data: (items) {
                final q = normalizeForSearch(_query.toUpperCase());
                final visible = q.isEmpty
                    ? items
                    : items
                        .where((it) =>
                            normalizeForSearch(it.symbol).contains(q) ||
                            normalizeForSearch(it.name ?? '').contains(q))
                        .toList();
                if (visible.isEmpty) {
                  return const EmptyView(
                    message: 'Aucune action ne correspond à ces critères.',
                    icon: Icons.insights_outlined,
                  );
                }
                return RefreshIndicator(
                  onRefresh: () => ref
                      .refresh(valuationScreenerProvider((_sort, _filter)).future)
                      .then<void>((_) {}, onError: (_, _) {}),
                  child: ListView.separated(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
                    itemCount: visible.length + 1,
                    separatorBuilder: (_, _) => const SizedBox(height: 8),
                    itemBuilder: (_, i) {
                      if (i == visible.length) {
                        return Padding(
                          padding: const EdgeInsets.all(8),
                          child: Text(
                            '${visible.length} titre(s) · Estimations indicatives fondamentales — ne constituent pas un conseil en investissement.',
                            textAlign: TextAlign.center,
                            style: Theme.of(context)
                                .textTheme
                                .bodySmall
                                ?.copyWith(color: colors.muted, fontSize: 11),
                          ),
                        );
                      }
                      return _ScreenerTile(
                        brief: visible[i],
                        sort: _sort,
                      );
                    },
                  ),
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

class _ScreenerTile extends StatelessWidget {
  const _ScreenerTile({required this.brief, required this.sort});

  final ValuationBrief brief;
  final String sort;

  String get _headlineValue {
    switch (sort) {
      case 'per':
        return brief.per != null ? '${formatAmount(brief.per)}x' : '—';
      case 'pbr':
        return brief.pbr != null ? '${formatAmount(brief.pbr)}x' : '—';
      case 'yield':
        return formatPercent(brief.dividendYieldPct);
      case 'roe':
        return formatPercent(brief.roePct);
      default:
        return formatPercent(brief.upsidePct);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final up = brief.upsidePct;
    final upColor = up == null || up == 0
        ? colors.muted
        : (up > 0 ? colors.gain : colors.loss);

    return Card(
      margin: EdgeInsets.zero,
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: () => context.push('/marche/symbol/${brief.symbol}'),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Row(
            children: <Widget>[
              CompanyLogo(symbol: brief.symbol, size: 40),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        Text(brief.symbol,
                            style: theme.textTheme.titleSmall
                                ?.copyWith(fontWeight: FontWeight.w700)),
                        const SizedBox(width: 8),
                        Flexible(
                          child: Text(
                            brief.label ?? '',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: theme.textTheme.labelSmall
                                ?.copyWith(color: upColor),
                          ),
                        ),
                      ],
                    ),
                    if (brief.name != null)
                      Text(brief.name!,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: theme.textTheme.bodySmall
                              ?.copyWith(color: colors.muted)),
                    const SizedBox(height: 4),
                    Text(
                      'Cours ${formatFcfa(brief.price)} · Juste val. ${formatFcfa(brief.fairValue)}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.labelSmall
                          ?.copyWith(color: colors.muted),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: <Widget>[
                  Text(
                    _headlineValue,
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w800,
                      color: sort == 'upside' ? upColor : colors.primary,
                    ),
                  ),
                  const SizedBox(height: 4),
                  ValuationGaugeBar(
                      position: brief.gaugePosition, width: 74, height: 6),
                  if (sort != 'upside' && brief.upsidePct != null) ...<Widget>[
                    const SizedBox(height: 2),
                    Text(formatPercent(brief.upsidePct),
                        style: theme.textTheme.labelSmall
                            ?.copyWith(color: upColor, fontSize: 10)),
                  ],
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
