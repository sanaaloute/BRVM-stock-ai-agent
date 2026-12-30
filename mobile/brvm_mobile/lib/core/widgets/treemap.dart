import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../ui.dart';

/// Élément positionné d'un treemap binaire : [rect] exact dans l'espace [width]×[height].
class TreemapRect {
  const TreemapRect({
    required this.index,
    required this.rect,
    required this.weight,
  });

  final int index;
  final Rect rect;
  final double weight;
}

/// Treemap binaire déterministe par partition équilibrée des poids.
///
/// Garanties : aucune boîte ne se chevauche, union exacte de [width]×[height]
/// (aux tolérances flottantes près), aire de chaque boîte proportionnelle à son
/// poids. Algorithme pur et testable hors widget.
List<TreemapRect> computeBinaryTreemap(
  List<double> weights,
  double width,
  double height,
) {
  final n = weights.length;
  if (n == 0 || width <= 0 || height <= 0) return const <TreemapRect>[];
  final clean = List<double>.generate(
    n,
    (i) => weights[i].isFinite && weights[i] > 0 ? weights[i] : 0.0,
  );
  final total = clean.fold<double>(0, (a, b) => a + b);
  if (total <= 0) {
    return <TreemapRect>[
      for (var i = 0; i < n; i++)
        TreemapRect(
          index: i,
          weight: 1.0 / n,
          rect: _gridRect(i, n, width, height),
        ),
    ];
  }

  final order = List<int>.generate(n, (i) => i)
    ..sort((a, b) => clean[b].compareTo(clean[a]));

  final result = List<TreemapRect?>.filled(n, null);

  void split(List<int> idxs, Rect rect) {
    if (idxs.isEmpty) return;
    if (idxs.length == 1) {
      result[idxs.first] = TreemapRect(
        index: idxs.first,
        rect: rect,
        weight: clean[idxs.first] / total,
      );
      return;
    }
    final sum = idxs.fold<double>(0.0, (acc, i) => acc + clean[i]);
    final half = sum / 2.0;
    var acc = 0.0;
    var bestK = 1;
    var bestDiff = double.infinity;
    for (var k = 1; k < idxs.length; k++) {
      acc += clean[idxs[k - 1]];
      final diff = (acc - half).abs();
      if (diff < bestDiff) {
        bestDiff = diff;
        bestK = k;
      }
    }
    double aLeft = 0.0;
    for (var k = 0; k < bestK; k++) {
      aLeft += clean[idxs[k]];
    }
    final ratio = sum > 0
        ? (aLeft / sum).clamp(0.05, 0.95)
        : bestK / idxs.length;
    final leftList = idxs.sublist(0, bestK);
    final rightList = idxs.sublist(bestK);
    if (rect.width >= rect.height) {
      final lw = rect.width * ratio;
      split(leftList, Rect.fromLTWH(rect.left, rect.top, lw, rect.height));
      split(
        rightList,
        Rect.fromLTWH(rect.left + lw, rect.top, rect.width - lw, rect.height),
      );
    } else {
      final lh = rect.height * ratio;
      split(leftList, Rect.fromLTWH(rect.left, rect.top, rect.width, lh));
      split(
        rightList,
        Rect.fromLTWH(rect.left, rect.top + lh, rect.width, rect.height - lh),
      );
    }
  }

  split(order, Rect.fromLTWH(0, 0, width, height));
  return [for (final r in result) r!];
}

Rect _gridRect(int i, int n, double width, double height) {
  final cols = math.max(1, math.sqrt(n).ceil());
  final rows = (n / cols).ceil();
  final r = i ~/ cols;
  final c = i % cols;
  return Rect.fromLTWH(
    c * width / cols,
    r * height / rows,
    width / cols,
    height / rows,
  );
}

class HeatmapTileData {
  const HeatmapTileData({
    required this.id,
    required this.label,
    required this.subLabel,
    required this.weight,
    required this.color,
    this.onTap,
  });

