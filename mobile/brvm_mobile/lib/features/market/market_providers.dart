import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/providers.dart';
import 'market_models.dart';
import 'market_repository.dart';

final marketRepositoryProvider = Provider<MarketRepository>(
  (ref) => MarketRepository(ref.watch(apiClientProvider)),
);

final palmaresProvider = FutureProvider.autoDispose<List<PalmaresStock>>(
  (ref) => ref.watch(marketRepositoryProvider).getPalmares(),
);

final palmaresSymbolsProvider = Provider<AsyncValue<List<String>>>(
  (ref) => ref.watch(palmaresProvider).whenData(
        (stocks) => stocks.map((s) => s.symbol).toList()..sort(),
      ),
);

/// Dernier cours connu d'un symbole (aide à la saisie, indicatif).
final quoteProvider =
    FutureProvider.autoDispose.family<double?, String>(
  (ref, symbol) => ref.watch(marketRepositoryProvider).getQuote(symbol),
);

/// Article complet (lecture in-app), indexé par l'URL de l'article.
final articleProvider = FutureProvider.autoDispose
    .family<NewsArticle, String>(
  (ref, url) => ref.watch(marketRepositoryProvider).getArticle(url),
);

final brokersProvider = FutureProvider.autoDispose<List<BrokerEntry>>(
  (ref) => ref.watch(marketRepositoryProvider).getBrokers(),
);

/// Obligations cotées à la BRVM (onglet « Obligations » du marché).
final bondsProvider = FutureProvider.autoDispose<List<BondEntry>>(
  (ref) => ref.watch(marketRepositoryProvider).getBonds(),
);

/// Détail d'une obligation (écran `/marche/obligation/:symbol`).
final bondProvider = FutureProvider.autoDispose.family<BondEntry, String>(
  (ref, symbol) => ref.watch(marketRepositoryProvider).getBond(symbol),
);

/// Symboles actions + obligations : saisie assistée dans les formulaires
/// (portefeuille, import, alertes).
final allSymbolsProvider = Provider<AsyncValue<List<String>>>(
  (ref) {
    final stocks = ref.watch(palmaresProvider).valueOrNull ?? const <PalmaresStock>[];
    final bonds = ref.watch(bondsProvider).valueOrNull ?? const <BondEntry>[];
    final symbols = <String>{
      ...stocks.map((s) => s.symbol),
      ...bonds.map((b) => b.symbol),
    }.toList()
      ..sort();
    return AsyncValue.data(symbols);
  },
);

/// Détail d'un courtier (écran `/marche/courtier/:id`).
final brokerProvider = FutureProvider.autoDispose
    .family<BrokerEntry, int>(
  (ref, id) => ref.watch(marketRepositoryProvider).getBroker(id),
);

final newsProvider = FutureProvider.autoDispose<NewsFeed>(
  (ref) => ref.watch(marketRepositoryProvider).getNews(),
);
