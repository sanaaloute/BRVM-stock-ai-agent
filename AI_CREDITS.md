# Crédits IA — calcul et mesure

Ce document décrit le système de crédits IA de Kora Bourse (BRVM) de bout en
bout : comment un crédit est défini, comment la consommation est mesurée par
requête, comment le solde est débité et renouvelé, et comment les forfaits
sont dimensionnés pour garantir la marge.

Fichiers concernés :

| Fichier | Rôle |
|---|---|
| `app/services/pricing.py` | Conversion tokens → crédits, table de prix par modèle |
| `app/services/tiers.py` | Allotments mensuels par forfait (`monthly_credits`) + prix commerciaux (XOF) |
| `app/models/metering.py` | Comptage des tokens par requête (callback LangChain `UsageCollector`) |
| `app/agents/graph.py` | Attache le collector à chaque run ; expose `result["_usage"]` |
| `app/api/chat.py` | Barrière pré-requête (`_credits_reject`) + débit post-run (`_meter_run`) |
| `app/utils/user_db.py` | Cycle de vie du solde (`get_credit_state`, `set_tier`, `record_ai_usage`) |
| `app/db/models.py`, migration `0011` | Colonnes `users.tier/credits_*`, `usage_daily.tokens_*/credits`, table `payments` |
| `app/services/yengapay.py`, `app/api/payments.py` | Paiements Mobile Money (intent, webhook HMAC, statut) |
| `app/api/mobile.py` | Exposition au client (`GET /mobile/v1/quota` → bloc `credits`) |

## 1. Définition du crédit

**1 crédit IA = 0,01 USD de coût modèle au prix catalogue** (`CREDIT_VALUE_USD`
dans `pricing.py`). Le crédit est une unité de compte interne : l'utilisateur
ne voit que des crédits, jamais des dollars ni des tokens.

Les prix par modèle sont les prix catalogue OpenRouter par million de tokens,
majorés des ~5 % de frais de rechargement de crédits OpenRouter, de sorte
qu'un crédit brûlé couvre toujours la dépense réelle chez le fournisseur :

```python
MODEL_PRICES_PER_MTOK = {
    "deepseek/deepseek-v4-flash": (0.0945, 0.189),  # (entrée, sortie) USD / 1M tokens
    "deepseek/deepseek-v4-pro": (0.9345, 1.5822),
    "anthropic/claude-sonnet-4.5": (3.15, 15.75),
}
DEFAULT_PRICE_PER_MTOK = (3.15, 15.75)  # modèle inconnu -> prix frontier
```

Deux règles de robustesse :

- **Préfixe de routage ignoré** : `bare_model()` enlève `openrouter/`, `openai/`
  avant la recherche de prix.
- **Modèle inconnu = prix frontier** : si un nouveau modèle arrive avant la
  mise à jour de la table, il est facturé au tarif le plus cher. On ne
  sous-facture jamais par accident.

## 2. Conversion tokens → crédits

Pour un appel donné :

```
coût_usd  = (tokens_entrée × prix_entrée + tokens_sortie × prix_sortie) / 1_000_000
crédits   = coût_usd / 0.01
```

Exemples (22 000 tokens en entrée, 4 900 en sortie — une requête d'analyse
typique avec contexte portefeuille) :

- DeepSeek v4 Flash : (22 000 × 0,0945 + 4 900 × 0,189) / 1M = 0,0030 USD → **≈ 0,3 crédit**
- DeepSeek v4 Pro : (22 000 × 0,9345 + 4 900 × 1,5822) / 1M = 0,0283 USD → **≈ 2,8 crédits**
- Claude Sonnet 4.5 : (22 000 × 3,15 + 4 900 × 15,75) / 1M = 0,1464 USD → **≈ 14,6 crédits**

Le coût est **proportionnel au prix réel du modèle utilisé**, ce qui reflète
la répartition des modèles par rôle : routage (NLU/supervisor) et workers sur
le modèle primaire bon marché (`OPENROUTER_MODEL`), agents d'analyse
approfondie (advisor, portfolio, analytics, prediction, company_details) sur
`SYNTHESIS_MODEL` (voir `get_agent_llm` dans `app/models/llm.py`).

## 3. Mesure : un collector par requête

Contrairement au pattern « compteurs partagés + snapshot avant/après »
(dangereux ici : les clients LLM sont **mutualisés** entre requêtes via
`_llm_cache` et 4 agents peuvent tourner en parallèle), chaque run du graphe
porte son propre compteur :

