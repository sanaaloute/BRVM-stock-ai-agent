import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/info_sheet.dart';
import '../../core/ui.dart';
import '../../core/widgets/company_logo.dart';
import 'investor_models.dart';
import 'investor_providers.dart';

/// Calendrier complet des dividendes BRVM : montants nets, statut de paiement,
/// dates ex-dividende et de paiement annoncées + meilleurs rendements courants.
class DividendCalendarScreen extends ConsumerWidget {
  const DividendCalendarScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final async = ref.watch(dividendCalendarProvider);
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: KoraAppBar(
          title: const Text('Dividendes BRVM'),
          actions: <Widget>[
            IconButton(
              tooltip: 'Comprendre',
              icon: const Icon(Icons.help_outline),
              onPressed: () => showInfoSheet(
                context,
                title: 'Dividendes : les dates clés',
                body:
                    '• Date ex-dividende (détachement) : à partir de cette date, l’acheteur de l’action ne touche '
                    'plus le dividende en cours de distribution. Pour le percevoir, il faut détenir le titre avant '
                    'cette date — acheter la veille pour « toucher le dividende » ne crée aucun gain en soi.\n\n'
                    '• Date de paiement (mise en paiement) : versement effectif des fonds par votre SGI.\n\n'
                    '• Montants : dividendes nets d’IRVM (impôt déjà retenu à la source), ajustés des fractionnements.\n\n'
                    '• Statuts : « À venir » (officiel, pas encore payé), « Provisoire » (peut encore changer), '
                    '« Versé » (déjà payé). Les paiements à venir apparaissent en premier, du plus proche au plus lointain.\n\n'
                    '• Rendement : dividende net rapporté au dernier cours connu. Un rendement élevé peut refléter '
                    'une baisse du cours — il n’est jamais garanti d’un exercice sur l’autre.',
              ),
            ),
          ],
          bottom: const TabBar(
            tabs: <Widget>[
              Tab(text: 'Calendrier'),
              Tab(text: 'Meilleurs rendements'),
            ],
          ),
        ),
        body: async.when(
          skipLoadingOnReload: true,
          loading: () => const LoadingView(),
          error: (e, _) => ErrorView(
            message: 'Impossible de charger les dividendes.\n$e',
            onRetry: () => ref.invalidate(dividendCalendarProvider),
          ),
          data: (data) {
            final calendar = (data['upcoming'] as List<dynamic>? ?? const <dynamic>[])
                .map((e) => DividendYieldRow.fromJson(
                    e is Map ? e.cast<String, dynamic>() : const <String, dynamic>{}))
                .toList();
            final top = (data['top_yields'] as List<dynamic>? ?? const <dynamic>[])
                .map((e) => DividendYieldRow.fromJson(
                    e is Map ? e.cast<String, dynamic>() : const <String, dynamic>{}))
                .toList();
            final meta = data['meta'] is Map
                ? (data['meta'] as Map).cast<String, dynamic>()
                : const <String, dynamic>{};
            final nonPayers = (data['non_payeurs'] as List<dynamic>? ?? const <dynamic>[])
                .map((e) => e.toString())
                .where((s) => s.isNotEmpty)
                .toList();
            final notAnnounced = (data['non_annonces'] as List<dynamic>? ?? const <dynamic>[])
                .map((e) => e.toString())
                .where((s) => s.isNotEmpty)
                .toList();
            return TabBarView(
              children: <Widget>[
                _CalendarListView(
                  items: calendar,
                  meta: meta,
                  nonPayers: nonPayers,
                  notAnnounced: notAnnounced,
                  onRefresh: () async =>
                      ref.refresh(dividendCalendarProvider.future),
                ),
                _buildSimpleList(context, ref, top, isCalendar: false),
              ],
            );
          },
        ),
      ),
    );
  }

  static Widget _buildSimpleList(
    BuildContext context,
    WidgetRef ref,
    List<DividendYieldRow> items, {
    required bool isCalendar,
  }) {
    if (items.isEmpty) {
      return EmptyView(
        message: 'Aucun rendement disponible pour le moment.',
        icon: Icons.payments_outlined,
        onRetry: () => ref.invalidate(dividendCalendarProvider),
      );
    }
    return RefreshIndicator(
      onRefresh: () async => ref.refresh(dividendCalendarProvider.future),
      child: ListView.separated(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(16),
        itemCount: items.length,
        separatorBuilder: (_, _) => const SizedBox(height: 10),
        itemBuilder: (_, i) => _DividendCard(row: items[i], isCalendar: false),
      ),
    );
  }
}

class _CalendarListView extends StatelessWidget {
  const _CalendarListView({
    required this.items,
    required this.meta,
    required this.nonPayers,
    required this.notAnnounced,
    required this.onRefresh,
  });

  final List<DividendYieldRow> items;
  final Map<String, dynamic> meta;
  final List<String> nonPayers;
  final List<String> notAnnounced;
  final Future<void> Function() onRefresh;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final fiscalYear = meta['fiscal_year'];
    final paymentYear = meta['payment_year'];
    final netOfTax = meta['net_of_tax'] == true;

