import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/info_sheet.dart';
import '../../core/ui.dart';
import '../../core/widgets/treemap.dart';
import 'market_models.dart';
import 'market_providers.dart';

/// Regroupement pur du palmarès par secteur pour le treemap (testable hors widget).
List<SectorHeatmapGroup> groupStocksBySector(List<PalmaresStock> stocks) {
  final map = <String, List<PalmaresStock>>{};
  for (final s in stocks) {
    if (s.symbol.isEmpty) continue;
    final sec = (s.sector ?? '').trim().isEmpty
        ? 'Autres'
        : (s.sector ?? '').trim();
    map.putIfAbsent(sec, () => <PalmaresStock>[]).add(s);
  }
  final groups = <SectorHeatmapGroup>[
    for (final e in map.entries)
      SectorHeatmapGroup(
        sector: e.key,
        stocks: e.value,
        totalCap: e.value.fold<double>(
          0.0,
          (acc, s) => acc + (s.capitalisation ?? 0.0),
        ),
      ),
  ];
  groups.sort((a, b) {
    if (a.totalCap > 0 && b.totalCap > 0) {
      return b.totalCap.compareTo(a.totalCap);
    }
    return b.stocks.length.compareTo(a.stocks.length);
  });
  return groups;
}

class SectorHeatmapGroup {
  const SectorHeatmapGroup({
    required this.sector,
    required this.stocks,
    required this.totalCap,
  });

  final String sector;
  final List<PalmaresStock> stocks;
  final double totalCap;
}

class MarketHeatmapScreen extends ConsumerWidget {
  const MarketHeatmapScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final palm = ref.watch(palmaresProvider);
    return Scaffold(
      appBar: KoraAppBar(
        title: const Text('Heatmap du marché'),
        actions: <Widget>[
          IconButton(
            tooltip: 'Comprendre la heatmap',
            icon: const Icon(Icons.help_outline),
            onPressed: () => showInfoSheet(
              context,
              title: 'Lire la heatmap du marché',
              body:
                  'Chaque rectangle représente une action BRVM. Sa taille est proportionnelle à sa capitalisation boursière (ou de poids égal quand la capitalisation manque). Sa couleur reflète la variation du jour : vert pour une hausse, rouge pour une baisse, gris pour une stagnation ou absence de variation. Touchez un titre pour ouvrir sa fiche.',
            ),
          ),
          IconButton(
            tooltip: 'Actualiser',
            icon: const Icon(Icons.refresh),
            onPressed: () => ref.invalidate(palmaresProvider),
          ),
        ],
      ),
      body: palm.when(
        skipLoadingOnReload: true,
        loading: () => const LoadingView(message: 'Préparation de la heatmap…'),
        error: (_, _) => ErrorView(
          message: 'Impossible de charger le palmarès pour la heatmap.',
          onRetry: () => ref.invalidate(palmaresProvider),
        ),
        data: (stocks) {
          final groups = groupStocksBySector(stocks);
          if (groups.isEmpty) {
            return const EmptyView(
              message: 'Aucune cotation disponible pour la heatmap.',
              icon: Icons.grid_view,
            );
          }
          return RefreshIndicator(
            onRefresh: () async => ref.invalidate(palmaresProvider),
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
              children: <Widget>[
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 4),
                  child: Row(
                    children: <Widget>[
                      Text(
                        'Baisse',
                        style: TextStyle(fontSize: 11, color: colors.muted),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Container(
                          height: 10,
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(99),
                            gradient: const LinearGradient(
                              colors: <Color>[
                                Color(0xFFDC2626),
                                Color(0xFFE7E5E4),
                                Color(0xFF15803D),
                              ],
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Text(
                        'Hausse',
                        style: TextStyle(fontSize: 11, color: colors.muted),
                      ),
                      const SizedBox(width: 12),
                      Text(
                        'Taille = capitalisation',
                        style: TextStyle(fontSize: 10.5, color: colors.muted),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 12),
                for (final g in groups) ...<Widget>[
                  Card(
                    margin: EdgeInsets.zero,
                    child: Padding(
                      padding: const EdgeInsets.all(14),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Row(
                            children: <Widget>[
                              Expanded(
                                child: Text(
                                  g.sector,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: theme.textTheme.titleSmall?.copyWith(
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                              Text(
                                '${g.stocks.length} titre${g.stocks.length > 1 ? 's' : ''}',
                                style: TextStyle(
                                  fontSize: 11,
                                  color: colors.muted,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 10),
                          HeatmapTreemap(
                            height: g.stocks.length > 10 ? 300 : 210,
                            tiles: <HeatmapTileData>[
                              for (final s in g.stocks)
                                HeatmapTileData(
                                  id: s.symbol,
                                  label: s.symbol,
                                  subLabel: s.variationPct == null
                                      ? ''
                                      : formatPercent(s.variationPct),
                                  weight:
                                      (s.capitalisation != null &&
                                          s.capitalisation! > 0)
                                      ? s.capitalisation!
                                      : 1.0,
                                  color: heatmapDivergingColor(
                                    colors,
                                    s.variationPct,
                                    scale: 5.0,
                                  ),
                                  onTap: () => context.push(
                                    '/marche/symbol/${s.symbol}',
                                  ),
                                ),
                            ],
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),
                ],
              ],
            ),
          );
        },
      ),
    );
  }
}
