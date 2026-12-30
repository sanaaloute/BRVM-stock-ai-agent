import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/config.dart';
import '../../core/json_utils.dart';
import '../../core/providers.dart';
import 'investor_models.dart';

final investorRepositoryProvider = Provider<InvestorRepository>(
  (ref) => InvestorRepository(
    ref.watch(apiClientProvider),
  ),
);

class InvestorRepository {
  InvestorRepository(this._api);

  final ApiClient _api;

  Future<MarketOverview> getOverview() async {
    final r = await _api.get('${AppConfig.apiPrefix}/market/overview');
    return MarketOverview.fromJson(asMap(r.data));
  }

  Future<List<ValuationBrief>> getValuations({
    String sort = 'upside',
    String filter = 'all',
  }) async {
    final r = await _api.get(
      '${AppConfig.apiPrefix}/market/valuations',
      queryParameters: <String, dynamic>{'sort': sort, 'filter': filter},
    );
    return asMapList(asMap(r.data)['items'])
        .map(ValuationBrief.fromJson)
        .where((e) => e.symbol.isNotEmpty)
        .toList();
  }

  Future<Map<String, dynamic>> getDividendCalendar() async {
    final r = await _api.get('${AppConfig.apiPrefix}/market/dividends');
    return asMap(r.data);
  }

  Future<List<WatchlistNewsItem>> getWatchlistNews() async {
    final r = await _api.get('${AppConfig.apiPrefix}/watchlist/news');
    return asMapList(asMap(r.data)['items'])
        .map(WatchlistNewsItem.fromJson)
        .where((e) => e.title.isNotEmpty)
        .toList();
  }
}

final marketOverviewProvider = FutureProvider.autoDispose<MarketOverview>(
  (ref) => ref.watch(investorRepositoryProvider).getOverview(),
);

/// Clé du screener : (sort, filter).
final valuationScreenerProvider = FutureProvider.autoDispose
    .family<List<ValuationBrief>, (String, String)>((ref, params) {
  final (sort, filter) = params;
  return ref
      .watch(investorRepositoryProvider)
      .getValuations(sort: sort, filter: filter);
});

final dividendCalendarProvider =
    FutureProvider.autoDispose<Map<String, dynamic>>(
  (ref) => ref.watch(investorRepositoryProvider).getDividendCalendar(),
);

final watchlistNewsProvider =
    FutureProvider.autoDispose<List<WatchlistNewsItem>>((ref) {
  ref.watch(currentUserIdProvider);
  return ref.watch(investorRepositoryProvider).getWatchlistNews();
});
