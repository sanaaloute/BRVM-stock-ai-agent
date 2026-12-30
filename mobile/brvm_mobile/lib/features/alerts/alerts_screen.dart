import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/ui.dart';
import '../../core/info_sheet.dart';
import '../../core/widgets/sparkline.dart';
import '../../core/widgets/company_logo.dart';
import '../market/market_providers.dart';
import '../market/investor_providers.dart';
import '../watchlist/watchlist_providers.dart';
import 'alerts_providers.dart';

/// Ouvre le dialogue de création/édition d'alerte (réutilisable depuis la fiche titre).
Future<void> showAlertFormDialog(
  BuildContext context, {
  PriceAlert? alert,
  String? initialSymbol,
}) {
  return showDialog<void>(
    context: context,
    builder: (_) => _AlertFormDialog(alert: alert, initialSymbol: initialSymbol),
  );
}

/// Onglet « Alertes » (sous-onglet du Marché) : alertes de prix et liste de
/// suivi réunies sur une même page (deux sections défilantes).
/// Sans AppBar propre — l'en-tête est portée par l'écran Marché.
class AlertsScreen extends ConsumerStatefulWidget {
  const AlertsScreen({super.key});

  @override
  ConsumerState<AlertsScreen> createState() => _AlertsScreenState();
}

enum _WatchFilter { all, stocks, bonds }

class _AlertsScreenState extends ConsumerState<AlertsScreen> {
  _WatchFilter _watchFilter = _WatchFilter.all;

