import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/config.dart';
import '../../core/format.dart';
import '../../core/info_sheet.dart';
import '../../core/json_utils.dart';
import '../../core/providers.dart';
import '../../core/ui.dart';
import '../chat/chat_providers.dart';
import 'market_providers.dart';

class ComparisonRow {
  const ComparisonRow({
    required this.key,
    required this.label,
    required this.section,
    required this.display,
    this.bestSymbol,
  });

  factory ComparisonRow.fromJson(Map<String, dynamic> json) {
    final disp = asMap(json['display']);
    return ComparisonRow(
      key: asString(json['key']) ?? '',
      label: asString(json['label']) ?? '',
      section: asString(json['section']) ?? '',
      display: <String, String>{
        for (final e in disp.entries) e.key: e.value?.toString() ?? '—',
      },
      bestSymbol: asString(json['best_symbol']),
    );
  }

  final String key;
  final String label;
  final String section;
  final Map<String, String> display;
  final String? bestSymbol;
}

class StockComparison {
  const StockComparison({
    required this.symbols,
    required this.rows,
    this.leader,
    this.conclusion = '',
    this.disclaimer = '',
  });

  factory StockComparison.fromJson(Map<String, dynamic> json) =>
      StockComparison(
        symbols: asStringList(json['symbols']),
        rows: asMapList(json['rows']).map(ComparisonRow.fromJson).toList(),
        leader: asString(json['leader']),
        conclusion: asString(json['conclusion']) ?? '',
        disclaimer: asString(json['disclaimer']) ?? '',
      );

  final List<String> symbols;
  final List<ComparisonRow> rows;
  final String? leader;
  final String conclusion;
  final String disclaimer;
}

final stockCompareProvider = FutureProvider.autoDispose
    .family<StockComparison, String>((ref, csv) async {
      final r = await ref
          .watch(apiClientProvider)
          .get(
            '${AppConfig.apiPrefix}/market/compare',
            queryParameters: <String, dynamic>{'symbols': csv},
          );
      return StockComparison.fromJson(asMap(r.data));
    });

/// Sélection de 2 ou 3 symboles à comparer (provider global testable).
final compareSelectionProvider = StateProvider<List<String>>(
  (ref) => const <String>['SNTS', 'SLBC'],
);

class StockCompareScreen extends ConsumerStatefulWidget {
  const StockCompareScreen({super.key, this.initialSymbol});

  final String? initialSymbol;

  @override
  ConsumerState<StockCompareScreen> createState() => _StockCompareScreenState();
}

class _StockCompareScreenState extends ConsumerState<StockCompareScreen> {
  late List<String> _selected;

