import '../../core/json_utils.dart';

double? _d(dynamic v) => asDouble(v);
String? _s(dynamic v) => asString(v);

List<double> _doubleList(dynamic raw) {
  if (raw is! List) return const <double>[];
  return raw.map(asDouble).whereType<double>().toList();
}

/// Résumé compact d'une valorisation pour les listes (screener, cartes Marché).
class ValuationBrief {
  const ValuationBrief({
    required this.symbol,
    this.name,
    this.sector,
    this.price,
    this.fairValue,
    this.fairValueLow,
    this.fairValueHigh,
    this.upsidePct,
    this.label,
    this.gaugePosition,
    this.confidence,
    this.per,
    this.perSectorMedian,
    this.pbr,
    this.dividendYieldPct,
    this.roePct,
    this.healthScorePct,
  });

  factory ValuationBrief.fromJson(Map<String, dynamic> json) => ValuationBrief(
    symbol: _s(json['symbol']) ?? '',
    name: _s(json['name']),
    sector: _s(json['sector']),
    price: _d(json['price']),
    fairValue: _d(json['fair_value']),
    fairValueLow: _d(json['fair_value_low']),
    fairValueHigh: _d(json['fair_value_high']),
    upsidePct: _d(json['upside_pct']),
    label: _s(json['label']),
    gaugePosition: _d(json['gauge_position']),
    confidence: _s(json['confidence']),
    per: _d(json['per']),
    perSectorMedian: _d(json['per_sector_median']),
    pbr: _d(json['pbr']),
    dividendYieldPct: _d(json['dividend_yield_pct']),
    roePct: _d(json['roe_pct']),
    healthScorePct: _d(json['health_score_pct']),
  );

  final String symbol;
  final String? name;
  final String? sector;
  final double? price;
  final double? fairValue;
  final double? fairValueLow;
  final double? fairValueHigh;
  final double? upsidePct;
  final String? label;
  final double? gaugePosition;
  final String? confidence;
  final double? per;
  final double? perSectorMedian;
  final double? pbr;
  final double? dividendYieldPct;
  final double? roePct;
  final double? healthScorePct;
}

class ValuationMethod {
  const ValuationMethod({
    required this.key,
    required this.label,
    this.value,
    this.weight,
    this.detail,
  });

  factory ValuationMethod.fromJson(Map<String, dynamic> json) =>
      ValuationMethod(
        key: _s(json['key']) ?? '',
        label: _s(json['label']) ?? '',
        value: _d(json['value']),
        weight: _d(json['weight']),
        detail: _s(json['detail']),
      );

  final String key;
  final String label;
  final double? value;
  final double? weight;
  final String? detail;
}

class SectorComparisonRow {
  const SectorComparisonRow({
    required this.key,
    required this.label,
    this.value,
    this.median,
    this.rank,
    this.betterThanMedian,
    this.higherIsBetter = true,
    this.unit = '',
    this.tooltip,
    this.peersCount,
    this.sectorLabel,
  });

  factory SectorComparisonRow.fromJson(Map<String, dynamic> json) =>
      SectorComparisonRow(
        key: _s(json['key']) ?? '',
        label: _s(json['label']) ?? '',
        value: _d(json['value']),
        median: _d(json['median']),
        rank: _s(json['rank']),
        betterThanMedian: json['better_than_median'] == null
            ? null
            : (json['better_than_median'] == true),
        higherIsBetter: json['higher_is_better'] != false,
        unit: _s(json['unit']) ?? '',
        tooltip: _s(json['tooltip']),
        peersCount: asInt(json['peers_count']),
        sectorLabel: _s(json['sector_label']),
      );

  final String key;
  final String label;
  final double? value;
  final double? median;
  final String? rank;
  final bool? betterThanMedian;
  final bool higherIsBetter;
  final String unit;
  final String? tooltip;
  final int? peersCount;
  final String? sectorLabel;
}

class KeyIndicator {
  const KeyIndicator({
    required this.key,
    required this.label,
    this.value,
    required this.display,
    required this.status,
    required this.category,
    this.tooltip,
  });

