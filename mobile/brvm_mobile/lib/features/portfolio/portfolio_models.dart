import '../../core/json_utils.dart';

/// Lot d'achat : une ligne d'achat unitaire du portefeuille.
class Lot {
  const Lot({
    this.id,
    required this.symbol,
    this.sgi = 'Non affecté',
    this.buyPrice,
    this.buyDate,
    this.quantity,
  });

  factory Lot.fromJson(Map<String, dynamic> json) => Lot(
    id: asInt(json['id']),
    symbol: asString(json['symbol']) ?? '',
    sgi: asString(json['sgi']) ?? 'Non affecté',
    buyPrice: asDouble(json['buy_price']),
    buyDate: asString(json['buy_date']),
    quantity: asDouble(json['quantity']),
  );

  final int? id;
  final String symbol;
  final String sgi;
  final double? buyPrice;
  final String? buyDate;
  final double? quantity;

  double? get invested =>
      (buyPrice != null && quantity != null) ? buyPrice! * quantity! : null;
}

/// Position agrégée : total des lots d'un symbole.
class Position {
  const Position({
    required this.symbol,
    this.sgi = 'Non affecté',
    this.assetType = 'stock',
    this.companyName,
    this.sector,
    this.quantity,
    this.avgBuyPrice,
    this.totalCost,
    this.currentPrice,
    this.currentValueFcfa,
    this.gainLossFcfa,
    this.gainLossPct,
    this.lots = const <Lot>[],
  });

  factory Position.fromJson(Map<String, dynamic> json) => Position(
    symbol: asString(json['symbol']) ?? '',
    sgi: asString(json['sgi']) ?? 'Non affecté',
    assetType: asString(json['asset_type']) ?? 'stock',
    companyName: asString(json['company_name']),
    sector: asString(json['sector']),
    quantity: asDouble(json['quantity']),
    avgBuyPrice: asDouble(json['avg_buy_price']),
    totalCost: asDouble(json['total_cost']),
    currentPrice: asDouble(json['current_price']),
    currentValueFcfa: asDouble(json['current_value_fcfa']),
    gainLossFcfa: asDouble(json['gain_loss_fcfa']),
    gainLossPct: asDouble(json['gain_loss_pct']),
    lots: asMapList(json['lots']).map(Lot.fromJson).toList(),
  );

  final String symbol;
  final String sgi;
  final String assetType; // 'stock' (action) | 'bond' (obligation)
  final String? companyName;
  final String? sector;
  final double? quantity;
  final double? avgBuyPrice;
  final double? totalCost;
  final double? currentPrice;
  final double? currentValueFcfa;
  final double? gainLossFcfa;
  final double? gainLossPct;
  final List<Lot> lots;
}

/// Dividende enregistré : une ligne de paiement unitaire. Pour une
/// obligation, il s'agit d'un coupon (assetType == 'bond').
class DividendEntry {
  const DividendEntry({
    this.id,
    required this.symbol,
    this.sgi = 'Non affecté',
    this.assetType = 'stock',
    this.sector,
    this.amount,
    this.paymentDate,
  });

  factory DividendEntry.fromJson(Map<String, dynamic> json) => DividendEntry(
    id: asInt(json['id']),
    symbol: asString(json['symbol']) ?? '',
    sgi: asString(json['sgi']) ?? 'Non affecté',
    assetType: asString(json['asset_type']) ?? 'stock',
    sector: asString(json['sector']),
    amount: asDouble(json['amount']),
    paymentDate: asString(json['payment_date']),
  );

  final int? id;
  final String symbol;
  final String sgi;
  final String assetType;
  final String? sector;
  final double? amount;
  final String? paymentDate;
}

/// Synthèse du portefeuille.
class PortfolioSummary {
  const PortfolioSummary({
    this.totalCostFcfa,
    this.totalValueFcfa,
    this.gainLossFcfa,
    this.gainLossPct,
    this.dividendsFcfa,
    this.totalGainLossFcfa,
    this.totalGainLossPct,
    this.positionsCount,
    this.lotsCount,
    this.gainLossTodayFcfa,
    this.gainLossTodayPct,
  });