  @override
  Widget build(BuildContext context) {
    final alerts = ref.watch(alertsProvider);
    final watchlist = ref.watch(watchlistProvider);
    return Scaffold(
      body: RefreshIndicator(
        onRefresh: () async {
          ref.invalidate(alertsProvider);
          ref.invalidate(watchlistProvider);
          ref.invalidate(watchlistNewsProvider);
        },
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 96),
          children: <Widget>[
            const _SectionHeader('Mes alertes'),
            const SizedBox(height: 10),
            _buildAlertsSection(context, ref, alerts),
            const SizedBox(height: 24),
            _SectionHeader(
              'Liste de suivi',
              trailing: IconButton(
                tooltip: 'Ajouter un titre à la liste de suivi',
                visualDensity: VisualDensity.compact,
                icon: const Icon(Icons.add),
                onPressed: () => _showWatchlistAddDialog(context, ref),
              ),
            ),
            const SizedBox(height: 6),
            Wrap(
              spacing: 6,
              children: <Widget>[
                ChoiceChip(
                  label: const Text('Tous', style: TextStyle(fontSize: 11)),
                  showCheckmark: false,
                  visualDensity: VisualDensity.compact,
                  selected: _watchFilter == _WatchFilter.all,
                  onSelected: (_) =>
                      setState(() => _watchFilter = _WatchFilter.all),
                ),
                ChoiceChip(
                  label: const Text('Actions', style: TextStyle(fontSize: 11)),
                  showCheckmark: false,
                  visualDensity: VisualDensity.compact,
                  selected: _watchFilter == _WatchFilter.stocks,
                  onSelected: (_) =>
                      setState(() => _watchFilter = _WatchFilter.stocks),
                ),
                ChoiceChip(
                  label: const Text('Obligations', style: TextStyle(fontSize: 11)),
                  showCheckmark: false,
                  visualDensity: VisualDensity.compact,
                  selected: _watchFilter == _WatchFilter.bonds,
                  onSelected: (_) =>
                      setState(() => _watchFilter = _WatchFilter.bonds),
                ),
              ],
            ),
            const SizedBox(height: 10),
            _buildWatchlistSection(context, ref, watchlist),
            const SizedBox(height: 20),
            const _WatchlistNewsSection(),
          ],
        ),
      ),
      floatingActionButton: FloatingActionButton.extended(
        heroTag: 'alerts-fab',
        onPressed: () => showAlertFormDialog(context),
        icon: const Icon(Icons.add_alert),
        label: const Text('Nouvelle alerte'),
      ),
    );
  }

  Widget _buildAlertsSection(
    BuildContext context,
    WidgetRef ref,
    AsyncValue<List<PriceAlert>> alerts,
  ) {
    return alerts.when(
      loading: () => const _SectionPlaceholder(
        icon: Icons.notifications_none,
        message: 'Chargement des alertes…',
        loading: true,
      ),
      error: (error, _) => _SectionPlaceholder(
        icon: Icons.cloud_off_outlined,
        message: userFacingError('Impossible de charger les alertes.\n$error'),
        actionLabel: 'Réessayer',
        onAction: () => ref.invalidate(alertsProvider),
      ),
      data: (items) {
        if (items.isEmpty) {
          return const _SectionPlaceholder(
            icon: Icons.notifications_none,
            message:
                'Aucune alerte. Créez une alerte pour être notifié quand un titre atteint un cours cible.',
          );
        }
        return Column(
          children: <Widget>[
            for (var i = 0; i < items.length; i++) ...<Widget>[
              if (i > 0) const SizedBox(height: 10),
              Dismissible(
                key: ValueKey('alert-${items[i].id}'),
                direction: DismissDirection.endToStart,
                background: Container(
                  decoration: BoxDecoration(
                    color: Theme.of(context).colorScheme.error,
                    borderRadius: BorderRadius.circular(16),
                  ),
                  alignment: Alignment.centerRight,
                  padding: const EdgeInsets.only(right: 24),
                  child:
                      const Icon(Icons.delete_outline, color: Colors.white),
                ),
                confirmDismiss: (_) =>
                    _confirmDelete(context, ref, items[i].id),
                onDismissed: (_) =>
                    ref.read(alertsProvider.notifier).delete(items[i].id),
                child: _AlertCard(
                  alert: items[i],
                  onEdit: () => _editAlert(context, items[i]),
                ),
              ),
            ],
          ],
        );
      },
    );
  }

  Widget _buildWatchlistSection(
    BuildContext context,
    WidgetRef ref,
    AsyncValue<List<WatchlistEntry>> watchlist,
  ) {
    return watchlist.when(
      skipLoadingOnReload: true,
      loading: () => const _SectionPlaceholder(
        icon: Icons.star_outline,
        message: 'Chargement de la liste de suivi…',
        loading: true,
      ),
      error: (error, _) => _SectionPlaceholder(
        icon: Icons.cloud_off_outlined,
        message:
            userFacingError('Impossible de charger votre liste de suivi.\n$error'),
        actionLabel: 'Réessayer',
        onAction: () => ref.invalidate(watchlistProvider),
      ),
      data: (entries) {
        final filtered = entries.where((e) {
          if (_watchFilter == _WatchFilter.stocks) return !e.isBond;
          if (_watchFilter == _WatchFilter.bonds) return e.isBond;
          return true;
        }).toList();
        if (filtered.isEmpty) {
          return _SectionPlaceholder(
            icon: Icons.star_outline,
            message: entries.isEmpty
                ? 'Votre liste de suivi est vide. Suivez des actions pour les retrouver ici.'
                : 'Aucun titre dans cette catégorie.',
            actionLabel: entries.isEmpty ? 'Ajouter un titre' : null,
            onAction: entries.isEmpty
                ? () => _showWatchlistAddDialog(context, ref)
                : null,
          );
        }
        return Column(
          children: <Widget>[
            for (var i = 0; i < filtered.length; i++) ...<Widget>[
              if (i > 0) const SizedBox(height: 10),
              Dismissible(
                key: ValueKey('watchlist-${filtered[i].symbol}'),
                direction: DismissDirection.endToStart,
                background: Container(
                  decoration: BoxDecoration(
                    color: Theme.of(context).colorScheme.error,
                    borderRadius: BorderRadius.circular(16),
                  ),
                  alignment: Alignment.centerRight,
                  padding: const EdgeInsets.only(right: 24),
                  child:
                      const Icon(Icons.delete_outline, color: Colors.white),
                ),
                confirmDismiss: (_) =>
                    _confirmRemove(context, filtered[i].symbol),
                onDismissed: (_) => ref
                    .read(watchlistProvider.notifier)
                    .remove(filtered[i].symbol),
                child: _WatchlistCard(
                  entry: filtered[i],
                  onRemove: () => _confirmRemove(context, filtered[i].symbol)
                      .then((confirmed) {
                    if (confirmed) {
                      ref
                          .read(watchlistProvider.notifier)
                          .remove(filtered[i].symbol);
                    }
                  }),
                ),
              ),
            ],
          ],
        );
      },
    );
  }

  void _editAlert(BuildContext context, PriceAlert alert) {
    showDialog<void>(
      context: context,
      builder: (context) => _AlertFormDialog(alert: alert),
    );
  }

  Future<bool> _confirmDelete(
    BuildContext context,
    WidgetRef ref,
    String alertId,
  ) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Supprimer cette alerte ?'),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Supprimer'),
          ),
        ],
      ),
    );
    return confirmed ?? false;
  }

  Future<bool> _confirmRemove(BuildContext context, String symbol) async {
    final result = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('Retirer $symbol ?'),
        content: const Text('Ce titre sera retiré de votre liste de suivi.'),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Retirer'),
          ),
        ],
      ),
    );
    return result ?? false;
  }

  Future<void> _showWatchlistAddDialog(BuildContext context, WidgetRef ref) async {
    final symbols = ref
            .read(allSymbolsProvider)
            .valueOrNull ??
        const <String>[];
    final controller = TextEditingController();
    final formKey = GlobalKey<FormState>();
    String? error;

    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        return StatefulBuilder(
          builder: (context, setState) {
            return AlertDialog(
              title: const Text('Ajouter un titre'),
              content: Form(
                key: formKey,
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: <Widget>[
                    if (symbols.isNotEmpty)
                      Autocomplete<String>(
                        optionsBuilder: (textEditingValue) {
                          final query = textEditingValue.text.toUpperCase();
                          if (query.isEmpty) return symbols;
                          return symbols
                              .where((s) => s.contains(query))
                              .toList();
                        },
                        onSelected: (value) => controller.text = value,
                        fieldViewBuilder: (context, fieldController, focusNode, _) {
                          // On réutilise le contrôleur externe pour la validation.
                          fieldController.text = controller.text;
                          fieldController.addListener(() {
                            controller.text = fieldController.text;
                          });
                          return TextFormField(
                            controller: fieldController,
                            focusNode: focusNode,
                            textCapitalization: TextCapitalization.characters,
                            decoration: const InputDecoration(
                              labelText: 'Symbole (ex. SONATEL)',
                              border: OutlineInputBorder(),
                            ),
                            validator: (value) {
                              final v = value?.trim() ?? '';
                              if (v.isEmpty) return 'Saisissez un symbole.';
                              if (!RegExp(r'^[A-Za-z0-9&.\- ]{1,15}$')
                                  .hasMatch(v)) {
                                return 'Symbole invalide.';
                              }
                              return null;
                            },
                          );
                        },
                      )
                    else
                      TextFormField(
                        controller: controller,
                        textCapitalization: TextCapitalization.characters,
                        decoration: const InputDecoration(
                          labelText: 'Symbole (ex. SONATEL)',
                          border: OutlineInputBorder(),
                        ),
                        validator: (value) =>
                            (value == null || value.trim().isEmpty)
                                ? 'Saisissez un symbole.'
                                : null,
                      ),
                    if (error != null) FormError(message: error!),
                  ],
                ),
              ),
              actions: <Widget>[
                TextButton(
                  onPressed: () => Navigator.of(dialogContext).pop(),
                  child: const Text('Annuler'),
                ),
                FilledButton(
                  onPressed: () async {
                    if (!(formKey.currentState?.validate() ?? false)) return;
                    final symbol = controller.text.trim().toUpperCase();
                    final message = await ref
                        .read(watchlistProvider.notifier)
                        .add(symbol);
                    if (!dialogContext.mounted) return;
                    if (message == null) {
                      Navigator.of(dialogContext).pop();
                    } else {
                      setState(() => error = message);
                    }
                  },
                  child: const Text('Ajouter'),
                ),
              ],
            );
          },
        );
      },
    );
    controller.dispose();
  }
}

