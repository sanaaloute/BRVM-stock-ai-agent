import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/ui.dart';
import '../market/market_models.dart';
import '../market/market_providers.dart';
import 'portfolio_models.dart';
import 'portfolio_providers.dart';

/// Écran pleine page d'import d'un relevé SGI :
/// 1. choix du document (PDF, DOCX, XLSX, CSV) → 2. vérification/édition des
/// lignes extraites (les informations manquantes sont signalées) → 3. résumé
/// et validation avant enregistrement dans le portefeuille.
class PortfolioImportScreen extends ConsumerStatefulWidget {
  const PortfolioImportScreen({super.key});

  @override
  ConsumerState<PortfolioImportScreen> createState() =>
      _PortfolioImportScreenState();
}

double? _parseAmount(String raw) {
  final cleaned = raw
      .replaceAll(' ', '') // espace insécable
      .replaceAll(' ', '') // espace fine insécable
      .replaceAll(' ', '')
      .replaceAll(',', '.');
  return double.tryParse(cleaned);
}

String _numText(double value) => value == value.roundToDouble()
    ? value.toInt().toString()
    : value.toString();

/// Ligne éditable de l'assistant : contrôleurs + état d'une transaction.
class _ImportRow {
  _ImportRow({
    required this.symbolController,
    required this.quantityController,
    required this.priceController,
    required this.amountController,
    required this.side,
    required this.date,
    required this.sgi,
    required this.issues,
  });

  factory _ImportRow.fromTransaction(SgiTransaction tx) {
    final isDividend = tx.side == 'dividend';
    return _ImportRow(
      symbolController: TextEditingController(text: tx.symbol ?? ''),
      quantityController: TextEditingController(
        text: !isDividend && (tx.quantity ?? 0) > 0
            ? _numText(tx.quantity!)
            : '',
      ),
      priceController: TextEditingController(
        text: !isDividend && (tx.price ?? 0) > 0 ? _numText(tx.price!) : '',
      ),
      amountController: TextEditingController(
        text: isDividend && (tx.amount ?? 0) > 0 ? _numText(tx.amount!) : '',
      ),
      side: tx.side ?? 'buy',
      date: DateTime.tryParse(tx.date ?? ''),
      sgi: tx.sgi,
      issues: List<String>.of(tx.issues),
    );
  }

  factory _ImportRow.empty() => _ImportRow(
    symbolController: TextEditingController(),
    quantityController: TextEditingController(),
    priceController: TextEditingController(),
    amountController: TextEditingController(),
    side: 'buy',
    date: null,
    sgi: 'Non affecté',
    issues: const <String>[],
  );

  final TextEditingController symbolController;
  final TextEditingController quantityController;
  final TextEditingController priceController;
  final TextEditingController amountController;
  String side; // 'buy' | 'sell' | 'dividend'
  DateTime? date;
  String sgi;
  List<String> issues;

  void dispose() {
    symbolController.dispose();
    quantityController.dispose();
    priceController.dispose();
    amountController.dispose();
  }

  /// Transaction confirmable, ou null si la ligne est incomplète/invalide.
  SgiTransaction? toTransaction() {
    final symbol = symbolController.text.trim().toUpperCase();
    final day = date;
    if (symbol.isEmpty || day == null) return null;
    final dayText = day.toIso8601String().substring(0, 10);
    if (side == 'dividend') {
      final amount = _parseAmount(amountController.text);
      if (amount == null || amount <= 0) return null;
      return SgiTransaction(
        symbol: symbol,
        side: side,
        date: dayText,
        amount: amount,
        sgi: sgi,
      );
    }
    final quantity = _parseAmount(quantityController.text);
    final price = _parseAmount(priceController.text);
    if (quantity == null || quantity <= 0 || price == null || price <= 0) {
      return null;
    }
    return SgiTransaction(
      symbol: symbol,
      side: side,
      date: dayText,
      quantity: quantity,
      price: price,
      amount: quantity * price,
      sgi: sgi,
    );
  }

  bool get isValid => toTransaction() != null;
}

