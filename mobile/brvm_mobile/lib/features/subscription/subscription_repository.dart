import 'package:dio/dio.dart';

import '../../core/api_client.dart';
import '../../core/config.dart';
import '../../core/json_utils.dart';
import '../watchlist/watchlist_providers.dart' show dioDetailMessage;
import 'subscription_models.dart';

/// Accès réseau aux endpoints d'abonnement (`/mobile/v1/payments/*`).
class SubscriptionRepository {
  SubscriptionRepository(this._api);

  final ApiClient _api;

  Future<PlansPage> getPlans() async {
    final response = await _api.get('${AppConfig.apiPrefix}/payments/plans');
    final data = asMap(response.data);
    return PlansPage(
      plans: asMapList(data['plans']).map(Plan.fromJson).toList(),
      paymentsEnabled: asBool(data['payments_enabled']),
    );
  }

  Future<List<PaymentRecord>> getPayments() async {
    final response = await _api.get('${AppConfig.apiPrefix}/payments/me');
    return asMapList(asMap(response.data)['payments'])
        .map(PaymentRecord.fromJson)
        .toList();
  }

  /// Crée un intent de paiement. Retourne `null` si OK, sinon le message
  /// d'erreur à afficher.
  Future<({PaymentIntentResult? intent, String? error})> createIntent(
    String tier,
  ) async {
    try {
      final response = await _api.post(
        '${AppConfig.apiPrefix}/payments/intent',
        data: <String, dynamic>{'tier': tier},
      );
      return (intent: PaymentIntentResult.fromJson(asMap(response.data)), error: null);
    } on DioException catch (e) {
      return (
        intent: null,
        error: dioDetailMessage(e) ?? 'Impossible de créer le paiement.',
      );
    }
  }

  /// Statut d'un paiement (le serveur réconcilie avec YengaPay si le webhook
  /// a été manqué).
  Future<PaymentRecord?> getPaymentStatus(String paymentId) async {
    try {
      final response =
          await _api.get('${AppConfig.apiPrefix}/payments/$paymentId/status');
      return PaymentRecord.fromJson(asMap(response.data));
    } on DioException {
      return null;
    }
  }
}