/// En-tête de section de la page fusionnée (titre fort + action optionnelle).
class _SectionHeader extends StatelessWidget {
  const _SectionHeader(this.title, {this.trailing});

  final String title;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Row(
      children: <Widget>[
        Expanded(
          child: Text(
            title,
            style: theme.textTheme.titleSmall
                ?.copyWith(fontWeight: FontWeight.w700),
          ),
        ),
        ?trailing,
      ],
    );
  }
}

/// Placeholder compact (chargement / erreur / vide) d'une section de la page
/// fusionnée : les deux sections restent visibles quoi qu'il arrive, sans
/// vue plein écran.
class _SectionPlaceholder extends StatelessWidget {
  const _SectionPlaceholder({
    required this.icon,
    required this.message,
    this.loading = false,
    this.actionLabel,
    this.onAction,
  });

  final IconData icon;
  final String message;

  /// Affiche une barre de progression discrète au lieu d'un bouton.
  final bool loading;

  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 20),
      decoration: BoxDecoration(
        color: colors.surfaceContainerHighest.withValues(alpha: 0.4),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Icon(icon, size: 28, color: colors.muted),
          const SizedBox(height: 8),
          Text(
            message,
            textAlign: TextAlign.center,
            style: theme.textTheme.bodyMedium?.copyWith(color: colors.muted),
          ),
          if (loading) ...<Widget>[
            const SizedBox(height: 12),
            const SizedBox(
              height: 18,
              width: 18,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
          ] else if (actionLabel != null && onAction != null) ...<Widget>[
            const SizedBox(height: 10),
            FilledButton.tonal(
              onPressed: onAction,
              child: Text(actionLabel!),
            ),
          ],
        ],
      ),
    );
  }
}

/// Carte d'alerte : affiche la condition (prix ou indicateur), la fréquence,
/// la note personnelle et l'état de déclenchement.
class _AlertCard extends StatelessWidget {
  const _AlertCard({required this.alert, required this.onEdit});

