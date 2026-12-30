import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/ui.dart';
import '../../core/widgets/company_logo.dart';
import '../../core/info_sheet.dart';
import '../market/market_models.dart';
import '../market/market_providers.dart';
import 'portfolio_allocation_chart.dart';
import 'portfolio_chart.dart';
import 'portfolio_models.dart';
import 'portfolio_providers.dart';
import 'portfolio_pro_tabs.dart';

/// Ouvre l'assistant d'import pleine page et affiche le résultat au retour.
Future<void> _startImport(BuildContext context) async {
  final message = await context.push<String>('/portefeuille/importer');
  if (message != null && context.mounted) {
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(SnackBar(content: Text(message)));
  }
}

/// Onglet « Portefeuille » : valorisation agrégée des positions, chaque
/// position regroupant ses lignes d'achat (lots).
enum _PositionFilter { all, gain, loss }

/// Onglets de la carte du bas : positions ou dividendes.
enum _PortfolioTab { positions, dividends }

/// Instrument détenu : action ou obligation (marché obligataire BRVM).
enum _InstrumentType { stock, bond }

List<BrokerEntry> _sortedBrokers(Iterable<dynamic> brokers) {
  final sorted = brokers
      .whereType<BrokerEntry>()
      .where((broker) => broker.fullName.isNotEmpty)
      .toList();
  sorted.sort(
    (a, b) =>
        normalizeForSearch(a.sigle).compareTo(normalizeForSearch(b.sigle)),
  );
  return sorted;
}

/// Sigle du SGI d'une position. Les noms stockés ne sont pas toujours
/// identiques au registre (« BOA Securities » vs « BOA CAPITAL SECURITIES »,
/// SGI hors registre saisi librement) : correspondance exacte normalisée,
/// puis sous-ensemble de mots, puis initiales dérivées du nom stocké.
String? resolveBrokerSigle(String sgiName, List<BrokerEntry> brokers) {
  final wanted = normalizeForSearch(sgiName).trim();
  if (wanted.isEmpty || wanted == normalizeForSearch('Non affecté')) {
    return null;
  }
  Set<String> tokensOf(String value) => normalizeForSearch(value)
      .replaceAll(RegExp(r'[^a-z0-9]+'), ' ')
      .trim()
      .split(RegExp(r'\s+'))
      .where((token) => token.isNotEmpty)
      .toSet();
  final wantedTokens = tokensOf(sgiName);
  BrokerEntry? tokenMatch;
  for (final broker in brokers) {
    final full = normalizeForSearch(broker.fullName).trim();
    if (full == wanted ||
        normalizeForSearch(broker.name ?? '').trim() == wanted) {
      return broker.sigle;
    }
    final brokerTokens = tokensOf(broker.fullName);
    if (wantedTokens.isNotEmpty &&
        (wantedTokens.containsAll(brokerTokens) ||
            brokerTokens.containsAll(wantedTokens))) {
      tokenMatch ??= broker;
    }
  }
  if (tokenMatch != null) return tokenMatch.sigle;
  return BrokerEntry.deriveSigle(sgiName);
}

class _SgiOption extends StatelessWidget {
  const _SgiOption({required this.broker});

  final BrokerEntry broker;

  @override
  Widget build(BuildContext context) {
    return ListTile(
      dense: true,
      contentPadding: EdgeInsets.zero,
      visualDensity: VisualDensity.compact,
      title: Text(broker.sigle, maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: Text(
        broker.fullName,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
      ),
    );
  }
}

List<Widget> _selectedBrokerItems(
  List<BrokerEntry> brokers,
  String placeholder,
) {
  return <Widget>[
    Text(placeholder, maxLines: 1, overflow: TextOverflow.ellipsis),
    for (final broker in brokers)
      Text(broker.sigle, maxLines: 1, overflow: TextOverflow.ellipsis),
  ];
}

class PortfolioScreen extends ConsumerStatefulWidget {
  const PortfolioScreen({super.key});

  @override
  ConsumerState<PortfolioScreen> createState() => _PortfolioScreenState();
}

class _PortfolioScreenState extends ConsumerState<PortfolioScreen> {
  final _searchController = TextEditingController();
  _PositionFilter _filter = _PositionFilter.all;
  _PortfolioTab _tab = _PortfolioTab.positions;
  int _sectionIndex = 0;