  factory PortfolioSummary.fromJson(Map<String, dynamic> json) =>
      PortfolioSummary(
        totalCostFcfa: asDouble(json['total_cost_fcfa']),
        totalValueFcfa: asDouble(json['total_value_fcfa']),
        gainLossFcfa: asDouble(json['gain_loss_fcfa']),
        gainLossPct: asDouble(json['gain_loss_pct']),
        dividendsFcfa: asDouble(json['dividends_fcfa']),
        totalGainLossFcfa: asDouble(json['total_gain_loss_fcfa']),
        totalGainLossPct: asDouble(json['total_gain_loss_pct']),
        positionsCount: asInt(json['positions_count']),
        lotsCount: asInt(json['lots_count']),
        gainLossTodayFcfa: asDouble(json['gain_loss_today_fcfa']),
        gainLossTodayPct: asDouble(json['gain_loss_today_pct']),
      );

  final double? totalCostFcfa;
  final double? totalValueFcfa;
  final double? gainLossFcfa;
  final double? gainLossPct;
  final double? dividendsFcfa;
  final double? totalGainLossFcfa;
  final double? totalGainLossPct;
  final int? positionsCount;
  final int? lotsCount;
  final double? gainLossTodayFcfa;
  final double? gainLossTodayPct;
}

class SgiSummary {
  const SgiSummary({
    required this.sgi,
    required this.positionsCount,
    required this.quantity,
    required this.totalCostFcfa,
    required this.currentValueFcfa,
    required this.gainLossFcfa,
    required this.gainLossPct,
    required this.dividendsFcfa,
  });

  factory SgiSummary.fromJson(Map<String, dynamic> json) => SgiSummary(
    sgi: asString(json['sgi']) ?? 'Non affecté',
    positionsCount: asInt(json['positions_count']) ?? 0,
    quantity: asDouble(json['quantity']) ?? 0,
    totalCostFcfa: asDouble(json['total_cost_fcfa']),
    currentValueFcfa: asDouble(json['current_value_fcfa']),
    gainLossFcfa: asDouble(json['gain_loss_fcfa']),
    gainLossPct: asDouble(json['gain_loss_pct']),
    dividendsFcfa: asDouble(json['dividends_fcfa']) ?? 0,
  );

  final String sgi;
  final int positionsCount;
  final double quantity;
  final double? totalCostFcfa;
  final double? currentValueFcfa;
  final double? gainLossFcfa;
  final double? gainLossPct;
  final double dividendsFcfa;
}

class PortfolioData {
  const PortfolioData({
    required this.summary,
    required this.positions,
    required this.sgiBreakdown,
    this.dividends = const <DividendEntry>[],
    this.analytics,
  });

  factory PortfolioData.fromJson(Map<String, dynamic> json) => PortfolioData(
    summary: PortfolioSummary.fromJson(asMap(json['summary'])),
    positions: asMapList(
      json['positions'],
    ).map(Position.fromJson).where((p) => p.symbol.isNotEmpty).toList(),
    sgiBreakdown: asMapList(
      json['sgi_breakdown'],
    ).map(SgiSummary.fromJson).toList(),
    dividends: asMapList(
      json['dividends'],
    ).map(DividendEntry.fromJson).where((d) => d.symbol.isNotEmpty).toList(),
    analytics: json['analytics'] is Map && asMap(json['analytics']).isNotEmpty
        ? PortfolioAnalytics.fromJson(asMap(json['analytics']))
        : null,
  );

  final PortfolioSummary summary;
  final List<Position> positions;
  final List<SgiSummary> sgiBreakdown;
  final List<DividendEntry> dividends;
  final PortfolioAnalytics? analytics;
}

class SectorWeight {
  const SectorWeight({
    required this.sector,
    this.weightPct = 0,
    this.valueFcfa = 0,
  });

  factory SectorWeight.fromJson(Map<String, dynamic> json) => SectorWeight(
    sector: asString(json['sector']) ?? 'Autre',
    weightPct: asDouble(json['weight_pct']) ?? 0,
    valueFcfa: asDouble(json['value_fcfa']) ?? 0,
  );

  final String sector;
  final double weightPct;
  final double valueFcfa;
}

class PortfolioAnalytics {
  const PortfolioAnalytics({
    this.sectorBreakdown = const <SectorWeight>[],
    this.topPositionSymbol,
    this.top1WeightPct,
    this.top3WeightPct,
    this.concentrationLabel,
    this.estAnnualDividendsFcfa,
    this.estDividendYieldPct,
    this.weightedPer,
    this.weightedBeta,
  });