```python
# app/models/metering.py — un UsageCollector par requête, propagé par
# LangChain à tous les appels LLM imbriqués (nlu, supervisor, sous-graphes
# ReAct des workers) via run_config["callbacks"].
collector = UsageCollector()
run_config = _run_config(thread_id, telegram_user_id, callbacks=[collector])
result = graph.invoke(initial, config=run_config)
result["_usage"] = collector.snapshot()   # {totals, by_model}
```

`on_llm_end` lit `llm_output["token_usage"]` (avec repli sur
`usage_metadata` des messages) et cumule **par modèle** : une requête qui
touche 3 modèles est mesurée modèle par modèle. Le provider OpenRouter est
créé avec `stream_usage=True` (`provider_openrouter.py`) pour que les appels
streamés renvoient aussi leur usage.

Après un run réussi, `_meter_run` (`app/api/chat.py`) :

1. lit `result["_usage"]` ;
2. **fallback hors-ligne** : si le delta est nul (pas d'`usage` renvoyé par
   le provider), les tokens sont estimés à ~4 caractères/token à partir de la
   question et de la réponse, facturés au tarif frontier — la mesure reste
   réaliste et on ne sous-facture jamais par défaut d'attribution ;
3. convertit en crédits (`pricing.meter_run`, arrondi à 4 décimales) ;
4. appelle `user_db.record_ai_usage(...)` et **ne lève jamais d'exception** :
   la mesure ne doit jamais casser la réponse à l'utilisateur.

Seuls les runs **terminés** sont facturés : une requête qui échoue (erreur
LLM, timeout) n'est pas débitée.

## 4. Enregistrement : usage quotidien + débit atomique

`record_ai_usage` (`app/utils/user_db.py`) fait deux choses dans **la même
transaction** :

1. upsert de la ligne `usage_daily` du jour (clé `user_id + day`) : somme des
   tokens entrée/sortie, `count + 1`, somme des crédits ;
2. débit du solde : `credits_balance = max(0, balance - crédits)`. Si le solde
   était NULL (cycle jamais ouvert), il est d'abord initialisé à l'allotment
   du forfait.

Schéma (migration `0011_credits_payments`) :

```sql
ALTER TABLE users ADD COLUMN tier TEXT NOT NULL DEFAULT 'free';
ALTER TABLE users ADD COLUMN tier_expires_at TEXT NOT NULL DEFAULT '';
ALTER TABLE users ADD COLUMN credits_balance REAL;          -- NULL = cycle pas ouvert
ALTER TABLE users ADD COLUMN credits_reset_at TEXT NOT NULL DEFAULT '';
ALTER TABLE usage_daily ADD COLUMN tokens_in INTEGER NOT NULL DEFAULT 0;
ALTER TABLE usage_daily ADD COLUMN tokens_out INTEGER NOT NULL DEFAULT 0;
ALTER TABLE usage_daily ADD COLUMN credits REAL NOT NULL DEFAULT 0;
CREATE TABLE payments (id TEXT PRIMARY KEY, principal_id …, reference UNIQUE, …);
```

## 5. Cycle de vie du solde (30 jours)

`get_credit_state(principal_id)` est appelé paresseusement — au premier
contrôle — et gère tout le cycle sans tâche planifiée :

- **Ouverture** : solde NULL → on crédite l'allotment du forfait et on fixe
  `credits_reset_at = maintenant + 30 jours`.
- **Renouvellement** : `credits_reset_at` dépassé → remise à l'allotment
  complet, nouveau `reset_at` à +30 jours. **Les crédits ne se reportent pas**
  d'une période à l'autre.
- **Expiration d'un forfait payant** : `tier_expires_at` dépassé →
  rétrogradation en `free` et réouverture immédiate du cycle à l'allotment
  gratuit (on ne garde pas un solde payant jusqu'à l'ancienne date de reset).
- **Paiement / octroi admin** : `set_tier(principal_id, tier, days=30)`
  (appelé par le webhook YengaPay) applique le forfait, ouvre un cycle frais
  à l'allotment plein et fixe l'expiration.
- **Panne de base de données** : `get_credit_state` renvoie `None` → tous les
  appelants traitent `None` comme « ne pas bloquer ». Une panne de mesure ne
  met jamais le service en panne.

## 6. Application (enforcement)

La barrière est `_credits_reject` (`app/api/chat.py`), appelée au début de
chaque requête chat (sync et SSE) **avant** tout travail LLM :

