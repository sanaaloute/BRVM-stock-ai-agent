import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/config.dart';
import '../../core/json_utils.dart';
import '../../core/providers.dart';
import '../watchlist/watchlist_providers.dart' show dioDetailMessage;

/// Alerte investisseur (prix cible ou condition technique/fondamentale).
class PriceAlert {
  const PriceAlert({
    required this.id,
    required this.symbol,
    this.targetPrice,
    this.direction = 'above',
    this.notified = false,
    this.createdAt,
    this.alertType = 'price',
    this.frequency = 'once',
    this.note = '',
    this.indicator = '',
    this.description,
    this.active,
    this.triggeredToday = false,
    this.assetType = 'stock',
    this.companyName,
    this.currentPrice,
  });

  factory PriceAlert.fromJson(Map<String, dynamic> json) => PriceAlert(
        id: asString(json['id']) ?? '',
        symbol: asString(json['symbol']) ?? '',
        targetPrice: asDouble(json['target_price']),
        direction: asString(json['direction']) ?? 'above',
        notified: asBool(json['notified']),
        createdAt: asString(json['created_at']),
        alertType: asString(json['alert_type']) ?? 'price',
        frequency: asString(json['frequency']) ?? 'once',
        note: asString(json['note']) ?? '',
        indicator: asString(json['indicator']) ?? '',
        description: asString(json['description']),
        active: json['active'] == null ? null : asBool(json['active']),
        triggeredToday: asBool(json['triggered_today']),
        assetType: asString(json['asset_type']) ?? 'stock',
        companyName: asString(json['company_name']),
        currentPrice: asDouble(json['current_price']),
      );

  final String id;
  final String symbol;
  final double? targetPrice;
  final String direction;
  final bool notified;
  final String? createdAt;
  final String alertType;
  final String frequency;
  final String note;
  final String indicator;
  final String? description;
  final bool? active;
  final bool triggeredToday;
  final String assetType;
  final String? companyName;
  final double? currentPrice;

  bool get isAbove => direction == 'above';
  bool get isRecurring => frequency == 'daily';
  bool get isActive => active ?? !notified || isRecurring;

  String get conditionLabel {
    if (description != null && description!.isNotEmpty) return description!;
    final t = targetPrice ?? 0;
    final op = isAbove ? '≥' : '≤';
    switch (alertType) {
      case 'price':
        return 'Cours $op ${t.toStringAsFixed(0)} FCFA';
      case 'change_pct':
        return 'Variation du jour $op ${t.toStringAsFixed(1)} %';
      case 'volume':
        return 'Volume du jour $op ${formatAlertNum(t)} titres';
      case 'rsi':
        return 'RSI (14) $op ${t.toStringAsFixed(0)}';
      case 'sma':
        return 'Cours ${isAbove ? 'au-dessus' : 'en dessous'} de la MM${indicator.isEmpty ? '50' : indicator}';
      case 'sma_cross':
        return isAbove ? 'Golden cross MM50 > MM200' : 'Death cross MM50 < MM200';
      case 'per':
        return 'PER $op ${t.toStringAsFixed(1)}x';
      case 'undervalued':
        return 'Potentiel juste valeur ≥ ${t.toStringAsFixed(0)} %';
      default:
        return 'Cours $op ${t.toStringAsFixed(0)} FCFA';
    }
  }
}

String formatAlertNum(double v) {
  final s = v.toStringAsFixed(v == v.roundToDouble() ? 0 : 1);
  final parts = s.split('.');
  final intPart = parts[0].replaceAllMapped(
    RegExp(r'(\d)(?=(\d{3})+(?!\d))'),
    (m) => '${m[1]} ',
  );
  return parts.length > 1 ? '$intPart,${parts[1]}' : intPart;
}

class AlertsRepository {
  AlertsRepository(this._api);

  final ApiClient _api;

  Future<List<PriceAlert>> get() async {
    final response = await _api.get('${AppConfig.apiPrefix}/alerts');
    return asMapList(asMap(response.data)['alerts'])
        .map(PriceAlert.fromJson)
        .toList();
  }

  /// Retourne `null` si OK, sinon le message d'erreur.
  Future<String?> create(String symbol, double targetPrice, String direction) async {
    try {
      await _api.post(
        '${AppConfig.apiPrefix}/alerts',
        data: <String, dynamic>{
          'symbol': symbol,
          'target_price': targetPrice,
          'direction': direction,
        },
      );
      return null;
    } on DioException catch (e) {
      return dioDetailMessage(e) ?? 'Impossible de créer l’alerte.';
    }
  }

