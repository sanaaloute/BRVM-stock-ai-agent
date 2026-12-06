import '../../core/json_utils.dart';

/// Offre d'abonnement servie par `GET /mobile/v1/payments/plans`.
class Plan {
  const Plan({
    required this.tier,
    required this.label,
    required this.tagline,
    required this.priceXof,
    required this.currency,
    required this.periodDays,
    required this.purchasable,
    required this.highlight,
    required this.monthlyCredits,
    required this.perks,
  });

  factory Plan.fromJson(Map<String, dynamic> json) => Plan(
        tier: asString(json['tier']) ?? '',
        label: asString(json['label']) ?? '',
        tagline: asString(json['tagline']) ?? '',
        priceXof: asInt(json['price_xof']) ?? 0,
        currency: asString(json['currency']) ?? 'XOF',
        periodDays: asInt(json['period_days']) ?? 30,
        purchasable: asBool(json['purchasable']),
        highlight: asBool(json['highlight']),
        monthlyCredits: asInt(json['monthly_credits']) ?? 0,
        perks: asStringList(json['perks']),
      );

  final String tier;
  final String label;
  final String tagline;
  final int priceXof;
  final String currency;
  final int periodDays;
  final bool purchasable;
  final bool highlight;
  final int monthlyCredits;
  final List<String> perks;
}

/// Catalogue + disponibilité des paiements (côté serveur).
class PlansPage {
  const PlansPage({required this.plans, required this.paymentsEnabled});

  final List<Plan> plans;
  final bool paymentsEnabled;
}

/// Résultat de `POST /mobile/v1/payments/intent`.
class PaymentIntentResult {
  const PaymentIntentResult({
    required this.paymentId,
    required this.reference,
    required this.tier,
    required this.amountXof,
    required this.checkoutUrl,
  });

  factory PaymentIntentResult.fromJson(Map<String, dynamic> json) =>
      PaymentIntentResult(
        paymentId: asString(json['payment_id']) ?? '',
        reference: asString(json['reference']) ?? '',
        tier: asString(json['tier']) ?? '',
        amountXof: asInt(json['amount_xof']) ?? 0,
        checkoutUrl: asString(json['checkout_url']) ?? '',
      );

  final String paymentId;
  final String reference;
  final String tier;
  final int amountXof;
  final String checkoutUrl;
}

/// Achat passé ou en cours (`GET /mobile/v1/payments/me` ou /status).
class PaymentRecord {
  const PaymentRecord({
    required this.id,
    required this.reference,
    required this.tierTarget,
    required this.amountXof,
    required this.status,
    required this.checkoutUrl,
    required this.createdAt,
    required this.paidAt,
    this.currentTier,
  });

  factory PaymentRecord.fromJson(Map<String, dynamic> json) => PaymentRecord(
        // /status renvoie payment_id, /me renvoie id.
        id: asString(json['payment_id']) ?? asString(json['id']) ?? '',
        reference: asString(json['reference']) ?? '',
        tierTarget: asString(json['tier_target']) ?? '',
        amountXof: asInt(json['amount_xof']) ?? 0,
        status: asString(json['status']) ?? 'pending',
        checkoutUrl: asString(json['checkout_url']) ?? '',
        createdAt: asString(json['created_at']) ?? '',
        paidAt: asString(json['paid_at']) ?? '',
        currentTier: asString(json['current_tier']),
      );

  final String id;
  final String reference;
  final String tierTarget;
  final int amountXof;
  final String status; // pending | paid | failed | cancelled
  final String checkoutUrl;
  final String createdAt;
  final String paidAt;

  /// Forfait courant de l'utilisateur (renseigné uniquement par /status).
  final String? currentTier;

  bool get isPending => status == 'pending';
  bool get isPaid => status == 'paid';
}