  factory PortfolioAnalytics.fromJson(Map<String, dynamic> json) =>
      PortfolioAnalytics(
        sectorBreakdown: asMapList(
          json['sector_breakdown'],
        ).map(SectorWeight.fromJson).toList(),
        topPositionSymbol: asString(json['top_position_symbol']),
        top1WeightPct: asDouble(json['top1_weight_pct']),
        top3WeightPct: asDouble(json['top3_weight_pct']),
        concentrationLabel: asString(json['concentration_label']),
        estAnnualDividendsFcfa: asDouble(json['est_annual_dividends_fcfa']),
        estDividendYieldPct: asDouble(json['est_dividend_yield_pct']),
        weightedPer: asDouble(json['weighted_per']),
        weightedBeta: asDouble(json['weighted_beta']),
      );

  final List<SectorWeight> sectorBreakdown;
  final String? topPositionSymbol;
  final double? top1WeightPct;
  final double? top3WeightPct;
  final String? concentrationLabel;
  final double? estAnnualDividendsFcfa;
  final double? estDividendYieldPct;
  final double? weightedPer;
  final double? weightedBeta;
}

class SgiTransaction {
  /// Transaction extraite d'un relevé SGI. Les champs sont nullables : en mode
  /// révision, les lignes incomplètes ou invalides sont conservées (avec
  /// [issues]) pour être corrigées par l'utilisateur avant confirmation.
  const SgiTransaction({
    this.symbol,
    this.side,
    this.date,
    this.quantity,
    this.price,
    this.amount,
    this.sgi = 'Non affecté',
    this.issues = const <String>[],
  });

  factory SgiTransaction.fromJson(Map<String, dynamic> json) => SgiTransaction(
    symbol: asString(json['symbol']),
    side: asString(json['side']),
    date: asString(json['date']),
    quantity: asDouble(json['quantity']),
    price: asDouble(json['price']),
    amount: asDouble(json['amount']),
    sgi: asString(json['sgi']) ?? 'Non affecté',
    issues: (json['issues'] as List<dynamic>? ?? const <dynamic>[])
        .map((issue) => issue.toString())
        .toList(),
  );

  final String? symbol;
  final String? side;
  final String? date;
  final double? quantity;
  final double? price;
  final double? amount;
  final String sgi;
  final List<String> issues;

  /// La ligne peut être confirmée : tous les champs requis sont présents.
  bool get isComplete {
    if ((symbol ?? '').isEmpty || side == null || (date ?? '').isEmpty) {
      return false;
    }
    if (side == 'dividend') return (amount ?? 0) > 0;
    return (quantity ?? 0) > 0 && (price ?? 0) > 0;
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
    'symbol': symbol,
    'side': side,
    'date': date,
    'quantity': quantity ?? 0,
    'price': price ?? 0,
    'amount': amount,
    'sgi': sgi,
  };

  String get sideLabel {
    if (side == 'sell') return 'Vente';
    if (side == 'dividend') return 'Dividende';
    return 'Achat';
  }
}

class SgiImportPreview {
  const SgiImportPreview({
    required this.contentHash,
    required this.transactions,
    required this.warnings,
  });

  factory SgiImportPreview.fromJson(Map<String, dynamic> json) =>
      SgiImportPreview(
        contentHash: asString(json['content_hash']) ?? '',
        transactions: asMapList(
          json['transactions'],
        ).map(SgiTransaction.fromJson).toList(),
        warnings: (json['warnings'] as List<dynamic>? ?? const <dynamic>[])
            .map((warning) => warning.toString())
            .toList(),
      );

  final String contentHash;
  final List<SgiTransaction> transactions;
  final List<String> warnings;
}

class PortfolioHistoryPoint {
  const PortfolioHistoryPoint({
    required this.day,
    required this.totalCostFcfa,
    required this.totalValueFcfa,
    required this.gainLossFcfa,
    required this.gainLossPct,
    required this.dividendsFcfa,
  });

  factory PortfolioHistoryPoint.fromJson(Map<String, dynamic> json) =>
      PortfolioHistoryPoint(
        day: DateTime.tryParse(asString(json['day']) ?? ''),
        totalCostFcfa: asDouble(json['total_cost_fcfa']),
        totalValueFcfa: asDouble(json['total_value_fcfa']),
        gainLossFcfa: asDouble(json['gain_loss_fcfa']),
        gainLossPct: asDouble(json['gain_loss_pct']),
        dividendsFcfa: asDouble(json['dividends_fcfa']) ?? 0,
      );

  final DateTime? day;
  final double? totalCostFcfa;
  final double? totalValueFcfa;
  final double? gainLossFcfa;
  final double? gainLossPct;
  final double dividendsFcfa;
}
