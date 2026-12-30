import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/ui.dart';
import '../../core/widgets/company_logo.dart';
import '../alerts/alerts_screen.dart';
import '../notifications/notifications_screen.dart';
import '../predictions/predictions_tab.dart';
import '../watchlist/watchlist_providers.dart';
import 'market_models.dart';
import 'market_providers.dart';
import 'market_tabs.dart';
import 'overview_tab.dart';

/// Onglet « Marché » : Aperçu (tableau de bord valorisation & momentum), actions
/// (palmarès), obligations, prévisions IA, alertes/suivi et actualités.
class MarketScreen extends StatelessWidget {
  const MarketScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 6,
      child: Scaffold(
        appBar: KoraAppBar(
          title: const Text('Le Marché'),
          actions: <Widget>[
            const NotificationBellButton(),
            IconButton(
              tooltip: 'Simulateurs d’investissement',
              icon: const Icon(Icons.calculate_outlined),
              onPressed: () => context.push('/outils/simulateurs'),
            ),
          ],
          bottom: const TabBar(
            isScrollable: true,
            // Material 3 décale les TabBar scrollables de 52 dp au départ
            // (TabAlignment.startOffset) : forcer l'alignement à gauche.
            tabAlignment: TabAlignment.start,
            padding: EdgeInsets.zero,
            tabs: <Widget>[
              Tab(text: 'Aperçu', icon: Icon(Icons.space_dashboard_outlined)),
              Tab(text: 'Actions', icon: Icon(Icons.leaderboard_outlined)),
              Tab(
                text: 'Obligations',
                icon: Icon(Icons.account_balance_outlined),
              ),
              Tab(text: 'Prévisions', icon: Icon(Icons.auto_graph_outlined)),
              Tab(text: 'Alertes', icon: Icon(Icons.notifications_outlined)),
              Tab(text: 'Actualités', icon: Icon(Icons.newspaper_outlined)),
            ],
          ),
        ),
        body: const TabBarView(
          children: <Widget>[
            MarketOverviewTab(),
            PalmaresTab(),
            BondsTab(),
            PredictionsTab(),
            AlertsScreen(),
            NewsTab(),
          ],
        ),
      ),
    );
  }
}

enum _VariationFilter { all, up, down }

enum _PalmaresSort { alpha, variation, price }

/// Palmarès : recherche, filtre de variation et tri appliqués côté client.
class PalmaresTab extends ConsumerStatefulWidget {
  const PalmaresTab({super.key});

  @override
  ConsumerState<PalmaresTab> createState() => _PalmaresTabState();
}

class _PalmaresTabState extends ConsumerState<PalmaresTab> {
  final _searchController = TextEditingController();
  String _query = '';
  _VariationFilter _filter = _VariationFilter.all;
  _PalmaresSort _sort = _PalmaresSort.alpha;

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  List<PalmaresStock> _apply(List<PalmaresStock> stocks) {
    final query = normalizeForSearch(_query.trim());
    final filtered = stocks.where((stock) {
      switch (_filter) {
        case _VariationFilter.up:
          if ((stock.variationPct ?? 0) <= 0) return false;
        case _VariationFilter.down:
          if ((stock.variationPct ?? 0) >= 0) return false;
        case _VariationFilter.all:
          break;
      }
      if (query.isEmpty) return true;
      return normalizeForSearch(stock.symbol).contains(query) ||
          (stock.name != null &&
              normalizeForSearch(stock.name!).contains(query));
    }).toList();
    switch (_sort) {
      case _PalmaresSort.alpha:
        filtered.sort((a, b) => a.symbol.compareTo(b.symbol));
      case _PalmaresSort.variation:
        filtered.sort(
          (a, b) => (b.variationPct ?? -double.infinity).compareTo(
            a.variationPct ?? -double.infinity,
          ),
        );
      case _PalmaresSort.price:
        filtered.sort(
          (a, b) => (b.coursActuel ?? -double.infinity).compareTo(
            a.coursActuel ?? -double.infinity,
          ),
        );
    }
    return filtered;
  }

