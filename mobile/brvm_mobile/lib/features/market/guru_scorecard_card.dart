import 'package:flutter/material.dart';

import '../../core/format.dart';
import '../../core/info_sheet.dart';
import '../../core/ui.dart';
import 'investor_models.dart';

/// Carte « Grilles de style d'investisseur » : 4 grilles mécaniques éducatives
/// (Value / Graham, GARP / Lynch, Qualité / Buffett, Rendement) avec score,
/// verdict, barre de points et liste des critères avec statut ✓ / ● / ✕.
class GuruScorecardCard extends StatefulWidget {
  const GuruScorecardCard({super.key, required this.pack});

  final GuruPack pack;

  @override
  State<GuruScorecardCard> createState() => _GuruScorecardCardState();
}

class _GuruScorecardCardState extends State<GuruScorecardCard> {
  String _selectedKey = '';

  @override
  void initState() {
    super.initState();
    _selectedKey = widget.pack.strategies.first.key;
  }

  @override
  Widget build(BuildContext context) {
    if (!widget.pack.hasData) return const SizedBox.shrink();
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final strategies = widget.pack.strategies;
    final selected = strategies.firstWhere(
      (s) => s.key == _selectedKey,
      orElse: () => strategies.first,
    );
    final toneColor = _toneColor(colors, selected.tone);

    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    'Style d’investisseur',
                    style: theme.textTheme.titleMedium?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Comprendre les grilles',
                  visualDensity: VisualDensity.compact,
                  iconSize: 20,
                  icon: Icon(Icons.help_outline, color: colors.muted, size: 20),
                  onPressed: () => showInfoSheet(
                    context,
                    title: 'Grilles de style d’investisseur',
                    body:
                        '${widget.pack.disclaimer}\n\nChaque grille note 8 règles chiffrées sur les données financières disponibles localement : ✓ respecté (1 pt), neutre (0,5 pt), ✕ non respecté (0 pt). Les critères sans donnée (« Donnée manquante ») sont exclus du calcul au lieu d’être comptés comme réussis.',
                  ),
                ),
              ],
            ),
            Text(
              '8 critères par philosophie sur les comptes publiés',
              style: theme.textTheme.bodySmall?.copyWith(color: colors.muted),
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                for (final s in strategies)
                  ChoiceChip(
                    label: Text(s.shortLabel),
                    selected: s.key == selected.key,
                    showCheckmark: false,
                    onSelected: (_) => setState(() => _selectedKey = s.key),
                  ),
              ],
            ),
            const SizedBox(height: 14),
            Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: <Widget>[
                Text(
                  selected.scorePct == null
                      ? '—'
                      : '${selected.scorePct!.toStringAsFixed(0)} %',
                  style: theme.textTheme.headlineSmall?.copyWith(
                    fontWeight: FontWeight.w800,
                    color: toneColor,
                    fontFeatures: const <FontFeature>[
                      FontFeature.tabularFigures(),
                    ],
                  ),
                ),
                const Spacer(),
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 5,
                  ),
                  decoration: BoxDecoration(
                    color: toneColor.withValues(alpha: 0.12),
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(
                      color: toneColor.withValues(alpha: 0.35),
                    ),
                  ),
                  child: Text(
                    selected.label,
                    style: theme.textTheme.labelMedium?.copyWith(
                      color: toneColor,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            ClipRRect(
              borderRadius: BorderRadius.circular(8),
              child: LinearProgressIndicator(
                value: ((selected.scorePct ?? 0) / 100.0).clamp(0.0, 1.0),
                minHeight: 8,
                color: toneColor,
                backgroundColor: colors.outline.withValues(alpha: 0.15),
              ),
            ),
            const SizedBox(height: 8),
            Text(
              '${selected.name} · ${selected.passed} ✓ · ${selected.neutral} neutre · ${selected.failed} ✕'
              '${selected.na > 0 ? ' · ${selected.na} N/D' : ''}',
              style: theme.textTheme.labelSmall?.copyWith(color: colors.muted),
            ),
            if (selected.summary.isNotEmpty) ...<Widget>[
              const SizedBox(height: 4),
              Text(selected.summary, style: theme.textTheme.bodySmall),
            ],
            if (widget.pack.bestFitName != null &&
                widget.pack.bestFitKey != selected.key &&
                widget.pack.bestFitScorePct != null) ...<Widget>[
              const SizedBox(height: 10),
              InkWell(
                borderRadius: BorderRadius.circular(10),
                onTap: () =>
                    setState(() => _selectedKey = widget.pack.bestFitKey!),
                child: Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 12,
                    vertical: 8,
                  ),
                  decoration: BoxDecoration(
                    color: colors.primary.withValues(alpha: 0.07),
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: Row(
                    children: <Widget>[
                      Icon(
                        Icons.workspace_premium_outlined,
                        size: 18,
                        color: colors.primary,
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          'Profil le plus proche : ${widget.pack.bestFitName} (${widget.pack.bestFitScorePct!.toStringAsFixed(0)} %)',
                          style: theme.textTheme.labelMedium?.copyWith(
                            color: colors.primary,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
            const SizedBox(height: 12),
            Divider(
              height: 1,
              color: colors.outlineVariant.withValues(alpha: 0.6),
            ),
            const SizedBox(height: 6),
            for (final c in selected.criteria) _CriterionTile(criterion: c),
            const SizedBox(height: 6),
            Row(
              children: <Widget>[
                _LegendDot(
                  color: colors.gain,
                  icon: Icons.check,
                  label: 'Respecté',
                ),
                const SizedBox(width: 12),
                _LegendDot(
                  color: colors.muted,
                  icon: Icons.remove,
                  label: 'Neutre',
                ),
                const SizedBox(width: 12),
                _LegendDot(
                  color: colors.loss,
                  icon: Icons.close,
                  label: 'Non respecté',
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              widget.pack.disclaimer,
              style: theme.textTheme.labelSmall?.copyWith(
                color: colors.muted,
                fontSize: 10.5,
                height: 1.35,
              ),
            ),
          ],
        ),
      ),
    );
  }

  Color _toneColor(ColorScheme colors, String tone) => switch (tone) {
    'good' => colors.gain,
    'ok' => colors.primary,
    'bad' => colors.loss,
    _ => colors.muted,
  };
}

class _LegendDot extends StatelessWidget {
  const _LegendDot({
    required this.color,
    required this.icon,
    required this.label,
  });

  final Color color;
  final IconData icon;
  final String label;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Icon(icon, size: 13, color: color),
        const SizedBox(width: 3),
        Text(
          label,
          style: Theme.of(
            context,
          ).textTheme.labelSmall?.copyWith(color: color, fontSize: 10.5),
        ),
      ],
    );
  }
}

class _CriterionTile extends StatelessWidget {
  const _CriterionTile({required this.criterion});

  final GuruCriterion criterion;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final (iconData, iconColor, bg) = switch (criterion.status) {
      'pass' => (Icons.check, colors.gain, colors.gain.withValues(alpha: 0.14)),
      'fail' => (Icons.close, colors.loss, colors.loss.withValues(alpha: 0.12)),
      'neutral' => (Icons.remove, colors.muted, colors.surfaceContainerHighest),
      _ => (Icons.help_outline, colors.muted, colors.surfaceContainerHighest),
    };
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Container(
            width: 24,
            height: 24,
            decoration: BoxDecoration(color: bg, shape: BoxShape.circle),
            child: Icon(iconData, size: 15, color: iconColor),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Row(
                  children: <Widget>[
                    Expanded(
                      child: Text(
                        criterion.label,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Text(
                      criterion.value,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    IconButton(
                      tooltip: 'Explication : ${criterion.label}',
                      visualDensity: VisualDensity.compact,
                      padding: EdgeInsets.zero,
                      constraints: const BoxConstraints(
                        minWidth: 28,
                        minHeight: 28,
                      ),
                      icon: Icon(
                        Icons.info_outline,
                        size: 16,
                        color: colors.muted,
                      ),
                      onPressed: () => showInfoSheet(
                        context,
                        title: criterion.label,
                        body:
                            'Valeur actuelle : ${criterion.value}\n\nRepère de la grille : ${criterion.rule}\n\n${criterion.detail}',
                      ),
                    ),
                  ],
                ),
                Text(
                  criterion.rule,
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: colors.muted,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

// Used only by legacy analytics label formatting helper if needed by callers.
String formatGuruScorePct(double? value) =>
    value == null ? '—' : formatPercent(value);