  factory KeyIndicator.fromJson(Map<String, dynamic> json) => KeyIndicator(
    key: _s(json['key']) ?? '',
    label: _s(json['label']) ?? '',
    value: _d(json['value']),
    display: _s(json['display']) ?? '—',
    status: _s(json['status']) ?? 'na',
    category: _s(json['category']) ?? 'other',
    tooltip: _s(json['tooltip']),
  );

  final String key;
  final String label;
  final double? value;
  final String display;
  final String status; // good | neutral | bad | na
  final String category;
  final String? tooltip;
}

class HealthSummary {
  const HealthSummary({
    this.scorePct,
    this.label,
    this.good = 0,
    this.neutral = 0,
    this.bad = 0,
    this.rated = 0,
  });

  factory HealthSummary.fromJson(Map<String, dynamic> json) => HealthSummary(
    scorePct: _d(json['score_pct']),
    label: _s(json['label']),
    good: asInt(json['good']) ?? 0,
    neutral: asInt(json['neutral']) ?? 0,
    bad: asInt(json['bad']) ?? 0,
    rated: asInt(json['rated']) ?? 0,
  );

  final double? scorePct;
  final String? label;
  final int good;
  final int neutral;
  final int bad;
  final int rated;
}

class DividendYearPoint {
  const DividendYearPoint({this.year, this.amount, this.yieldPct});

  factory DividendYearPoint.fromJson(Map<String, dynamic> json) =>
      DividendYearPoint(
        year: asInt(json['year']),
        amount: _d(json['amount']),
        yieldPct: _d(json['yield_pct']),
      );

  final int? year;
  final double? amount;
  final double? yieldPct;
}

class DividendDetail {
  const DividendDetail({
    this.fiscalYear,
    this.lastAmount,
    this.exDate,
    this.paymentDate,
    this.yieldCurrentPct,
    this.yieldAtAnnouncementPct,
    this.yieldAtExDatePct,
    this.avgYield5yPct,
    this.payoutRatioPct,
    this.cagr3yPct,
    this.neverCut,
    this.yearsInHistory = 0,
    this.history = const <DividendYearPoint>[],
    this.projectedNextAmount,
    this.projectedNextYieldPct,
  });

  factory DividendDetail.fromJson(Map<String, dynamic> json) {
    final proj = asMap(json['projected_next']);
    return DividendDetail(
      fiscalYear: asInt(json['fiscal_year']),
      lastAmount: _d(json['last_amount']),
      exDate: _s(json['ex_date']),
      paymentDate: _s(json['payment_date']),
      yieldCurrentPct: _d(json['yield_current_pct']),
      yieldAtAnnouncementPct: _d(json['yield_at_announcement_pct']),
      yieldAtExDatePct: _d(json['yield_at_ex_date_pct']),
      avgYield5yPct: _d(json['avg_yield_5y_pct']),
      payoutRatioPct: _d(json['payout_ratio_pct']),
      cagr3yPct: _d(json['cagr_3y_pct']),
      neverCut: json['never_cut'] == null ? null : json['never_cut'] == true,
      yearsInHistory: asInt(json['years_in_history']) ?? 0,
      history: asMapList(
        json['history'],
      ).map(DividendYearPoint.fromJson).toList(),
      projectedNextAmount: _d(proj['amount']),
      projectedNextYieldPct: _d(proj['yield_pct']),
    );
  }

  final int? fiscalYear;
  final double? lastAmount;
  final String? exDate;
  final String? paymentDate;
  final double? yieldCurrentPct;
  final double? yieldAtAnnouncementPct;
  final double? yieldAtExDatePct;
  final double? avgYield5yPct;
  final double? payoutRatioPct;
  final double? cagr3yPct;
  final bool? neverCut;
  final int yearsInHistory;
  final List<DividendYearPoint> history;
  final double? projectedNextAmount;
  final double? projectedNextYieldPct;
}

