import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';

import '../ui.dart';

/// Mini-courbe de tendance réutilisable (sparkline sans axes).
class SparklineChart extends StatelessWidget {
  const SparklineChart({
    super.key,
    required this.points,
    this.variation,
    this.width = 64,
    this.height = 32,
  });

  final List<double> points;
  final double? variation;
  final double width;
  final double height;

  @override
  Widget build(BuildContext context) {
    if (points.length < 2) return const SizedBox.shrink();
    final colors = Theme.of(context).colorScheme;
    final v = variation;
    final color = v == null || v == 0
        ? colors.neutral
        : (v > 0 ? colors.gain : colors.loss);
    return SizedBox(
      width: width,
      height: height,
      child: LineChart(
        LineChartData(
          gridData: const FlGridData(show: false),
          titlesData: const FlTitlesData(show: false),
          borderData: FlBorderData(show: false),
          lineTouchData: const LineTouchData(enabled: false),
          lineBarsData: <LineChartBarData>[
            LineChartBarData(
              spots: <FlSpot>[
                for (var i = 0; i < points.length; i++)
                  FlSpot(i.toDouble(), points[i]),
              ],
              isCurved: true,
              barWidth: 1.6,
              color: color,
              dotData: const FlDotData(show: false),
              belowBarData: BarAreaData(
                show: true,
                color: color.withValues(alpha: 0.15),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
