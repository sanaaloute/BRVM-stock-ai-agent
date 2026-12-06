import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/ui.dart';
import 'market_models.dart';
import 'market_providers.dart';

/// Obligations (marché obligataire BRVM) : onglet du marché.
class BondsTab extends ConsumerStatefulWidget {
  const BondsTab({super.key});

  @override
  ConsumerState<BondsTab> createState() => _BondsTabState();
}

class _BondsTabState extends ConsumerState<BondsTab> {
  final _searchController = TextEditingController();
  String _query = '';

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final bonds = ref.watch(bondsProvider);
    return bonds.when(
      loading: () => const LoadingView(),
      error: (error, _) => ErrorView(
        message: 'Impossible de charger les obligations.\n$error',
        onRetry: () => ref.invalidate(bondsProvider),
      ),
      data: (all) {
        final query = normalizeForSearch(_query.trim());
        final visible = all.where((bond) {
          if (query.isEmpty) return true;
          return normalizeForSearch(bond.symbol).contains(query) ||
              (bond.name != null &&
                  normalizeForSearch(bond.name!).contains(query)) ||
              (bond.issuer != null &&
                  normalizeForSearch(bond.issuer!).contains(query));
        }).toList();
        return Column(
          children: <Widget>[
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
              child: TextField(
                controller: _searchController,
                onChanged: (value) => setState(() => _query = value),
                textInputAction: TextInputAction.search,
                decoration: InputDecoration(
                  hintText: 'Rechercher une obligation…',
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
            Expanded(
              child: visible.isEmpty
                  ? EmptyView(
                      message: all.isEmpty
                          ? 'Aucune obligation disponible pour le moment.'
                          : 'Aucune obligation ne correspond à votre recherche.',
                      icon: Icons.account_balance_outlined,
                      onRetry: all.isEmpty
                          ? () => ref.invalidate(bondsProvider)
                          : null,
                    )
                  : RefreshIndicator(
                      onRefresh: () async => ref.invalidate(bondsProvider),
                      child: ListView.separated(
                        physics: const AlwaysScrollableScrollPhysics(),
                        padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
                        itemCount: visible.length,
                        separatorBuilder: (_, _) => const SizedBox(height: 10),
                        itemBuilder: (_, index) =>
                            _BondTile(bond: visible[index]),
                      ),
                    ),
            ),
          ],
        );
      },
    );
  }
}

class _BondTile extends StatelessWidget {
  const _BondTile({required this.bond});

  final BondEntry bond;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final details = <String>[
      if (bond.category != null) bond.category!,
      if (bond.couponRate != null)
        'Coupon ${formatAmount(bond.couponRate!)} %',
      if (bond.maturity != null) 'Échéance ${bond.maturity}',
    ].join(' · ');
    return Card(
      margin: EdgeInsets.zero,
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: () => context.push('/marche/obligation/${bond.symbol}'),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Row(
            children: <Widget>[
              // Tuile icône teintée tertiaire : pas de logo société pour une
              // obligation (émetteur public/privé, pas de ticker action).
              Container(
                width: 42,
                height: 42,
                decoration: BoxDecoration(
                  color: colors.tertiary.withValues(alpha: 0.14),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Icon(Icons.account_balance_outlined,
                    size: 20, color: colors.tertiary),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      bond.symbol,
                      style: theme.textTheme.titleSmall
                          ?.copyWith(fontWeight: FontWeight.w700),
                    ),
                    if (bond.name != null)
                      Text(
                        bond.name!,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.bodySmall
                            ?.copyWith(color: colors.muted),
                      ),
                    if (details.isNotEmpty)
                      Text(
                        details,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.bodySmall
                            ?.copyWith(color: colors.muted),
                      ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: <Widget>[
                  PriceText(bond.coursActuel, style: theme.textTheme.titleSmall),
                  // Pas de variation quotidienne pour une obligation : on
                  // affiche la plage d'années de l'émission à la place.
                  if (bond.yearRange != null) ...<Widget>[
                    const SizedBox(height: 4),
                    YearRangeChip(bond.yearRange!),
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

/// Actualités : onglet du marché.
class NewsTab extends ConsumerWidget {const NewsTab({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final news = ref.watch(newsProvider);
    return news.when(
      loading: () => const LoadingView(),
      error: (error, _) => ErrorView(
        message: 'Impossible de charger les actualités.\n$error',
        onRetry: () => ref.invalidate(newsProvider),
      ),
      data: (feed) {
        // Section en erreur sans aucun item : erreur + réessai.
        if (feed.items.isEmpty && feed.error != null) {
          return ErrorView(
            message: feed.error!,
            onRetry: () => ref.invalidate(newsProvider),
          );
        }
        if (feed.items.isEmpty) {
          return const EmptyView(
            message: 'Aucune actualité pour le moment.',
            icon: Icons.newspaper_outlined,
          );
        }
        return RefreshIndicator(
          onRefresh: () async => ref.invalidate(newsProvider),
          child: ListView.separated(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
            itemCount: feed.items.length + (feed.warning != null ? 1 : 0),
            separatorBuilder: (_, _) => const SizedBox(height: 10),
            itemBuilder: (context, index) {
              if (feed.warning != null && index == 0) {
                return _NewsWarningBanner(warning: feed.warning!);
              }
              final item = feed.items[index - (feed.warning != null ? 1 : 0)];
              return _NewsCard(item: item);
            },
          ),
        );
      },
    );
  }
}

/// Carte d'actualité : icône teintée, titre, date et résumé — lecture
/// in-app (le site source bloque souvent les navigateurs mobiles).
class _NewsCard extends StatelessWidget {
  const _NewsCard({required this.item});

  final NewsItem item;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Card(
      margin: EdgeInsets.zero,
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: item.url != null
            ? () => context.push(Uri(
                  path: '/marche/actualite',
                  queryParameters: <String, String>{'url': item.url!},
                ).toString())
            : null,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Container(
                width: 40,
                height: 40,
                decoration: BoxDecoration(
                  color: colors.primary.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Icon(Icons.article_outlined,
                    size: 20, color: colors.primary),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      item.title ?? 'Actualité',
                      style: theme.textTheme.titleSmall
                          ?.copyWith(fontWeight: FontWeight.w600),
                    ),
                    if (item.date != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 3),
                        child: Text(
                          item.date!,
                          style: theme.textTheme.labelSmall
                              ?.copyWith(color: colors.muted),
                        ),
                      ),
                    if (item.summary != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 4),
                        child: Text(
                          item.summary!,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: theme.textTheme.bodySmall
                              ?.copyWith(color: colors.muted),
                        ),
                      ),
                  ],
                ),
              ),
              if (item.url != null)
                Padding(
                  padding: const EdgeInsets.only(top: 8, left: 6),
                  child: Icon(Icons.chevron_right,
                      size: 20, color: colors.muted),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Bannière d'avertissement (source de repli) en tête de liste.
class _NewsWarningBanner extends StatelessWidget {
  const _NewsWarningBanner({required this.warning});

  final String warning;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Container(
      margin: EdgeInsets.zero,
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: colors.surfaceContainerHighest.withValues(alpha: 0.5),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: colors.outlineVariant.withValues(alpha: 0.6)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.only(top: 1),
            child: Icon(Icons.info_outline, size: 16, color: colors.muted),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              warning,
              style: theme.textTheme.bodySmall?.copyWith(color: colors.muted),
            ),
          ),
        ],
      ),
    );
  }
}
