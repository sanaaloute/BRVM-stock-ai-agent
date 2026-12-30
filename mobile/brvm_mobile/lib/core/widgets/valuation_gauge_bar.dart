import 'package:flutter/material.dart';

/// Barre de valorisation rouge → jaune → verte avec repère noir.
/// position = 0 (surévaluée) à 1 (sous-évaluée), 0,5 = juste valeur.
class ValuationGaugeBar extends StatelessWidget {
  const ValuationGaugeBar({
    super.key,
    required this.position,
    this.height = 8,
    this.showLabels = false,
    this.width,
  });

  final double? position;
  final double height;
  final bool showLabels;
  final double? width;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final pos = (position ?? 0.5).clamp(0.0, 1.0).toDouble();

    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        SizedBox(
          width: width,
          height: height + 8,
          child: LayoutBuilder(
            builder: (context, constraints) {
              final w = constraints.maxWidth.isFinite
                  ? constraints.maxWidth
                  : (width ?? 120);
              final markerX = (pos * (w - 4)).clamp(0.0, w - 4);
              return Stack(
                alignment: Alignment.centerLeft,
                children: <Widget>[
                  Container(
                    height: height,
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(height / 2),
                      gradient: const LinearGradient(
                        colors: <Color>[
                          Color(0xFFE05252),
                          Color(0xFFF2C94C),
                          Color(0xFF17A66A),
                        ],
                      ),
                    ),
                  ),
                  Positioned(
                    left: markerX,
                    top: 0,
                    bottom: 0,
                    child: Container(
                      width: 4,
                      decoration: BoxDecoration(
                        color: colors.onSurface,
                        borderRadius: BorderRadius.circular(2),
                        border: Border.all(
                          color: colors.surface,
                          width: 1,
                        ),
                      ),
                    ),
                  ),
                ],
              );
            },
          ),
        ),
        if (showLabels) ...<Widget>[
          const SizedBox(height: 2),
          SizedBox(
            width: width,
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: <Widget>[
                Flexible(child: Text('Surévaluée',
                    style: Theme.of(context)
                        .textTheme
                        .labelSmall
                        ?.copyWith(fontSize: 10))),
                Flexible(child: Text('Juste valeur',
                    style: Theme.of(context)
                        .textTheme
                        .labelSmall
                        ?.copyWith(fontSize: 10))),
                Flexible(child: Text('Sous-évaluée',
                    style: Theme.of(context)
                        .textTheme
                        .labelSmall
                        ?.copyWith(fontSize: 10))),
              ],
            ),
          ),
        ],
      ],
    );
  }
}
