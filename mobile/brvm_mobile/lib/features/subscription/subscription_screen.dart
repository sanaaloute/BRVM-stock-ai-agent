import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/format.dart';
import '../../core/ui.dart';
import '../settings/settings_providers.dart';
import 'subscription_models.dart';
import 'subscription_providers.dart';

/// Écran « Abonnement » : forfait courant avec jauge de crédits IA, catalogue
/// des offres (Gratuit / Standard / Pro), souscription via le checkout
/// YengaPay (Orange Money, Moov, Telecel, Wave…), suivi du paiement et
/// historique des achats.
class SubscriptionScreen extends ConsumerWidget {
  const SubscriptionScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final quota = ref.watch(quotaProvider);
    final plansPage = ref.watch(plansProvider);
    final payments = ref.watch(paymentsProvider);

    return Scaffold(
      appBar: const KoraAppBar(title: Text('Abonnement')),
      body: RefreshIndicator(
        onRefresh: () async {
          ref.invalidate(quotaProvider);
          ref.invalidate(plansProvider);
          ref.invalidate(paymentsProvider);
        },
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.all(16),
          children: <Widget>[
            quota.when(
              loading: () => const Card(
                child: Padding(
                  padding: EdgeInsets.all(24),
                  child: LoadingView(),
                ),
              ),
              error: (error, _) => Card(
                child: ErrorView(
                  message: 'Forfait indisponible.\n$error',
                  onRetry: () => ref.invalidate(quotaProvider),
                ),
              ),
              data: (q) => _CurrentPlanCard(quota: q),
            ),
            const SizedBox(height: 16),
            Text('Offres', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            plansPage.when(
              loading: () => const Card(
                child: Padding(
                  padding: EdgeInsets.all(24),
                  child: LoadingView(),
                ),
              ),
              error: (error, _) => Card(
                child: ErrorView(
                  message: 'Offres indisponibles.\n$error',
                  onRetry: () => ref.invalidate(plansProvider),
                ),
              ),
              data: (page) => _PlansColumn(
                page: page,
                currentTier: quota.valueOrNull?.tier ?? 'free',
              ),
            ),
            const SizedBox(height: 16),
            payments.when(
              loading: () => const SizedBox.shrink(),
              error: (_, _) => const SizedBox.shrink(),
              data: (rows) => rows.isEmpty
                  ? const SizedBox.shrink()
                  : _PaymentsHistory(payments: rows),
            ),
          ],
        ),
      ),
    );
  }
}

/// Carte du forfait courant : nom, jauge de crédits IA et date de
/// renouvellement. En mode dev (crédits désactivés), seul le quota
/// journalier existe — la carte l'indique sobrement.
class _CurrentPlanCard extends StatelessWidget {
  const _CurrentPlanCard({required this.quota});

  final Quota quota;

  static const _tierLabels = <String, String>{
    'free': 'Gratuit',
    'standard': 'Standard',
    'pro': 'Pro',
  };

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final tierLabel = _tierLabels[quota.tier] ?? 'Gratuit';
    final balance = quota.creditsBalance;
    final monthly = quota.monthlyCredits;
    final ratio = (balance != null && monthly != null && monthly > 0)
        ? (balance / monthly).clamp(0.0, 1.0)
        : null;