  @override
  void initState() {
    super.initState();
    _selected = List<String>.of(ref.read(compareSelectionProvider));
    final init = (widget.initialSymbol ?? '').trim().toUpperCase();
    if (init.isNotEmpty) {
      _selected = <String>[init, if (init != 'SNTS') 'SNTS' else 'SLBC'];
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        ref.read(compareSelectionProvider.notifier).state = List<String>.of(
          _selected,
        );
      }
    });
  }

  void _sync(List<String> next) {
    setState(() => _selected = next);
    ref.read(compareSelectionProvider.notifier).state = List<String>.of(next);
  }

  void _remove(String sym) {
    if (_selected.length <= 2) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Gardez au moins 2 titres à comparer.')),
      );
      return;
    }
    _sync(_selected.where((s) => s != sym).toList());
  }

  Future<void> _addSymbolDialog({int? replaceIndex}) async {
    final picked = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (ctx) {
        var query = '';
        return StatefulBuilder(
          builder: (ctx, setModalState) {
            return Consumer(
              builder: (context, ref, _) {
                final stocksAsync = ref.watch(palmaresProvider);
                final stocks = stocksAsync.valueOrNull ?? const [];
                final q = normalizeForSearch(query);
                final candidates = stocks.where((s) {
                  if (replaceIndex == null && _selected.contains(s.symbol)) {
                    return false;
                  }
                  if (q.isEmpty) return true;
                  return normalizeForSearch(s.symbol).contains(q) ||
                      normalizeForSearch(s.name ?? '').contains(q);
                }).toList();
                return SafeArea(
                  child: Padding(
                    padding: EdgeInsets.only(
                      bottom: MediaQuery.of(ctx).viewInsets.bottom,
                    ),
                    child: SizedBox(
                      height: MediaQuery.of(ctx).size.height * 0.65,
                      child: Column(
                        children: <Widget>[
                          const Padding(
                            padding: EdgeInsets.fromLTRB(16, 0, 16, 8),
                            child: Align(
                              alignment: Alignment.centerLeft,
                              child: Text(
                                'Choisir un titre à comparer',
                                style: TextStyle(
                                  fontWeight: FontWeight.w700,
                                  fontSize: 16,
                                ),
                              ),
                            ),
                          ),
                          Padding(
                            padding: const EdgeInsets.symmetric(horizontal: 16),
                            child: TextField(
                              autofocus: true,
                              decoration: const InputDecoration(
                                hintText: 'Symbole ou nom (ex. BOAC, Sonatel…)',
                                prefixIcon: Icon(Icons.search),
                                isDense: true,
                              ),
                              onChanged: (v) => setModalState(() => query = v),
                            ),
                          ),
                          const SizedBox(height: 8),
                          Expanded(
                            child: stocksAsync.isLoading && stocks.isEmpty
                                ? const Center(
                                    child: CircularProgressIndicator(),
                                  )
                                : candidates.isEmpty
                                ? Center(
                                    child: Text(
                                      stocksAsync.hasError
                                          ? 'Impossible de charger les titres. Réessayez.'
                                          : 'Aucun autre titre trouvé.',
                                    ),
                                  )
                                : ListView.builder(
                                    itemCount: candidates.length,
                                    itemBuilder: (_, i) {
                                      final s = candidates[i];
                                      return ListTile(
                                        dense: true,
                                        title: Text(
                                          s.symbol,
                                          style: const TextStyle(
                                            fontWeight: FontWeight.w700,
                                          ),
                                        ),
                                        subtitle: s.name != null
                                            ? Text(
                                                s.name!,
                                                maxLines: 1,
                                                overflow: TextOverflow.ellipsis,
                                              )
                                            : null,
                                        onTap: () =>
                                            Navigator.of(ctx).pop(s.symbol),
                                      );
                                    },
                                  ),
                          ),
                        ],
                      ),
                    ),
                  ),
                );
              },
            );
          },
        );
      },
    );
    if (picked == null) return;
    if (replaceIndex != null && replaceIndex < _selected.length) {
      if (_selected.contains(picked) && _selected[replaceIndex] != picked) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text('$picked est déjà dans la comparaison.')),
          );
        }
        return;
      }
      final next = List<String>.of(_selected);
      next[replaceIndex] = picked;
      _sync(next);
    } else if (!_selected.contains(picked)) {
      if (_selected.length >= 3) {
        final next = List<String>.of(_selected);
        next[next.length - 1] = picked;
        _sync(next);
      } else {
        _sync(<String>[..._selected, picked]);
      }
    }
  }

  void _askKora(List<String> syms) {
    ref.read(chatDraftProvider.notifier).state =
        'Compare ${syms.join(' et ')} pour un investisseur BRVM : juste valeur et potentiel de hausse, PER/PBR, ROE et marges, endettement, dividendes, puis conclus laquelle est la plus attractive selon le profil.';
    context.go('/chat');
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final csv = _selected.join(',');
    final comp = ref.watch(stockCompareProvider(csv));
    return Scaffold(
      appBar: KoraAppBar(
        title: const Text('Comparer des actions'),
        actions: <Widget>[
          IconButton(
            tooltip: 'Comprendre la comparaison',
            icon: const Icon(Icons.help_outline),
            onPressed: () => showInfoSheet(
              context,
              title: 'Comparer des actions',
              body:
                  'Chaque indicateur est comparé côte à côte : la cellule surlignée en vert est la meilleure valeur (PER/PBR les plus bas, ROE/rendement/potentiel les plus élevés). Un ex æquo ou une case non informative ne désigne personne. La juste valeur et les multiples proviennent de nos modèles locaux sur les derniers comptes disponibles.',
            ),
          ),
        ],
      ),
      body: Column(
        children: <Widget>[
          Container(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 10),
            decoration: BoxDecoration(
              color: theme.cardTheme.color ?? colors.surface,
              border: Border(
                bottom: BorderSide(
                  color: colors.outlineVariant.withValues(alpha: 0.6),
                ),
              ),
            ),
            child: Wrap(
              spacing: 8,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                for (var i = 0; i < _selected.length; i++)
                  InputChip(
                    tooltip: 'Toucher pour remplacer ${_selected[i]}',
                    label: Text(
                      _selected[i],
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    avatar: CircleAvatar(
                      backgroundColor: colors.primary.withValues(alpha: 0.15),
                      child: Text(
                        '${i + 1}',
                        style: TextStyle(fontSize: 11, color: colors.primary),
                      ),
                    ),
                    onPressed: () => _addSymbolDialog(replaceIndex: i),
                    onDeleted: () => _remove(_selected[i]),
                  ),
                if (_selected.length < 3)
                  ActionChip(
                    avatar: const Icon(Icons.add, size: 18),
                    label: const Text('Ajouter'),
                    onPressed: () => _addSymbolDialog(),
                  )
                else
                  Text(
                    'Toucher un titre pour le remplacer',
                    style: TextStyle(
                      fontSize: 12,
                      color: colors.onSurfaceVariant,
                    ),
                  ),
              ],
            ),
          ),
          Expanded(
            child: comp.when(
              skipLoadingOnReload: true,
              loading: () =>
                  const LoadingView(message: 'Comparaison des sociétés…'),
              error: (_, _) => ErrorView(
                message: 'Impossible de comparer ces titres pour le moment.',
                onRetry: () => ref.invalidate(stockCompareProvider(csv)),
              ),
              data: (c) {
                if (c.symbols.length < 2) {
                  return const EmptyView(
                    message: 'Données de comparaison indisponibles.',
                  );
                }
                final sections = <String>[];
                for (final r in c.rows) {
                  if (!sections.contains(r.section)) sections.add(r.section);
                }
                return RefreshIndicator(
                  onRefresh: () async =>
                      ref.invalidate(stockCompareProvider(csv)),
                  child: ListView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
                    children: <Widget>[
                      Card(
                        margin: EdgeInsets.zero,
                        child: Padding(
                          padding: const EdgeInsets.all(16),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: <Widget>[
                              Row(
                                children: <Widget>[
                                  Icon(
                                    Icons.emoji_events_outlined,
                                    size: 20,
                                    color: c.leader != null
                                        ? colors.gain
                                        : colors.muted,
                                  ),
                                  const SizedBox(width: 8),
                                  Expanded(
                                    child: Text(
                                      c.leader != null
                                          ? 'En tête sur les critères : ${c.leader}'
                                          : 'Comparaison équilibrée',
                                      style: theme.textTheme.titleSmall
                                          ?.copyWith(
                                            fontWeight: FontWeight.w800,
                                          ),
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 8),
                              Text(
                                c.conclusion,
                                style: theme.textTheme.bodySmall?.copyWith(
                                  height: 1.45,
                                ),
                              ),
                              const SizedBox(height: 14),
                              SizedBox(
                                width: double.infinity,
                                child: FilledButton.tonalIcon(
                                  onPressed: () => _askKora(c.symbols),
                                  icon: const Icon(
                                    Icons.auto_awesome_outlined,
                                    size: 18,
                                  ),
                                  label: const Text(
                                    'Demander une analyse à Kora',
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 12),
                      for (final sec in sections) ...<Widget>[
                        _SectionComparisonCard(
                          section: sec,
                          rows: c.rows.where((r) => r.section == sec).toList(),
                          symbols: c.symbols,
                        ),
                        const SizedBox(height: 12),
                      ],
                      Text(
                        c.disclaimer,
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: colors.muted,
                          height: 1.35,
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

class _SectionComparisonCard extends StatelessWidget {
  const _SectionComparisonCard({
    required this.section,
    required this.rows,
    required this.symbols,
  });

  final String section;
  final List<ComparisonRow> rows;
  final List<String> symbols;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              section,
              style: theme.textTheme.titleSmall?.copyWith(
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 10),
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Row(
                children: <Widget>[
                  const Expanded(flex: 5, child: SizedBox.shrink()),
                  for (final s in symbols)
                    Expanded(
                      flex: 3,
                      child: Text(
                        s,
                        textAlign: TextAlign.center,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.labelMedium?.copyWith(
                          fontWeight: FontWeight.w800,
                          color: colors.primary,
                        ),
                      ),
                    ),
                ],
              ),
            ),
            Divider(
              height: 1,
              color: colors.outlineVariant.withValues(alpha: 0.6),
            ),
            for (final r in rows)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 7),
                child: Row(
                  children: <Widget>[
                    Expanded(
                      flex: 5,
                      child: Padding(
                        padding: const EdgeInsets.only(right: 6),
                        child: Text(
                          r.label,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: theme.textTheme.bodySmall,
                        ),
                      ),
                    ),
                    for (final s in symbols)
                      Expanded(
                        flex: 3,
                        child: _CellValue(
                          text: r.display[s] ?? '—',
                          isBest: r.bestSymbol != null && r.bestSymbol == s,
                          fontSize: symbols.length >= 3 ? 11.0 : 12.0,
                        ),
                      ),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _CellValue extends StatelessWidget {
  const _CellValue({
    required this.text,
    required this.isBest,
    required this.fontSize,
  });

  final String text;
  final bool isBest;
  final double fontSize;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Container(
      margin: const EdgeInsets.symmetric(horizontal: 2),
      padding: const EdgeInsets.symmetric(vertical: 4, horizontal: 3),
      decoration: isBest
          ? BoxDecoration(
              color: colors.gain.withValues(alpha: 0.13),
              borderRadius: BorderRadius.circular(8),
              border: Border.all(color: colors.gain.withValues(alpha: 0.35)),
            )
          : null,
      child: Text(
        text,
        textAlign: TextAlign.center,
        maxLines: 2,
        overflow: TextOverflow.ellipsis,
        style: TextStyle(
          fontSize: fontSize,
          fontWeight: isBest ? FontWeight.w800 : FontWeight.w500,
          color: isBest ? colors.gain : colors.onSurface,
          fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
        ),
      ),
    );
  }
}