  static const _sectionLabels = <String>[
    'Portefeuille',
    'Analyse IA',
    'Performance',
    'Objectif',
    'Transactions',
  ];

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final hidden = ref.watch(hidePortfolioAmountsProvider);
    final portfolio = ref.watch(portfolioProvider);
    return Scaffold(
      appBar: KoraAppBar(
        title: PopupMenuButton<int>(
          key: const Key('portfolio-section-menu'),
          tooltip: 'Changer de vue du portefeuille',
          onSelected: (v) => setState(() => _sectionIndex = v),
          itemBuilder: (context) => <PopupMenuEntry<int>>[
            for (var i = 0; i < _sectionLabels.length; i++)
              PopupMenuItem<int>(
                value: i,
                child: Row(
                  children: <Widget>[
                    Icon(
                      i == _sectionIndex ? Icons.check : Icons.circle_outlined,
                      size: 16,
                      color: i == _sectionIndex
                          ? Theme.of(context).colorScheme.primary
                          : Colors.transparent,
                    ),
                    const SizedBox(width: 8),
                    Text(_sectionLabels[i]),
                  ],
                ),
              ),
          ],
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              Flexible(
                child: Text(
                  _sectionIndex == 0
                      ? 'Portefeuille'
                      : _sectionLabels[_sectionIndex],
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: Theme.of(
                    context,
                  ).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700),
                ),
              ),
              const Icon(Icons.keyboard_arrow_down, size: 20),
            ],
          ),
        ),
        actions: <Widget>[
          IconButton(
            tooltip: hidden ? 'Afficher les montants' : 'Masquer les montants',
            onPressed: () =>
                ref.read(hidePortfolioAmountsProvider.notifier).state = !hidden,
            icon: Icon(
              hidden
                  ? Icons.visibility_off_outlined
                  : Icons.visibility_outlined,
            ),
          ),
          const _SgiFilterDropdown(),
          IconButton(
            tooltip: 'Importer un document SGI',
            onPressed: () => _startImport(context),
            icon: const Icon(Icons.upload_file),
          ),
          IconButton(
            tooltip: 'Ajouter une opération',
            onPressed: () => context.push('/portefeuille/form'),
            icon: const Icon(Icons.add),
          ),
        ],
      ),
      body: _sectionIndex == 0
          ? portfolio.when(
              skipLoadingOnReload: true,
              loading: () => const LoadingView(),
              error: (error, _) => ErrorView(
                message: 'Impossible de charger votre portefeuille.\n$error',
                onRetry: () => ref.invalidate(portfolioProvider),
              ),
              data: (data) {
                final query = normalizeForSearch(_searchController.text.trim());
                final visible = data.positions.where((position) {
                  if (_filter == _PositionFilter.gain &&
                      (position.gainLossPct ?? 0) <= 0) {
                    return false;
                  }
                  if (_filter == _PositionFilter.loss &&
                      (position.gainLossPct ?? 0) >= 0) {
                    return false;
                  }
                  if (query.isEmpty) return true;
                  return normalizeForSearch(position.symbol).contains(query) ||
                      normalizeForSearch(position.sgi).contains(query);
                }).toList();
                final visibleDividends = data.dividends.where((dividend) {
                  if (query.isEmpty) return true;
                  return normalizeForSearch(dividend.symbol).contains(query) ||
                      normalizeForSearch(dividend.sgi).contains(query);
                }).toList();
                return RefreshIndicator(
                  onRefresh: () async => ref.invalidate(portfolioProvider),
                  child: ListView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.all(16),
                    children: <Widget>[
                      _SummaryCard(summary: data.summary, hidden: hidden),
                      const SizedBox(height: 16),
                      const PortfolioHistoryChart(),
                      const SizedBox(height: 16),
                      PortfolioAllocationChart(data: data),
                      if (data.analytics != null &&
                          data
                              .analytics!
                              .sectorBreakdown
                              .isNotEmpty) ...<Widget>[
                        const SizedBox(height: 16),
                        _PortfolioAnalyticsCard(
                          analytics: data.analytics!,
                          hidden: hidden,
                        ),
                      ],
                      const SizedBox(height: 16),
                      _buildHoldingsCard(data, visible, visibleDividends),
                    ],
                  ),
                );
              },
            )
          : switch (_sectionIndex) {
              1 => const ProPortfolioTabScaffold(child: PortfolioAiScoreTab()),
              2 => const ProPortfolioTabScaffold(
                child: PortfolioPerformanceTab(),
              ),
              3 => const ProPortfolioTabScaffold(child: PortfolioGoalTab()),
              4 => const ProPortfolioTabScaffold(
                child: PortfolioTransactionsTab(),
              ),
              _ => const SizedBox.shrink(),
            },
    );
  }

  /// Section du bas : recherche, filtres et listes Positions / Dividendes —
  /// à nu (sans carte englobante) pour éviter l'imbrication carte-dans-carte.
  Widget _buildHoldingsCard(
    PortfolioData data,
    List<Position> visible,
    List<DividendEntry> visibleDividends,
  ) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          'Titres détenus',
          style: theme.textTheme.titleMedium?.copyWith(
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: 12),
        SegmentedButton<_PortfolioTab>(
          segments: const <ButtonSegment<_PortfolioTab>>[
            ButtonSegment<_PortfolioTab>(
              value: _PortfolioTab.positions,
              label: Text('Positions'),
              icon: Icon(Icons.pie_chart_outline),
            ),
            ButtonSegment<_PortfolioTab>(
              value: _PortfolioTab.dividends,
              label: Text('Dividendes'),
              icon: Icon(Icons.payments_outlined),
            ),
          ],
          selected: <_PortfolioTab>{_tab},
          onSelectionChanged: (selection) {
            setState(() => _tab = selection.first);
          },
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _searchController,
          decoration: const InputDecoration(
            prefixIcon: Icon(Icons.search),
            hintText: 'Rechercher un titre ou une SGI',
            border: OutlineInputBorder(),
          ),
          onChanged: (_) => setState(() {}),
        ),
        // Les filtres gains/pertes ne s'appliquent pas aux dividendes.
        if (_tab == _PortfolioTab.positions) ...<Widget>[
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            children: <Widget>[
              ChoiceChip(
                label: const Text('Tous'),
                selected: _filter == _PositionFilter.all,
                onSelected: (_) =>
                    setState(() => _filter = _PositionFilter.all),
              ),
              ChoiceChip(
                label: const Text('Gains'),
                selected: _filter == _PositionFilter.gain,
                onSelected: (_) =>
                    setState(() => _filter = _PositionFilter.gain),
              ),
              ChoiceChip(
                label: const Text('Pertes'),
                selected: _filter == _PositionFilter.loss,
                onSelected: (_) =>
                    setState(() => _filter = _PositionFilter.loss),
              ),
            ],
          ),
        ],
        const SizedBox(height: 12),
        if (_tab == _PortfolioTab.positions)
          ..._buildPositions(data, visible)
        else
          ..._buildDividends(data, visibleDividends),
      ],
    );
  }

  List<Widget> _buildPositions(PortfolioData data, List<Position> visible) {
    if (visible.isEmpty) {
      return <Widget>[
        EmptyView(
          message: data.positions.isEmpty
              ? 'Votre portefeuille est vide.'
              : 'Aucune position ne correspond aux filtres.',
          icon: Icons.pie_chart_outline,
          onRetry: data.positions.isEmpty
              ? () => ref.invalidate(portfolioProvider)
              : null,
        ),
      ];
    }
    final stocks = visible.where((p) => p.assetType != 'bond').toList();
    final bonds = visible.where((p) => p.assetType == 'bond').toList();
    if (bonds.isEmpty) {
      return <Widget>[
        ...visible.map((position) => _PositionCard(position: position)),
      ];
    }
    return <Widget>[
      if (stocks.isNotEmpty) ...<Widget>[
        const _AssetTypeHeader('Actions'),
        ...stocks.map((position) => _PositionCard(position: position)),
      ],
      const _AssetTypeHeader('Obligations'),
      ...bonds.map((position) => _PositionCard(position: position)),
    ];
  }

  List<Widget> _buildDividends(
    PortfolioData data,
    List<DividendEntry> visibleDividends,
  ) {
    if (visibleDividends.isEmpty) {
      return <Widget>[
        EmptyView(
          message: data.dividends.isEmpty
              ? 'Aucun dividende enregistré.'
              : 'Aucun dividende ne correspond à la recherche.',
          icon: Icons.payments_outlined,
        ),
      ];
    }
    return <Widget>[
      ...visibleDividends.map((dividend) => _DividendCard(dividend: dividend)),
    ];
  }
}

/// Petit badge « Coupon » sur les paiements d'obligations.
class _CouponBadge extends StatelessWidget {
  const _CouponBadge();

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
      decoration: BoxDecoration(
        color: colors.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: colors.outlineVariant),
      ),
      child: Text(
        'Coupon',
        style: Theme.of(
          context,
        ).textTheme.labelSmall?.copyWith(color: colors.muted),
      ),
    );
  }
}

/// En-tête de section du portefeuille (« Actions » / « Obligations »).
class _AssetTypeHeader extends StatelessWidget {
  const _AssetTypeHeader(this.label);

  final String label;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: 8, bottom: 4),
      child: Text(
        label,
        style: theme.textTheme.labelLarge?.copyWith(
          color: theme.colorScheme.muted,
        ),
      ),
    );
  }
}

