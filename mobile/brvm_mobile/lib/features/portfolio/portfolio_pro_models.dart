import '../../core/json_utils.dart';
import 'portfolio_models.dart';

class PortfolioAccountItem {
  const PortfolioAccountItem({
    required this.name,
    this.isVirtual = false,
    this.positionsCount = 0,
    this.currentValueFcfa,
    this.goalType = 'capital',
    this.targetAmount,
    this.targetDate = '',
  });

  factory PortfolioAccountItem.fromJson(Map<String, dynamic> json) =>
      PortfolioAccountItem(
        name: asString(json['name']) ?? 'Principal',
        isVirtual: asBool(json['is_virtual']),
        positionsCount: asInt(json['positions_count']) ?? 0,
        currentValueFcfa: asDouble(json['current_value_fcfa']),
        goalType: asString(json['goal_type']) ?? 'capital',
        targetAmount: asDouble(json['target_amount']),
        targetDate: asString(json['target_date']) ?? '',
      );

  final String name;
  final bool isVirtual;
  final int positionsCount;
  final double? currentValueFcfa;
  final String goalType;
  final double? targetAmount;
  final String targetDate;
}

class LedgerTransaction {
  const LedgerTransaction({
    required this.key,
    this.id,
    required this.side,
    this.symbol,
    this.quantity = 0,
    this.price = 0,
    this.amount = 0,
    this.fees = 0,
    this.realizedPl,
    this.txDate = '',
    this.sgi = '',
    this.portfolioName = 'Principal',
    this.note = '',
  });

  factory LedgerTransaction.fromJson(Map<String, dynamic> json) =>
      LedgerTransaction(
        key: asString(json['key']) ?? '',
        id: asInt(json['id']),
        side: asString(json['side']) ?? '',
        symbol: asString(json['symbol']),
        quantity: asDouble(json['quantity']) ?? 0,
        price: asDouble(json['price']) ?? 0,
        amount: asDouble(json['amount']) ?? 0,
        fees: asDouble(json['fees']) ?? 0,
        realizedPl: asDouble(json['realized_pl']),
        txDate: asString(json['tx_date']) ?? '',
        sgi: asString(json['sgi']) ?? '',
        portfolioName: asString(json['portfolio_name']) ?? 'Principal',
        note: asString(json['note']) ?? '',
      );

  final String key;
  final int? id;
  final String side;
  final String? symbol;
  final double quantity;
  final double price;
  final double amount;
  final double fees;
  final double? realizedPl;
  final String txDate;
  final String sgi;
  final String portfolioName;
  final String note;

  bool get deletable => id != null && side != 'sell';

  String get typeLabel => switch (side) {
    'buy' => 'Achat',
    'sell' => 'Vente',
    'dividend' => 'Dividende',
    'deposit' => 'Dépôt',
    'withdrawal' => 'Retrait',
    _ => side,
  };
}

class AiCategoryScore {
  const AiCategoryScore({
    required this.key,
    required this.label,
    required this.score,
    required this.max,
    required this.comment,
  });

  factory AiCategoryScore.fromJson(Map<String, dynamic> json) =>
      AiCategoryScore(
        key: asString(json['key']) ?? '',
        label: asString(json['label']) ?? '',
        score: asDouble(json['score']) ?? 0,
        max: asDouble(json['max']) ?? 25,
        comment: asString(json['comment']) ?? '',
      );

  final String key;
  final String label;
  final double score;
  final double max;
  final String comment;
}

class PortfolioAiScoreModel {
  const PortfolioAiScoreModel({
    this.score,
    this.label = '',
    this.tone = 'na',
    this.categories = const <AiCategoryScore>[],
    this.strengths = const <String>[],
    this.improvements = const <String>[],
    this.methodologyNote = '',
    this.weightedBeta,
  });

