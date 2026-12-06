import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/ui.dart';
import '../../core/widgets/company_logo.dart';
import '../market/market_models.dart';
import '../market/market_providers.dart';

/// Onglet « SGI » : les Sociétés de Gestion et d'Intermédiation agréées
/// BRVM ont désormais leur propre écran (retiré de l'onglet Marché) —
/// socle des futures analyses détaillées par courtier.
class SgiScreen extends ConsumerStatefulWidget {
  const SgiScreen({super.key});

  @override
  ConsumerState<SgiScreen> createState() => _SgiScreenState();
}

class _SgiScreenState extends ConsumerState<SgiScreen> {
  final _searchController = TextEditingController();
  String _query = '';
  String? _country;

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  List<BrokerEntry> _apply(List<BrokerEntry> brokers) {
    final query = normalizeForSearch(_query.trim());
    return brokers.where((broker) {
      if (_country != null && broker.country != _country) return false;
      if (query.isEmpty) return true;
      return broker.name != null &&
          normalizeForSearch(broker.name!).contains(query);
    }).toList();
  }

  @override
  Widget build(BuildContext context) {
    final brokers = ref.watch(brokersProvider);
    return Scaffold(
      appBar: const KoraAppBar(title: Text('SGI')),
      body: brokers.when(
        loading: () => const LoadingView(),
        error: (error, _) => ErrorView(
          message: 'Impossible de charger les SGI.\n$error',
          onRetry: () => ref.invalidate(brokersProvider),
        ),
        data: (all) {
          final countries = all
              .map((b) => b.country)
              .whereType<String>()
              .toSet()
              .toList()
            ..sort();
          // Pays sélectionné disparu de la liste (rechargement) : réinitialise.
          if (_country != null && !countries.contains(_country)) {
            _country = null;
          }
          final visible = _apply(all);
          return Column(
            children: <Widget>[
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
                child: TextField(
                  controller: _searchController,
                  onChanged: (value) => setState(() => _query = value),
                  textInputAction: TextInputAction.search,
                  decoration: InputDecoration(
                    hintText: 'Rechercher une SGI…',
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
              if (countries.isNotEmpty)
                SizedBox(
                  height: 48,
                  child: ListView(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    children: <Widget>[
                      Padding(
                        padding: const EdgeInsets.only(right: 8),
                        child: FilterChip(
                          label: const Text('Tous'),
                          showCheckmark: false,
                          selected: _country == null,
                          onSelected: (_) => setState(() => _country = null),
                        ),
                      ),
                      for (final country in countries)
                        Padding(
                          padding: const EdgeInsets.only(right: 8),
                          child: FilterChip(
                            label: Text(country),
                            showCheckmark: false,
                            selected: _country == country,
                            onSelected: (_) =>
                                setState(() => _country = country),
                          ),
                        ),
                    ],
                  ),
                ),
              Expanded(
                child: visible.isEmpty
                    ? EmptyView(
                        message: all.isEmpty
                            ? 'Aucune donnée SGI disponible. Réessayez.'
                            : 'Aucune SGI ne correspond à votre recherche.',
                        icon: Icons.business_outlined,
                        onRetry: all.isEmpty
                            ? () => ref.invalidate(brokersProvider)
                            : null,
                      )
                    : RefreshIndicator(
                        onRefresh: () async => ref.invalidate(brokersProvider),
                        child: ListView.separated(
                          physics: const AlwaysScrollableScrollPhysics(),
                          padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
                          itemCount: visible.length,
                          separatorBuilder: (_, _) =>
                              const SizedBox(height: 10),
                          itemBuilder: (_, index) =>
                              _BrokerCard(broker: visible[index]),
                        ),
                      ),
              ),
            ],
          );
        },
      ),
    );
  }
}

/// Carte courtier : tuile sigle colorée, nom, pays · téléphone, remarque,
/// chevron vers la fiche détail (appel / site web).
class _BrokerCard extends StatelessWidget {
  const _BrokerCard({required this.broker});

  final BrokerEntry broker;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final name = broker.name ?? 'Courtier';
    final location = <String>[
      if (broker.country != null) broker.country!,
      if (broker.phone != null) broker.phone!,
    ].join(' · ');
    return Card(
      margin: EdgeInsets.zero,
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        // La fiche détail (in-app) porte les actions appel / site web.
        onTap: broker.id != null
            ? () => context.push('/sgi/courtier/${broker.id}')
            : null,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              CompanyLogo(
                symbol: broker.sigle,
                size: 46,
                shape: BoxShape.rectangle,
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      name,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.titleSmall
                          ?.copyWith(fontWeight: FontWeight.w600),
                    ),
                    if (location.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 3),
                      Text(
                        location,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.bodySmall
                            ?.copyWith(color: colors.muted),
                      ),
                    ],
                    if (broker.note != null) ...<Widget>[
                      const SizedBox(height: 4),
                      Text(
                        broker.note!,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.bodySmall
                            ?.copyWith(color: colors.tertiary),
                      ),
                    ],
                  ],
                ),
              ),
              if (broker.id != null)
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