/// Filtre SGI compact dans la barre d'action : libellé « SGI » suivi d'une
/// liste déroulante des courtiers présents dans le portefeuille (positions
/// ou dividendes). Sélection affichée en forme courte (« Tous » / sigle) ;
/// le menu garde la présentation détaillée (sigle + nom complet).
class _SgiFilterDropdown extends ConsumerWidget {
  const _SgiFilterDropdown();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final selected = ref.watch(portfolioSgiFilterProvider);
    final breakdown =
        ref.watch(portfolioProvider).valueOrNull?.sgiBreakdown ??
        const <SgiSummary>[];
    final brokers = _sortedBrokers(
      breakdown.map(
        (summary) =>
            BrokerEntry(raw: const <String, dynamic>{}, name: summary.sgi),
      ),
    );
    // La valeur sélectionnée doit toujours figurer dans les items, sinon le
    // DropdownButton jette une assertion (ex. courtier dont le dernier lot
    // vient d'être supprimé alors que le filtre pointe dessus).
    final missingSelected =
        selected != null && brokers.every((broker) => broker.name != selected);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Text(
          'SGI',
          style: Theme.of(context).textTheme.bodySmall?.copyWith(
            color: Theme.of(context).colorScheme.muted,
          ),
        ),
        const SizedBox(width: 4),
        DropdownButtonHideUnderline(
          child: DropdownButton<String?>(
            value: selected,
            isDense: true,
            itemHeight: 72,
            hint: const Text('Tous'),
            selectedItemBuilder: (context) => <Widget>[
              const _ShortBrokerLabel(text: 'Tous'),
              for (final broker in brokers)
                _ShortBrokerLabel(text: broker.sigle),
              if (missingSelected) _ShortBrokerLabel(text: selected),
            ],
            items: <DropdownMenuItem<String?>>[
              const DropdownMenuItem<String?>(
                value: null,
                child: Text('Tous les SGI'),
              ),
              for (final broker in brokers)
                DropdownMenuItem<String?>(
                  value: broker.name as String,
                  child: _SgiOption(broker: broker),
                ),
              if (missingSelected)
                DropdownMenuItem<String?>(
                  value: selected,
                  child: Text(selected),
                ),
            ],
            onChanged: (value) {
              ref.read(portfolioSgiFilterProvider.notifier).state = value;
            },
          ),
        ),
      ],
    );
  }
}

/// Étiquette courte et bornée pour la sélection affichée dans l'AppBar.
class _ShortBrokerLabel extends StatelessWidget {
  const _ShortBrokerLabel({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 96),
      child: Text(text, maxLines: 1, overflow: TextOverflow.ellipsis),
    );
  }
}

class _SummaryCard extends StatelessWidget {
  const _SummaryCard({required this.summary, this.hidden = false});

  final PortfolioSummary summary;
  final bool hidden;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final total = summary.totalGainLossFcfa;
    final totalColor = total == null || total == 0
        ? colors.neutral
        : (total > 0 ? colors.gain : colors.loss);
    final latent = summary.gainLossFcfa;
    final latentColor = latent == null || latent == 0
        ? colors.neutral
        : (latent > 0 ? colors.gain : colors.loss);

