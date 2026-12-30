import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/config.dart';
import '../../core/json_utils.dart';
import '../../core/providers.dart';
import '../../core/ui.dart';
import '../chat/chat_providers.dart';

class LearnSummary {
  const LearnSummary({
    required this.slug,
    required this.title,
    required this.category,
    required this.minutes,
    required this.summary,
  });

  factory LearnSummary.fromJson(Map<String, dynamic> json) => LearnSummary(
    slug: asString(json['slug']) ?? '',
    title: asString(json['title']) ?? '',
    category: asString(json['category']) ?? '',
    minutes: asInt(json['minutes']) ?? 5,
    summary: asString(json['summary']) ?? '',
  );

  final String slug;
  final String title;
  final String category;
  final int minutes;
  final String summary;
}

class LearnSection {
  const LearnSection({
    required this.heading,
    required this.body,
    required this.bullets,
  });

  factory LearnSection.fromJson(Map<String, dynamic> json) => LearnSection(
    heading: asString(json['heading']) ?? '',
    body: asString(json['body']) ?? '',
    bullets: asStringList(json['bullets']),
  );

  final String heading;
  final String body;
  final List<String> bullets;
}

class LearnArticle {
  const LearnArticle({
    required this.slug,
    required this.title,
    required this.category,
    required this.minutes,
    required this.summary,
    required this.sections,
    required this.keyTakeaways,
  });

  factory LearnArticle.fromJson(Map<String, dynamic> json) => LearnArticle(
    slug: asString(json['slug']) ?? '',
    title: asString(json['title']) ?? '',
    category: asString(json['category']) ?? '',
    minutes: asInt(json['minutes']) ?? 5,
    summary: asString(json['summary']) ?? '',
    sections: asMapList(json['sections']).map(LearnSection.fromJson).toList(),
    keyTakeaways: asStringList(json['key_takeaways']),
  );

  final String slug;
  final String title;
  final String category;
  final int minutes;
  final String summary;
  final List<LearnSection> sections;
  final List<String> keyTakeaways;
}

final learnListProvider = FutureProvider.autoDispose<List<LearnSummary>>((
  ref,
) async {
  final r = await ref
      .watch(apiClientProvider)
      .get('${AppConfig.apiPrefix}/market/learn');
  return asMapList(
    asMap(r.data)['articles'],
  ).map(LearnSummary.fromJson).toList();
});

final learnDetailProvider = FutureProvider.autoDispose
    .family<LearnArticle, String>((ref, slug) async {
      final r = await ref
          .watch(apiClientProvider)
          .get('${AppConfig.apiPrefix}/market/learn/$slug');
      return LearnArticle.fromJson(asMap(asMap(r.data)['article']));
    });

class LearnScreen extends ConsumerStatefulWidget {
  const LearnScreen({super.key});

  @override
  ConsumerState<LearnScreen> createState() => _LearnScreenState();
}