1. Appelants sans identité DB (`telegram_user_id` absent, clients API-key de
   dev) et ids exemptés (`QUOTA_EXEMPT_IDS`) : non mesurés, on passe.
2. Plafond anti-abus : tokens du jour ≥ `daily_token_budget` (5 M tokens,
   même valeur sur tous les forfaits) → refus. C'est un garde-fou, pas une
   limite commerciale.
3. Si les crédits sont activés : `get_credit_state` (ce qui ouvre/renouvelle
   le cycle au passage) et **solde ≤ 0 → refus** avec un message invitant à
   passer au forfait supérieur ou à attendre le renouvellement.

Il n'y a **volontairement pas de limite de nombre de requêtes par jour** en
mode crédits : l'utilisateur consomme ses crédits à son rythme jusqu'à
épuisement. Le quota journalier `DAILY_FREE_QUOTA` (30 requêtes/jour) ne
s'applique **que** quand les crédits sont désactivés (dev Afrikia).

Activation (`pricing.credits_enabled()`) :

- automatique **ON** quand `LLM_PROVIDER=openrouter` (facturation réelle par
  token) ;
- automatique OFF en dev (provider Afrikia, coût infra forfaitaire) ;
- forçable dans les deux sens par `CREDITS_ENABLED=true|false`.

Côté client, `GET /mobile/v1/quota` renvoie `{used, limit, exempt, tier,
credits: {enabled, balance, monthly_credits, reset_at}}` — c'est ce qui
alimente la jauge de l'écran Abonnement. Les réponses chat incluent le même
bloc `credits` (`tier` + solde) dans leur charge utile finale.

## 7. Paiements Mobile Money (YengaPay)

Agrégateur YengaPay (Orange Money, Moov, Telecel, Coris, Wave) — checkout
hébergé :

1. `POST /mobile/v1/payments/intent {tier}` crée la ligne `payments`
   (status `pending`) puis l'intent YengaPay → renvoie `checkout_url` ;
   l'app ouvre cette URL (navigateur) où l'utilisateur choisit son opérateur.
2. YengaPay notifie `POST /mobile/v1/payments/webhook` (public, vérifié
   HMAC-SHA256 via l'en-tête `X-Webhook-Hash` et le secret du projet).
   `transition_payment_status` est idempotent : `paid` est terminal, un
   webhook rejoué ne re-crédite jamais le forfait. `paid` → `set_tier`.
3. L'app interroge `GET /mobile/v1/payments/{id}/status` (polling) : si la
   ligne est encore `pending` et qu'on a un `intent_id`, le provider est
   consulté une fois — un webhook manqué est appliqué exactement comme s'il
   était arrivé (y compris l'octroi du forfait).

Config : `YENGAPAY_API_KEY / GROUP_ID / PROJECT_ID / ENVIRONMENT /
WEBHOOK_SECRET` (les noms `LEGAL_AI_YENGAPAY_*` sont acceptés en repli).
L'URL de webhook se configure dans le projet YengaPay :
`https://<domaine>/mobile/v1/payments/webhook`.

## 8. Dimensionnement des forfaits et marge

| Forfait | Prix / 30 j | Crédits / 30 j | Coût si brûlés à 100 % (modèle frontier) |
|---|---|---|---|
| Gratuit | 0 XOF | 60 | 0,60 USD (coût d'acquisition) |
| Standard | 1 500 XOF | 250 | 2,50 USD |
| Pro | 4 000 XOF | 700 | 7,00 USD |

À ~600 XOF/USD et ~3 % de frais agrégateur : Standard net ≈ 2,43 USD, Pro
net ≈ 6,45 USD. Le pire cas théorique (100 % des crédits brûlés au tarif
frontier de secours) serait proche du point mort — il est encore moins
réaliste ici : le routage et les workers tournent sur DeepSeek v4 Flash
(~33× moins cher en entrée que le frontier), seuls les agents d'analyse
profonde tournent sur le modèle Pro (~3× moins cher), et la plupart des
utilisateurs ne brûlent qu'une fraction de leur allotment.

Règle de dimensionnement (à appliquer avant tout changement de prix ou
d'allotment) :

```
crédits_mensuels ≤ (prix_net_après_frais_USD × (1 − marge_cible)) / 0.01
```

Si l'usage réel dérive vers le modèle frontier, baisser les allotments via
`TIER_CATALOG_JSON` (ex. `{"standard": {"monthly_credits": 170}}`) plutôt que
de changer le code.