    return TweenAnimationBuilder<double>(
      duration: const Duration(milliseconds: 350),
      curve: Curves.easeOutCubic,
      tween: Tween<double>(begin: 0, end: 1),
      builder: (context, animation, child) {
        return Opacity(
          opacity: animation,
          child: Transform.translate(
            offset: Offset(0, 10 * (1 - animation)),
            child: child,
          ),
        );
      },
      child: Card(
        clipBehavior: Clip.antiAlias,
        child: Container(
          padding: const EdgeInsets.all(20),
          decoration: BoxDecoration(
            gradient: LinearGradient(
              begin: Alignment.topLeft,
              end: Alignment.bottomRight,
              colors: <Color>[
                colors.primary.withValues(alpha: 0.14),
                colors.surface,
              ],
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Row(
                children: <Widget>[
                  Container(
                    width: 38,
                    height: 38,
                    decoration: BoxDecoration(
                      color: colors.primary.withValues(alpha: 0.12),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Icon(
                      Icons.account_balance_wallet_outlined,
                      size: 20,
                      color: colors.primary,
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          'Valeur actuelle',
                          style: theme.textTheme.titleSmall,
                        ),
                        Text(
                          'Valeur marchande de vos titres',
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: colors.muted,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              if (hidden)
                Text(
                  '••••••',
                  style: priceTextStyle(theme.textTheme.headlineSmall, colors),
                )
              else
                PriceText(
                  summary.totalValueFcfa,
                  style: theme.textTheme.headlineSmall,
                ),
              const SizedBox(height: 20),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  color: totalColor.withValues(alpha: 0.09),
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: totalColor.withValues(alpha: 0.24)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        Expanded(
                          child: Text(
                            'Performance globale',
                            style: theme.textTheme.labelLarge,
                          ),
                        ),
                        if (!hidden) VariationChip(summary.totalGainLossPct),
                      ],
                    ),
                    const SizedBox(height: 4),
                    Text(
                      hidden ? '••••••' : formatSignedFcfa(total),
                      style: theme.textTheme.titleLarge?.copyWith(
                        color: totalColor,
                        fontWeight: FontWeight.bold,
                        fontFeatures: const <FontFeature>[
                          FontFeature.tabularFigures(),
                        ],
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      'Dividendes + gain/perte latent(e)',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: colors.muted,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 16),
              _SummaryMetricRow(
                icon: Icons.shopping_bag_outlined,
                label: 'Coût d’achat',
                value: hidden ? '••••••' : formatFcfa(summary.totalCostFcfa),
              ),
              const SizedBox(height: 8),
              _SummaryMetricRow(
                icon: Icons.show_chart,
                label: 'Gain/Perte latent(e)',
                value: hidden
                    ? '••••••'
                    : '${formatSignedFcfa(latent)} (${formatPercent(summary.gainLossPct)})',
                color: latentColor,
              ),
              const SizedBox(height: 8),
              _SummaryMetricRow(
                icon: Icons.payments_outlined,
                label: 'Dividendes perçus',
                value: hidden ? '••••••' : formatFcfa(summary.dividendsFcfa),
                color: colors.tertiary,
              ),
              const SizedBox(height: 8),
              _SummaryMetricRow(
                icon: Icons.pie_chart_outline,
                label: 'Positions',
                value: '${summary.positionsCount ?? '—'}',
              ),
              const SizedBox(height: 8),
              _SummaryMetricRow(
                icon: Icons.today_outlined,
                label: 'Performance du jour',
                value: hidden
                    ? '••••••'
                    : '${formatSignedFcfa(summary.gainLossTodayFcfa)} (${formatPercent(summary.gainLossTodayPct)})',
                color: (summary.gainLossTodayFcfa ?? 0) >= 0
                    ? colors.gain
                    : colors.loss,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Carte d'analyse de diversification, concentration et rendement de dividendes.
class _PortfolioAnalyticsCard extends StatelessWidget {
  const _PortfolioAnalyticsCard({required this.analytics, this.hidden = false});

  final PortfolioAnalytics analytics;
  final bool hidden;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final a = analytics;

    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    'Diversification & rendement',
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Comprendre ces indicateurs',
                  visualDensity: VisualDensity.compact,
                  icon: Icon(Icons.help_outline, size: 18, color: colors.muted),
                  onPressed: () => showInfoSheet(
                    context,
                    title: 'Diversification et risque du portefeuille',
                    body:
                        '• Concentration : poids de votre plus grosse ligne (top 1) et de vos 3 plus grosses '
                        'lignes (top 3). Au-delà de 35 % sur un titre ou 75 % sur trois, le risque spécifique est élevé.\n\n'
                        '• Rendement dividende estimé : dividendes annuels théoriques des titres détenus '
                        '(dernier dividende publié × quantité) rapportés à la valeur actuelle du portefeuille. '
                        'Il diffère des dividendes effectivement perçus et n’est pas garanti.',
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                if (a.concentrationLabel != null)
                  StatChip(
                    label: 'Profil de concentration',
                    value: a.concentrationLabel!,
                  ),
                if (a.top1WeightPct != null)
                  StatChip(
                    label: 'Poids 1re ligne',
                    value:
                        '${formatAmount(a.top1WeightPct)} %${a.topPositionSymbol != null ? ' (${a.topPositionSymbol})' : ''}',
                  ),
                if (a.estDividendYieldPct != null)
                  StatChip(
                    label: 'Rendement div. estimé',
                    value: hidden
                        ? '•••'
                        : '${formatAmount(a.estDividendYieldPct)} %',
                  ),
                if (!hidden && (a.estAnnualDividendsFcfa ?? 0) > 0)
                  StatChip(
                    label: 'Dividendes annuels visés',
                    value: '~${formatCompactFcfa(a.estAnnualDividendsFcfa)}',
                  ),
              ],
            ),
            if (a.sectorBreakdown.isNotEmpty) ...<Widget>[
              const SizedBox(height: 14),
              Text(
                'Répartition sectorielle',
                style: theme.textTheme.labelLarge?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 8),
              for (final s in a.sectorBreakdown.take(6))
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Row(
                        children: <Widget>[
                          Expanded(
                            child: Text(
                              s.sector,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: theme.textTheme.bodySmall,
                            ),
                          ),
                          Text(
                            '${formatAmount(s.weightPct)} %',
                            style: theme.textTheme.bodySmall?.copyWith(
                              fontWeight: FontWeight.w600,
                              fontFeatures: const <FontFeature>[
                                FontFeature.tabularFigures(),
                              ],
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 4),
                      ClipRRect(
                        borderRadius: BorderRadius.circular(4),
                        child: LinearProgressIndicator(
                          value: (s.weightPct / 100).clamp(0.0, 1.0),
                          minHeight: 6,
                          color: colors.primary,
                          backgroundColor: colors.outlineVariant.withValues(
                            alpha: 0.4,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
            ],
          ],
        ),
      ),
    );
  }
}

class _SummaryMetricRow extends StatelessWidget {
  const _SummaryMetricRow({
    required this.icon,
    required this.label,
    required this.value,
    this.color,
  });

  final IconData icon;
  final String label;
  final String value;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: colors.surface.withValues(alpha: 0.68),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
          color: colors.outlineVariant.withValues(alpha: 0.55),
        ),
      ),
      child: Row(
        children: <Widget>[
          Icon(icon, size: 18, color: color ?? colors.muted),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: theme.textTheme.bodyMedium?.copyWith(color: colors.muted),
            ),
          ),
          const SizedBox(width: 12),
          Flexible(
            child: Text(
              value,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              textAlign: TextAlign.end,
              style: theme.textTheme.titleSmall?.copyWith(
                color: color ?? colors.onSurface,
                fontWeight: FontWeight.w600,
                fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Carte de position dépliable : résumé agrégé + liste des lots d'achat.
class _PositionCard extends ConsumerStatefulWidget {
  const _PositionCard({required this.position});

  final Position position;

  @override
  ConsumerState<_PositionCard> createState() => _PositionCardState();
}

class _PositionCardState extends ConsumerState<_PositionCard> {
  bool _expanded = false;

  Position get position => widget.position;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final lots = position.lots;
    final isBond = position.assetType == 'bond';
    // Sigle du SGI (ex. « BCS » pour BOA Capital Securities) : affiché en
    // bout de ligne d'achat, la ligne de sous-titre portant désormais le nom
    // de la société.
    final brokers =
        ref.watch(brokersProvider).valueOrNull ?? const <BrokerEntry>[];
    final sgiSigle = resolveBrokerSigle(position.sgi, brokers);
    final subtitle = (position.companyName ?? '').trim();
    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      clipBehavior: Clip.antiAlias,
      child: Column(
        children: <Widget>[
          InkWell(
            onTap: () => setState(() => _expanded = !_expanded),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 10, 10, 10),
              child: Row(
                children: <Widget>[
                  // Logo société (action) ou icône banque teintée
                  // (obligation) ; un tap ouvre la fiche du titre.
                  GestureDetector(
                    onTap: () => context.push(
                      isBond
                          ? '/marche/obligation/${position.symbol}'
                          : '/marche/symbol/${position.symbol}',
                    ),
                    child: isBond
                        ? Container(
                            width: 42,
                            height: 42,
                            decoration: BoxDecoration(
                              color: colors.tertiary.withValues(alpha: 0.14),
                              borderRadius: BorderRadius.circular(12),
                            ),
                            child: Icon(
                              Icons.account_balance_outlined,
                              size: 20,
                              color: colors.tertiary,
                            ),
                          )
                        : CompanyLogo(symbol: position.symbol, size: 42),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: <Widget>[
                        Text(
                          position.symbol,
                          style: theme.textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          subtitle.isNotEmpty ? subtitle : position.sgi,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: theme.textTheme.labelSmall?.copyWith(
                            color: colors.muted,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          <String>[
                            if (position.quantity != null)
                              '${formatAmount(position.quantity)} titres',
                            if (position.avgBuyPrice != null)
                              'achat moy. ${formatFcfa(position.avgBuyPrice)}',
                            ?sgiSigle,
                          ].join(' · '),
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: colors.muted,
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: <Widget>[
                      PriceText(
                        position.currentPrice,
                        style: theme.textTheme.titleSmall,
                      ),
                      const SizedBox(height: 4),
                      VariationChip(position.gainLossPct),
                      const SizedBox(height: 4),
                      Text(
                        formatSignedFcfa(position.gainLossFcfa),
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: (position.gainLossFcfa ?? 0) < 0
                              ? colors.loss
                              : colors.gain,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(width: 2),
                  _ExpandChevron(expanded: _expanded, lotsCount: lots.length),
                ],
              ),
            ),
          ),
          AnimatedCrossFade(
            firstChild: const SizedBox(width: double.infinity),
            secondChild: _LotsPanel(position: position),
            crossFadeState: _expanded
                ? CrossFadeState.showSecond
                : CrossFadeState.showFirst,
            duration: const Duration(milliseconds: 200),
          ),
        ],
      ),
    );
  }
}

/// Pastille d'expansion : chevron animé + nombre de lots.
class _ExpandChevron extends StatelessWidget {
  const _ExpandChevron({required this.expanded, required this.lotsCount});

  final bool expanded;
  final int lotsCount;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Column(
      mainAxisAlignment: MainAxisAlignment.center,
      children: <Widget>[
        AnimatedRotation(
          turns: expanded ? 0.5 : 0,
          duration: const Duration(milliseconds: 200),
          child: Icon(Icons.expand_more, size: 20, color: colors.muted),
        ),
        Text(
          '$lotsCount lot${lotsCount > 1 ? 's' : ''}',
          style: theme.textTheme.labelSmall?.copyWith(color: colors.muted),
        ),
      ],
    );
  }
}

/// Contenu déplié : lots + action « Tout supprimer ».
class _LotsPanel extends ConsumerWidget {
  const _LotsPanel({required this.position});

  final Position position;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    final lots = position.lots;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Divider(height: 1, color: theme.colorScheme.outlineVariant),
        if (lots.isEmpty)
          Padding(
            padding: const EdgeInsets.all(16),
            child: Text(
              'Aucun lot détaillé.',
              style: theme.textTheme.bodyMedium?.copyWith(
                color: theme.colorScheme.muted,
              ),
            ),
          )
        else
          for (final lot in lots) _LotRow(lot: lot),
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
          child: Align(
            alignment: Alignment.centerRight,
            child: TextButton.icon(
              onPressed: () => _confirmDeleteSymbol(context, ref),
              icon: Icon(
                Icons.delete_forever_outlined,
                size: 18,
                color: theme.colorScheme.loss,
              ),
              label: Text(
                'Tout supprimer',
                style: TextStyle(color: theme.colorScheme.loss),
              ),
            ),
          ),
        ),
      ],
    );
  }

  Future<void> _confirmDeleteSymbol(BuildContext context, WidgetRef ref) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('Supprimer ${position.symbol} ?'),
        content: const Text(
          'Toutes les lignes d’achat de ce titre seront retirées du portefeuille.',
        ),
        actions: <Widget>[
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Tout supprimer'),
          ),
        ],
      ),
    );
    if (confirmed == true) {
      await ref.read(portfolioProvider.notifier).deleteSymbol(position.symbol);
    }
  }
}

class _LotRow extends ConsumerWidget {
  const _LotRow({required this.lot});

  final Lot lot;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: <Widget>[
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  '${formatAmount(lot.quantity)} titres @ ${formatFcfa(lot.buyPrice)}',
                  style: theme.textTheme.bodyMedium,
                ),
                if (lot.buyDate != null)
                  Text(
                    lot.buyDate!,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: theme.colorScheme.muted,
                    ),
                  ),
              ],
            ),
          ),
          IconButton(
            tooltip: 'Modifier le lot',
            icon: const Icon(Icons.edit_outlined, size: 18),
            onPressed: () => _editLot(context, ref, lot),
          ),
          IconButton(
            tooltip: 'Supprimer le lot',
            icon: Icon(
              Icons.delete_outline,
              size: 18,
              color: theme.colorScheme.loss,
            ),
            onPressed: () => _confirmDeleteLot(context, ref, lot),
          ),
        ],
      ),
    );
  }

  Future<void> _editLot(BuildContext context, WidgetRef ref, Lot lot) async {
    await showDialog<void>(
      context: context,
      builder: (context) => _EditLotDialog(lot: lot),
    );
  }

  Future<void> _confirmDeleteLot(
    BuildContext context,
    WidgetRef ref,
    Lot lot,
  ) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Supprimer ce lot ?'),
        content: const Text(
          'Cette ligne d’achat sera retirée de votre portefeuille.',
        ),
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
    if (confirmed == true && lot.id != null) {
      await ref.read(portfolioProvider.notifier).deleteLot(lot.id!);
    }
  }
}

