import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/config.dart';
import '../../core/format.dart';
import '../../core/json_utils.dart';
import '../../core/providers.dart';
import '../../core/ui.dart';

class SgiRankItem {
  const SgiRankItem({
    required this.rank,
    required this.name,
    this.id,
    this.country = '',
    this.rating5,
    this.minDepositFcfa,
    this.minDepositDisplay,
    this.coverageCount = 1,
  });

  factory SgiRankItem.fromJson(Map<String, dynamic> json) => SgiRankItem(
    rank: asInt(json['rank']) ?? 0,
    name: asString(json['name']) ?? '',
    id: asInt(json['id']),
    country: asString(json['country']) ?? '',
    rating5: asDouble(json['rating_5']),
    minDepositFcfa: asDouble(json['min_deposit_fcfa']),
    minDepositDisplay: asString(json['min_deposit_display']),
    coverageCount: asInt(json['coverage_count']) ?? 1,
  );

  final int rank;
  final String name;
  final int? id;
  final String country;
  final double? rating5;
  final double? minDepositFcfa;
  final String? minDepositDisplay;
  final int coverageCount;
}

class SgiRankingData {
  const SgiRankingData({
    required this.items,
    required this.countries,
    required this.note,
    required this.sort,
  });

  factory SgiRankingData.fromJson(Map<String, dynamic> json) => SgiRankingData(
    items: asMapList(json['items']).map(SgiRankItem.fromJson).toList(),
    countries: asStringList(json['countries']),
    note: asString(json['note']) ?? '',
    sort: asString(json['sort']) ?? 'rating',
  );

  final List<SgiRankItem> items;
  final List<String> countries;
  final String note;
  final String sort;
}

class SgiRankingQuery {
  const SgiRankingQuery({this.sort = 'rating', this.country});

  final String sort;
  final String? country;

  @override
  bool operator ==(Object other) =>
      other is SgiRankingQuery &&
      other.sort == sort &&
      other.country == country;

  @override
  int get hashCode => Object.hash(sort, country);
}

final sgiRankingProvider = FutureProvider.autoDispose
    .family<SgiRankingData, SgiRankingQuery>((ref, q) async {
      final r = await ref
          .watch(apiClientProvider)
          .get(
            '${AppConfig.apiPrefix}/market/sgi-ranking',
            queryParameters: <String, dynamic>{
              'sort': q.sort,
              if (q.country != null) 'country': q.country,
            },
          );
      return SgiRankingData.fromJson(asMap(r.data));
    });

class SgiRankingScreen extends ConsumerStatefulWidget {
  const SgiRankingScreen({super.key});

  @override
  ConsumerState<SgiRankingScreen> createState() => _SgiRankingScreenState();
}

