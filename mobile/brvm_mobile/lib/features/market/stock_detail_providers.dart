import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/config.dart';
import '../../core/json_utils.dart';

import '../../core/providers.dart';
import 'stock_detail_models.dart';
import 'stock_detail_repository.dart';

final stockDetailRepositoryProvider = Provider<StockDetailRepository>(
  (ref) => StockDetailRepository(ref.watch(apiClientProvider)),
);

/// Fiche complète (période par défaut 3M) : en-tête, score, profil,
/// dividendes, actualités et prévision.
final stockDetailProvider =
    FutureProvider.autoDispose.family<SymbolDetail, String>(
  (ref, symbol) => ref.watch(stockDetailRepositoryProvider).getSymbolDetail(symbol),
);

/// Historique des cours pour une période donnée, rafraîchi indépendamment
/// du reste de la fiche (le sélecteur de période ne recharge que le
/// graphique).
final stockHistoryProvider =
    FutureProvider.autoDispose.family<StockHistory, (String, String)>(
  (ref, record) async {
    final (symbol, period) = record;
    final api = ref.watch(apiClientProvider);
    try {
      final r = await api.get(
        '${AppConfig.apiPrefix}/market/symbols/$symbol/history',
        queryParameters: <String, dynamic>{'period': period},
      );
      final map = asMap(r.data);
      return StockHistory.fromJson(map['points'] ?? map);
    } on DioException catch (e) {
      if (e.response?.statusCode == 404) {
        // Repli sur anciens backends sans /history (ou symbole non action).
        final detail = await ref
            .read(stockDetailRepositoryProvider)
            .getSymbolDetail(symbol, period: period);
        return detail.history;
      }
      rethrow;
    }
  },
);