class _PortfolioImportScreenState extends ConsumerState<PortfolioImportScreen> {
  int _step = 0;
  bool _parsing = false;
  bool _applying = false;
  String? _error;
  String? _fileName;
  String? _contentHash;
  List<String> _warnings = const <String>[];
  final List<_ImportRow> _rows = <_ImportRow>[];

  static const _stepTitles = <String>['Document', 'Vérification', 'Validation'];

  @override
  void dispose() {
    for (final row in _rows) {
      row.dispose();
    }
    super.dispose();
  }

  Future<void> _pickAndParse() async {
    setState(() {
      _parsing = true;
      _error = null;
    });
    try {
      final result = await FilePicker.platform.pickFiles(
        type: FileType.custom,
        allowedExtensions: const <String>['pdf', 'docx', 'xlsx', 'csv'],
        allowMultiple: false,
        withData: true,
      );
      if (result == null) return;
      final file = result.files.single;
      final bytes = file.bytes;
      if (bytes == null) {
        throw StateError('Impossible de lire le document sélectionné.');
      }
      if (bytes.length > 10 * 1024 * 1024) {
        throw StateError('Le document dépasse la taille maximale de 10 Mo.');
      }
      final preview = await ref
          .read(portfolioRepositoryProvider)
          .parseImport(bytes, file.name);
      if (!mounted) return;
      for (final row in _rows) {
        row.dispose();
      }
      _rows
        ..clear()
        ..addAll(preview.transactions.map(_ImportRow.fromTransaction));
      setState(() {
        _fileName = file.name;
        _contentHash = preview.contentHash;
        _warnings = preview.warnings;
        _step = 1;
      });
    } on StateError catch (error) {
      if (mounted) setState(() => _error = error.message);
    } catch (_) {
      if (mounted) {
        setState(() => _error = 'Impossible d’analyser ce document.');
      }
    } finally {
      if (mounted) setState(() => _parsing = false);
    }
  }

  void _addRow() {
    setState(() => _rows.add(_ImportRow.empty()));
  }

  void _removeRow(int index) {
    setState(() {
      _rows.removeAt(index).dispose();
    });
  }

  bool get _canReview => _rows.isNotEmpty && _rows.every((row) => row.isValid);