class _SgiRankingScreenState extends ConsumerState<SgiRankingScreen> {
  String _sort = 'rating';
  String? _country;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final query = SgiRankingQuery(sort: _sort, country: _country);
    final data = ref.watch(sgiRankingProvider(query));
    // Keep country chips stable across filter changes via base unfiltered list.
    final allCountries =
        ref
            .watch(sgiRankingProvider(const SgiRankingQuery()))
            .valueOrNull
            ?.countries ??
        data.valueOrNull?.countries ??
        const <String>[];
    return Scaffold(
      appBar: const KoraAppBar(title: Text('Classement des SGI')),
      body: Column(
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 6),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                SizedBox(
                  width: double.infinity,
                  child: SegmentedButton<String>(
                    showSelectedIcon: false,
                    segments: const <ButtonSegment<String>>[
                      ButtonSegment(
                        value: 'rating',
                        label: Text('Meilleures notes'),
                      ),
                      ButtonSegment(
                        value: 'min_deposit',
                        label: Text('Petit dépôt initial'),
                      ),
                    ],
                    selected: <String>{_sort},
                    onSelectionChanged: (s) => setState(() => _sort = s.first),
                  ),
                ),
                if (allCountries.isNotEmpty) ...<Widget>[
                  const SizedBox(height: 8),
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(
                      children: <Widget>[
                        FilterChip(
                          label: const Text('Tous les pays'),
                          selected: _country == null,
                          onSelected: (_) => setState(() => _country = null),
                        ),
                        const SizedBox(width: 6),
                        for (final c in allCountries) ...<Widget>[
                          FilterChip(
                            label: Text(c),
                            selected: _country == c,
                            onSelected: (_) => setState(
                              () => _country = _country == c ? null : c,
                            ),
                          ),
                          const SizedBox(width: 6),
                        ],
                      ],
                    ),
                  ),
                ],
              ],
            ),
          ),
          Expanded(
            child: data.when(
              skipLoadingOnReload: true,
              loading: () =>
                  const LoadingView(message: 'Classement des courtiers…'),
              error: (_, _) => ErrorView(
                message: 'Impossible de charger le classement des SGI.',
                onRetry: () => ref.invalidate(sgiRankingProvider(query)),
              ),
              data: (d) {
                if (d.items.isEmpty) {
                  return EmptyView(
                    message: 'Aucun courtier dans cette sélection.',
                    icon: Icons.business_outlined,
                    onRetry: () => setState(() {
                      _country = null;
                    }),
                  );
                }
                return RefreshIndicator(
                  onRefresh: () async =>
                      ref.invalidate(sgiRankingProvider(query)),
                  child: ListView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
                    children: <Widget>[
                      for (final b in d.items) ...<Widget>[
                        Card(
                          margin: EdgeInsets.zero,
                          child: ListTile(
                            contentPadding: const EdgeInsets.fromLTRB(
                              12,
                              10,
                              12,
                              10,
                            ),
                            leading: CircleAvatar(
                              radius: 20,
                              backgroundColor: b.rank == 1
                                  ? colors.primary.withValues(alpha: 0.2)
                                  : colors.surfaceContainerHighest,
                              child: Text(
                                '#${b.rank}',
                                style: TextStyle(
                                  fontWeight: FontWeight.w800,
                                  color: b.rank == 1
                                      ? colors.primary
                                      : colors.onSurface,
                                  fontSize: 12,
                                ),
                              ),
                            ),
                            title: Text(
                              b.name,
                              style: theme.textTheme.titleSmall?.copyWith(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            subtitle: Padding(
                              padding: const EdgeInsets.only(top: 5),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: <Widget>[
                                  Wrap(
                                    spacing: 8,
                                    runSpacing: 4,
                                    children: <Widget>[
                                      if (b.rating5 != null)
                                        Row(
                                          mainAxisSize: MainAxisSize.min,
                                          children: <Widget>[
                                            const Icon(
                                              Icons.star,
                                              size: 15,
                                              color: Color(0xFFF59E0B),
                                            ),
                                            const SizedBox(width: 3),
                                            Text(
                                              '${b.rating5!.toStringAsFixed(2).replaceAll('.', ',')}/5',
                                              style: const TextStyle(
                                                fontWeight: FontWeight.w700,
                                                fontSize: 12,
                                              ),
                                            ),
                                          ],
                                        ),
                                      if (b.country.isNotEmpty)
                                        Text(
                                          b.country,
                                          style: theme.textTheme.bodySmall
                                              ?.copyWith(color: colors.muted),
                                        ),
                                    ],
                                  ),
                                  const SizedBox(height: 3),
                                  Text(
                                    b.minDepositFcfa != null
                                        ? 'Dépôt initial : ${formatAmount(b.minDepositFcfa)} FCFA'
                                        : 'Dépôt initial : non précisé',
                                    style: theme.textTheme.bodySmall,
                                  ),
                                ],
                              ),
                            ),
                            trailing: const Icon(Icons.chevron_right),
                            onTap: b.id != null
                                ? () => context.push('/sgi/courtier/${b.id}')
                                : null,
                          ),
                        ),
                        const SizedBox(height: 8),
                      ],
                      const SizedBox(height: 8),
                      Card(
                        margin: EdgeInsets.zero,
                        color: colors.surfaceContainerHighest.withValues(
                          alpha: 0.4,
                        ),
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Text(
                            d.note,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: colors.muted,
                              height: 1.45,
                            ),
                          ),
                        ),
                      ),
                    ],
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