  final String id;
  final String label;
  final String subLabel;
  final double weight;
  final Color color;
  final VoidCallback? onTap;
}

/// Treemap colorée réutilisable (heatmap marché ou portefeuille).
class HeatmapTreemap extends StatelessWidget {
  const HeatmapTreemap({super.key, required this.tiles, this.height = 260});

  final List<HeatmapTileData> tiles;
  final double height;

  @override
  Widget build(BuildContext context) {
    if (tiles.isEmpty) {
      return SizedBox(
        height: height,
        child: Center(
          child: Text(
            'Aucune donnée à afficher',
            style: TextStyle(color: Theme.of(context).colorScheme.muted),
          ),
        ),
      );
    }
    return LayoutBuilder(
      builder: (context, constraints) {
        final w = constraints.maxWidth > 0 ? constraints.maxWidth : 360.0;
        final rects = computeBinaryTreemap(
          tiles.map((t) => t.weight).toList(),
          w,
          height,
        );
        return SizedBox(
          width: w,
          height: height,
          child: Stack(
            children: <Widget>[
              for (final r in rects)
                Positioned.fromRect(
                  rect: r.rect,
                  child: _TreemapCell(tile: tiles[r.index]),
                ),
            ],
          ),
        );
      },
    );
  }
}

class _TreemapCell extends StatelessWidget {
  const _TreemapCell({required this.tile});

  final HeatmapTileData tile;

  @override
  Widget build(BuildContext context) {
    final bg = tile.color;
    final fg = ThemeData.estimateBrightnessForColor(bg) == Brightness.dark
        ? Colors.white
        : Colors.black87;
    return Padding(
      padding: const EdgeInsets.all(1.5),
      child: Material(
        color: bg,
        borderRadius: BorderRadius.circular(6),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: tile.onTap,
          child: LayoutBuilder(
            builder: (context, c) {
              final w = c.maxWidth;
              final h = c.maxHeight;
              if (w < 24 || h < 14) {
                return const SizedBox.expand();
              }
              final showSub = h >= 46 && w >= 58 && tile.subLabel.isNotEmpty;
              return Padding(
                padding: EdgeInsets.symmetric(
                  horizontal: 3,
                  vertical: h < 26 ? 1 : 3,
                ),
                child: Center(
                  child: FittedBox(
                    fit: BoxFit.scaleDown,
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      mainAxisSize: MainAxisSize.min,
                      children: <Widget>[
                        Text(
                          tile.label,
                          maxLines: 1,
                          softWrap: false,
                          style: TextStyle(
                            color: fg,
                            fontWeight: FontWeight.w800,
                            fontSize: w < 44 ? 10.5 : 12,
                          ),
                        ),
                        if (showSub)
                          Text(
                            tile.subLabel,
                            maxLines: 1,
                            softWrap: false,
                            style: TextStyle(
                              color: fg.withValues(alpha: 0.92),
                              fontSize: 10.5,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
              );
            },
          ),
        ),
      ),
    );
  }
}

/// Couleur continue rouge → neutre → vert pour une variation en %.
Color heatmapDivergingColor(
  ColorScheme colors,
  double? valuePct, {
  double scale = 5.0,
}) {
  final v = valuePct;
  if (v == null || v.isNaN) return colors.surfaceContainerHighest;
  final clamped = v.clamp(-scale, scale).toDouble();
  final strength = (clamped.abs() / scale).clamp(0.12, 1.0).toDouble();
  if (clamped.abs() < 0.05) {
    return Color.lerp(
      colors.surfaceContainerHighest,
      colors.outlineVariant,
      0.35,
    )!;
  }
  final base = clamped > 0 ? const Color(0xFF15803D) : const Color(0xFFDC2626);
  // Keep mid-tones readable with white/black labels
  return Color.lerp(
    colors.surfaceContainerHighest,
    base,
    (0.35 + 0.65 * strength).clamp(0.0, 1.0),
  )!;
}
