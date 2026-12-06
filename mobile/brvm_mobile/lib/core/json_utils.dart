/// Conversion défensive des valeurs JSON renvoyées par le backend.
/// Toutes les clés des réponses de l'API sont optionnelles.
library;

/// Convertit une valeur quelconque en [double] si possible.
/// Gère les nombres, les chaînes avec virgule décimale française
/// (« 12 345,6 % », « +1,2 »), les espaces insécables et le symbole %.
double? asDouble(dynamic value) {
  if (value == null) return null;
  if (value is num) return value.toDouble();
  if (value is String) {
    final cleaned = value
        .replaceAll(RegExp(r'[\s\u00A0\u202F]'), '')
        .replaceAll(',', '.')
        .replaceAll('%', '')
        .replaceAll('+', '');
    if (cleaned.isEmpty) return null;
    return double.tryParse(cleaned);
  }
  return null;
}

/// Convertit une valeur quelconque en [int] si possible.
int? asInt(dynamic value) {
  if (value == null) return null;
  if (value is int) return value;
  if (value is num) return value.toInt();
  if (value is String) {
    final cleaned = value.replaceAll(RegExp(r'[\s\u00A0\u202F]'), '');
    return int.tryParse(cleaned);
  }
  return null;
}

/// Convertit une valeur quelconque en [String] non vide si possible.
String? asString(dynamic value) {
  if (value == null) return null;
  if (value is String) {
    final trimmed = value.trim();
    return trimmed.isEmpty ? null : trimmed;
  }
  return value.toString();
}

/// Convertit une valeur en [Map<String, dynamic>].
Map<String, dynamic> asMap(dynamic value) {
  if (value is Map) {
    return value.map((key, v) => MapEntry(key.toString(), v));
  }
  return <String, dynamic>{};
}

/// Convertit une valeur en [List] de cartes.
List<Map<String, dynamic>> asMapList(dynamic value) {
  if (value is List) {
    return value.whereType<Map>().map(asMap).toList();
  }
  return <Map<String, dynamic>>[];
}

/// Convertit une valeur en liste de chaînes.
List<String> asStringList(dynamic value) {
  if (value is List) {
    return value.map(asString).whereType<String>().toList();
  }
  return const <String>[];
}

/// Convertit une valeur en liste de nombres (num ou chaînes numériques ;
/// entrées invalides ignorées) — utilisée pour les mini-historiques
/// (sparklines) des cartes du palmarès.
List<double> asDoubleList(dynamic value) {
  if (value is List) {
    return value.map(asDouble).whereType<double>().toList();
  }
  return const <double>[];
}

/// Booléen tolérant (« true », 1, true…).
bool asBool(dynamic value, {bool defaultValue = false}) {
  if (value is bool) return value;
  if (value is num) return value != 0;
  if (value is String) return value.toLowerCase() == 'true';
  return defaultValue;
}

/// Traduit la liste `detail` d'une erreur 422 FastAPI
/// (`[{type: string_too_short, loc: [body, password], msg: ...}]`) en un
/// message français lisible au lieu du verbatim JSON brut.
String friendlyValidationMessage(List<dynamic> errors) {
  const fieldLabels = <String, String>{
    'identifier': 'L’identifiant',
    'email': 'L’e-mail',
    'phone': 'Le numéro de téléphone',
    'password': 'Le mot de passe',
    'current_password': 'Le mot de passe actuel',
    'new_password': 'Le nouveau mot de passe',
    'code': 'Le code de vérification',
    'display_name': 'Le nom affiché',
    'symbol': 'Le symbole',
    'amount': 'Le montant',
    'quantity': 'La quantité',
    'price': 'Le prix',
  };
  final messages = <String>{};
  for (final raw in errors) {
    final item = asMap(raw);
    final loc = item['loc'];
    final field = loc is List && loc.isNotEmpty ? loc.last.toString() : '';
    final label = fieldLabels[field] ??
        (field.isEmpty ? 'Un champ' : 'Le champ « $field »');
    final type = asString(item['type']) ?? '';
    if (type == 'missing' || type.startsWith('string_too_short')) {
      messages.add('$label est requis.');
    } else if (type.startsWith('string_too_long')) {
      messages.add('$label est trop long.');
    } else {
      messages.add('$label est invalide.');
    }
  }
  if (messages.isEmpty) return 'Vérifiez les informations saisies.';
  return messages.join('\n');
}