  final PriceAlert alert;
  final VoidCallback onEdit;

  IconData _typeIcon() {
    switch (alert.alertType) {
      case 'rsi':
        return Icons.speed;
      case 'volume':
        return Icons.bar_chart;
      case 'change_pct':
        return Icons.percent;
      case 'sma':
      case 'sma_cross':
        return Icons.show_chart;
      case 'per':
        return Icons.calculate_outlined;
      case 'undervalued':
        return Icons.diamond_outlined;
      default:
        return Icons.flag_outlined;
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final directionColor = alert.isAbove ? colors.gain : colors.loss;
    final isPrice = alert.alertType == 'price';

    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 12, 4, 12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: <Widget>[
            if (isPrice)
              CompanyLogo(symbol: alert.symbol, size: 42)
            else
              CircleAvatar(
                radius: 21,
                backgroundColor: colors.primary.withValues(alpha: 0.12),
                child: Icon(_typeIcon(), color: colors.primary, size: 20),
              ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Row(
                    children: <Widget>[
                      Flexible(
                        child: Text(
                          alert.symbol,
                          style: theme.textTheme.titleSmall
                              ?.copyWith(fontWeight: FontWeight.w700),
                        ),
                      ),
                      if (alert.isRecurring) ...<Widget>[
                        const SizedBox(width: 6),
                        Container(
                          padding: const EdgeInsets.symmetric(
                              horizontal: 6, vertical: 1),
                          decoration: BoxDecoration(
                            color: colors.tertiary.withValues(alpha: 0.12),
                            borderRadius: BorderRadius.circular(6),
                          ),
                          child: Text('1×/j',
                              style: theme.textTheme.labelSmall?.copyWith(
                                  fontSize: 9.5, color: colors.tertiary)),
                        ),
                      ],
                    ],
                  ),
                  const SizedBox(height: 3),
                  if (isPrice)
                    Row(
                      children: <Widget>[
                        Icon(
                          alert.isAbove
                              ? Icons.arrow_upward
                              : Icons.arrow_downward,
                          size: 13,
                          color: directionColor,
                        ),
                        const SizedBox(width: 4),
                        Flexible(
                          child: Text(
                            alert.isAbove ? 'Au-dessus de' : 'En dessous de',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: theme.textTheme.bodySmall
                                ?.copyWith(color: colors.muted),
                          ),
                        ),
                        if (alert.notified) ...<Widget>[
                          const SizedBox(width: 8),
                          Icon(Icons.check_circle,
                              size: 13, color: colors.gain),
                          const SizedBox(width: 3),
                          Text(
                            'Déclenchée',
                            style: theme.textTheme.bodySmall
                                ?.copyWith(color: colors.gain),
                          ),
                        ],
                      ],
                    )
                  else ...<Widget>[
                    Text(
                      alert.conditionLabel,
                      style: theme.textTheme.bodySmall
                          ?.copyWith(fontWeight: FontWeight.w600),
                    ),
                    if (alert.triggeredToday)
                      Text('Déclenchée aujourd’hui',
                          style: theme.textTheme.labelSmall
                              ?.copyWith(color: colors.gain))
                    else if (!alert.isActive && alert.notified)
                      Text('Déclenchée',
                          style: theme.textTheme.labelSmall
                              ?.copyWith(color: colors.muted)),
                  ],
                  if (alert.note.isNotEmpty) ...<Widget>[
                    const SizedBox(height: 3),
                    Text(
                      'Note : ${alert.note}',
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.labelSmall
                          ?.copyWith(color: colors.muted, fontStyle: FontStyle.italic),
                    ),
                  ],
                ],
              ),
            ),
            if (isPrice)
              PriceText(alert.targetPrice, style: theme.textTheme.titleSmall),
            IconButton(
              tooltip: 'Modifier l’alerte',
              visualDensity: VisualDensity.compact,
              icon: const Icon(Icons.edit_outlined, size: 18),
              onPressed: onEdit,
            ),
          ],
        ),
      ),
    );
  }
}

/// Carte enrichie de la liste de suivi : logo, symbole, nom, sparkline, variation
/// et badge de décote éventuelle.
class _WatchlistCard extends StatelessWidget {
  const _WatchlistCard({required this.entry, required this.onRemove});

