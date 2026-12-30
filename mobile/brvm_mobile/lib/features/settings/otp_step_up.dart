import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/models/auth_user.dart';
import '../../core/providers.dart';
import '../watchlist/watchlist_providers.dart' show dioDetailMessage;
import 'settings_providers.dart';

bool isOtpStepUpMessage(String message) {
  final m = message.toLowerCase();
  return m.contains('vérification') && m.contains('code');
}

/// État partagé des dialogues de sécurité : code OTP affiché uniquement après
/// une réponse serveur `otp_required` / `otp_invalid` (comptes sans mot de passe).
mixin OtpStepUpDialogState<T extends ConsumerStatefulWidget>
    on ConsumerState<T> {
  final TextEditingController otpController = TextEditingController();
  bool needsOtp = false;
  bool sendingOtp = false;

  bool trackOtpMessage(String message) {
    if (isOtpStepUpMessage(message)) {
      needsOtp = true;
      return true;
    }
    return false;
  }

  Future<void> sendStepUpCode() async {
    if (sendingOtp) return;
    setState(() => sendingOtp = true);
    final me = ref.read(meProvider).valueOrNull;
    final auth = ref.read(authStateProvider);
    final sessionUser = auth is AuthAuthenticated ? auth.user : null;
    final ident =
        me?.email ??
        sessionUser?.email ??
        me?.phone ??
        sessionUser?.phone ??
        '';
    try {
      if (ident.isEmpty) {
        throw const AuthException(
          'Aucun e-mail ni téléphone associé à ce compte.',
        );
      }
      await ref.read(authRepositoryProvider).requestVerificationCode(ident);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Code de vérification envoyé. Consultez vos messages.'),
        ),
      );
    } on AuthException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(e.message)));
      }
    } on DioException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              dioDetailMessage(e) ?? 'Impossible d’envoyer le code.',
            ),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => sendingOtp = false);
    }
  }

  void disposeOtp() => otpController.dispose();
}

class OtpStepUpField extends StatelessWidget {
  const OtpStepUpField({
    super.key,
    required this.controller,
    required this.sending,
    required this.onSend,
  });

  final TextEditingController controller;
  final bool sending;
  final VoidCallback onSend;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: <Widget>[
          Expanded(
            child: TextFormField(
              key: const Key('step-up-otp-input'),
              controller: controller,
              keyboardType: TextInputType.number,
              maxLength: 8,
              decoration: const InputDecoration(
                labelText: 'Code de vérification',
                hintText: '6 chiffres',
                counterText: '',
                border: OutlineInputBorder(),
                isDense: true,
              ),
            ),
          ),
          const SizedBox(width: 8),
          TextButton(
            onPressed: sending ? null : onSend,
            child: Text(sending ? 'Envoi…' : 'Envoyer le code'),
          ),
        ],
      ),
    );
  }
}
