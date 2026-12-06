import 'package:flutter/material.dart';

import 'format.dart';

/// Couleurs hausse/baisse cohérentes avec le thème (lisibles en clair
/// comme en sombre). Vert = gain, rouge = perte.
extension MarketColors on ColorScheme {
  Color get gain =>
      brightness == Brightness.dark ? const Color(0xFF2EE6A8) : const Color(0xFF0E9F6E);

  Color get loss => brightness == Brightness.dark
      ? const Color(0xFFFF6E63)
      : const Color(0xFFD23B31);

  /// Texte secondaire / description : repose sur [ColorScheme.onSurfaceVariant],
  /// dont les valeurs du thème garantissent le contraste dans les deux modes.
  Color get muted => onSurfaceVariant;

  /// Variation nulle / signal neutre (texte + bordures de pastille).
  Color get neutral => muted;
}

/// Style commun aux montants : chiffres tabulaires, graisse forte.
TextStyle priceTextStyle(TextStyle? base, ColorScheme colors) =>
    (base ?? const TextStyle()).copyWith(
      fontWeight: FontWeight.bold,
      fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
      color: (base?.color ?? colors.onSurface),
    );

/// Prix en FCFA : graisse forte + chiffres tabulaires.
class PriceText extends StatelessWidget {
  const PriceText(this.value, {super.key, this.style, this.unit = 'FCFA'});

  final double? value;
  final TextStyle? style;
  final String unit;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final text =
        value == null ? '—' : '${formatAmount(value)} $unit';
    return Text(text, style: priceTextStyle(style, colors));
  }
}

/// Pastille de variation arrondie : ▲ +1,2 % (pilule verte pleine) /
/// ▼ −0,9 % (pilule rouge translucide) — langage visuel « fintech »
/// (ref. new-design-ref : gains pleins, pertes atténuées).
class VariationChip extends StatelessWidget {
  const VariationChip(this.value, {super.key, this.showIcon = true});

  final double? value;

  /// Affiche la flèche directionnelle avant la valeur.
  final bool showIcon;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final v = value;
    final icon = v == null || v == 0
        ? Icons.remove
        : (v > 0 ? Icons.arrow_upward : Icons.arrow_downward);
    final isGain = v != null && v > 0;
    final isLoss = v != null && v < 0;

    // Gain : pilule pleine émeraude, texte sombre. Perte : rouge translucide,
    // texte rouge. Nul/indisponible : contour neutre discret.
    final background = isGain
        ? colors.gain
        : isLoss
            ? colors.loss.withValues(alpha: 0.14)
            : colors.surfaceContainerHighest.withValues(alpha: 0.55);
    final foreground = isGain
        ? (colors.brightness == Brightness.dark
            ? const Color(0xFF03231A)
            : Colors.white)
        : isLoss
            ? colors.loss
            : colors.neutral;

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(999),
        border: isGain
            ? null
            : Border.all(
                color: isLoss
                    ? colors.loss.withValues(alpha: 0.35)
                    : colors.outlineVariant.withValues(alpha: 0.7),
              ),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          if (showIcon) ...<Widget>[
            Icon(icon, size: 12, color: foreground),
            const SizedBox(width: 3),
          ],
          Text(
            formatPercent(v),
            style: Theme.of(context).textTheme.labelSmall?.copyWith(
                  color: foreground,
                  fontWeight: FontWeight.w600,
                  fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
                ),
          ),
        ],
      ),
    );
  }
}

/// Pastille neutre de plage d'années (« 2024-2029 ») pour une obligation :
/// contrairement aux actions, une obligation n'a pas de variation
/// quotidienne affichée (le titre se tient à l'échéance).
class YearRangeChip extends StatelessWidget {
  const YearRangeChip(this.label, {super.key});

  final String label;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: colors.surfaceContainerHighest.withValues(alpha: 0.55),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(
          color: colors.outlineVariant.withValues(alpha: 0.7),
        ),
      ),
      child: Text(
        label,
        style: Theme.of(context).textTheme.labelSmall?.copyWith(
              color: colors.muted,
              fontWeight: FontWeight.w600,
              fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
            ),
      ),
    );
  }
}

