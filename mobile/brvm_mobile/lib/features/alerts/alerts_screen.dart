import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/ui.dart';
import '../../core/widgets/company_logo.dart';
import '../market/market_providers.dart';
import '../watchlist/watchlist_providers.dart';
import 'alerts_providers.dart';

/// Onglet « Alertes » (sous-onglet du Marché) : alertes de prix et liste de
/// suivi réunies sur une même page (deux sections défilantes).
/// Sans AppBar propre — l'en-tête est portée par l'écran Marché.
class AlertsScreen extends ConsumerWidget {
  const AlertsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final alerts = ref.watch(alertsProvider);
    final watchlist = ref.watch(watchlistProvider);
    return Scaffold(
      body: RefreshIndicator(
        onRefresh: () async {
          ref.invalidate(alertsProvider);
          ref.invalidate(watchlistProvider);
        },
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 96),
          children: <Widget>[
            const _SectionHeader('Alertes de prix'),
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
            const SizedBox(height: 10),
            _buildWatchlistSection(context, ref, watchlist),
          ],
        ),
      ),
      floatingActionButton: FloatingActionButton.extended(
        heroTag: 'alerts-fab',
        onPressed: () => showDialog<void>(
          context: context,
          builder: (context) => const _AlertFormDialog(),
        ),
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
        if (entries.isEmpty) {
          return _SectionPlaceholder(
            icon: Icons.star_outline,
            message:
                'Votre liste de suivi est vide. Suivez des actions pour les retrouver ici.',
            actionLabel: 'Ajouter un titre',
            onAction: () => _showWatchlistAddDialog(context, ref),
          );
        }
        return Column(
          children: <Widget>[
            for (var i = 0; i < entries.length; i++) ...<Widget>[
              if (i > 0) const SizedBox(height: 10),
              Dismissible(
                key: ValueKey('watchlist-${entries[i].symbol}'),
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
                    _confirmRemove(context, entries[i].symbol),
                onDismissed: (_) => ref
                    .read(watchlistProvider.notifier)
                    .remove(entries[i].symbol),
                child: _WatchlistCard(
                  entry: entries[i],
                  onRemove: () => _confirmRemove(context, entries[i].symbol)
                      .then((confirmed) {
                    if (confirmed) {
                      ref
                          .read(watchlistProvider.notifier)
                          .remove(entries[i].symbol);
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

/// Carte d'alerte : logo société, symbole, direction (flèche colorée),
/// cours cible en gras et bouton d'édition circulaire (ref. new-design-ref).
class _AlertCard extends StatelessWidget {
  const _AlertCard({required this.alert, required this.onEdit});

  final PriceAlert alert;
  final VoidCallback onEdit;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final directionColor = alert.isAbove ? colors.gain : colors.loss;
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 12, 4, 12),
        child: Row(
          children: <Widget>[
            CompanyLogo(symbol: alert.symbol, size: 42),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    alert.symbol,
                    style: theme.textTheme.titleSmall
                        ?.copyWith(fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 3),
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
                  ),
                ],
              ),
            ),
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

/// Carte de la liste de suivi : logo société, symbole, dernier cours et
/// étoile dorée (un tap retire le titre, après confirmation).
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
          padding: const EdgeInsets.fromLTRB(12, 12, 4, 12),
          child: Row(
            children: <Widget>[
              CompanyLogo(symbol: entry.symbol, size: 42),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  entry.symbol,
                  style: theme.textTheme.titleSmall
                      ?.copyWith(fontWeight: FontWeight.w700),
                ),
              ),
              PriceText(entry.price, style: theme.textTheme.titleSmall),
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

/// Dialogue de création/modification d'alerte : contrôleurs possédés par
/// l'état (créés dans initState, disposés dans dispose) — aucun
/// StatefulBuilder, donc aucun écouteur ni texte réinjecté à chaque rebuild.
/// Avec [alert] non nul, le dialogue passe en mode édition : symbole fixe,
/// cours cible et direction pré-remplis.
class _AlertFormDialog extends ConsumerStatefulWidget {
  const _AlertFormDialog({this.alert});

  final PriceAlert? alert;

  @override
  ConsumerState<_AlertFormDialog> createState() => _AlertFormDialogState();
}

class _AlertFormDialogState extends ConsumerState<_AlertFormDialog> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _symbolController;
  late final TextEditingController _priceController;
  String _direction = 'above';
  String? _symbol;
  String? _error;
  bool _saving = false;

  PriceAlert? get _alert => widget.alert;
  bool get _isEdit => _alert != null;

  @override
  void initState() {
    super.initState();
    _symbolController = TextEditingController();
    _priceController = TextEditingController(
      text: _alert?.targetPrice?.toString() ?? '',
    );
    _direction = _alert?.direction ?? 'above';
    _symbol = _alert?.symbol;
  }

  @override
  void dispose() {
    _symbolController.dispose();
    _priceController.dispose();
    super.dispose();
  }

  static final _symbolPattern = RegExp(r'^[A-Za-z0-9&.\- ]{1,15}$');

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
    setState(() {
      _error = null;
      _saving = true;
    });
    final target =
        double.parse(_priceController.text.replaceAll(',', '.'));
    final notifier = ref.read(alertsProvider.notifier);
    final message = _isEdit
        ? await notifier.updateAlert(
            alert!.id,
            targetPrice: target,
            direction: _direction,
          )
        : await notifier.create(symbol, target, _direction);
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
    // Cours actuel du titre sélectionné (indicatif pour le cours cible).
    final quote = _symbol != null
        ? ref.watch(quoteProvider(_symbol!)).valueOrNull
        : null;

    return AlertDialog(
      title: Text(_isEdit ? 'Modifier l’alerte' : 'Nouvelle alerte'),
      content: Form(
        key: _formKey,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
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
            TextFormField(
              key: const Key('alert-price-field'),
              controller: _priceController,
              keyboardType:
                  const TextInputType.numberWithOptions(decimal: true),
              inputFormatters: <TextInputFormatter>[
                FilteringTextInputFormatter.allow(RegExp(r'[0-9.,]')),
              ],
              decoration: InputDecoration(
                labelText: 'Cours cible (FCFA)',
                helperText:
                    quote != null ? 'Cours actuel : ${formatFcfa(quote)}' : null,
                border: const OutlineInputBorder(),
              ),
              validator: (value) {
                final parsed =
                    double.tryParse((value ?? '').replaceAll(',', '.'));
                if (parsed == null || parsed <= 0) {
                  return 'Saisissez un cours valide.';
                }
                return null;
              },
            ),
            const SizedBox(height: 12),
            SegmentedButton<String>(
              showSelectedIcon: false, // sélection lisible à l'état plein, flèches toujours visibles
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
            if (_error != null) FormError(message: _error!),
          ],
        ),
      ),
      actions: <Widget>[
        TextButton(
          onPressed: _saving ? null : () => Navigator.of(context).pop(),
          child: const Text('Annuler'),
        ),
        FilledButton(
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