class FinancialRow {
  const FinancialRow({
    required this.key,
    required this.label,
    required this.kind,
    required this.unit,
    required this.values,
  });

  factory FinancialRow.fromJson(Map<String, dynamic> json) {
    final rawVals = asMap(json['values']);
    final vals = <String, double?>{
      for (final entry in rawVals.entries) entry.key: _d(entry.value),
    };
    return FinancialRow(
      key: _s(json['key']) ?? '',
      label: _s(json['label']) ?? '',
      kind: _s(json['kind']) ?? 'money',
      unit: _s(json['unit']) ?? '',
      values: vals,
    );
  }

  final String key;
  final String label;
  final String kind; // money | pct | per_share | multiple
  final String unit;
  final Map<String, double?> values;
}

class FinancialStatements {
  const FinancialStatements({
    this.unit = 'MFCFA',
    this.hasBalanceSheet = false,
    this.incomeYears = const <String>[],
    this.incomeRows = const <FinancialRow>[],
    this.balanceYears = const <String>[],
    this.balanceRows = const <FinancialRow>[],
  });

  factory FinancialStatements.fromJson(Map<String, dynamic> json) {
    final inc = asMap(json['income_statement']);
    final bal = asMap(json['balance_sheet']);
    List<String> yearsOf(Map<String, dynamic> m) =>
        (m['years'] as List<dynamic>? ?? const <dynamic>[])
            .map((e) => e.toString())
            .toList();
    return FinancialStatements(
      unit: _s(json['unit']) ?? 'MFCFA',
      hasBalanceSheet: json['has_balance_sheet'] == true,
      incomeYears: yearsOf(inc),
      incomeRows: asMapList(inc['rows']).map(FinancialRow.fromJson).toList(),
      balanceYears: yearsOf(bal),
      balanceRows: asMapList(bal['rows']).map(FinancialRow.fromJson).toList(),
    );
  }

  final String unit;
  final bool hasBalanceSheet;
  final List<String> incomeYears;
  final List<FinancialRow> incomeRows;
  final List<String> balanceYears;
  final List<FinancialRow> balanceRows;

  bool get hasData => incomeRows.isNotEmpty;
}

class GaugeInfo {
  const GaugeInfo({
    this.label = '',
    this.position = 0.5,
    this.up = 0,
    this.down = 0,
    this.neutral = 0,
    this.total = 0,
  });

  factory GaugeInfo.fromJson(Map<String, dynamic> json) => GaugeInfo(
    label: _s(json['label']) ?? '',
    position: _d(json['position']) ?? 0.5,
    up: asInt(json['up']) ?? 0,
    down: asInt(json['down']) ?? 0,
    neutral: asInt(json['neutral']) ?? 0,
    total: asInt(json['total']) ?? 0,
  );

  final String label;
  final double position;
  final int up;
  final int down;
  final int neutral;
  final int total;
}

class TechnicalIndicatorRow {
  const TechnicalIndicatorRow({
    required this.key,
    required this.label,
    this.value,
    required this.action,
    this.display,
  });

  factory TechnicalIndicatorRow.fromJson(Map<String, dynamic> json) =>
      TechnicalIndicatorRow(
        key: _s(json['key']) ?? '',
        label: _s(json['label']) ?? '',
        value: _d(json['value']),
        action: _s(json['action']) ?? '',
        display: _s(json['display']),
      );

  final String key;
  final String label;
  final double? value;
  final String action;
  final String? display;
}

class TechnicalsDetail {
  const TechnicalsDetail({
    this.gauges = const <String, GaugeInfo>{},
    this.movingAverages = const <TechnicalIndicatorRow>[],
    this.oscillators = const <TechnicalIndicatorRow>[],
    this.stats = const <String, dynamic>{},
    this.asOf,
    this.error,
  });