/// Dialogue de modification d'un lot : prix, quantité, date d'achat.
class _EditLotDialog extends ConsumerStatefulWidget {
  const _EditLotDialog({required this.lot});

  final Lot lot;

  @override
  ConsumerState<_EditLotDialog> createState() => _EditLotDialogState();
}

class _EditLotDialogState extends ConsumerState<_EditLotDialog> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _priceController;
  late final TextEditingController _quantityController;
  DateTime? _buyDate;
  bool _saving = false;
  String? _error;
  late String _sgi;

  @override
  void initState() {
    super.initState();
    _sgi = widget.lot.sgi;
    _priceController = TextEditingController(
      text: widget.lot.buyPrice?.toString() ?? '',
    );
    _quantityController = TextEditingController(
      text: widget.lot.quantity?.toString() ?? '',
    );
    if (widget.lot.buyDate != null) {
      _buyDate = DateTime.tryParse(widget.lot.buyDate!);
    }
  }

  @override
  void dispose() {
    _priceController.dispose();
    _quantityController.dispose();
    super.dispose();
  }

  Future<void> _pickDate() async {
    final picked = await showDatePicker(
      context: context,
      initialDate: _buyDate ?? DateTime.now(),
      firstDate: DateTime(1998), // Création de la BRVM.
      lastDate: DateTime.now(),
      locale: const Locale('fr', 'FR'),
    );
    if (picked != null) setState(() => _buyDate = picked);
  }

  Future<void> _save() async {
    if (!(_formKey.currentState?.validate() ?? false)) return;
    if (_buyDate == null) {
      setState(() => _error = 'Sélectionnez la date d’achat.');
      return;
    }
    setState(() {
      _error = null;
      _saving = true;
    });
    final lotId = widget.lot.id;
    if (lotId == null) {
      setState(() {
        _saving = false;
        _error = 'Identifiant du lot manquant.';
      });
      return;
    }
    final message = await ref
        .read(portfolioProvider.notifier)
        .updateLot(
          lotId,
          buyPrice: double.parse(_priceController.text.replaceAll(',', '.')),
          buyDate: _buyDate!.toIso8601String().substring(0, 10),
          quantity: double.parse(_quantityController.text.replaceAll(',', '.')),
          sgi: _sgi,
        );
    if (!mounted) return;
    setState(() => _saving = false);
    if (message == null) {
      Navigator.of(context).pop();
    } else {
      setState(() => _error = message);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text('Modifier le lot ${widget.lot.symbol}'),
      // Défilement activé : quand le clavier réduit la hauteur du dialogue,
      // le contenu (4 champs + date) défile au lieu de déborder.
      scrollable: true,
      content: Form(
        key: _formKey,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            Builder(
              builder: (context) {
                final brokers = _sortedBrokers(
                  ref.watch(brokersProvider).valueOrNull ?? const <dynamic>[],
                );
                // La valeur courante doit toujours figurer dans les items,
                // même si la liste des courtiers n'est pas encore chargée —
                // sinon le DropdownButtonFormField lève une assertion.
                final missingCurrent =
                    _sgi != 'Non affecté' &&
                    brokers.every((broker) => broker.name != _sgi);
                return DropdownButtonFormField<String>(
                  initialValue: _sgi,
                  isExpanded: true,
                  itemHeight: 72,
                  selectedItemBuilder: (context) => <Widget>[
                    ..._selectedBrokerItems(brokers, 'Non affecté'),
                    if (missingCurrent)
                      Text(_sgi, maxLines: 1, overflow: TextOverflow.ellipsis),
                  ],
                  decoration: const InputDecoration(
                    labelText: 'SGI',
                    border: OutlineInputBorder(),
                  ),
                  items: <DropdownMenuItem<String>>[
                    const DropdownMenuItem<String>(
                      value: 'Non affecté',
                      child: Text('Non affecté'),
                    ),
                    for (final broker in brokers)
                      DropdownMenuItem<String>(
                        value: broker.name as String,
                        child: _SgiOption(broker: broker),
                      ),
                    if (missingCurrent)
                      DropdownMenuItem<String>(value: _sgi, child: Text(_sgi)),
                  ],
                  onChanged: (value) =>
                      setState(() => _sgi = value ?? 'Non affecté'),
                );
              },
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _priceController,
              keyboardType: const TextInputType.numberWithOptions(
                decimal: true,
              ),
              inputFormatters: <TextInputFormatter>[
                FilteringTextInputFormatter.allow(RegExp(r'[0-9.,]')),
              ],
              decoration: const InputDecoration(
                labelText: 'Prix d’achat (FCFA)',
                border: OutlineInputBorder(),
              ),
              validator: (value) {
                final parsed = double.tryParse(
                  (value ?? '').replaceAll(',', '.'),
                );
                if (parsed == null || parsed <= 0) {
                  return 'Saisissez un prix valide.';
                }
                return null;
              },
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _quantityController,
              keyboardType: const TextInputType.numberWithOptions(
                decimal: true,
              ),
              inputFormatters: <TextInputFormatter>[
                FilteringTextInputFormatter.allow(RegExp(r'[0-9.,]')),
              ],
              decoration: const InputDecoration(
                labelText: 'Quantité',
                border: OutlineInputBorder(),
              ),
              validator: (value) {
                final parsed = double.tryParse(
                  (value ?? '').replaceAll(',', '.'),
                );
                if (parsed == null || parsed <= 0) {
                  return 'Saisissez une quantité valide.';
                }
                return null;
              },
            ),
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: _pickDate,
              icon: const Icon(Icons.calendar_today),
              label: Text(
                _buyDate == null
                    ? 'Date d’achat'
                    : 'Date d’achat : ${_buyDate!.toIso8601String().substring(0, 10)}',
              ),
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
              : const Text('Enregistrer'),
        ),
      ],
    );
  }
}