  @override
  Widget build(BuildContext context) {
    final palmares = ref.watch(palmaresProvider);
    return palmares.when(
      skipLoadingOnReload: true,
      loading: () => const LoadingView(),
      error: (error, _) => ErrorView(
        message: 'Impossible de charger le palmarès.\n$error',
        onRetry: () => ref.invalidate(palmaresProvider),
      ),
      data: (stocks) {
        final visible = _apply(stocks);
        return Column(
          children: <Widget>[
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
              child: TextField(
                controller: _searchController,
                onChanged: (value) => setState(() => _query = value),
                textInputAction: TextInputAction.search,
                decoration: InputDecoration(
                  hintText: 'Rechercher un titre ou une société…',
                  prefixIcon: const Icon(Icons.search),
                  isDense: true,
                  suffixIcon: _query.isEmpty
                      ? null
                      : IconButton(
                          icon: const Icon(Icons.clear),
                          tooltip: 'Effacer',
                          onPressed: () {
                            _searchController.clear();
                            setState(() => _query = '');
                          },
                        ),
                ),
              ),
            ),
            SizedBox(
              height: 48,
              child: ListView(
                scrollDirection: Axis.horizontal,
                padding: const EdgeInsets.symmetric(horizontal: 16),
                children: <Widget>[
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: FilterChip(
                      label: const Text('Toutes'),
                      showCheckmark: false,
                      selected: _filter == _VariationFilter.all,
                      onSelected: (_) =>
                          setState(() => _filter = _VariationFilter.all),
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: FilterChip(
                      avatar: Icon(
                        Icons.arrow_upward,
                        size: 14,
                        color: _filter == _VariationFilter.up
                            ? Theme.of(context).colorScheme.gain
                            : null,
                      ),
                      label: const Text('En hausse'),
                      showCheckmark: false,
                      selected: _filter == _VariationFilter.up,
                      onSelected: (_) =>
                          setState(() => _filter = _VariationFilter.up),
                    ),
                  ),
                  FilterChip(
                    avatar: Icon(
                      Icons.arrow_downward,
                      size: 14,
                      color: _filter == _VariationFilter.down
                          ? Theme.of(context).colorScheme.loss
                          : null,
                    ),
                    label: const Text('En baisse'),
                    showCheckmark: false,
                    selected: _filter == _VariationFilter.down,
                    onSelected: (_) =>
                        setState(() => _filter = _VariationFilter.down),
                  ),
                  const Padding(
                    padding: EdgeInsets.symmetric(vertical: 10),
                    child: VerticalDivider(width: 24),
                  ),
                  for (final sort in _PalmaresSort.values)
                    Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: ChoiceChip(
                        avatar: Icon(switch (sort) {
                          _PalmaresSort.alpha => Icons.sort_by_alpha,
                          _PalmaresSort.variation => Icons.percent,
                          _PalmaresSort.price => Icons.payments_outlined,
                        }, size: 14),
                        label: Text(switch (sort) {
                          _PalmaresSort.alpha => 'A→Z',
                          _PalmaresSort.variation => 'Variation %',
                          _PalmaresSort.price => 'Cours',
                        }),
                        showCheckmark: false,
                        selected: _sort == sort,
                        onSelected: (_) => setState(() => _sort = sort),
                      ),
                    ),
                ],
              ),
            ),
            Expanded(
              child: visible.isEmpty
                  ? EmptyView(
                      message: stocks.isEmpty
                          ? 'Aucune cotation disponible pour le moment.'
                          : 'Aucun titre ne correspond à votre recherche.',
                      icon: Icons.leaderboard_outlined,
                      onRetry: stocks.isEmpty
                          ? () => ref.invalidate(palmaresProvider)
                          : null,
                    )
                  : RefreshIndicator(
                      onRefresh: () async => ref.invalidate(palmaresProvider),
                      child: ListView.separated(
                        physics: const AlwaysScrollableScrollPhysics(),
                        padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
                        itemCount: visible.length,
                        separatorBuilder: (_, _) => const SizedBox(height: 10),
                        itemBuilder: (_, index) =>
                            PalmaresTile(stock: visible[index]),
                      ),
                    ),
            ),
          ],
        );
      },
    );
  }
}

/// Tuile du palmarès : logo société, symbole + nom, cours, pastille de
/// variation et étoile (ajout/retrait rapide de la liste de suivi).
class PalmaresTile extends ConsumerWidget {
  const PalmaresTile({super.key, required this.stock});

  final PalmaresStock stock;

