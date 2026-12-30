import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/config.dart';
import '../../core/json_utils.dart';
import '../../core/providers.dart';
import '../watchlist/watchlist_providers.dart' show dioDetailMessage;
import 'portfolio_pro_models.dart';
import 'portfolio_providers.dart';

class PortfolioProRepository {
  PortfolioProRepository(this._api);

  final ApiClient _api;

  Future<PortfolioProOverview> overview({
    String? account,
    double brokerFeePct = 0.75,
    bool dividendsAreGross = false,
  }) async {
    final r = await _api.get(
      '${AppConfig.apiPrefix}/portfolio/pro',
      queryParameters: <String, dynamic>{
        if (account case final String a when a.isNotEmpty) 'account': a,
        'broker_fee_pct': brokerFeePct,
        'dividends_are_gross': dividendsAreGross,
      },
    );
    return PortfolioProOverview.fromJson(asMap(r.data));
  }

  Future<Map<String, dynamic>> createTransaction(
    Map<String, dynamic> body,
  ) async {
    try {
      final r = await _api.post(
        '${AppConfig.apiPrefix}/portfolio/transactions',
        data: body,
      );
      return asMap(r.data);
    } on DioException catch (e) {
      throw StateError(
        dioDetailMessage(e) ?? 'Impossible d’enregistrer cette opération.',
      );
    }
  }

  Future<String?> deleteTransaction(int id) async {
    try {
      await _api.delete('${AppConfig.apiPrefix}/portfolio/transactions/$id');
      return null;
    } on DioException catch (e) {
      return dioDetailMessage(e) ?? 'Impossible de supprimer cette opération.';
    }
  }

  Future<String?> createAccount(String name, {bool isVirtual = false}) async {
    try {
      await _api.post(
        '${AppConfig.apiPrefix}/portfolio/accounts',
        data: <String, dynamic>{'name': name, 'is_virtual': isVirtual},
      );
      return null;
    } on DioException catch (e) {
      return dioDetailMessage(e) ?? 'Impossible de créer ce portefeuille.';
    }
  }

  Future<String?> deleteAccount(String name) async {
    try {
      await _api.delete(
        '${AppConfig.apiPrefix}/portfolio/accounts/${Uri.encodeComponent(name)}',
      );
      return null;
    } on DioException catch (e) {
      return dioDetailMessage(e) ?? 'Impossible de supprimer ce portefeuille.';
    }
  }

  Future<String?> saveGoal({
    required String account,
    String goalType = 'capital',
    double? targetAmount,
    String? targetDate,
    double expectedReturnPct = 8.0,
  }) async {
    try {
      await _api.put(
        '${AppConfig.apiPrefix}/portfolio/accounts/goal',
        data: _goalPayload(
          account,
          goalType,
          targetAmount,
          targetDate,
          expectedReturnPct,
        ),
      );
      return null;
    } on DioException catch (e) {
      return dioDetailMessage(e) ?? 'Impossible d’enregistrer l’objectif.';
    }
  }
}

final portfolioProRepositoryProvider = Provider<PortfolioProRepository>(
  (ref) => PortfolioProRepository(ref.watch(apiClientProvider)),
);

/// Portefeuille actuellement sélectionné dans les nouveaux onglets (null = tous).
final portfolioProSelectedAccountProvider = StateProvider<String?>(
  (ref) => null,
);

final portfolioProOverviewProvider =
    FutureProvider.autoDispose<PortfolioProOverview>(
      (ref) => ref
          .watch(portfolioProRepositoryProvider)
          .overview(account: ref.watch(portfolioProSelectedAccountProvider)),
    );

/// Rafraîchit à la fois la synthèse Pro et les données classiques du portefeuille.
void invalidatePortfolioPro(WidgetRef ref) {
  ref.invalidate(portfolioProOverviewProvider);
  ref.invalidate(portfolioProvider);
}

Map<String, dynamic> _goalPayload(
  String account,
  String goalType,
  double? targetAmount,
  String? targetDate,
  double expectedReturnPct,
) {
  final map = <String, dynamic>{
    'account': account,
    'goal_type': goalType,
    'expected_return_pct': expectedReturnPct,
  };
  if (targetAmount != null) map['target_amount'] = targetAmount;
  if (targetDate != null && targetDate.isNotEmpty) {
    map['target_date'] = targetDate;
  }
  return map;
}