    final title = (fiscalYear != null && paymentYear != null)
        ? 'Dividendes de l’exercice $fiscalYear versés en $paymentYear'
        : 'Annonces de dividendes BRVM';
    final subParts = <String>[
      if (netOfTax) 'Montants nets d’IRVM',
      'Rendement recalculé au dernier cours connu',
    ];
    final hasFooter = nonPayers.isNotEmpty || notAnnounced.isNotEmpty;

    return RefreshIndicator(
      onRefresh: onRefresh,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(16),
        children: <Widget>[
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: colors.primaryContainer.withValues(alpha: 0.18),
              borderRadius: BorderRadius.circular(14),
              border: Border.all(
                  color: colors.primary.withValues(alpha: 0.25)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(title,
                    style: theme.textTheme.titleSmall
                        ?.copyWith(fontWeight: FontWeight.w700)),
                const SizedBox(height: 4),
                Text('${subParts.join(' · ')}. À venir d’abord, puis versés.',
                    style: TextStyle(color: colors.muted, fontSize: 11.5)),
              ],
            ),
          ),
          const SizedBox(height: 12),
          if (items.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 24),
              child: Text('Aucun dividende annoncé au calendrier pour le moment.',
                  textAlign: TextAlign.center,
                  style: TextStyle(color: colors.muted)),
            )
          else
            for (var i = 0; i < items.length; i++) ...<Widget>[
              if (i > 0) const SizedBox(height: 10),
              _DividendCard(row: items[i], isCalendar: true),
            ],
          if (hasFooter) ...<Widget>[
            const SizedBox(height: 12),
            Card(
              margin: EdgeInsets.zero,
              child: ExpansionTile(
                title: const Text('Sociétés sans dividende cette année',
                    style:
                        TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600)),
                children: <Widget>[
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        if (nonPayers.isNotEmpty) ...<Widget>[
                          Text('Ne versent pas cette année',
                              style: TextStyle(
                                  fontWeight: FontWeight.w600,
                                  fontSize: 12,
                                  color: colors.muted)),
                          const SizedBox(height: 4),
                          Text(nonPayers.join(', '),
                              style: const TextStyle(fontSize: 12.5)),
                        ],
                        if (nonPayers.isNotEmpty && notAnnounced.isNotEmpty)
                          const SizedBox(height: 10),
                        if (notAnnounced.isNotEmpty) ...<Widget>[
                          Text('Pas encore annoncé ni tranché',
                              style: TextStyle(
                                  fontWeight: FontWeight.w600,
                                  fontSize: 12,
                                  color: colors.muted)),
                          const SizedBox(height: 4),
                          Text(notAnnounced.join(', '),
                              style: const TextStyle(fontSize: 12.5)),
                        ],
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ],
          const SizedBox(height: 8),
        ],
      ),
    );
  }
}

class _DividendCard extends StatelessWidget {
  const _DividendCard({required this.row, required this.isCalendar});

  final DividendYieldRow row;
  final bool isCalendar;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Card(
      margin: EdgeInsets.zero,
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: row.symbol != null
            ? () => context.push('/marche/symbol/${row.symbol}')
            : null,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Row(
            children: <Widget>[
              CompanyLogo(symbol: row.symbol ?? '', size: 40),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(row.symbol ?? row.name ?? '—',
                        style: theme.textTheme.titleSmall
                            ?.copyWith(fontWeight: FontWeight.w700)),
                    if (row.name != null)
                      Text(row.name!,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(color: colors.muted, fontSize: 12)),
                    const SizedBox(height: 4),
                    Text(
                      isCalendar
                          ? <String>[
                              if (row.exDate != null) 'Ex-div. : ${row.exDate}',
                              if (row.paymentDate != null)
                                'Paiement : ${row.paymentDate}',
                            ].join('  ·  ')
                          : <String>[
                              if (row.dividendPerShare != null)
                                'Div./action : ${formatFcfa(row.dividendPerShare)}',
                              if (row.avgYield5yPct != null)
                                'Moy. 5 ans : ${formatAmount(row.avgYield5yPct)} %',
                            ].join('  ·  '),
                      style: TextStyle(color: colors.muted, fontSize: 11.5),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: <Widget>[
                  Text(
                    formatPercent(row.dividendYieldPct),
                    style: theme.textTheme.titleSmall?.copyWith(
                      color: colors.gain,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  if (isCalendar && row.dividendPerShare != null)
                    Text(formatFcfa(row.dividendPerShare),
                        style: TextStyle(fontSize: 11, color: colors.muted)),
                  if (isCalendar && row.statusLabel != null) ...<Widget>[
                    const SizedBox(height: 4),
                    _StatusBadge(
                      label: row.statusLabel!,
                      status: row.status,
                    ),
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

class _StatusBadge extends StatelessWidget {
  const _StatusBadge({required this.label, this.status});

  final String label;
  final String? status;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final Color fg = switch (status) {
      'upcoming' => colors.primary,
      'provisional' => const Color(0xFFB26A00),
      _ => colors.muted,
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
      decoration: BoxDecoration(
        color: fg.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Text(
        label,
        style: TextStyle(fontSize: 10, fontWeight: FontWeight.w600, color: fg),
      ),
    );
  }
}
