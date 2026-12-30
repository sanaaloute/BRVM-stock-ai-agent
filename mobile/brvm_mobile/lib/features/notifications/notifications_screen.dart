import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api_client.dart';
import '../../core/config.dart';
import '../../core/format.dart';
import '../../core/info_sheet.dart';
import '../../core/json_utils.dart';
import '../../core/providers.dart';
import '../../core/ui.dart';

class InboxNotification {
  const InboxNotification({
    required this.id,
    required this.kind,
    required this.title,
    required this.body,
    this.symbol,
    required this.isRead,
    this.createdAt,
  });

  factory InboxNotification.fromJson(Map<String, dynamic> json) =>
      InboxNotification(
        id: (asInt(json['id']) ?? 0),
        kind: asString(json['kind']) ?? 'alert',
        title: asString(json['title']) ?? '',
        body: asString(json['body']) ?? '',
        symbol: asString(json['symbol']),
        isRead: asBool(json['is_read']),
        createdAt: DateTime.tryParse(
          asString(json['created_at']) ?? '',
        )?.toLocal(),
      );

  final int id;
  final String kind;
  final String title;
  final String body;
  final String? symbol;
  final bool isRead;
  final DateTime? createdAt;

  InboxNotification copyWithRead() => InboxNotification(
    id: id,
    kind: kind,
    title: title,
    body: body,
    symbol: symbol,
    isRead: true,
    createdAt: createdAt,
  );
}

class InboxData {
  const InboxData({required this.items, required this.unreadCount});

  factory InboxData.fromJson(Map<String, dynamic> json) {
    final items = asMapList(
      json['items'],
    ).map(InboxNotification.fromJson).toList();
    return InboxData(
      items: items,
      unreadCount:
          asInt(json['unread_count']) ?? items.where((e) => !e.isRead).length,
    );
  }

  final List<InboxNotification> items;
  final int unreadCount;
}

class NotificationsRepository {
  NotificationsRepository(this._api);

  final ApiClient _api;

  Future<InboxData> fetch({int limit = 100}) async {
    final r = await _api.get(
      '${AppConfig.apiPrefix}/notifications',
      queryParameters: <String, dynamic>{'limit': limit},
    );
    return InboxData.fromJson(asMap(r.data));
  }

  Future<void> markAllRead() async {
    await _api.post(
      '${AppConfig.apiPrefix}/notifications/read',
      data: <String, dynamic>{'mark_all': true},
    );
  }

  Future<void> markOneRead(int id) async {
    await _api.post(
      '${AppConfig.apiPrefix}/notifications/read',
      data: <String, dynamic>{
        'ids': <int>[id],
        'mark_all': false,
      },
    );
  }

  Future<void> delete(int id) async {
    await _api.delete('${AppConfig.apiPrefix}/notifications/$id');
  }
}

final notificationsRepositoryProvider = Provider<NotificationsRepository>(
  (ref) => NotificationsRepository(ref.watch(apiClientProvider)),
);

final notificationsProvider = FutureProvider.autoDispose<InboxData>(
  (ref) => ref.watch(notificationsRepositoryProvider).fetch(),
);

/// Nombre de notifications non lues (0 tant que la réponse n'est pas arrivée —
/// jamais de chargement bloquant sur le badge de navigation).
final unreadNotificationsCountProvider = Provider<int>(
  (ref) => ref.watch(notificationsProvider).valueOrNull?.unreadCount ?? 0,
);

class NotificationsScreen extends ConsumerWidget {
  const NotificationsScreen({super.key});

  Future<void> _markAll(WidgetRef ref) async {
    await ref.read(notificationsRepositoryProvider).markAllRead();
    ref.invalidate(notificationsProvider);
  }

