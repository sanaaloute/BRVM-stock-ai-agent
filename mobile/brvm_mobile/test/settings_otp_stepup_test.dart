import 'package:brvm_mobile/core/api_client.dart';
import 'package:brvm_mobile/core/auth_repository.dart';
import 'package:brvm_mobile/core/models/auth_user.dart';
import 'package:brvm_mobile/core/providers.dart';
import 'package:brvm_mobile/core/token_storage.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_models.dart';
import 'package:brvm_mobile/features/portfolio/portfolio_providers.dart';
import 'package:brvm_mobile/features/settings/settings_providers.dart';
import 'package:brvm_mobile/features/settings/settings_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _StepUpAuthRepo extends AuthRepository {
  _StepUpAuthRepo(this.user)
    : super(ApiClient(TokenStorage(MemoryKeyValueStore())));

  AuthUser user;
  String? requestedFor;
  final List<String?> otpSeen = <String?>[];

  @override
  Future<AuthUser> me() async => user;

  @override
  Future<void> requestVerificationCode(String identifier) async {
    requestedFor = identifier;
  }

  @override
  Future<AuthUser> updateProfile({
    String? name,
    String? email,
    String? phone,
    String? currentPassword,
    String? otpCode,
  }) async {
    otpSeen.add(otpCode);
    final identChanged =
        (email != null && email != user.email) ||
        (phone != null && phone != user.phone);
    if (identChanged && otpCode != '123456') {
      throw const AuthException(
        'Code de vérification requis pour modifier l\'e-mail ou le numéro de ce compte sans mot de passe. Demandez un code puis saisissez-le.',
      );
    }
    user = AuthUser(
      id: user.id,
      email: email ?? user.email,
      phone: phone ?? user.phone,
      name: (name ?? '').isEmpty ? user.name : name,
      hasPassword: user.hasPassword,
      hasTelegram: user.hasTelegram,
    );
    return user;
  }
}

class _FakeSettingsRepo extends SettingsRepository {
  _FakeSettingsRepo() : super(ApiClient(TokenStorage(MemoryKeyValueStore())));

  @override
  Future<Quota> getQuota() async => const Quota(used: 0, limit: 10);
}

class _FakePortfolioRepo extends PortfolioRepository {
  _FakePortfolioRepo() : super(ApiClient(TokenStorage(MemoryKeyValueStore())));

  @override
  Future<PortfolioData> get({String? sgi}) async => PortfolioData(
    summary: const PortfolioSummary(),
    positions: const <Position>[],
    sgiBreakdown: const <SgiSummary>[],
  );
}

void main() {
  testWidgets(
    'passwordless profile email change prompts for OTP and retries with code',
    (tester) async {
      tester.view.physicalSize = const Size(420, 1000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      const initialUser = AuthUser(
        id: 'u-otp',
        email: 'avant@brvm.ci',
        hasPassword: false,
        hasTelegram: false,
      );
      final repo = _StepUpAuthRepo(initialUser);
      final storage = TokenStorage(MemoryKeyValueStore());
      await storage.saveSession(
        const AuthSession(
          user: initialUser,
          accessToken: 'at',
          accessExpiresIn: 900,
          refreshToken: 'rt',
          refreshExpiresIn: 1209600,
          tokenType: 'Bearer',
        ),
      );

      await tester.pumpWidget(
        ProviderScope(
          overrides: <Override>[
            storageProvider.overrideWithValue(storage),
            authRepositoryProvider.overrideWithValue(repo),
            settingsRepositoryProvider.overrideWithValue(_FakeSettingsRepo()),
            portfolioRepositoryProvider.overrideWithValue(_FakePortfolioRepo()),
          ],
          child: const MaterialApp(home: SettingsScreen()),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.byTooltip('Modifier le profil'));
      await tester.pumpAndSettle();

      // Initially no OTP field is shown (no clutter for password accounts / first attempt).
      expect(find.byKey(const Key('step-up-otp-input')), findsNothing);

      await tester.enterText(
        find.widgetWithText(TextFormField, 'E-mail'),
        'nouveau@brvm.ci',
      );
      await tester.tap(find.widgetWithText(FilledButton, 'Enregistrer'));
      await tester.pumpAndSettle();

      // Server asked for OTP -> field now visible
      expect(find.byKey(const Key('step-up-otp-input')), findsOneWidget);

      // Send verification code
      await tester.tap(find.text('Envoyer le code'));
      await tester.pumpAndSettle();
      expect(repo.requestedFor, 'avant@brvm.ci');

      // Enter OTP and submit again
      await tester.enterText(
        find.byKey(const Key('step-up-otp-input')),
        '123456',
      );
      await tester.tap(find.widgetWithText(FilledButton, 'Enregistrer'));
      await tester.pumpAndSettle();

      expect(find.byType(AlertDialog), findsNothing);
      expect(repo.otpSeen.last, '123456');
      expect(repo.user.email, 'nouveau@brvm.ci');
      expect(tester.takeException(), isNull);
    },
  );
}