/// Petite pastille statistique (libellé + valeur), style « chip » arrondi.
class StatChip extends StatelessWidget {
  const StatChip({super.key, required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: colors.surfaceContainerHighest.withValues(alpha: 0.55),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: colors.outlineVariant.withValues(alpha: 0.6)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Text(
            label,
            style: theme.textTheme.labelSmall
                ?.copyWith(color: colors.muted, fontSize: 10.5),
          ),
          const SizedBox(height: 2),
          Text(
            value,
            style: theme.textTheme.labelMedium?.copyWith(
              fontWeight: FontWeight.w600,
              fontFeatures: const <FontFeature>[FontFeature.tabularFigures()],
            ),
          ),
        ],
      ),
    );
  }
}

/// AppBar standard de l'application avec halo dégradé discret dans la zone
/// d'en-tête (dégradé couleur primaire → transparent).
class KoraAppBar extends StatelessWidget implements PreferredSizeWidget {
  const KoraAppBar({super.key, required this.title, this.actions, this.bottom});

  final Widget title;
  final List<Widget>? actions;
  final PreferredSizeWidget? bottom;

  @override
  Size get preferredSize =>
      Size.fromHeight(kToolbarHeight + (bottom?.preferredSize.height ?? 0));

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return AppBar(
      title: title,
      actions: actions,
      bottom: bottom,
      flexibleSpace: DecoratedBox(
        decoration: BoxDecoration(
          gradient: LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: <Color>[
              colors.primary.withValues(alpha: 0.16),
              Colors.transparent,
            ],
          ),
        ),
      ),
    );
  }
}

/// Indicateur de chargement centré.
class LoadingView extends StatelessWidget {
  const LoadingView({super.key, this.message});

  final String? message;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          const CircularProgressIndicator(),
          if (message != null) ...<Widget>[
            const SizedBox(height: 16),
            Text(message!, style: Theme.of(context).textTheme.bodyMedium),
          ],
        ],
      ),
    );
  }
}

/// Marqueurs qui ne doivent jamais apparaître dans un message utilisateur :
/// exceptions techniques, pile d'appels, HTML, JSON brut, SQL…
final RegExp _technicalPattern = RegExp(
  r"dioexception|socketexception|httpexception|handshakeexception|"
  r"timeoutexception|formatexception|clientexception|stateerror|"
  r"type '.+' is not a subtype|traceback|sqlalchemy|"
  r"<!doctype html|<html|cloudflare|#\d+\s|\{|\[\{",
  caseSensitive: false,
);

final RegExp _urlPattern = RegExp(
  r"https?://[^\s)\]}>]+|www\.[^\s)\]}>]+|\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b|"
  r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:net|com|org|io|dev|ci|fr)\b(?::\d+)?",
  caseSensitive: false,
);

/// True si le message est une phrase propre présentable à l'utilisateur
/// (pas d'URL, pas de marqueur technique, pas de JSON).
bool isCleanUserMessage(String message) {
  if (message.trim().isEmpty) return false;
  return !_technicalPattern.hasMatch(message) && !_urlPattern.hasMatch(message);
}