  factory TechnicalsDetail.fromJson(Map<String, dynamic> json) {
    final rawG = asMap(json['gauges']);
    final gauges = <String, GaugeInfo>{
      for (final e in rawG.entries) e.key: GaugeInfo.fromJson(asMap(e.value)),
    };
    return TechnicalsDetail(
      gauges: gauges,
      movingAverages: asMapList(
        json['moving_averages'],
      ).map(TechnicalIndicatorRow.fromJson).toList(),
      oscillators: asMapList(
        json['oscillators'],
      ).map(TechnicalIndicatorRow.fromJson).toList(),
      stats: asMap(json['stats']),
      asOf: _s(json['as_of']),
      error: _s(json['error']),
    );
  }

  final Map<String, GaugeInfo> gauges;
  final List<TechnicalIndicatorRow> movingAverages;
  final List<TechnicalIndicatorRow> oscillators;
  final Map<String, dynamic> stats;
  final String? asOf;
  final String? error;

  bool get hasData => gauges.isNotEmpty || movingAverages.isNotEmpty;
}

class QuoteStats {
  const QuoteStats({
    this.open,
    this.high,
    this.low,
    this.prevClose,
    this.volume,
    this.capitalisation,
    this.week52High,
    this.week52Low,
    this.avgVolume20d,
    this.per,
  });

  factory QuoteStats.fromJson(Map<String, dynamic> json) => QuoteStats(
    open: _d(json['open']),
    high: _d(json['high']),
    low: _d(json['low']),
    prevClose: _d(json['prev_close']),
    volume: _d(json['volume']),
    capitalisation: _d(json['capitalisation']),
    week52High: _d(json['week_52_high']),
    week52Low: _d(json['week_52_low']),
    avgVolume20d: _d(json['avg_volume_20d']),
    per: _d(json['per']),
  );

  final double? open;
  final double? high;
  final double? low;
  final double? prevClose;
  final double? volume;
  final double? capitalisation;
  final double? week52High;
  final double? week52Low;
  final double? avgVolume20d;
  final double? per;
}

/// Pack valorisation complet (carte Juste valeur, multiples, secteur, indicateurs).
class ValuationPack {
  const ValuationPack({
    this.price,
    this.fairValue,
    this.fairValueLow,
    this.fairValueHigh,
    this.upsidePct,
    this.marginOfSafetyPct,
    this.label,
    this.gaugePosition,
    this.confidence,
    this.costOfEquityPct,
    this.sector,
    this.priceDate,
    this.marketNote,
    this.methods = const <ValuationMethod>[],
    this.multiples = const <String, double?>{},
    this.sectorComparison = const <SectorComparisonRow>[],
    this.keyIndicators = const <KeyIndicator>[],
    this.healthSummary = const HealthSummary(),
    this.greenFlags = const <String>[],
    this.redFlags = const <String>[],
    this.dividendDetail,
    this.tooltips = const <String, String>{},
    this.dataWarnings = const <String>[],
    this.guru,
  });

  factory ValuationPack.fromJson(Map<String, dynamic> json) {
    final rawMult = asMap(json['multiples']);
    final mult = <String, double?>{
      for (final e in rawMult.entries) e.key: _d(e.value),
    };
    final rawTips = asMap(json['tooltips']);
    return ValuationPack(
      price: _d(json['price']),
      fairValue: _d(json['fair_value']),
      fairValueLow: _d(json['fair_value_low']),
      fairValueHigh: _d(json['fair_value_high']),
      upsidePct: _d(json['upside_pct']),
      marginOfSafetyPct: _d(json['margin_of_safety_pct']),
      label: _s(json['label']),
      gaugePosition: _d(json['gauge_position']),
      confidence: _s(json['confidence']),
      costOfEquityPct: _d(json['cost_of_equity_pct']),
      sector: _s(json['sector']),
      priceDate: _s(json['price_date']),
      marketNote: _s(json['market_note']),
      methods: asMapList(
        json['methods'],
      ).map(ValuationMethod.fromJson).toList(),
      multiples: mult,
      sectorComparison: asMapList(
        json['sector_comparison'],
      ).map(SectorComparisonRow.fromJson).toList(),
      keyIndicators: asMapList(
        json['key_indicators'],
      ).map(KeyIndicator.fromJson).toList(),
      healthSummary: HealthSummary.fromJson(asMap(json['health_summary'])),
      greenFlags: (json['green_flags'] as List<dynamic>? ?? const <dynamic>[])
          .map((e) => e.toString())
          .toList(),
      redFlags: (json['red_flags'] as List<dynamic>? ?? const <dynamic>[])
          .map((e) => e.toString())
          .toList(),
      dividendDetail: json['dividend_detail'] is Map
          ? DividendDetail.fromJson(asMap(json['dividend_detail']))
          : null,
      tooltips: <String, String>{
        for (final e in rawTips.entries) e.key: e.value?.toString() ?? '',
      },
      dataWarnings:
          (json['data_warnings'] as List<dynamic>? ?? const <dynamic>[])
              .map((e) => e.toString())
              .toList(),
      guru: json['guru'] is Map ? GuruPack.fromJson(asMap(json['guru'])) : null,
    );
  }