  Future<void> _openItem(
    BuildContext context,
    WidgetRef ref,
    InboxNotification item,
  ) async {
    if (!item.isRead) {
      await ref.read(notificationsRepositoryProvider).markOneRead(item.id);
      ref.invalidate(notificationsProvider);
    }
    if (!context.mounted) return;
    if (item.symbol != null && item.symbol!.isNotEmpty) {
      context.push('/marche/symbol/${item.symbol}');
      return;
    }
    await showInfoSheet(
      context,
      title: item.title.isEmpty ? 'Notification' : item.title,
      body: item.body,
    );
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final inbox = ref.watch(notificationsProvider);
    return Scaffold(
      appBar: KoraAppBar(
        title: const Text('Mes notifications'),
        actions: <Widget>[
          IconButton(
            tooltip: 'Tout marquer comme lu',
            onPressed:
                inbox.valueOrNull == null || inbox.valueOrNull!.unreadCount == 0
                ? null
                : () => _markAll(ref),
            icon: const Icon(Icons.done_all),
          ),
          IconButton(
            tooltip: 'Actualiser',
            onPressed: () => ref.invalidate(notificationsProvider),
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: inbox.when(
        skipLoadingOnReload: true,
        loading: () =>
            const LoadingView(message: 'Chargement des notifications…'),
        error: (_, _) => ErrorView(
          message: 'Impossible de charger vos notifications.',
          onRetry: () => ref.invalidate(notificationsProvider),
        ),
        data: (data) {
          if (data.items.isEmpty) {
            return const EmptyView(
              message:
                  'Aucune notification pour le moment.\nVos alertes de prix, RSI, valorisation et vos bilans apparaîtront ici, même si les notifications push sont désactivées.',
              icon: Icons.notifications_none,
            );
          }
          return RefreshIndicator(
            onRefresh: () async => ref.invalidate(notificationsProvider),
            child: ListView.separated(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
              itemCount: data.items.length,
              separatorBuilder: (_, _) => const SizedBox(height: 8),
              itemBuilder: (context, i) {
                final item = data.items[i];
                return _NotificationCard(
                  item: item,
                  onTap: () => _openItem(context, ref, item),
                  onDelete: () async {
                    await ref
                        .read(notificationsRepositoryProvider)
                        .delete(item.id);
                    ref.invalidate(notificationsProvider);
                  },
                );
              },
            ),
          );
        },
      ),
    );
  }
}

class _NotificationCard extends StatelessWidget {
  const _NotificationCard({
    required this.item,
    required this.onTap,
    required this.onDelete,
  });

  final InboxNotification item;
  final VoidCallback onTap;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final icon = switch (item.kind) {
      'alert' => Icons.notifications_active_outlined,
      'digest' => Icons.summarize_outlined,
      _ => Icons.info_outline,
    };
    return Card(
      margin: EdgeInsets.zero,
      color: item.isRead
          ? null
          : Color.alphaBlend(
              colors.primary.withValues(alpha: 0.05),
              colors.surface,
            ),
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 12, 6, 12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Icon(
                icon,
                size: 22,
                color: item.isRead ? colors.muted : colors.primary,
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        Expanded(
                          child: Text(
                            item.title.isEmpty ? 'Notification' : item.title,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: theme.textTheme.titleSmall?.copyWith(
                              fontWeight: item.isRead
                                  ? FontWeight.w600
                                  : FontWeight.w800,
                            ),
                          ),
                        ),
                        if (item.symbol != null && item.symbol!.isNotEmpty)
                          Padding(
                            padding: const EdgeInsets.only(left: 6),
                            child: Text(
                              item.symbol!,
                              style: TextStyle(
                                fontSize: 11,
                                fontWeight: FontWeight.w700,
                                color: colors.primary,
                              ),
                            ),
                          ),
                      ],
                    ),
                    const SizedBox(height: 4),
                    Text(
                      item.body,
                      style: theme.textTheme.bodySmall?.copyWith(height: 1.4),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      formatRelativeTime(item.createdAt),
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: colors.muted,
                      ),
                    ),
                  ],
                ),
              ),
              Column(
                children: <Widget>[
                  if (!item.isRead)
                    Container(
                      width: 8,
                      height: 8,
                      margin: const EdgeInsets.only(top: 4, right: 10),
                      decoration: BoxDecoration(
                        color: colors.primary,
                        shape: BoxShape.circle,
                      ),
                    )
                  else
                    const SizedBox(height: 12),
                  IconButton(
                    tooltip: 'Supprimer',
                    visualDensity: VisualDensity.compact,
                    iconSize: 18,
                    icon: Icon(Icons.close, color: colors.muted, size: 18),
                    onPressed: onDelete,
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Cloche de notifications avec pastille de non-lus (réutilisable dans les AppBar).
class NotificationBellButton extends ConsumerWidget {
  const NotificationBellButton({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final unread = ref.watch(unreadNotificationsCountProvider);
    return IconButton(
      tooltip: 'Mes notifications',
      onPressed: () => context.push('/notifications'),
      icon: Badge.count(
        count: unread,
        isLabelVisible: unread > 0,
        child: const Icon(Icons.notifications_none),
      ),
    );
  }
}