    String? renewal;
    final resetAt = quota.creditsResetAt;
    if (resetAt != null && resetAt.isNotEmpty) {
      final parsed = DateTime.tryParse(resetAt);
      if (parsed != null) {
        final local = parsed.toLocal();
        renewal =
            '${local.day.toString().padLeft(2, '0')}/${local.month.toString().padLeft(2, '0')}/${local.year}';
      }
    }

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              children: <Widget>[
                Icon(Icons.workspace_premium_outlined, color: colors.primary),
                const SizedBox(width: 8),
                Expanded(
                  child: Text('Forfait $tierLabel',
                      style: theme.textTheme.titleMedium
                          ?.copyWith(fontWeight: FontWeight.bold)),
                ),
              ],
            ),
            if (quota.creditsEnabled) ...<Widget>[
              const SizedBox(height: 12),
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: <Widget>[
                  Text('Crédits IA',
                      style: theme.textTheme.bodySmall
                          ?.copyWith(color: colors.muted)),
                  Text(
                    balance == null || monthly == null
                        ? '—'
                        : '${balance.toStringAsFixed(1)} / ${monthly.toStringAsFixed(0)}',
                    style: theme.textTheme.bodySmall
                        ?.copyWith(fontWeight: FontWeight.w600),
                  ),
                ],
              ),
              const SizedBox(height: 6),
              LinearProgressIndicator(
                value: ratio,
                minHeight: 8,
                borderRadius: BorderRadius.circular(4),
              ),
              if (renewal != null) ...<Widget>[
                const SizedBox(height: 8),
                Text(
                  'Renouvellement le $renewal',
                  style: theme.textTheme.bodySmall
                      ?.copyWith(color: colors.muted),
                ),
              ],
            ] else ...<Widget>[
              const SizedBox(height: 8),
              Text(
                quota.exempt
                    ? 'Utilisation illimitée (compte exempté).'
                    : '${quota.used ?? '—'} / ${quota.limit ?? '—'} requêtes utilisées aujourd’hui.',
                style:
                    theme.textTheme.bodySmall?.copyWith(color: colors.muted),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// Colonne des offres : une carte par forfait, avec le bouton de souscription
/// (checkout YengaPay) sur les offres payantes.
class _PlansColumn extends ConsumerStatefulWidget {
  const _PlansColumn({required this.page, required this.currentTier});

  final PlansPage page;
  final String currentTier;

  @override
  ConsumerState<_PlansColumn> createState() => _PlansColumnState();
}

class _PlansColumnState extends ConsumerState<_PlansColumn> {
  /// Tier en cours de souscription (spinner sur le bouton).
  String? _busyTier;

  Future<void> _subscribe(Plan plan) async {
    if (_busyTier != null) return;
    setState(() => _busyTier = plan.tier);
    final repo = ref.read(subscriptionRepositoryProvider);
    final result = await repo.createIntent(plan.tier);
    if (!mounted) return;
    setState(() => _busyTier = null);
    final intent = result.intent;
    if (result.error != null || intent == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(result.error ?? 'Impossible de créer le paiement.')),
      );
      return;
    }
    final uri = Uri.parse(intent.checkoutUrl);
    try {
      await launchUrl(uri, mode: LaunchMode.externalApplication);
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Impossible d’ouvrir la page de paiement.')),
        );
      }
      return;
    }
    if (!mounted) return;
    final paid = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (context) => _PaymentWaitDialog(paymentId: intent.paymentId),
    );
    // Quoi qu'il arrive (payé, échoué ou fermé), on recharge l'historique et
    // le solde : le webhook a pu confirmer entre-temps.
    ref.invalidate(paymentsProvider);
    ref.invalidate(quotaProvider);
    if (paid == true && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Forfait ${plan.label} activé. Merci !')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        if (!widget.page.paymentsEnabled)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Row(
                  children: <Widget>[
                    Icon(Icons.info_outline, size: 18, color: colors.muted),
                    const SizedBox(width: 8),
                    const Expanded(
                      child: Text(
                        'Les paiements Mobile Money ne sont pas encore '
                        'disponibles. Réessayez plus tard.',
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        for (final plan in widget.page.plans)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: _PlanCard(
              plan: plan,
              isCurrent: plan.tier == widget.currentTier,
              busy: _busyTier == plan.tier,
              enabled: widget.page.paymentsEnabled,
              onSubscribe: () => _subscribe(plan),
            ),
          ),
      ],
    );
  }
}

class _PlanCard extends StatelessWidget {
  const _PlanCard({
    required this.plan,
    required this.isCurrent,
    required this.busy,
    required this.enabled,
    required this.onSubscribe,
  });