  final double? price;
  final double? fairValue;
  final double? fairValueLow;
  final double? fairValueHigh;
  final double? upsidePct;
  final double? marginOfSafetyPct;
  final String? label;
  final double? gaugePosition;
  final String? confidence;
  final double? costOfEquityPct;
  final String? sector;
  final String? priceDate;
  final String? marketNote;
  final List<ValuationMethod> methods;
  final Map<String, double?> multiples;
  final List<SectorComparisonRow> sectorComparison;
  final List<KeyIndicator> keyIndicators;
  final HealthSummary healthSummary;
  final List<String> greenFlags;
  final List<String> redFlags;
  final DividendDetail? dividendDetail;
  final Map<String, String> tooltips;
  final List<String> dataWarnings;
  final GuruPack? guru;

  bool get hasFairValue => fairValue != null && (fairValue! > 0);
  bool get hasKeyIndicators => keyIndicators.isNotEmpty;
  String? tooltipFor(String key) => tooltips[key];
}

/// Ligne générique d'un classement Marché (plus actifs, palmarès, 52 semaines).
class OverviewStockRow {
  const OverviewStockRow({
    required this.symbol,
    this.name,
    this.price,
    this.variationPct,
    this.changeFcfa,
    this.volume,
    this.valueFcfa,
    this.history = const <double>[],
    this.week52High,
    this.week52Low,
    this.distancePct,
  });

  factory OverviewStockRow.fromJson(Map<String, dynamic> json) =>
      OverviewStockRow(
        symbol: _s(json['symbol']) ?? '',
        name: _s(json['name']),
        price: _d(json['price']),
        variationPct: _d(json['variation_pct']),
        changeFcfa: _d(json['change_fcfa']),
        volume: _d(json['volume']),
        valueFcfa: _d(json['value_fcfa']),
        history: _doubleList(json['history']),
        week52High: _d(json['week_52_high']),
        week52Low: _d(json['week_52_low']),
        distancePct: _d(json['distance_pct']),
      );

  final String symbol;
  final String? name;
  final double? price;
  final double? variationPct;
  final double? changeFcfa;
  final double? volume;
  final double? valueFcfa;
  final List<double> history;
  final double? week52High;
  final double? week52Low;
  final double? distancePct;
}

class DividendYieldRow {
  const DividendYieldRow({
    this.symbol,
    this.name,
    this.price,
    this.dividendYieldPct,
    this.dividendPerShare,
    this.avgYield5yPct,
    this.payout,
    this.neverCut,
    this.exDate,
    this.paymentDate,
    this.status,
    this.statusLabel,
  });

  factory DividendYieldRow.fromJson(
    Map<String, dynamic> json,
  ) => DividendYieldRow(
    symbol: _s(json['symbol']),
    name: _s(json['name']) ?? _s(json['company']),
    price: _d(json['price']) ?? _d(json['current_price']),
    dividendYieldPct: _d(json['dividend_yield_pct']) ?? _d(json['rendement']),
    dividendPerShare: _d(json['dividend_per_share']) ?? _d(json['dividende']),
    avgYield5yPct: _d(json['avg_yield_5y_pct']),
    payout: _d(json['payout']),
    neverCut: json['never_cut'] == null ? null : json['never_cut'] == true,
    exDate: _s(json['ex_dividende']),
    paymentDate: _s(json['date_paiement']),
    status: _s(json['status']),
    statusLabel: _s(json['status_label']),
  );