  final WatchlistEntry entry;
  final VoidCallback onRemove;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Card(
      margin: EdgeInsets.zero,
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: () => context.push('/marche/symbol/${entry.symbol}'),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 10, 4, 10),
          child: Row(
            children: <Widget>[
              CompanyLogo(symbol: entry.symbol, size: 40),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      entry.symbol,
                      style: theme.textTheme.titleSmall
                          ?.copyWith(fontWeight: FontWeight.w700),
                    ),
                    if (entry.name != null && entry.name!.isNotEmpty)
                      Text(
                        entry.name!,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.bodySmall
                            ?.copyWith(color: colors.muted, fontSize: 11),
                      ),
                    if (entry.valuationLabel != null &&
                        entry.valuationLabel!.isNotEmpty) ...<Widget>[
                      const SizedBox(height: 2),
                      Text(
                        entry.upsidePct != null
                            ? '${entry.valuationLabel} (${formatPercent(entry.upsidePct)})'
                            : entry.valuationLabel!,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.labelSmall?.copyWith(
                          fontSize: 10,
                          color: (entry.upsidePct ?? 0) >= 0
                              ? colors.gain
                              : colors.loss,
                        ),
                      ),
                    ],
                  ],
                ),
              ),
              if (entry.history.length >= 2) ...<Widget>[
                SparklineChart(
                  points: entry.history,
                  variation: entry.variationPct,
                  width: 52,
                  height: 30,
                ),
                const SizedBox(width: 6),
              ],
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: <Widget>[
                  PriceText(entry.price,
                      style: theme.textTheme.titleSmall
                          ?.copyWith(fontSize: 13)),
                  if (entry.variationPct != null) ...<Widget>[
                    const SizedBox(height: 2),
                    Text(
                      formatPercent(entry.variationPct),
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: (entry.variationPct ?? 0) >= 0
                            ? colors.gain
                            : colors.loss,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ],
                ],
              ),
              IconButton(
                tooltip: 'Retirer de la liste de suivi',
                visualDensity: VisualDensity.compact,
                icon: Icon(Icons.star, color: colors.secondary),
                onPressed: onRemove,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Section « Actualités liées à votre liste de suivi » : ne s'affiche que
/// lorsqu'il existe réellement des nouvelles liées aux titres suivis.
class _WatchlistNewsSection extends ConsumerWidget {
  const _WatchlistNewsSection();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final async = ref.watch(watchlistNewsProvider);
    final items = async.valueOrNull;
    if (items == null || items.isEmpty) return const SizedBox.shrink();
    final theme = Theme.of(context);
    final colors = theme.colorScheme;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const _SectionHeader('Actualités liées à vos suivis'),
        const SizedBox(height: 10),
        for (final item in items.take(12))
          Card(
            margin: const EdgeInsets.only(bottom: 10),
            child: InkWell(
              borderRadius: BorderRadius.circular(16),
              onTap: item.url == null || item.url!.isEmpty
                  ? null
                  : () => context.push(
                        '/marche/actualite?url=${Uri.encodeComponent(item.url!)}',
                      ),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        for (final s in item.symbols.take(3))
                          Padding(
                            padding: const EdgeInsets.only(right: 6),
                            child: Container(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: 6, vertical: 2),
                              decoration: BoxDecoration(
                                color: colors.primary.withValues(alpha: 0.12),
                                borderRadius: BorderRadius.circular(6),
                              ),
                              child: Text(s,
                                  style: TextStyle(
                                      fontSize: 10,
                                      color: colors.primary,
                                      fontWeight: FontWeight.w700)),
                            ),
                          ),
                        if (item.kind == 'announcement')
                          Text('Officiel',
                              style: TextStyle(
                                  fontSize: 10, color: colors.secondary)),
                        const Spacer(),
                        if (item.date != null)
                          Text(item.date!,
                              style: TextStyle(
                                  fontSize: 10.5, color: colors.muted)),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Text(item.title,
                        style: theme.textTheme.bodyMedium
                            ?.copyWith(fontWeight: FontWeight.w600)),
                  ],
                ),
              ),
            ),
          ),
      ],
    );
  }
}

/// Dialogue de création/édition d'alerte multi-type.
/// Contrat UI conservé pour le mode « Cours cible » (défaut) :
/// DropdownMenu de symbole inchangé, champ Key('alert-price-field'),
/// SegmentedButton Au-dessus / En dessous, boutons Annuler / Créer / Enregistrer.
class _AlertFormDialog extends ConsumerStatefulWidget {
  const _AlertFormDialog({this.alert, this.initialSymbol});

  final PriceAlert? alert;
  final String? initialSymbol;

  @override
  ConsumerState<_AlertFormDialog> createState() => _AlertFormDialogState();
}