class _LearnScreenState extends ConsumerState<LearnScreen> {
  String? _category;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final list = ref.watch(learnListProvider);
    return Scaffold(
      appBar: const KoraAppBar(title: Text('Apprendre la BRVM')),
      body: list.when(
        skipLoadingOnReload: true,
        loading: () =>
            const LoadingView(message: 'Chargement de la bibliothèque…'),
        error: (_, _) => ErrorView(
          message: 'Impossible de charger les guides.',
          onRetry: () => ref.invalidate(learnListProvider),
        ),
        data: (articles) {
          final cats = <String>[];
          for (final a in articles) {
            if (!cats.contains(a.category)) cats.add(a.category);
          }
          final visible = _category == null
              ? articles
              : articles.where((a) => a.category == _category).toList();
          return ListView(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
            children: <Widget>[
              Card(
                margin: EdgeInsets.zero,
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        'Investir en connaissance de cause',
                        style: theme.textTheme.titleMedium?.copyWith(
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        'Des guides courts et concrets sur la valorisation, les dividendes, les obligations, les frais SGI et l\'analyse technique en zone UEMOA.',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: colors.muted,
                          height: 1.45,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 10),
              SizedBox(
                height: 40,
                child: ListView(
                  scrollDirection: Axis.horizontal,
                  children: <Widget>[
                    Padding(
                      padding: const EdgeInsets.only(right: 6),
                      child: ChoiceChip(
                        label: const Text('Tous'),
                        selected: _category == null,
                        showCheckmark: false,
                        onSelected: (_) => setState(() => _category = null),
                      ),
                    ),
                    for (final c in cats) ...<Widget>[
                      Padding(
                        padding: const EdgeInsets.only(right: 6),
                        child: ChoiceChip(
                          label: Text(c),
                          selected: _category == c,
                          showCheckmark: false,
                          onSelected: (_) => setState(
                            () => _category = _category == c ? null : c,
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
              ),
              const SizedBox(height: 8),
              for (final a in visible) ...<Widget>[
                Card(
                  margin: EdgeInsets.zero,
                  child: ListTile(
                    contentPadding: const EdgeInsets.all(14),
                    title: Text(
                      a.title,
                      style: theme.textTheme.titleSmall?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    subtitle: Padding(
                      padding: const EdgeInsets.only(top: 6),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            a.summary,
                            style: theme.textTheme.bodySmall?.copyWith(
                              height: 1.4,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Text(
                            '${a.category} · ${a.minutes} min de lecture',
                            style: TextStyle(
                              fontSize: 11.5,
                              color: colors.primary,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ],
                      ),
                    ),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => context.push(
                      '/apprendre/article?slug=${Uri.encodeComponent(a.slug)}',
                    ),
                  ),
                ),
                const SizedBox(height: 10),
              ],
            ],
          );
        },
      ),
    );
  }
}

class LearnArticleScreen extends ConsumerWidget {
  const LearnArticleScreen({super.key, required this.slug});

  final String slug;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final article = ref.watch(learnDetailProvider(slug));
    return Scaffold(
      appBar: KoraAppBar(
        title: const Text('Guide investisseur'),
        actions: <Widget>[
          if (article.valueOrNull != null)
            IconButton(
              tooltip: 'Poser une question à Kora',
              icon: const Icon(Icons.auto_awesome_outlined),
              onPressed: () {
                final a = article.valueOrNull!;
                ref.read(chatDraftProvider.notifier).state =
                    'Explique-moi simplement ce point avec des exemples chiffrés sur la BRVM : ${a.title}';
                context.go('/chat');
              },
            ),
        ],
      ),
      body: article.when(
        skipLoadingOnReload: true,
        loading: () => const LoadingView(message: 'Ouverture du guide…'),
        error: (_, _) => ErrorView(
          message: 'Impossible d\'ouvrir ce guide.',
          onRetry: () => ref.invalidate(learnDetailProvider(slug)),
        ),
        data: (a) => ListView(
          padding: const EdgeInsets.fromLTRB(18, 16, 18, 40),
          children: <Widget>[
            Text(
              a.category.toUpperCase(),
              style: theme.textTheme.labelSmall?.copyWith(
                color: colors.primary,
                fontWeight: FontWeight.w800,
                letterSpacing: 0.8,
              ),
            ),
            const SizedBox(height: 6),
            Text(
              a.title,
              style: theme.textTheme.headlineSmall?.copyWith(
                fontWeight: FontWeight.w800,
              ),
            ),
            const SizedBox(height: 6),
            Text(
              'Lecture estimée : ${a.minutes} min',
              style: theme.textTheme.bodySmall?.copyWith(color: colors.muted),
            ),
            const SizedBox(height: 16),
            for (final sec in a.sections) ...<Widget>[
              Text(
                sec.heading,
                style: theme.textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 6),
              if (sec.body.isNotEmpty)
                Text(
                  sec.body,
                  style: theme.textTheme.bodyMedium?.copyWith(height: 1.55),
                ),
              for (final b in sec.bullets)
                Padding(
                  padding: const EdgeInsets.only(top: 6, left: 6),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        '• ',
                        style: TextStyle(
                          color: colors.primary,
                          fontWeight: FontWeight.bold,
                        ),
                      ),
                      Expanded(
                        child: Text(
                          b,
                          style: theme.textTheme.bodyMedium?.copyWith(
                            height: 1.45,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              const SizedBox(height: 18),
            ],
            Card(
              margin: EdgeInsets.zero,
              color: Color.alphaBlend(
                colors.primary.withValues(alpha: 0.06),
                theme.cardTheme.color ?? colors.surface,
              ),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      'À retenir',
                      style: theme.textTheme.titleSmall?.copyWith(
                        fontWeight: FontWeight.w800,
                        color: colors.primary,
                      ),
                    ),
                    const SizedBox(height: 10),
                    for (final t in a.keyTakeaways)
                      Padding(
                        padding: const EdgeInsets.symmetric(vertical: 4),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: <Widget>[
                            Icon(
                              Icons.check_circle_outline,
                              size: 18,
                              color: colors.primary,
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: Text(
                                t,
                                style: theme.textTheme.bodySmall?.copyWith(
                                  height: 1.45,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 16),
            OutlinedButton.icon(
              onPressed: () {
                ref.read(chatDraftProvider.notifier).state =
                    'Question sur « ${a.title} » : ';
                context.go('/chat');
              },
              icon: const Icon(Icons.auto_awesome_outlined, size: 18),
              label: const Text('Discuter de ce sujet avec Kora'),
            ),
          ],
        ),
      ),
    );
  }
}