  final String? symbol;
  final String? name;
  final double? price;
  final double? dividendYieldPct;
  final double? dividendPerShare;
  final double? avgYield5yPct;
  final double? payout;
  final bool? neverCut;
  final String? exDate;
  final String? paymentDate;
  final String? status;
  final String? statusLabel;
}

class MarketOverview {
  const MarketOverview({
    required this.isOpen,
    required this.statusLabel,
    this.sessionDate,
    this.note,
    required this.up,
    required this.down,
    required this.flat,
    this.totalVolume,
    this.totalValueFcfa,
    this.undervalued = const <ValuationBrief>[],
    this.overvalued = const <ValuationBrief>[],
    this.high52w = const <OverviewStockRow>[],
    this.low52w = const <OverviewStockRow>[],
    this.mostActiveVolume = const <OverviewStockRow>[],
    this.mostActiveValue = const <OverviewStockRow>[],
    this.topGainers = const <OverviewStockRow>[],
    this.topLosers = const <OverviewStockRow>[],
    this.dividendTopYields = const <DividendYieldRow>[],
    this.dividendUpcoming = const <DividendYieldRow>[],
  });

  factory MarketOverview.fromJson(Map<String, dynamic> json) {
    final ms = asMap(json['market_status']);
    final b = asMap(json['breadth']);
    List<ValuationBrief> briefs(dynamic raw) =>
        asMapList(raw).map(ValuationBrief.fromJson).toList();
    List<OverviewStockRow> rows(dynamic raw) =>
        asMapList(raw).map(OverviewStockRow.fromJson).toList();
    return MarketOverview(
      isOpen: ms['is_open'] == true,
      statusLabel: _s(ms['label']) ?? 'Marché',
      sessionDate: _s(ms['session_date']),
      note: _s(ms['note']),
      up: asInt(b['up']) ?? 0,
      down: asInt(b['down']) ?? 0,
      flat: asInt(b['flat']) ?? 0,
      totalVolume: _d(b['total_volume']),
      totalValueFcfa: _d(b['total_value_fcfa']),
      undervalued: briefs(json['undervalued']),
      overvalued: briefs(json['overvalued']),
      high52w: rows(json['high_52w']),
      low52w: rows(json['low_52w']),
      mostActiveVolume: rows(json['most_active_volume']),
      mostActiveValue: rows(json['most_active_value']),
      topGainers: rows(json['top_gainers']),
      topLosers: rows(json['top_losers']),
      dividendTopYields: asMapList(
        json['dividend_top_yields'],
      ).map(DividendYieldRow.fromJson).toList(),
      dividendUpcoming: asMapList(
        json['dividend_upcoming'],
      ).map(DividendYieldRow.fromJson).toList(),
    );
  }

  final bool isOpen;
  final String statusLabel;
  final String? sessionDate;
  final String? note;
  final int up;
  final int down;
  final int flat;
  final double? totalVolume;
  final double? totalValueFcfa;
  final List<ValuationBrief> undervalued;
  final List<ValuationBrief> overvalued;
  final List<OverviewStockRow> high52w;
  final List<OverviewStockRow> low52w;
  final List<OverviewStockRow> mostActiveVolume;
  final List<OverviewStockRow> mostActiveValue;
  final List<OverviewStockRow> topGainers;
  final List<OverviewStockRow> topLosers;
  final List<DividendYieldRow> dividendTopYields;
  final List<DividendYieldRow> dividendUpcoming;
}

class WatchlistNewsItem {
  const WatchlistNewsItem({
    this.date,
    required this.title,
    this.url,
    this.snippet,
    this.kind = 'news',
    this.symbols = const <String>[],
  });

