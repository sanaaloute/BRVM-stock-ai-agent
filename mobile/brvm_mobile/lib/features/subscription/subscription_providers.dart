import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/providers.dart';
import 'subscription_models.dart';
import 'subscription_repository.dart';

final subscriptionRepositoryProvider = Provider<SubscriptionRepository>(
  (ref) => SubscriptionRepository(ref.watch(apiClientProvider)),
);

/// Catalogue des offres (free/standard/pro) + disponibilité des paiements.
final plansProvider = FutureProvider.autoDispose<PlansPage>(
  (ref) {
    ref.watch(currentUserIdProvider);
    return ref.watch(subscriptionRepositoryProvider).getPlans();
  },
);

/// Historique des achats de l'utilisateur connecté.
final paymentsProvider = FutureProvider.autoDispose<List<PaymentRecord>>(
  (ref) {
    ref.watch(currentUserIdProvider);
    return ref.watch(subscriptionRepositoryProvider).getPayments();
  },
);
