import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/format.dart';
import '../../core/ui.dart';
import 'market_models.dart';
import 'market_providers.dart';

/// Fiche d'une obligation BRVM : émetteur, taux du coupon, échéance, nominal
/// et dernier cours. Pas de fiche société ni de prévision pour les
/// obligations — uniquement les informations du marché obligataire.
class BondDetailScreen extends ConsumerWidget {
  const BondDetailScreen({super.key, required this.symbol});

  final String symbol;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final bond = ref.watch(bondProvider(symbol));
    return Scaffold(
      appBar: KoraAppBar(title: Text(symbol)),
      body: bond.when(
        loading: () => const LoadingView(),
        error: (error, _) => ErrorView(
          message: 'Impossible de charger cette obligation.\n$error',
          onRetry: () => ref.invalidate(bondProvider(symbol)),
        ),
        data: (entry) => _BondDetail(bond: entry),
      ),
    );
  }
}

class _BondDetail extends StatelessWidget {
  const _BondDetail({required this.bond});

  final BondEntry bond;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        if (bond.name != null)
          Text(bond.name!, style: theme.textTheme.titleMedium),
        if (bond.issuer != null)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              bond.issuer!,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: theme.colorScheme.muted,
              ),
            ),
          ),
        const SizedBox(height: 16),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: <Widget>[
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        'Dernier cours',
                        style: theme.textTheme.labelMedium?.copyWith(
                          color: theme.colorScheme.muted,
                        ),
                      ),
                      const SizedBox(height: 4),
                      PriceText(
                        bond.coursActuel,
                        style: theme.textTheme.headlineSmall,
                      ),
                    ],
                  ),
                ),
                // Pas de variation quotidienne pour une obligation : plage
                // d'années de l'émission à la place de la pastille.
                if (bond.yearRange != null) YearRangeChip(bond.yearRange!),
              ],
            ),
          ),
        ),
        const SizedBox(height: 8),
        Card(
          child: Column(
            children: <Widget>[
              if (bond.category != null) ...<Widget>[
                _InfoRow(label: 'Catégorie', value: bond.category!),
                const Divider(height: 1, indent: 16),
              ],
              _InfoRow(
                label: 'Taux du coupon',
                value: bond.couponRate != null
                    ? '${formatAmount(bond.couponRate!)} %'
                    : '—',
              ),
              const Divider(height: 1, indent: 16),
              _InfoRow(label: 'Échéance', value: bond.maturity ?? '—'),
              const Divider(height: 1, indent: 16),
              _InfoRow(
                label: 'Valeur nominale',
                value: bond.nominal != null ? formatFcfa(bond.nominal) : '—',
              ),
              if (bond.day != null) ...<Widget>[
                const Divider(height: 1, indent: 16),
                _InfoRow(label: 'Cotation du', value: bond.day!),
              ],
            ],
          ),
        ),
      ],
    );
  }
}

class _InfoRow extends StatelessWidget {
  const _InfoRow({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: <Widget>[
          Text(
            label,
            style: theme.textTheme.bodyMedium?.copyWith(
              color: theme.colorScheme.muted,
            ),
          ),
          Text(
            value,
            style: theme.textTheme.bodyMedium
                ?.copyWith(fontWeight: FontWeight.w600),
          ),
        ],
      ),
    );
  }
}