  factory PortfolioAiScoreModel.fromJson(Map<String, dynamic> json) =>
      PortfolioAiScoreModel(
        score: asDouble(json['score']),
        label: asString(json['label']) ?? '',
        tone: asString(json['tone']) ?? 'na',
        categories: asMapList(
          json['categories'],
        ).map(AiCategoryScore.fromJson).toList(),
        strengths: asStringList(json['strengths']),
        improvements: asStringList(json['improvements']),
        methodologyNote: asString(json['methodology_note']) ?? '',
        weightedBeta: asDouble(json['weighted_beta']),
      );

  final double? score;
  final String label;
  final String tone;
  final List<AiCategoryScore> categories;
  final List<String> strengths;
  final List<String> improvements;
  final String methodologyNote;
  final double? weightedBeta;

  bool get hasScore => score != null;
}

class PerfGainBlock {
  const PerfGainBlock({
    this.unrealizedPl = 0,
    this.realizedPl = 0,
    this.dividendsReceived = 0,
    this.totalGain = 0,
    this.totalGainPct,
    this.annualizedReturnPct,
  });

  factory PerfGainBlock.fromJson(Map<String, dynamic> json) => PerfGainBlock(
    unrealizedPl: asDouble(json['unrealized_pl_fcfa']) ?? 0,
    realizedPl: asDouble(json['realized_pl_fcfa']) ?? 0,
    dividendsReceived: asDouble(json['dividends_received_fcfa']) ?? 0,
    totalGain: asDouble(json['total_gain_fcfa']) ?? 0,
    totalGainPct: asDouble(json['total_gain_pct']),
    annualizedReturnPct: asDouble(json['annualized_return_pct']),
  );

  final double unrealizedPl;
  final double realizedPl;
  final double dividendsReceived;
  final double totalGain;
  final double? totalGainPct;
  final double? annualizedReturnPct;
}

class PerformanceBundle {
  const PerformanceBundle({
    required this.gross,
    required this.net,
    this.netNote = '',
    this.annualizedNote = '',
    this.realizedEstimated = false,
    this.brokerFeePct = 0.75,
  });

  factory PerformanceBundle.fromJson(Map<String, dynamic> json) =>
      PerformanceBundle(
        gross: PerfGainBlock.fromJson(asMap(json['gross'])),
        net: PerfGainBlock.fromJson(asMap(json['net'])),
        netNote: asString(json['net_note']) ?? '',
        annualizedNote: asString(json['annualized_note']) ?? '',
        realizedEstimated: asBool(json['realized_estimated']),
        brokerFeePct: asDouble(json['broker_fee_pct']) ?? 0.75,
      );

  final PerfGainBlock gross;
  final PerfGainBlock net;
  final String netNote;
  final String annualizedNote;
  final bool realizedEstimated;
  final double brokerFeePct;
}

class PortfolioGoalModel {
  const PortfolioGoalModel({
    this.hasGoal = false,
    this.goalType = 'capital',
    this.targetAmount,
    this.targetDate = '',
    this.expectedReturnPct = 8,
    this.progressPct,
    this.currentValue = 0,
    this.remainingFcfa = 0,
    this.requiredMonthlyContribution,
    this.additionalCapitalNeeded,
    this.referenceYieldPct,
    this.targetDisplayUnit = '',
  });

  factory PortfolioGoalModel.fromJson(Map<String, dynamic> json) =>
      PortfolioGoalModel(
        hasGoal: asBool(json['has_goal']),
        goalType: asString(json['goal_type']) ?? 'capital',
        targetAmount: asDouble(json['target_amount']),
        targetDate: asString(json['target_date']) ?? '',
        expectedReturnPct: asDouble(json['expected_return_pct']) ?? 8,
        progressPct: asDouble(json['progress_pct']),
        currentValue: asDouble(json['current_value_fcfa']) ?? 0,
        remainingFcfa: asDouble(json['remaining_fcfa']) ?? 0,
        requiredMonthlyContribution: asDouble(
          json['required_monthly_contribution_fcfa'],
        ),
        additionalCapitalNeeded: asDouble(
          json['additional_capital_needed_fcfa'],
        ),
        referenceYieldPct: asDouble(json['reference_yield_pct']),
        targetDisplayUnit: asString(json['target_display_unit']) ?? '',
      );