  factory WatchlistNewsItem.fromJson(Map<String, dynamic> json) =>
      WatchlistNewsItem(
        date: _s(json['date']),
        title: _s(json['title']) ?? '',
        url: _s(json['url']),
        snippet: _s(json['snippet']),
        kind: _s(json['kind']) ?? 'news',
        symbols: (json['symbols'] as List<dynamic>? ?? const <dynamic>[])
            .map((e) => e.toString())
            .where((e) => e.isNotEmpty)
            .toList(),
      );

  final String? date;
  final String title;
  final String? url;
  final String? snippet;
  final String kind;
  final List<String> symbols;
}

class GuruCriterion {
  const GuruCriterion({
    required this.key,
    required this.label,
    required this.value,
    required this.rule,
    required this.status,
    required this.detail,
  });

  factory GuruCriterion.fromJson(Map<String, dynamic> json) => GuruCriterion(
    key: _s(json['key']) ?? '',
    label: _s(json['label']) ?? '',
    value: _s(json['value']) ?? '—',
    rule: _s(json['rule']) ?? '',
    status: _s(json['status']) ?? 'na',
    detail: _s(json['detail']) ?? '',
  );

  final String key;
  final String label;
  final String value;
  final String rule;
  final String status; // pass | neutral | fail | na
  final String detail;

  bool get isPass => status == 'pass';
  bool get isFail => status == 'fail';
}

class GuruStrategy {
  const GuruStrategy({
    required this.key,
    required this.name,
    required this.subtitle,
    this.scorePct,
    this.label = '',
    this.tone = 'na',
    this.passed = 0,
    this.neutral = 0,
    this.failed = 0,
    this.na = 0,
    this.total = 0,
    this.summary = '',
    this.criteria = const <GuruCriterion>[],
  });

  factory GuruStrategy.fromJson(Map<String, dynamic> json) => GuruStrategy(
    key: _s(json['key']) ?? '',
    name: _s(json['name']) ?? '',
    subtitle: _s(json['subtitle']) ?? '',
    scorePct: _d(json['score_pct']),
    label: _s(json['label']) ?? '',
    tone: _s(json['tone']) ?? 'na',
    passed: (_d(json['passed']) ?? 0).round(),
    neutral: (_d(json['neutral']) ?? 0).round(),
    failed: (_d(json['failed']) ?? 0).round(),
    na: (_d(json['na']) ?? 0).round(),
    total: (_d(json['total']) ?? 0).round(),
    summary: _s(json['summary']) ?? '',
    criteria: asMapList(json['criteria']).map(GuruCriterion.fromJson).toList(),
  );

  final String key;
  final String name;
  final String subtitle;
  final double? scorePct;
  final String label;
  final String tone;
  final int passed;
  final int neutral;
  final int failed;
  final int na;
  final int total;
  final String summary;
  final List<GuruCriterion> criteria;

  String get shortLabel => switch (key) {
    'graham' => 'Graham',
    'lynch' => 'Lynch',
    'buffett' => 'Buffett',
    'dividend' => 'Rendement',
    _ => name,
  };
}

class GuruPack {
  const GuruPack({
    this.strategies = const <GuruStrategy>[],
    this.bestFitKey,
    this.bestFitName,
    this.bestFitScorePct,
    this.disclaimer = '',
  });

  factory GuruPack.fromJson(Map<String, dynamic> json) {
    final best = asMap(json['best_fit']);
    return GuruPack(
      strategies: asMapList(
        json['strategies'],
      ).map(GuruStrategy.fromJson).toList(),
      bestFitKey: _s(best['key']),
      bestFitName: _s(best['name']),
      bestFitScorePct: _d(best['score_pct']),
      disclaimer: _s(json['disclaimer']) ?? '',
    );
  }

  final List<GuruStrategy> strategies;
  final String? bestFitKey;
  final String? bestFitName;
  final double? bestFitScorePct;
  final String disclaimer;

  bool get hasData => strategies.isNotEmpty;
}
