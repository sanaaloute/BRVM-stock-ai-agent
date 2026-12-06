import 'package:brvm_mobile/core/ui.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('userFacingError', () {
    test('les messages propres du serveur passent tels quels', () {
      expect(
        userFacingError('E-mail/numéro ou mot de passe incorrect.'),
        'E-mail/numéro ou mot de passe incorrect.',
      );
      expect(
        userFacingError('Trop de tentatives. Veuillez réessayer plus tard.'),
        'Trop de tentatives. Veuillez réessayer plus tard.',
      );
    });

    test('les URLs internes ne fuient jamais vers l’utilisateur', () {
      final result = userFacingError(
        'DioException [connection error]: The request was made to '
        '"https://kbourse.neobytech.net/mobile/v1/auth/login"',
      );
      expect(result, isNot(contains('kbourse')));
      expect(result, isNot(contains('http')));
      expect(result, isNot(contains('DioException')));
      expect(result, contains('Connexion impossible'));
    });

    test('les erreurs 5xx / Cloudflare deviennent un message de service', () {
      final result = userFacingError(
        'DioException [bad response]: 502 https://10.0.2.2:8001/mobile/v1/portfolio',
      );
      expect(result, isNot(contains('10.0.2.2')));
      expect(result, contains('Service temporairement indisponible'));
    });

    test('les erreurs de parsing/JSON ne montrent rien de technique', () {
      final result = userFacingError(
        "FormatException: Unexpected character (at line 3) {\"detail\": ...}",
      );
      expect(result, isNot(contains('FormatException')));
      expect(result, isNot(contains('detail')));
      expect(result, 'Une erreur est survenue. Veuillez réessayer.');
    });

    test('le contexte français précédent l’erreur technique est conservé', () {
      final result = userFacingError(
        'Impossible de charger le palmarès.\nDioException [connection error] '
        'https://kbourse.neobytech.net/mobile/v1/market/palmares',
      );
      expect(result, startsWith('Impossible de charger le palmarès.'));
      expect(result, contains('Connexion impossible'));
      expect(result, isNot(contains('http')));
    });

    test('isCleanUserMessage distingue propre et technique', () {
      expect(isCleanUserMessage('Vérifiez les informations saisies.'), isTrue);
      expect(isCleanUserMessage('voir https://exemple.com'), isFalse);
      expect(isCleanUserMessage('Erreur: {"detail": "x"}'), isFalse);
      expect(isCleanUserMessage('  '), isFalse);
    });
  });
}