/// Ligne de dividende : symbole, SGI, date de paiement, montant, avec
/// actions de modification et de suppression.
class _DividendCard extends ConsumerWidget {
  const _DividendCard({required this.dividend});

  final DividendEntry dividend;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 4, 8),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: <Widget>[
            // Logo société (action) ou icône banque teintée (obligation).
            dividend.assetType == 'bond'
                ? Container(
                    width: 38,
                    height: 38,
                    decoration: BoxDecoration(
                      color: colors.tertiary.withValues(alpha: 0.14),
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Icon(
                      Icons.account_balance_outlined,
                      size: 18,
                      color: colors.tertiary,
                    ),
                  )
                : CompanyLogo(symbol: dividend.symbol, size: 38),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Row(
                    mainAxisSize: MainAxisSize.min,
                    children: <Widget>[
                      Flexible(
                        child: Text(
                          dividend.symbol,
                          style: const TextStyle(fontWeight: FontWeight.bold),
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                      if (dividend.assetType == 'bond') ...<Widget>[
                        const SizedBox(width: 6),
                        const _CouponBadge(),
                      ],
                    ],
                  ),
                  const SizedBox(height: 2),
                  Text(
                    dividend.sgi,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: colors.muted,
                    ),
                  ),
                  if (dividend.paymentDate != null) ...<Widget>[
                    const SizedBox(height: 2),
                    Text(
                      'Payé le ${dividend.paymentDate}',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: colors.muted,
                      ),
                    ),
                  ],
                ],
              ),
            ),
            Text(
              formatFcfa(dividend.amount),
              style: theme.textTheme.titleSmall?.copyWith(
                color: colors.tertiary,
                fontWeight: FontWeight.w600,
                fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
              ),
            ),
            IconButton(
              tooltip: 'Modifier le dividende',
              icon: const Icon(Icons.edit_outlined, size: 18),
              onPressed: () => _editDividend(context),
            ),
            IconButton(
              tooltip: 'Supprimer le dividende',
              icon: Icon(Icons.delete_outline, size: 18, color: colors.loss),
              onPressed: () => _confirmDelete(context, ref),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _editDividend(BuildContext context) async {
    await showDialog<void>(
      context: context,
      builder: (context) => _EditDividendDialog(dividend: dividend),
    );
  }

  Future<void> _confirmDelete(BuildContext context, WidgetRef ref) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Supprimer ce dividende ?'),
        content: const Text('Ce dividende sera retiré de votre portefeuille.'),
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
    final id = dividend.id;
    if (confirmed == true && id != null) {
      await ref.read(portfolioProvider.notifier).deleteDividend(id);
    }
  }
}

/// Dialogue de modification d'un dividende : montant, date de paiement, SGI.
class _EditDividendDialog extends ConsumerStatefulWidget {
  const _EditDividendDialog({required this.dividend});

  final DividendEntry dividend;

  @override
  ConsumerState<_EditDividendDialog> createState() =>
      _EditDividendDialogState();
}

