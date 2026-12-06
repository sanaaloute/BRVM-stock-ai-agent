import 'package:flutter/material.dart';

/// Logo de société BRVM : image locale quand elle existe, sinon pastille
/// colorée portant le ticker. Les images se déposent dans
/// `assets/logos/` sous le nom du symbole normalisé (ex. `BOAB.png`,
/// `FSNLC_O1.png` pour `FSNLC.O1`) — tout symbole sans image conserve
/// la pastille de repli, donc les logos peuvent être ajoutés au fil
/// de l'eau sans toucher au code.
class CompanyLogo extends StatelessWidget {
  const CompanyLogo({
    super.key,
    required this.symbol,
    this.size = 44,
    this.shape = BoxShape.circle,
  });

  final String symbol;
  final double size;
  final BoxShape shape;

  /// Symbole → nom de fichier : majuscules, tout sauf [A-Z0-9] remplacé
  /// par `_` (les tranches obligataires « FSNLC.O1 » deviennent « FSNLC_O1 »).
  static String assetSlug(String symbol) =>
      symbol.trim().toUpperCase().replaceAll(RegExp(r'[^A-Z0-9]+'), '_');

  /// Palette déterministe : une couleur stable par symbole, choisie par
  /// hachage — la pastille d'un titre garde la même teinte partout.
  static const _palette = <Color>[
    Color(0xFF0E9F6E), // émeraude
    Color(0xFF2F7EEB), // bleu
    Color(0xFF8B5CF6), // violet
    Color(0xFFD4A94E), // doré
    Color(0xFFDC6A68), // corail
    Color(0xFF2AA8A0), // turquoise
    Color(0xFF3D8B4E), // vert forêt
    Color(0xFFB8860B), // vieil or
  ];

  Color _color() {
    var hash = 0;
    for (final code in symbol.codeUnits) {
      hash = (hash * 31 + code) & 0x7fffffff;
    }
    return _palette[hash % _palette.length];
  }

  /// Étiquette de la pastille : le ticker complet s'il tient, sinon les
  /// premières lettres (lisible jusqu'à ~5 caractères à taille 44).
  String get _label {
    final cleaned = symbol.trim().toUpperCase();
    if (cleaned.length <= 5) return cleaned;
    return cleaned.substring(0, 4);
  }

  @override
  Widget build(BuildContext context) {
    final slug = assetSlug(symbol);
    final radius = BorderRadius.circular(shape == BoxShape.circle ? size / 2 : 10);
    return ClipRRect(
      borderRadius: radius,
      child: Container(
        width: size,
        height: size,
        color: _color(),
        alignment: Alignment.center,
        child: Image.asset(
          'assets/logos/$slug.png',
          width: size,
          height: size,
          fit: BoxFit.cover,
          // Pas d'image pour ce symbole : pastille ticker en repli.
          errorBuilder: (_, _, _) => Text(
            _label,
            style: TextStyle(
              color: Colors.white,
              fontWeight: FontWeight.w700,
              fontSize: size * (shape == BoxShape.circle ? 0.30 : 0.28),
              letterSpacing: 0.4,
              height: 1,
            ),
            maxLines: 1,
            overflow: TextOverflow.clip,
            softWrap: false,
          ),
        ),
      ),
    );
  }
}