  Future<void> _toggleWatchlist(
    BuildContext context,
    WidgetRef ref,
    bool watched,
  ) async {
    final notifier = ref.read(watchlistProvider.notifier);
    if (watched) {
      await notifier.remove(stock.symbol);
    } else {
      final message = await notifier.add(stock.symbol);
      if (message != null && context.mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(message)));
      }
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final watched =
        ref
            .watch(watchlistProvider)
            .valueOrNull
            ?.any((e) => e.symbol == stock.symbol) ??
        false;
    return Card(
      margin: EdgeInsets.zero,
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: () => context.push('/marche/symbol/${stock.symbol}'),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 12, 0, 12),
          child: Row(
            children: <Widget>[
              CompanyLogo(
                symbol: stock.symbol,
                size: 44,
                shape: BoxShape.rectangle,
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      stock.symbol,
                      style: theme.textTheme.titleSmall?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    // Le nom est renvoyé par le backend ; sinon pas de
                    // sous-titre (aucune table symbole → nom côté client).
                    if (stock.name != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 2),
                        child: Text(
                          stock.name!,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: colors.muted,
                          ),
                        ),
                      ),
                  ],
                ),
              ),
              // Mini-graphe (~1 mois de clôtures, fourni par le backend) ;
              // « indispo. » quand le titre n'a pas d'historique récent
              // (titre suspendu ou source sans données), pour garder
              // l'alignement des colonnes.
              const SizedBox(width: 8),
              stock.history.length >= 2
                  ? _Sparkline(
                      points: stock.history,
                      variation: stock.variationPct,
                    )
                  : const _SparklineUnavailable(),
              const SizedBox(width: 8),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: <Widget>[
                  PriceText(
                    stock.coursActuel,
                    style: theme.textTheme.titleSmall,
                  ),
                  const SizedBox(height: 4),
                  VariationChip(stock.variationPct),
                ],
              ),
              IconButton(
                tooltip: watched
                    ? 'Retirer de la liste de suivi'
                    : 'Suivre ce titre',
                visualDensity: VisualDensity.compact,
                icon: Icon(
                  watched ? Icons.star : Icons.star_outline,
                  size: 20,
                  color: watched ? colors.secondary : colors.muted,
                ),
                onPressed: () => _toggleWatchlist(context, ref, watched),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Remplace la courbe quand le backend n'a aucune clôture récente pour le
/// titre (suspension de cotation ou trou dans la source de données) : libellé
/// discret à la place du graphe, en gardant le même emplacement.
class _SparklineUnavailable extends StatelessWidget {
  const _SparklineUnavailable();

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return SizedBox(
      width: 60,
      height: 34,
      child: Center(
        child: Text(
          'indispo.',
          style: Theme.of(
            context,
          ).textTheme.labelSmall?.copyWith(color: colors.muted, fontSize: 10),
        ),
      ),
    );
  }
}

/// Mini-courbe de tendance (« sparkline ») dessinée sur les clôtures
/// récentes, sans axes ni interaction — purement indicative. La couleur suit
/// la variation du jour (même référence que la pastille [VariationChip]) :
/// verte si le titre gagne, rouge s'il perd, neutre à variation nulle ou
/// inconnue — courbe et pastille racontent toujours la même chose.
class _Sparkline extends StatelessWidget {
  const _Sparkline({required this.points, this.variation});

  final List<double> points;

  /// Variation du jour en % (identique à la pastille) : pilote la couleur.
  final double? variation;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final v = variation;
    final color = v == null || v == 0
        ? colors.neutral
        : (v > 0 ? colors.gain : colors.loss);
    return SizedBox(
      width: 60,
      height: 34,
      child: LineChart(
        LineChartData(
          gridData: const FlGridData(show: false),
          titlesData: const FlTitlesData(show: false),
          borderData: FlBorderData(show: false),
          lineTouchData: const LineTouchData(enabled: false),
          lineBarsData: <LineChartBarData>[
            LineChartBarData(
              spots: <FlSpot>[
                for (var i = 0; i < points.length; i++)
                  FlSpot(i.toDouble(), points[i]),
              ],
              isCurved: true,
              barWidth: 1.6,
              color: color,
              dotData: const FlDotData(show: false),
              belowBarData: BarAreaData(
                show: true,
                color: color.withValues(alpha: 0.15),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