  /// Création d'une alerte avancée (multi-types, fréquence et note personnelle).
  Future<String?> createRich({
    required String symbol,
    double? targetPrice,
    String direction = 'above',
    String alertType = 'price',
    String frequency = 'once',
    String note = '',
    String indicator = '',
  }) async {
    try {
      await _api.post(
        '${AppConfig.apiPrefix}/alerts',
        data: <String, dynamic>{
          'symbol': symbol,
          'target_price': ?targetPrice,
          'direction': direction,
          'alert_type': alertType,
          'frequency': frequency,
          'note': note,
          'indicator': indicator,
        },
      );
      return null;
    } on DioException catch (e) {
      return dioDetailMessage(e) ?? 'Impossible de créer l’alerte.';
    }
  }

  Future<String?> updateRich(
    String id, {
    double? targetPrice,
    String? direction,
    String? alertType,
    String? frequency,
    String? note,
    String? indicator,
  }) async {
    try {
      await _api.put(
        '${AppConfig.apiPrefix}/alerts/$id',
        data: <String, dynamic>{
          'target_price': ?targetPrice,
          'direction': ?direction,
          'alert_type': ?alertType,
          'frequency': ?frequency,
          'note': ?note,
          'indicator': ?indicator,
        },
      );
      return null;
    } on DioException catch (e) {
      return dioDetailMessage(e) ?? 'Impossible de modifier l’alerte.';
    }
  }

  /// Modifie une alerte existante. Retourne `null` si OK, sinon le message
  /// d'erreur (404 si l'alerte n'appartient pas à l'utilisateur).
  Future<String?> updateAlert(
    String id, {
    double? targetPrice,
    String? direction,
  }) async {
    try {
      await _api.put(
        '${AppConfig.apiPrefix}/alerts/$id',
        data: <String, dynamic>{
          'target_price': ?targetPrice,
          'direction': ?direction,
        },
      );
      return null;
    } on DioException catch (e) {
      return dioDetailMessage(e) ?? 'Impossible de modifier l’alerte.';
    }
  }

  Future<void> delete(String id) async {
    await _api.delete('${AppConfig.apiPrefix}/alerts/$id');
  }
}

final alertsRepositoryProvider = Provider<AlertsRepository>(
  (ref) => AlertsRepository(ref.watch(apiClientProvider)),
);

final alertsProvider = AsyncNotifierProvider<AlertsNotifier, List<PriceAlert>>(
  AlertsNotifier.new,
);

class AlertsNotifier extends AsyncNotifier<List<PriceAlert>> {
  @override
  Future<List<PriceAlert>> build() {
    // Changement de compte → rechargement automatique (pas de cache croisé).
    ref.watch(currentUserIdProvider);
    return ref.watch(alertsRepositoryProvider).get();
  }

  Future<String?> create(String symbol, double targetPrice, String direction) async {
    final message = await ref
        .read(alertsRepositoryProvider)
        .create(symbol, targetPrice, direction);
    ref.invalidateSelf();
    return message;
  }

  Future<String?> createRich({
    required String symbol,
    double? targetPrice,
    String direction = 'above',
    String alertType = 'price',
    String frequency = 'once',
    String note = '',
    String indicator = '',
  }) async {
    final message = await ref.read(alertsRepositoryProvider).createRich(
          symbol: symbol,
          targetPrice: targetPrice,
          direction: direction,
          alertType: alertType,
          frequency: frequency,
          note: note,
          indicator: indicator,
        );
    ref.invalidateSelf();
    return message;
  }

  Future<String?> updateRich(
    String id, {
    double? targetPrice,
    String? direction,
    String? alertType,
    String? frequency,
    String? note,
    String? indicator,
  }) async {
    final message = await ref.read(alertsRepositoryProvider).updateRich(
          id,
          targetPrice: targetPrice,
          direction: direction,
          alertType: alertType,
          frequency: frequency,
          note: note,
          indicator: indicator,
        );
    ref.invalidateSelf();
    return message;
  }

  Future<String?> updateAlert(
    String id, {
    double? targetPrice,
    String? direction,
  }) async {
    final message = await ref
        .read(alertsRepositoryProvider)
        .updateAlert(id, targetPrice: targetPrice, direction: direction);
    ref.invalidateSelf();
    return message;
  }

  Future<void> delete(String id) async {
    // Suppression optimiste : l'élément quitte immédiatement la liste — le
    // Dismissible exige son retrait au rebuild qui suit onDismissed. En cas
    // d'échec réseau, le rechargement restaure l'alerte.
    final current = state.valueOrNull;
    if (current != null) {
      state = AsyncData(<PriceAlert>[
        for (final alert in current)
          if (alert.id != id) alert,
      ]);
    }
    try {
      await ref.read(alertsRepositoryProvider).delete(id);
    } catch (_) {
      ref.invalidateSelf();
    }
  }
}