class _EditDividendDialogState extends ConsumerState<_EditDividendDialog> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _amountController;
  DateTime? _paymentDate;
  bool _saving = false;
  String? _error;
  late String _sgi;

  @override
  void initState() {
    super.initState();
    _sgi = widget.dividend.sgi;
    _amountController = TextEditingController(
      text: widget.dividend.amount?.toString() ?? '',
    );
    if (widget.dividend.paymentDate != null) {
      _paymentDate = DateTime.tryParse(widget.dividend.paymentDate!);
    }
  }

  @override
  void dispose() {
    _amountController.dispose();
    super.dispose();
  }

  Future<void> _pickDate() async {
    final picked = await showDatePicker(
      context: context,
      initialDate: _paymentDate ?? DateTime.now(),
      firstDate: DateTime(1998), // Création de la BRVM.
      lastDate: DateTime.now(),
      locale: const Locale('fr', 'FR'),
    );
    if (picked != null) setState(() => _paymentDate = picked);
  }

  Future<void> _save() async {
    if (!(_formKey.currentState?.validate() ?? false)) return;
    if (_paymentDate == null) {
      setState(() => _error = 'Sélectionnez la date de paiement.');
      return;
    }
    setState(() {
      _error = null;
      _saving = true;
    });
    final dividendId = widget.dividend.id;
    if (dividendId == null) {
      setState(() {
        _saving = false;
        _error = 'Identifiant du dividende manquant.';
      });
      return;
    }
    final message = await ref
        .read(portfolioProvider.notifier)
        .updateDividend(
          dividendId,
          amount: double.parse(_amountController.text.replaceAll(',', '.')),
          paymentDate: _paymentDate!.toIso8601String().substring(0, 10),
          sgi: _sgi,
        );
    if (!mounted) return;
    setState(() => _saving = false);
    if (message == null) {
      Navigator.of(context).pop();
    } else {
      setState(() => _error = message);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text('Modifier le dividende ${widget.dividend.symbol}'),
      // Défilement activé : quand le clavier réduit la hauteur du dialogue,
      // le contenu défile au lieu de déborder (comme _EditLotDialog).
      scrollable: true,
      content: Form(
        key: _formKey,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            Builder(
              builder: (context) {
                final brokers = _sortedBrokers(
                  ref.watch(brokersProvider).valueOrNull ?? const <dynamic>[],
                );
                // La valeur courante doit toujours figurer dans les items,
                // même si la liste des courtiers n'est pas encore chargée —
                // sinon le DropdownButtonFormField lève une assertion.
                final missingCurrent =
                    _sgi != 'Non affecté' &&
                    brokers.every((broker) => broker.name != _sgi);
                return DropdownButtonFormField<String>(
                  initialValue: _sgi,
                  isExpanded: true,
                  itemHeight: 72,
                  selectedItemBuilder: (context) => <Widget>[
                    ..._selectedBrokerItems(brokers, 'Non affecté'),
                    if (missingCurrent)
                      Text(_sgi, maxLines: 1, overflow: TextOverflow.ellipsis),
                  ],
                  decoration: const InputDecoration(
                    labelText: 'SGI',
                    border: OutlineInputBorder(),
                  ),
                  items: <DropdownMenuItem<String>>[
                    const DropdownMenuItem<String>(
                      value: 'Non affecté',
                      child: Text('Non affecté'),
                    ),
                    for (final broker in brokers)
                      DropdownMenuItem<String>(
                        value: broker.name as String,
                        child: _SgiOption(broker: broker),
                      ),
                    if (missingCurrent)
                      DropdownMenuItem<String>(value: _sgi, child: Text(_sgi)),
                  ],
                  onChanged: (value) =>
                      setState(() => _sgi = value ?? 'Non affecté'),
                );
              },
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _amountController,
              keyboardType: const TextInputType.numberWithOptions(
                decimal: true,
              ),
              inputFormatters: <TextInputFormatter>[
                FilteringTextInputFormatter.allow(RegExp(r'[0-9.,]')),
              ],
              decoration: const InputDecoration(
                labelText: 'Montant du dividende (FCFA)',
                border: OutlineInputBorder(),
              ),
              validator: (value) {
                final parsed = double.tryParse(
                  (value ?? '').replaceAll(',', '.'),
                );
                if (parsed == null || parsed <= 0) {
                  return 'Saisissez un montant valide.';
                }
                return null;
              },
            ),
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: _pickDate,
              icon: const Icon(Icons.calendar_today),
              label: Text(
                _paymentDate == null
                    ? 'Date de paiement'
                    : 'Date de paiement : ${_paymentDate!.toIso8601String().substring(0, 10)}',
              ),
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
              : const Text('Enregistrer'),
        ),
      ],
    );
  }
}

enum _PortfolioEntryType { purchase, dividend }

/// Formulaire d'ajout d'un achat ou d'un dividende.
class PositionFormScreen extends ConsumerStatefulWidget {
  const PositionFormScreen({super.key});

  @override
  ConsumerState<PositionFormScreen> createState() => _PositionFormScreenState();
}

