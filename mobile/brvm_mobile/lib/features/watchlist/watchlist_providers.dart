import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/config.dart';
import '../../core/json_utils.dart';
import '../../core/providers.dart';
import '../../core/ui.dart' show isCleanUserMessage;

/// Titre suivi dans la watchlist.
class WatchlistEntry {
  const WatchlistEntry({
    required this.symbol,
    this.price,
    this.name,
    this.assetType = 'stock',
    this.variationPct,
    this.changeFcfa,
    this.history = const <double>[],
    this.upsidePct,
    this.valuationLabel,
  });

  factory WatchlistEntry.fromJson(Map<String, dynamic> json) => WatchlistEntry(
        symbol: asString(json['symbol']) ?? '',
        price: asDouble(json['price']),
        name: asString(json['name']),
        assetType: asString(json['asset_type']) ?? 'stock',
        variationPct: asDouble(json['variation_pct']),
        changeFcfa: asDouble(json['change_fcfa']),
        history: (json['history'] as List<dynamic>? ?? const <dynamic>[])
            .map(asDouble)
            .whereType<double>()
            .toList(),
        upsidePct: asDouble(json['upside_pct']),
        valuationLabel: asString(json['valuation_label']),
      );

  final String symbol;
  final double? price;
  final String? name;
  final String assetType; // 'stock' | 'bond'
  final double? variationPct;
  final double? changeFcfa;
  final List<double> history;
  final double? upsidePct;
  final String? valuationLabel;

  bool get isBond => assetType == 'bond';
}

/// Extrait le message `detail` d'une réponse d'erreur Dio.
String? dioDetailMessage(DioException error) {
  final detail = asMap(error.response?.data)['detail'];
  if (detail is Map) {
    final message = asString(detail['message']);
    return message != null && isCleanUserMessage(message) ? message : null;
  }
  // 422 FastAPI : liste brute de violations → message français lisible.
  if (detail is List) return friendlyValidationMessage(detail);
  final message = asString(detail);
  // Ne jamais relayer un détail technique (URL interne, pile d'appels…).
  return message != null && isCleanUserMessage(message) ? message : null;
}

class WatchlistRepository {
  WatchlistRepository(this._api);

  final ApiClient _api;

  Future<List<WatchlistEntry>> get() async {
    final response = await _api.get('${AppConfig.apiPrefix}/watchlist');
    return asMapList(asMap(response.data)['symbols'])
        .map(WatchlistEntry.fromJson)
        .where((e) => e.symbol.isNotEmpty)
        .toList();
  }

  /// Retourne `null` en cas de succès, sinon le message d'erreur.
  Future<String?> add(String symbol) async {
    try {
      await _api.post(
        '${AppConfig.apiPrefix}/watchlist',
        data: <String, dynamic>{'symbol': symbol},
      );
      return null;
    } on DioException catch (e) {
      return dioDetailMessage(e) ?? 'Impossible d’ajouter ce symbole.';
    }
  }

  Future<void> remove(String symbol) async {
    await _api.delete('${AppConfig.apiPrefix}/watchlist/$symbol');
  }
}

final watchlistRepositoryProvider = Provider<WatchlistRepository>(
  (ref) => WatchlistRepository(ref.watch(apiClientProvider)),
);

final watchlistProvider =
    AsyncNotifierProvider<WatchlistNotifier, List<WatchlistEntry>>(
  WatchlistNotifier.new,
);

class WatchlistNotifier extends AsyncNotifier<List<WatchlistEntry>> {
  @override
  Future<List<WatchlistEntry>> build() {
    // Changement de compte → rechargement automatique (pas de cache croisé).
    ref.watch(currentUserIdProvider);
    return ref.watch(watchlistRepositoryProvider).get();
  }

  /// Ajoute un symbole. Retourne `null` si OK, sinon le message d'erreur.
  Future<String?> add(String symbol) async {
    final message = await ref.read(watchlistRepositoryProvider).add(symbol);
    ref.invalidateSelf();
    return message;
  }

  Future<void> remove(String symbol) async {
    // Suppression optimiste (même contrainte Dismissible que les alertes) :
    // retrait immédiat de la liste, rechargement restaurateur en cas d'échec.
    final current = state.valueOrNull;
    if (current != null) {
      state = AsyncData(<WatchlistEntry>[
        for (final entry in current)
          if (entry.symbol != symbol) entry,
      ]);
    }
    try {
      await ref.read(watchlistRepositoryProvider).remove(symbol);
    } catch (_) {
      ref.invalidateSelf();
    }
  }
}