class _AlertFormDialogState extends ConsumerState<_AlertFormDialog> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _symbolController;
  late final TextEditingController _priceController;
  late final TextEditingController _noteController;
  late String _direction;
  late String _alertType;
  late String _frequency;
  late String _smaPeriod;
  String? _symbol;
  String? _error;
  bool _saving = false;

  PriceAlert? get _alert => widget.alert;
  bool get _isEdit => _alert != null;

  static const _typeOptions = <(String, String, String, String?)>[
    ('price', 'Cours', 'Alerte lorsque le cours atteint un prix cible en FCFA.', null),
    ('change_pct', 'Var. %', 'Variation du jour en % : ex. 5 pour +5 % (Au-dessus) ou -4 pour -4 % (En dessous).', '5'),
    ('volume', 'Volume', 'Volume quotidien échangé (en titres). Comparez à la moyenne 20 jours.', null),
    ('rsi', 'RSI', 'RSI (14) : 70 Au-dessus signale un surachat ; 30 En dessous une survente.', '70'),
    ('sma', 'Moy. mob.', 'Le cours passe au-dessus ou en dessous d’une moyenne mobile.', null),
    ('sma_cross', 'MM50/200', 'Croisement des moyennes 50 et 200 jours (golden cross / death cross).', null),
    ('undervalued', 'Décote', 'Se déclenche quand le potentiel vers la juste valeur estimée dépasse le seuil (%).', '15'),
    ('per', 'PER', 'Se déclenche quand le PER (cours / BPA) franchit le seuil choisi.', '10'),
  ];

  @override
  void initState() {
    super.initState();
    final a = _alert;
    _alertType = a?.alertType ?? 'price';
    _frequency = a?.frequency ?? 'once';
    _direction = a?.direction ?? 'above';
    _smaPeriod = (a?.indicator != null && a!.indicator.isNotEmpty)
        ? a.indicator
        : '50';
    _symbolController = TextEditingController(text: a?.symbol ?? widget.initialSymbol ?? '');
    _priceController = TextEditingController(
      text: a != null
          ? (a.targetPrice ?? 0).toString()
          : (_alertType == 'rsi' ? '70' : ''),
    );
    _noteController = TextEditingController(text: a?.note ?? '');
    _symbol = a?.symbol ??
        (widget.initialSymbol != null && widget.initialSymbol!.isNotEmpty
            ? widget.initialSymbol
            : null);
  }

  @override
  void dispose() {
    _symbolController.dispose();
    _priceController.dispose();
    _noteController.dispose();
    super.dispose();
  }

  static final _symbolPattern = RegExp(r'^[A-Za-z0-9&.\- ]{1,15}$');

  bool get _needsThreshold =>
      _alertType != 'sma' && _alertType != 'sma_cross';

  String get _thresholdLabel {
    switch (_alertType) {
      case 'price':
        return 'Cours cible (FCFA)';
      case 'change_pct':
        return 'Variation cible (%)';
      case 'volume':
        return 'Volume cible (titres)';
      case 'rsi':
        return 'Seuil RSI (0–100)';
      case 'per':
        return 'Seuil PER (x)';
      case 'undervalued':
        return 'Potentiel minimal (%)';
      default:
        return 'Seuil';
    }
  }

  Future<void> _save() async {
    if (_saving) return;
    final alert = _alert;
    final symbol =
        _isEdit ? alert!.symbol : _symbolController.text.trim().toUpperCase();
    if (symbol.isEmpty || !_symbolPattern.hasMatch(symbol)) {
      setState(() => _error = 'Saisissez un symbole valide.');
      return;
    }
    if (!(_formKey.currentState?.validate() ?? false)) return;

    final target = _needsThreshold
        ? double.tryParse(_priceController.text.replaceAll(',', '.').replaceAll(' ', ''))
        : 0.0;
    if (target == null) {
      setState(() => _error = 'Saisissez un seuil numérique valide.');
      return;
    }

    setState(() {
      _error = null;
      _saving = true;
    });

    final notifier = ref.read(alertsProvider.notifier);
    final isBasic = _alertType == 'price' &&
        _frequency == 'once' &&
        _noteController.text.trim().isEmpty;

    String? message;
    if (isBasic) {
      message = _isEdit
          ? await notifier.updateAlert(
              alert!.id,
              targetPrice: target,
              direction: _direction,
            )
          : await notifier.create(symbol, target, _direction);
    } else {
      message = _isEdit
          ? await notifier.updateRich(
              alert!.id,
              targetPrice: _needsThreshold ? target : 0.0,
              direction: _direction,
              alertType: _alertType,
              frequency: _frequency,
              note: _noteController.text.trim(),
              indicator: _alertType == 'sma' ? _smaPeriod : '',
            )
          : await notifier.createRich(
              symbol: symbol,
              targetPrice: target,
              direction: _direction,
              alertType: _alertType,
              frequency: _frequency,
              note: _noteController.text.trim(),
              indicator: _alertType == 'sma' ? _smaPeriod : '',
            );
    }
    if (!mounted) return;
    if (message == null) {
      Navigator.of(context).pop();
    } else {
      setState(() {
        _saving = false;
        _error = message;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final symbols = ref.watch(allSymbolsProvider).valueOrNull ??
        const <String>[];
    final activeSymbol = _isEdit ? _alert!.symbol : _symbol;
    final quote = activeSymbol != null
        ? ref.watch(quoteProvider(activeSymbol)).valueOrNull
        : null;

    final selectedType = _typeOptions.firstWhere(
      (t) => t.$1 == _alertType,
      orElse: () => _typeOptions.first,
    );

    return AlertDialog(
      title: Text(_isEdit ? 'Modifier l’alerte' : 'Nouvelle alerte'),
      scrollable: true,
      insetPadding: const EdgeInsets.symmetric(horizontal: 20, vertical: 24),
      titlePadding: const EdgeInsets.fromLTRB(20, 18, 20, 0),
      contentPadding: const EdgeInsets.fromLTRB(20, 10, 20, 4),
      actionsPadding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
      content: SingleChildScrollView(
        child: Form(
          key: _formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Row(
                children: <Widget>[
                  Expanded(
                    child: Text('Type d’alerte',
                        style: Theme.of(context).textTheme.labelLarge),
                  ),
                  IconButton(
                    tooltip: 'Aide sur les types d’alerte',
                    visualDensity: VisualDensity.compact,
                    icon: const Icon(Icons.help_outline, size: 18),
                    onPressed: () => showInfoSheet(
                      context,
                      title: 'Types d’alerte disponibles',
                      body: _typeOptions
                          .map((t) => '• ${t.$2} : ${t.$3}')
                          .join('\n\n'),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 6),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: <Widget>[
                  for (final t in _typeOptions)
                    ChoiceChip(
                      label: Text(t.$2, style: const TextStyle(fontSize: 11.5)),
                      showCheckmark: false,
                      visualDensity: VisualDensity.compact,
                      selected: _alertType == t.$1,
                      onSelected: (_) => setState(() {
                        _alertType = t.$1;
                        if (t.$4 != null &&
                            (_priceController.text.trim().isEmpty ||
                                _alertType != 'price')) {
                          if (t.$4 != null && t.$1 != 'sma' && t.$1 != 'sma_cross') {
                            _priceController.text = t.$4!;
                          }
                        }
                        if (_alertType == 'change_pct' && _direction == 'below') {
                          _priceController.text = '-5';
                        }
                      }),
                    ),
                ],
              ),
              const SizedBox(height: 6),
              Text(
                selectedType.$3,
                style: Theme.of(context).textTheme.labelSmall?.copyWith(
                    color: Theme.of(context).colorScheme.muted),
              ),
              const SizedBox(height: 12),
              if (_isEdit)
                InputDecorator(
                  decoration: const InputDecoration(
                    labelText: 'Symbole',
                    border: OutlineInputBorder(),
                  ),
                  child: Align(
                    alignment: Alignment.centerLeft,
                    child: Text(
                      _alert!.symbol,
                      style: const TextStyle(fontWeight: FontWeight.bold),
                    ),
                  ),
                )
              else if (symbols.isEmpty)
                TextFormField(
                  controller: _symbolController,
                  textCapitalization: TextCapitalization.characters,
                  onChanged: (v) =>
                      setState(() => _symbol = v.trim().toUpperCase()),
                  decoration: const InputDecoration(
                    labelText: 'Symbole',
                    hintText: 'Ex. SONATEL',
                    border: OutlineInputBorder(),
                  ),
                )
              else
                DropdownMenu<String>(
                  controller: _symbolController,
                  enableFilter: true,
                  requestFocusOnTap: true,
                  expandedInsets: EdgeInsets.zero,
                  menuHeight: 240,
                  label: const Text('Symbole'),
                  inputDecorationTheme: const InputDecorationTheme(
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                  dropdownMenuEntries: <DropdownMenuEntry<String>>[
                    for (final symbol in symbols)
                      DropdownMenuEntry<String>(value: symbol, label: symbol),
                  ],
                  onSelected: (value) => setState(() => _symbol = value),
                ),
              const SizedBox(height: 12),
              if (_alertType == 'sma') ...<Widget>[
                Text('Période de la moyenne mobile',
                    style: Theme.of(context).textTheme.labelMedium),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 6,
                  children: <Widget>[
                    for (final p in const <String>['10', '20', '50', '100', '200'])
                      ChoiceChip(
                        label: Text('MM$p'),
                        showCheckmark: false,
                        visualDensity: VisualDensity.compact,
                        selected: _smaPeriod == p,
                        onSelected: (_) => setState(() => _smaPeriod = p),
                      ),
                  ],
                ),
                const SizedBox(height: 12),
              ] else if (_alertType == 'sma_cross') ...<Widget>[
                const Padding(
                  padding: EdgeInsets.only(bottom: 12),
                  child: Text(
                    'Golden cross : MM50 croise au-dessus de MM200 (signal haussier de moyen terme). Death cross : l’inverse.',
                  ),
                ),
              ] else
                TextFormField(
                  key: const Key('alert-price-field'),
                  controller: _priceController,
                  keyboardType: TextInputType.numberWithOptions(
                    decimal: true,
                    signed: _alertType == 'change_pct',
                  ),
                  inputFormatters: <TextInputFormatter>[
                    FilteringTextInputFormatter.allow(
                        RegExp(_alertType == 'change_pct' ? r'[0-9.,\-]' : r'[0-9.,]')),
                  ],
                  decoration: InputDecoration(
                    labelText: _thresholdLabel,
                    helperText: (_alertType == 'price' && quote != null)
                        ? 'Cours actuel : ${formatFcfa(quote)}'
                        : null,
                    border: const OutlineInputBorder(),
                  ),
                  validator: (value) {
                    final raw = (value ?? '')
                        .replaceAll(' ', '')
                        .replaceAll(',', '.');
                    final parsed = double.tryParse(raw);
                    if (parsed == null) {
                      return _alertType == 'price'
                          ? 'Saisissez un cours valide.'
                          : 'Saisissez un seuil valide.';
                    }
                    if (_alertType == 'change_pct') {
                      if (parsed.abs() > 100 && parsed < 0) {
                        return 'La baisse ne peut dépasser 100 %.';
                      }
                      return null;
                    }
                    if (_alertType == 'rsi') {
                      if (parsed <= 0 || parsed >= 100) {
                        return 'Le RSI doit être entre 0 et 100.';
                      }
                      return null;
                    }
                    if (parsed <= 0) {
                      return _alertType == 'price'
                          ? 'Saisissez un cours valide.'
                          : 'Le seuil doit être positif.';
                    }
                    return null;
                  },
                ),
              if (_needsThreshold || _alertType == 'sma_cross') ...<Widget>[
                const SizedBox(height: 12),
                if (_alertType == 'sma_cross')
                  SegmentedButton<String>(
                    showSelectedIcon: false,
                    segments: const <ButtonSegment<String>>[
                      ButtonSegment<String>(
                        value: 'above',
                        label: Text('Golden cross'),
                      ),
                      ButtonSegment<String>(
                        value: 'below',
                        label: Text('Death cross'),
                      ),
                    ],
                    selected: <String>{_direction},
                    onSelectionChanged: (selection) =>
                        setState(() => _direction = selection.first),
                  )
                else
                  Center(
                    child: SegmentedButton<String>(
                      showSelectedIcon: false,
                      segments: const <ButtonSegment<String>>[
                        ButtonSegment<String>(
                          value: 'above',
                          label: Text('Au-dessus'),
                          icon: Icon(Icons.arrow_upward),
                        ),
                        ButtonSegment<String>(
                          value: 'below',
                          label: Text('En dessous'),
                          icon: Icon(Icons.arrow_downward),
                        ),
                      ],
                      selected: <String>{_direction},
                      onSelectionChanged: (selection) =>
                          setState(() => _direction = selection.first),
                    ),
                  ),
              ],
              const SizedBox(height: 12),
              Text('Fréquence', style: Theme.of(context).textTheme.labelMedium),
              const SizedBox(height: 4),
              Wrap(
                spacing: 6,
                children: <Widget>[
                  ChoiceChip(
                    label: const Text('Une seule fois',
                        style: TextStyle(fontSize: 11.5)),
                    showCheckmark: false,
                    visualDensity: VisualDensity.compact,
                    selected: _frequency == 'once',
                    onSelected: (_) => setState(() => _frequency = 'once'),
                  ),
                  ChoiceChip(
                    label: const Text('À chaque fois · max 1×/jour',
                        style: TextStyle(fontSize: 11.5)),
                    showCheckmark: false,
                    visualDensity: VisualDensity.compact,
                    selected: _frequency == 'daily',
                    onSelected: (_) => setState(() => _frequency = 'daily'),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _noteController,
                maxLength: 100,
                decoration: const InputDecoration(
                  labelText: 'Note (facultatif)',
                  hintText: 'Ex. Prévoir prise de bénéfices partielle',
                  counterText: '',
                  border: OutlineInputBorder(),
                  isDense: true,
                ),
              ),
              if (_error != null) FormError(message: _error!),
            ],
          ),
        ),
      ),
      actions: <Widget>[
        TextButton(
          onPressed: _saving ? null : () => Navigator.of(context).pop(),
          child: const Text('Annuler'),
        ),
        FilledButton(
          style: FilledButton.styleFrom(
            minimumSize: const Size(96, 44),
          ),
          onPressed: _saving ? null : _save,
          child: _saving
              ? const SizedBox(
                  height: 20,
                  width: 20,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : Text(_isEdit ? 'Enregistrer' : 'Créer'),
        ),
      ],
    );
  }
}