  final Plan plan;
  final bool isCurrent;
  final bool busy;
  final bool enabled;
  final VoidCallback onSubscribe;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Card(
      shape: plan.highlight
          ? RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(12),
              side: BorderSide(color: colors.primary, width: 1.5),
            )
          : null,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    plan.label,
                    style: theme.textTheme.titleMedium
                        ?.copyWith(fontWeight: FontWeight.bold),
                  ),
                ),
                if (plan.highlight)
                  Chip(
                    label: const Text('Recommandé'),
                    visualDensity: VisualDensity.compact,
                    backgroundColor: colors.primary.withValues(alpha: 0.12),
                    labelStyle: TextStyle(color: colors.primary),
                  ),
                if (isCurrent)
                  Chip(
                    label: const Text('Actuel'),
                    visualDensity: VisualDensity.compact,
                  ),
              ],
            ),
            Text(
              plan.priceXof <= 0
                  ? 'Gratuit'
                  : '${formatFcfa(plan.priceXof.toDouble())} / ${plan.periodDays} jours',
              style: theme.textTheme.titleSmall?.copyWith(color: colors.primary),
            ),
            const SizedBox(height: 4),
            Text(
              plan.tagline,
              style: theme.textTheme.bodySmall?.copyWith(color: colors.muted),
            ),
            if (plan.perks.isNotEmpty) ...<Widget>[
              const SizedBox(height: 10),
              for (final perk in plan.perks)
                Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Icon(Icons.check_circle_outline,
                          size: 16, color: colors.primary),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(perk, style: theme.textTheme.bodySmall),
                      ),
                    ],
                  ),
                ),
            ],
            if (plan.purchasable && !isCurrent) ...<Widget>[
              const SizedBox(height: 12),
              SizedBox(
                width: double.infinity,
                child: FilledButton(
                  onPressed: enabled && !busy ? onSubscribe : null,
                  child: busy
                      ? const SizedBox(
                          height: 20,
                          width: 20,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : Text('Passer à ${plan.label}'),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// Historique des achats avec statut ; les paiements en attente peuvent être
/// revérifiés (utile quand l'utilisateur a payé mais n'a pas attendu la
/// confirmation).
class _PaymentsHistory extends ConsumerWidget {
  const _PaymentsHistory({required this.payments});

  final List<PaymentRecord> payments;

  static const _statusLabels = <String, String>{
    'pending': 'En attente',
    'paid': 'Payé',
    'failed': 'Échoué',
    'cancelled': 'Annulé',
  };

  Future<void> _recheck(
    BuildContext context,
    WidgetRef ref,
    PaymentRecord payment,
  ) async {
    final paid = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (context) => _PaymentWaitDialog(paymentId: payment.id),
    );
    ref.invalidate(paymentsProvider);
    ref.invalidate(quotaProvider);
    if (paid == true && context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Paiement confirmé. Merci !')),
      );
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text('Historique des paiements',
            style: theme.textTheme.titleMedium),
        const SizedBox(height: 8),
        Card(
          child: Column(
            children: <Widget>[
              for (final payment in payments)
                ListTile(
                  dense: true,
                  leading: Icon(
                    payment.isPaid
                        ? Icons.check_circle_outline
                        : payment.isPending
                            ? Icons.hourglass_top_outlined
                            : Icons.cancel_outlined,
                    color: payment.isPaid
                        ? Colors.green
                        : payment.isPending
                            ? Colors.orange
                            : Theme.of(context).colorScheme.error,
                  ),
                  title: Text(
                      'Forfait ${payment.tierTarget} — ${formatFcfa(payment.amountXof.toDouble())}'),
                  subtitle: Text(_statusLabels[payment.status] ?? payment.status),
                  trailing: payment.isPending
                      ? TextButton(
                          onPressed: () => _recheck(context, ref, payment),
                          child: const Text('Vérifier'),
                        )
                      : null,
                ),
            ],
          ),
        ),
      ],
    );
  }
}

/// Dialogue de suivi du paiement : interroge le serveur toutes les 4 s jusqu'à
/// confirmation (payé/échoué) ou expiration (~3 min). Se ferme avec `true`
/// quand le paiement est confirmé, `false` sinon.
class _PaymentWaitDialog extends ConsumerStatefulWidget {
  const _PaymentWaitDialog({required this.paymentId});

  final String paymentId;

  @override
  ConsumerState<_PaymentWaitDialog> createState() => _PaymentWaitDialogState();
}

class _PaymentWaitDialogState extends ConsumerState<_PaymentWaitDialog> {
  Timer? _timer;
  bool _done = false;
  String? _failure;

  @override
  void initState() {
    super.initState();
    _poll();
    _timer = Timer.periodic(const Duration(seconds: 4), (_) => _poll());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _poll() async {
    if (_done || !mounted) return;
    final status = await ref
        .read(subscriptionRepositoryProvider)
        .getPaymentStatus(widget.paymentId);
    if (!mounted || status == null) return;
    if (status.isPaid) {
      _finish(true);
    } else if (!status.isPending) {
      setState(() => _failure = 'Le paiement a échoué ou a été annulé.');
      _timer?.cancel();
    }
  }

  void _finish(bool paid) {
    if (_done) return;
    _done = true;
    _timer?.cancel();
    if (mounted) Navigator.of(context).pop(paid);
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(_failure == null ? 'Paiement en cours' : 'Paiement non abouti'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          if (_failure == null) ...<Widget>[
            const CircularProgressIndicator(),
            const SizedBox(height: 16),
            const Text(
              'Validez le paiement sur votre téléphone (Orange Money, Moov, '
              'Telecel, Wave…). Cette page se met à jour automatiquement.',
              textAlign: TextAlign.center,
            ),
          ] else ...<Widget>[
            Text(_failure!),
          ],
        ],
      ),
      actions: <Widget>[
        if (_failure != null)
          FilledButton(
            onPressed: () => _finish(false),
            child: const Text('Fermer'),
          )
        else
          TextButton(
            onPressed: () => _finish(false),
            child: const Text('Fermer sans attendre'),
          ),
      ],
    );
  }
}