  Future<void> _confirm() async {
    final hash = _contentHash;
    if (hash == null || !_canReview) return;
    final transactions = _rows.map((row) => row.toTransaction()!).toList();
    setState(() {
      _applying = true;
      _error = null;
    });
    try {
      final result = await ref
          .read(portfolioRepositoryProvider)
          .confirmImport(hash, transactions);
      if (!mounted) return;
      ref.invalidate(portfolioProvider);
      ref.invalidate(portfolioHistoryProvider);
      ref.invalidate(accountPortfolioProvider);
      context.pop(
        'Import terminé : ${result['buy_count'] ?? 0} achat(s), '
        '${result['sell_count'] ?? 0} vente(s), '
        '${result['dividend_count'] ?? 0} dividende(s)/coupon(s).',
      );
    } on StateError catch (error) {
      if (mounted) setState(() => _error = error.message);
    } finally {
      if (mounted) setState(() => _applying = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final knownSymbols =
        ref.watch(allSymbolsProvider).valueOrNull ?? const <String>[];
    final brokers = ref.watch(brokersProvider).valueOrNull;
    return Scaffold(
      appBar: const KoraAppBar(title: Text('Importer un document SGI')),
      body: SafeArea(
        child: Column(
          children: <Widget>[
            _StepHeader(step: _step, titles: _stepTitles),
            Expanded(
              child: switch (_step) {
                0 => _buildDocumentStep(),
                1 => _buildReviewStep(knownSymbols, brokers),
                _ => _buildSummaryStep(),
              },
            ),
            if (_error != null)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: FormError(message: _error!),
              ),
            _buildBottomBar(),
          ],
        ),
      ),
    );
  }

  Widget _buildDocumentStep() {
    final theme = Theme.of(context);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        Text(
          'Sélectionnez un relevé de votre SGI (avis d’opérations, relevé de '
          'transactions ou de dividendes).',
          style: theme.textTheme.bodyLarge,
        ),
        const SizedBox(height: 8),
        Text(
          'Formats acceptés : PDF, DOCX, XLSX, CSV. Le document peut contenir '
          'plusieurs actions ou obligations achetées ou vendues le même jour : '
          'chaque ligne sera extraite puis affichée pour vérification.',
          style: theme.textTheme.bodyMedium,
        ),
        const SizedBox(height: 8),
        Text(
          'Le document n’est pas conservé. Taille maximale : 10 Mo.',
          style: theme.textTheme.bodySmall?.copyWith(
            color: theme.colorScheme.muted,
          ),
        ),
        if (_parsing)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 32),
            child: LoadingView(
              message:
                  'Analyse du document en cours…\n'
                  'Cela peut prendre jusqu’à une minute.',
            ),
          ),
      ],
    );
  }

  Widget _buildReviewStep(
    List<String> knownSymbols,
    List<BrokerEntry>? brokers,
  ) {
    final theme = Theme.of(context);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        Text(
          'Vérifiez les lignes extraites de « $_fileName ». Corrigez ou '
          'complétez les informations signalées, ou supprimez les lignes à ne '
          'pas importer.',
          style: theme.textTheme.bodyMedium,
        ),
        if (_warnings.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(
              _warnings.join('\n'),
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.tertiary,
              ),
            ),
          ),
        const SizedBox(height: 12),
        if (_rows.isEmpty)
          const EmptyView(
            message: 'Aucune transaction détectée dans ce document.',
            icon: Icons.find_in_page_outlined,
          )
        else
          for (var index = 0; index < _rows.length; index++)
            _TransactionCard(
              key: ObjectKey(_rows[index]),
              row: _rows[index],
              index: index,
              knownSymbols: knownSymbols,
              brokers: brokers,
              onDelete: () => _removeRow(index),
              onChanged: () => setState(() {
                // Dès que l'utilisateur reprend la main sur une ligne, les
                // problèmes d'extraction signalés ne sont plus d'actualité.
                if (_rows[index].issues.isNotEmpty) {
                  _rows[index].issues = <String>[];
                }
              }),
            ),
        const SizedBox(height: 8),
        OutlinedButton.icon(
          onPressed: _addRow,
          icon: const Icon(Icons.add),
          label: const Text('Ajouter une ligne'),
        ),
      ],
    );
  }

  Widget _buildSummaryStep() {
    final theme = Theme.of(context);
    var buys = 0, sells = 0, dividends = 0;
    var buyTotal = 0.0, sellTotal = 0.0, dividendTotal = 0.0;
    for (final row in _rows) {
      final tx = row.toTransaction();
      if (tx == null) continue;
      switch (tx.side) {
        case 'sell':
          sells++;
          sellTotal += tx.amount ?? 0;
        case 'dividend':
          dividends++;
          dividendTotal += tx.amount ?? 0;
        default:
          buys++;
          buyTotal += tx.amount ?? 0;
      }
    }
    return ListView(
      padding: const EdgeInsets.all(16),
      children: <Widget>[
        Text(
          'Résumé de l’import',
          style: theme.textTheme.titleMedium?.copyWith(
            fontWeight: FontWeight.bold,
          ),
        ),
        const SizedBox(height: 12),
        _SummaryLine(label: 'Achats', count: buys, total: buyTotal),
        _SummaryLine(label: 'Ventes', count: sells, total: sellTotal),
        _SummaryLine(
          label: 'Dividendes / coupons',
          count: dividends,
          total: dividendTotal,
        ),
        const SizedBox(height: 12),
        Text(
          'Les ventes sont déduites des titres détenus (par SGI). Les achats '
          'et dividendes sont ajoutés à votre portefeuille. Un même document '
          'ne peut être importé qu’une seule fois.',
          style: theme.textTheme.bodySmall?.copyWith(
            color: theme.colorScheme.muted,
          ),
        ),
      ],
    );
  }

  Widget _buildBottomBar() {
    // Le thème impose aux FilledButton une largeur minimale infinie (boutons
    // pleine largeur) : dans une Row, le bouton doit donc être dans un
    // Expanded, sinon la contrainte infinie plante la mise en page.
    final Widget primaryAction;
    if (_step == 0) {
      primaryAction = FilledButton.icon(
        onPressed: _parsing ? null : _pickAndParse,
        icon: const Icon(Icons.upload_file),
        label: const Text('Choisir le document'),
      );
    } else if (_step == 1) {
      primaryAction = FilledButton(
        onPressed: _canReview ? () => setState(() => _step = 2) : null,
        child: const Text('Suivant'),
      );
    } else {
      primaryAction = FilledButton(
        onPressed: (_applying || !_canReview) ? null : _confirm,
        child: _applying
            ? const SizedBox(
                width: 20,
                height: 20,
                child: CircularProgressIndicator(strokeWidth: 2),
              )
            : const Text('Valider et enregistrer'),
      );
    }
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
      child: Row(
        children: <Widget>[
          if (_step > 0)
            TextButton(
              onPressed: _applying ? null : () => setState(() => _step--),
              child: const Text('Précédent'),
            )
          else
            TextButton(
              onPressed: () => Navigator.of(context).maybePop(),
              child: const Text('Annuler'),
            ),
          const SizedBox(width: 12),
          Expanded(child: primaryAction),
        ],
      ),
    );
  }
}