  final bool hasGoal;
  final String goalType;
  final double? targetAmount;
  final String targetDate;
  final double expectedReturnPct;
  final double? progressPct;
  final double currentValue;
  final double remainingFcfa;
  final double? requiredMonthlyContribution;
  final double? additionalCapitalNeeded;
  final double? referenceYieldPct;
  final String targetDisplayUnit;

  bool get isDividendGoal => goalType == 'dividend';
}

class BilanMonthModel {
  const BilanMonthModel({
    required this.month,
    required this.label,
    this.startValue = 0,
    this.endValue = 0,
    this.changeFcfa = 0,
    this.changePct,
    this.dividendsFcfa = 0,
    this.netDepositsFcfa = 0,
    this.positionsCount = 0,
  });

  factory BilanMonthModel.fromJson(Map<String, dynamic> json) =>
      BilanMonthModel(
        month: asString(json['month']) ?? '',
        label: asString(json['label']) ?? '',
        startValue: asDouble(json['start_value_fcfa']) ?? 0,
        endValue: asDouble(json['end_value_fcfa']) ?? 0,
        changeFcfa: asDouble(json['change_fcfa']) ?? 0,
        changePct: asDouble(json['change_pct']),
        dividendsFcfa: asDouble(json['dividends_fcfa']) ?? 0,
        netDepositsFcfa: asDouble(json['net_deposits_fcfa']) ?? 0,
        positionsCount: asInt(json['positions_count']) ?? 0,
      );

  final String month;
  final String label;
  final double startValue;
  final double endValue;
  final double changeFcfa;
  final double? changePct;
  final double dividendsFcfa;
  final double netDepositsFcfa;
  final int positionsCount;
}

class PortfolioProOverview {
  const PortfolioProOverview({
    required this.account,
    this.accounts = const <PortfolioAccountItem>[],
    this.positions = const <Position>[],
    this.totalValueFcfa = 0,
    this.cashBalanceFcfa,
    this.totalWealthFcfa,
    required this.performance,
    required this.aiScore,
    required this.goal,
    this.bilans = const <BilanMonthModel>[],
    this.transactions = const <LedgerTransaction>[],
  });

  factory PortfolioProOverview.fromJson(Map<String, dynamic> json) {
    final summary = asMap(json['summary']);
    return PortfolioProOverview(
      account: asString(json['account']) ?? 'Tous les portefeuilles',
      accounts: asMapList(
        json['accounts'],
      ).map(PortfolioAccountItem.fromJson).toList(),
      positions: asMapList(
        json['positions'],
      ).map(Position.fromJson).where((p) => p.symbol.isNotEmpty).toList(),
      totalValueFcfa: asDouble(summary['total_value_fcfa']) ?? 0,
      cashBalanceFcfa: asDouble(summary['cash_balance_fcfa']),
      totalWealthFcfa: asDouble(summary['total_wealth_fcfa']),
      performance: PerformanceBundle.fromJson(asMap(json['performance'])),
      aiScore: PortfolioAiScoreModel.fromJson(asMap(json['ai_score'])),
      goal: PortfolioGoalModel.fromJson(asMap(json['goal'])),
      bilans: asMapList(json['bilans']).map(BilanMonthModel.fromJson).toList(),
      transactions: asMapList(
        json['transactions'],
      ).map(LedgerTransaction.fromJson).toList(),
    );
  }

  final String account;
  final List<PortfolioAccountItem> accounts;
  final List<Position> positions;
  final double totalValueFcfa;
  final double? cashBalanceFcfa;
  final double? totalWealthFcfa;
  final PerformanceBundle performance;
  final PortfolioAiScoreModel aiScore;
  final PortfolioGoalModel goal;
  final List<BilanMonthModel> bilans;
  final List<LedgerTransaction> transactions;
}