/// Nettoie un message d'erreur avant affichage : aucune URL, aucun détail
/// d'infrastructure (exceptions, JSON, HTML d'erreur) ne doit fuiter vers
/// l'utilisateur. Les messages propres (français, venant du serveur) passent
/// tels quels ; tout le reste devient une phrase générique.
String userFacingError(String message) {
  if (isCleanUserMessage(message)) return message;
  // Un contexte français peut précéder le détail technique (ex. « Impossible
  // de charger le palmarès.\nDioException … ») : on conserve ce contexte.
  final technicalError = RegExp(
    r'DioException|SocketException|HandshakeException|HttpException|'
    r'TimeoutException|FormatException|ClientException|StateError|'
    r'<!doctype html|<html|Cloudflare',
    caseSensitive: false,
  ).firstMatch(message);

  final cleaned = message.replaceAll(_urlPattern, '').trim();
  final context = technicalError != null
      ? message.substring(0, technicalError.start).replaceAll(_urlPattern, '').trim()
      : (isCleanUserMessage(cleaned) ? cleaned : '');
  final lower = message.toLowerCase();

  final friendlyMessage =
      lower.contains('failed host lookup') ||
          lower.contains('socketexception') ||
          lower.contains('connection error') ||
          lower.contains('connection refused') ||
          lower.contains('network is unreachable')
      ? 'Connexion impossible. Vérifiez votre connexion puis réessayez.'
      : lower.contains('timeout') ||
            lower.contains('timed out') ||
            RegExp(r'\b(500|502|503|504|520|524)\b').hasMatch(lower) ||
            lower.contains('cloudflare') ||
            lower.contains('<html')
      ? 'Service temporairement indisponible. Réessayez dans quelques instants.'
      : 'Une erreur est survenue. Veuillez réessayer.';

  return context.isEmpty ? friendlyMessage : '$context\n$friendlyMessage';
}

/// Vue d'erreur avec bouton « Réessayer ».
class ErrorView extends StatelessWidget {
  const ErrorView({super.key, required this.message, this.onRetry});

  final String message;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    // Scrollable : le message d'erreur peut dépasser la hauteur disponible
    // sur de petits écrans (la vue vit dans une liste rafraîchissable).
    // minHeight seulement quand la hauteur est bornée : dans une ListView
    // (hauteur infinie) la vue s'ajuste à son contenu.
    return LayoutBuilder(
      builder: (context, constraints) => SingleChildScrollView(
        physics: const AlwaysScrollableScrollPhysics(),
        child: ConstrainedBox(
          constraints: BoxConstraints(
            minHeight:
                constraints.hasBoundedHeight ? constraints.maxHeight : 0,
          ),
          child: Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Icon(Icons.cloud_off_outlined, size: 48, color: colors.error),
                  const SizedBox(height: 12),
                  Text(
                    userFacingError(message),
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.bodyLarge,
                  ),
                  if (onRetry != null) ...<Widget>[
                    const SizedBox(height: 16),
                    FilledButton.tonalIcon(
                      onPressed: onRetry,
                      icon: const Icon(Icons.refresh),
                      label: const Text('Réessayer'),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Vue pour une liste vide.
class EmptyView extends StatelessWidget {
  const EmptyView({
    super.key,
    required this.message,
    this.icon = Icons.inbox_outlined,
    this.onRetry,
  });

  final String message;
  final IconData icon;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    // Même garde-fou qu'ErrorView : minHeight seulement si la hauteur est
    // bornée (dans une ListView, la vue s'ajuste à son contenu).
    return LayoutBuilder(
      builder: (context, constraints) => SingleChildScrollView(
        physics: const AlwaysScrollableScrollPhysics(),
        child: ConstrainedBox(
          constraints: BoxConstraints(
            minHeight:
                constraints.hasBoundedHeight ? constraints.maxHeight : 0,
          ),
          child: Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  Icon(icon, size: 48, color: colors.muted),
                  const SizedBox(height: 12),
                  Text(
                    message,
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.bodyLarge,
                  ),
                  if (onRetry != null) ...<Widget>[
                    const SizedBox(height: 16),
                    FilledButton.tonalIcon(
                      onPressed: onRetry,
                      icon: const Icon(Icons.refresh),
                      label: const Text('Réessayer'),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Message d'erreur inline (formulaires).
class FormError extends StatelessWidget {
  const FormError({super.key, required this.message});

  final String message;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Row(
        children: <Widget>[
          Icon(Icons.error_outline, size: 18, color: colors.error),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              message,
              style: TextStyle(color: colors.error),
            ),
          ),
        ],
      ),
    );
  }
}