class _PositionFormScreenState extends ConsumerState<PositionFormScreen> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _symbolController;
  late final TextEditingController _priceController;
  late final TextEditingController _quantityController;
  DateTime? _buyDate;
  bool _saving = false;
  String? _error;
  _PortfolioEntryType _entryType = _PortfolioEntryType.purchase;
  _InstrumentType _instrument = _InstrumentType.stock;
  String _sgi = 'Non affecté';

  @override
  void initState() {
    super.initState();
    _symbolController = TextEditingController();
    _priceController = TextEditingController();
    _quantityController = TextEditingController();
  }

  @override
  void dispose() {
    _symbolController.dispose();
    _priceController.dispose();
    _quantityController.dispose();
    super.dispose();
  }

  Future<void> _pickDate() async {
    final picked = await showDatePicker(
      context: context,
      initialDate: _buyDate ?? DateTime.now(),
      firstDate: DateTime(1998), // Création de la BRVM.
      lastDate: DateTime.now(),
      locale: const Locale('fr', 'FR'),
    );
    if (picked != null) setState(() => _buyDate = picked);
  }

  Future<void> _save() async {
    if (!(_formKey.currentState?.validate() ?? false)) return;
    if (_buyDate == null) {
      setState(() {
        _error = _entryType == _PortfolioEntryType.purchase
            ? 'Sélectionnez la date d’achat.'
            : 'Sélectionnez la date de paiement.';
      });
      return;
    }
    setState(() {
      _error = null;
      _saving = true;
    });
    final symbol = _symbolController.text.trim().toUpperCase();
    final amount = double.parse(_priceController.text.replaceAll(',', '.'));
    final entryDate = _buyDate!.toIso8601String().substring(0, 10);
    final notifier = ref.read(portfolioProvider.notifier);
    final message = _entryType == _PortfolioEntryType.purchase
        ? await notifier.addLot(
            symbol,
            amount,
            entryDate,
            double.parse(_quantityController.text.replaceAll(',', '.')),
            sgi: _sgi,
          )
        : await notifier.addDividend(symbol, amount, entryDate, sgi: _sgi);
    if (!mounted) return;
    setState(() => _saving = false);
    if (message == null) {
      context.pop();
    } else {
      setState(() => _error = message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final stockSymbols =
        (ref.watch(palmaresProvider).valueOrNull ?? const <PalmaresStock>[])
            .map((s) => s.symbol)
            .toList();
    final bondSymbols =
        (ref.watch(bondsProvider).valueOrNull ?? const <BondEntry>[])
            .map((b) => b.symbol)
            .toList();
    final knownSymbols = _instrument == _InstrumentType.bond
        ? bondSymbols
        : stockSymbols;
    return Scaffold(
      appBar: const KoraAppBar(title: Text('Ajouter au portefeuille')),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: Form(
            key: _formKey,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                Text(
                  'Type d’opération',
                  style: Theme.of(context).textTheme.labelLarge,
                ),
                const SizedBox(height: 8),
                SegmentedButton<_PortfolioEntryType>(
                  segments: const <ButtonSegment<_PortfolioEntryType>>[
                    ButtonSegment<_PortfolioEntryType>(
                      value: _PortfolioEntryType.purchase,
                      label: Text('Achat'),
                      icon: Icon(Icons.shopping_cart_outlined),
                    ),
                    ButtonSegment<_PortfolioEntryType>(
                      value: _PortfolioEntryType.dividend,
                      label: Text('Dividende'),
                      icon: Icon(Icons.payments_outlined),
                    ),
                  ],
                  selected: <_PortfolioEntryType>{_entryType},
                  onSelectionChanged: (selection) {
                    setState(() => _entryType = selection.first);
                  },
                ),
                const SizedBox(height: 16),
                Text(
                  'Instrument',
                  style: Theme.of(context).textTheme.labelLarge,
                ),
                const SizedBox(height: 8),
                SegmentedButton<_InstrumentType>(
                  segments: const <ButtonSegment<_InstrumentType>>[
                    ButtonSegment<_InstrumentType>(
                      value: _InstrumentType.stock,
                      label: Text('Action'),
                      icon: Icon(Icons.show_chart),
                    ),
                    ButtonSegment<_InstrumentType>(
                      value: _InstrumentType.bond,
                      label: Text('Obligation'),
                      icon: Icon(Icons.account_balance_outlined),
                    ),
                  ],
                  selected: <_InstrumentType>{_instrument},
                  onSelectionChanged: (selection) {
                    setState(() {
                      _instrument = selection.first;
                      _symbolController.clear();
                    });
                  },
                ),
                const SizedBox(height: 16),
                if (knownSymbols.isNotEmpty)
                  Autocomplete<String>(
                    optionsBuilder: (value) {
                      final query = value.text.toUpperCase();
                      if (query.isEmpty) return knownSymbols;
                      return knownSymbols
                          .where((s) => s.contains(query))
                          .toList();
                    },
                    onSelected: (value) => _symbolController.text = value,
                    fieldViewBuilder: (context, fieldController, focusNode, _) {
                      fieldController.text = _symbolController.text;
                      fieldController.addListener(() {
                        _symbolController.text = fieldController.text;
                      });
                      return TextFormField(
                        controller: fieldController,
                        focusNode: focusNode,
                        textCapitalization: TextCapitalization.characters,
                        decoration: InputDecoration(
                          labelText: 'Symbole',
                          hintText: _instrument == _InstrumentType.bond
                              ? 'Ex. FSNLC.O1'
                              : 'Ex. SONATEL',
                          border: const OutlineInputBorder(),
                        ),
                        validator: (value) {
                          final v = value?.trim() ?? '';
                          if (v.isEmpty) return 'Saisissez un symbole.';
                          if (!RegExp(
                            r'^[A-Za-z0-9&.\- ]{1,15}$',
                          ).hasMatch(v)) {
                            return 'Symbole invalide.';
                          }
                          return null;
                        },
                      );
                    },
                  )
                else
                  TextFormField(
                    controller: _symbolController,
                    textCapitalization: TextCapitalization.characters,
                    decoration: const InputDecoration(
                      labelText: 'Symbole',
                      hintText: 'Ex. SONATEL',
                      border: OutlineInputBorder(),
                    ),
                    validator: (value) =>
                        (value == null || value.trim().isEmpty)
                        ? 'Saisissez un symbole.'
                        : null,
                  ),
                const SizedBox(height: 16),
                Builder(
                  builder: (context) {
                    final brokers = _sortedBrokers(
                      ref.watch(brokersProvider).valueOrNull ??
                          const <dynamic>[],
                    );
                    return DropdownButtonFormField<String>(
                      initialValue: _sgi,
                      isExpanded: true,
                      itemHeight: 72,
                      selectedItemBuilder: (context) =>
                          _selectedBrokerItems(brokers, 'Non affecté'),
                      decoration: const InputDecoration(
                        labelText: 'SGI',
                        border: OutlineInputBorder(),
                      ),
                      items: <DropdownMenuItem<String>>[
                        const DropdownMenuItem<String>(
                          value: 'Non affecté',
                          child: Text('Non affecté'),
                        ),
                        for (final broker in brokers)
                          DropdownMenuItem<String>(
                            value: broker.name as String,
                            child: _SgiOption(broker: broker),
                          ),
                      ],
                      onChanged: (value) =>
                          setState(() => _sgi = value ?? 'Non affecté'),
                    );
                  },
                ),
                const SizedBox(height: 16),
                if (_entryType == _PortfolioEntryType.purchase) ...<Widget>[
                  TextFormField(
                    controller: _priceController,
                    keyboardType: const TextInputType.numberWithOptions(
                      decimal: true,
                    ),
                    inputFormatters: <TextInputFormatter>[
                      FilteringTextInputFormatter.allow(RegExp(r'[0-9.,]')),
                    ],
                    decoration: const InputDecoration(
                      labelText: 'Prix d’achat (FCFA)',
                      border: OutlineInputBorder(),
                    ),
                    validator: (value) {
                      final parsed = double.tryParse(
                        (value ?? '').replaceAll(',', '.'),
                      );
                      if (parsed == null || parsed <= 0) {
                        return 'Saisissez un prix valide.';
                      }
                      return null;
                    },
                  ),
                  const SizedBox(height: 16),
                  TextFormField(
                    controller: _quantityController,
                    keyboardType: const TextInputType.numberWithOptions(
                      decimal: true,
                    ),
                    inputFormatters: <TextInputFormatter>[
                      FilteringTextInputFormatter.allow(RegExp(r'[0-9.,]')),
                    ],
                    decoration: const InputDecoration(
                      labelText: 'Quantité',
                      border: OutlineInputBorder(),
                    ),
                    validator: (value) {
                      final parsed = double.tryParse(
                        (value ?? '').replaceAll(',', '.'),
                      );
                      if (parsed == null || parsed <= 0) {
                        return 'Saisissez une quantité valide.';
                      }
                      return null;
                    },
                  ),
                ] else ...<Widget>[
                  TextFormField(
                    controller: _priceController,
                    keyboardType: const TextInputType.numberWithOptions(
                      decimal: true,
                    ),
                    inputFormatters: <TextInputFormatter>[
                      FilteringTextInputFormatter.allow(RegExp(r'[0-9.,]')),
                    ],
                    decoration: InputDecoration(
                      labelText: _instrument == _InstrumentType.bond
                          ? 'Montant du coupon (FCFA)'
                          : 'Montant du dividende (FCFA)',
                      border: const OutlineInputBorder(),
                    ),
                    validator: (value) {
                      final parsed = double.tryParse(
                        (value ?? '').replaceAll(',', '.'),
                      );
                      if (parsed == null || parsed <= 0) {
                        return 'Saisissez un montant valide.';
                      }
                      return null;
                    },
                  ),
                ],
                const SizedBox(height: 16),
                OutlinedButton.icon(
                  onPressed: _pickDate,
                  icon: const Icon(Icons.calendar_today),
                  label: Text(
                    _buyDate == null
                        ? (_entryType == _PortfolioEntryType.purchase
                              ? 'Date d’achat'
                              : 'Date de paiement')
                        : '${_entryType == _PortfolioEntryType.purchase ? 'Date d’achat' : 'Date de paiement'} : ${_buyDate!.toIso8601String().substring(0, 10)}',
                  ),
                ),
                if (_error != null) FormError(message: _error!),
                const SizedBox(height: 24),
                FilledButton(
                  onPressed: _saving ? null : _save,
                  child: _saving
                      ? const SizedBox(
                          height: 20,
                          width: 20,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : Text(
                          _entryType == _PortfolioEntryType.purchase
                              ? 'Ajouter l’achat'
                              : 'Ajouter le dividende',
                        ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