class _StepHeader extends StatelessWidget {
  const _StepHeader({required this.step, required this.titles});

  final int step;
  final List<String> titles;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            'Étape ${step + 1}/3 — ${titles[step]}',
            style: theme.textTheme.labelLarge,
          ),
          const SizedBox(height: 8),
          LinearProgressIndicator(value: (step + 1) / titles.length),
        ],
      ),
    );
  }
}

class _SummaryLine extends StatelessWidget {
  const _SummaryLine({
    required this.label,
    required this.count,
    required this.total,
  });

  final String label;
  final int count;
  final double total;

  @override
  Widget build(BuildContext context) {
    return ListTile(
      dense: true,
      contentPadding: EdgeInsets.zero,
      title: Text(label),
      subtitle: Text('$count ligne(s)'),
      trailing: Text(
        formatFcfa(total),
        style: const TextStyle(fontWeight: FontWeight.bold),
      ),
    );
  }
}

/// Carte éditable d'une transaction extraite (achat, vente ou dividende).
class _TransactionCard extends StatelessWidget {
  const _TransactionCard({
    super.key,
    required this.row,
    required this.index,
    required this.knownSymbols,
    required this.brokers,
    required this.onDelete,
    required this.onChanged,
  });

  final _ImportRow row;
  final int index;
  final List<String> knownSymbols;
  final List<BrokerEntry>? brokers;
  final VoidCallback onDelete;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final hasIssues = row.issues.isNotEmpty;
    final brokerList = (brokers ?? const <BrokerEntry>[])
        .where((b) => (b.name ?? '').isNotEmpty)
        .toList();
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: hasIssues
              ? theme.colorScheme.tertiary
              : theme.colorScheme.outlineVariant.withValues(alpha: 0.4),
          width: hasIssues ? 1.5 : 1,
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    'Ligne ${index + 1}',
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Supprimer cette ligne',
                  visualDensity: VisualDensity.compact,
                  onPressed: onDelete,
                  icon: const Icon(Icons.delete_outline),
                ),
              ],
            ),
            if (hasIssues)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Icon(
                      Icons.warning_amber,
                      size: 16,
                      color: theme.colorScheme.tertiary,
                    ),
                    const SizedBox(width: 6),
                    Expanded(
                      child: Text(
                        'À compléter : ${row.issues.join(', ')}',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.tertiary,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            _SymbolField(
              controller: row.symbolController,
              knownSymbols: knownSymbols,
              onChanged: onChanged,
            ),
            const SizedBox(height: 8),
            SegmentedButton<String>(
              segments: const <ButtonSegment<String>>[
                ButtonSegment<String>(value: 'buy', label: Text('Achat')),
                ButtonSegment<String>(value: 'sell', label: Text('Vente')),
                ButtonSegment<String>(
                  value: 'dividend',
                  label: Text('Dividende'),
                ),
              ],
              selected: <String>{row.side},
              onSelectionChanged: (selection) {
                row.side = selection.first;
                onChanged();
              },
            ),
            const SizedBox(height: 8),
            if (row.side == 'dividend')
              _NumberField(
                controller: row.amountController,
                label: 'Montant perçu (FCFA)',
                onChanged: onChanged,
              )
            else
              Row(
                children: <Widget>[
                  Expanded(
                    child: _NumberField(
                      controller: row.quantityController,
                      label: 'Quantité',
                      onChanged: onChanged,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: _NumberField(
                      controller: row.priceController,
                      label: 'Prix unitaire (FCFA)',
                      onChanged: onChanged,
                    ),
                  ),
                ],
              ),
            const SizedBox(height: 8),
            Row(
              children: <Widget>[
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: () async {
                      final picked = await showDatePicker(
                        context: context,
                        initialDate: row.date ?? DateTime.now(),
                        firstDate: DateTime(1998), // Création de la BRVM.
                        lastDate: DateTime.now(),
                        locale: const Locale('fr', 'FR'),
                      );
                      if (picked != null) {
                        row.date = picked;
                        onChanged();
                      }
                    },
                    icon: const Icon(Icons.calendar_today, size: 16),
                    label: Text(
                      row.date == null
                          ? 'Date'
                          : row.date!.toIso8601String().substring(0, 10),
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: DropdownButtonFormField<String>(
                    initialValue:
                        brokerList.any((b) => b.name == row.sgi) ||
                            row.sgi == 'Non affecté'
                        ? row.sgi
                        : 'Non affecté',
                    isExpanded: true,
                    decoration: const InputDecoration(
                      labelText: 'SGI',
                      border: OutlineInputBorder(),
                    ),
                    items: <DropdownMenuItem<String>>[
                      const DropdownMenuItem<String>(
                        value: 'Non affecté',
                        child: Text('Non affecté'),
                      ),
                      for (final broker in brokerList)
                        DropdownMenuItem<String>(
                          value: broker.name!,
                          child: Text(
                            broker.sigle,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                    ],
                    onChanged: (value) {
                      row.sgi = value ?? 'Non affecté';
                      onChanged();
                    },
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _SymbolField extends StatelessWidget {
  const _SymbolField({
    required this.controller,
    required this.knownSymbols,
    required this.onChanged,
  });

  final TextEditingController controller;
  final List<String> knownSymbols;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context) {
    if (knownSymbols.isEmpty) {
      return TextField(
        controller: controller,
        textCapitalization: TextCapitalization.characters,
        decoration: const InputDecoration(
          labelText: 'Symbole',
          hintText: 'Ex. SONATEL',
          border: OutlineInputBorder(),
        ),
        onChanged: (_) => onChanged(),
      );
    }
    return Autocomplete<String>(
      initialValue: TextEditingValue(text: controller.text),
      optionsBuilder: (value) {
        final query = value.text.toUpperCase();
        if (query.isEmpty) return knownSymbols;
        return knownSymbols.where((s) => s.contains(query)).toList();
      },
      onSelected: (value) {
        controller.text = value;
        onChanged();
      },
      fieldViewBuilder: (context, fieldController, focusNode, _) {
        fieldController.text = controller.text;
        fieldController.addListener(() {
          controller.text = fieldController.text;
          onChanged();
        });
        return TextField(
          controller: fieldController,
          focusNode: focusNode,
          textCapitalization: TextCapitalization.characters,
          decoration: const InputDecoration(
            labelText: 'Symbole',
            hintText: 'Ex. SONATEL',
            border: OutlineInputBorder(),
          ),
        );
      },
    );
  }
}

class _NumberField extends StatelessWidget {
  const _NumberField({
    required this.controller,
    required this.label,
    required this.onChanged,
  });

  final TextEditingController controller;
  final String label;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context) {
    return TextField(
      controller: controller,
      keyboardType: const TextInputType.numberWithOptions(decimal: true),
      inputFormatters: <TextInputFormatter>[
        FilteringTextInputFormatter.allow(RegExp(r'[0-9., ]')),
      ],
      decoration: InputDecoration(
        labelText: label,
        border: const OutlineInputBorder(),
      ),
      onChanged: (_) => onChanged(),
    );
  }
}
