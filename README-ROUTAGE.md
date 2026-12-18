# Routeur automatique de profils Mistral — déploiement sur le VPS (18/12/2026)

Objectif : chaque ordre reçu par l'agent VPS (`harness.py --ask`, donc Bot-pi-agent
et le worker de nuit) est automatiquement routé vers un profil de modèle **100 % Mistral** :

| Profil | Modèle | reasoning_effort | Usage |
|---|---|---|---|
| `nano-low` | `mistral-5-0-nano` | `low` | tâches courtes du quotidien (uptime, status, logs, listes…) |
| `flash-low` | `mistral-5-0-flash` | `low` | défaut pour un ordre standard |
| `flash-high` | `mistral-5-0-flash` | `high` | diagnostic, audit, recherche approfondie, code, sécurité |
| `flash-max` | `mistral-5-0-flash` | `max` | réservé aux demandes explicites « effort max » |

Classification : règles déterministes d'abord (gratuit), puis petit LLM routeur
(`mistral-5-0-nano`) si aucune règle ne matche, fallback `flash-low` si le routeur échoue.
`--model` en CLI reste prioritaire (profil « manuel »). `HARNESS_ROUTING=off` désactive tout.

Garanties « strictement Mistral » (mode strict ON par défaut) :
- `MISTRAL_API_URL` doit pointer vers `*.mistral.ai` (global ou `api.eu.mistral.ai`, +10 %) ;
- `HARNESS_MODEL` doit être un modèle Mistral (whitelist de préfixes) ;
- sinon le harness refuse de démarrer. Plan de secours OpenRouter (épisode crédit épuisé)
  reste possible UNIQUEMENT avec `HARNESS_STRICT_MISTRAL=0` + `HARNESS_ALLOW_NON_MISTRAL_URL=1`.

Autre changement : la **compaction de contexte reste toujours sur le petit modèle**
(`HARNESS_SUMMARY_MODEL`), jamais sur le modèle principal (Flash), pour ne pas payer
la compaction au prix fort.

## Fichiers livrés (à poser dans /home/ubuntu/pi-harness/)

- `harness/routing.py` (nouveau)
- `harness/config.py` (patché : nouvelles vars + validation strict)
- `harness/model.py` (patché : envoi de `reasoning_effort` si le modèle le supporte)
- `harness/agent.py` (patché : compaction sur `summary_model`)
- `harness.py` (patché : routage auto du `--ask`, ligne 🧭 dans le rapport)
- `.env.example`, `AGENTS.md` (documentation)
- `tests/test_routing.py` (tests hors-ligne, aucun appel réseau)

## Procédure de déploiement (ordre Telegram + PuTTY, pattern habituel)

1. Upload des 8 fichiers via fichiers.rennesdev.fr dans `/home/ubuntu/pi-harness/`
   (les 4 fichiers `harness/` dans `harness/`, `harness.py` à la racine, etc.).
2. Ordre Bot-pi-agent (1-3 commandes, sorties brutes) : vérifier les fichiers
   (`head` de `harness/routing.py`, `grep -c "routing" harness/config.py harness.py`,
   `grep -c "reasoning_effort" harness/model.py`, `grep -c "summary_model" harness/agent.py`).
3. **PuTTY (Emmanuel)** : tests hors-ligne AVANT toute activation :
   `cd /home/ubuntu/pi-harness && python3 -m unittest discover -s tests` (attendu : tous OK,
   dont les 11 nouveaux tests de routage).
4. **PuTTY** : `~/.pi-harness.env` (chmod 600, l'agent ne le touche pas), ajouter :
   ```
   HARNESS_MODEL=mistral-5-0-flash
   HARNESS_SUMMARY_MODEL=mistral-5-0-nano
   HARNESS_ROUTER_MODEL=mistral-5-0-nano
   HARNESS_ROUTING=auto
   HARNESS_STRICT_MISTRAL=1
   ```
   (MISTRAL_API_URL reste `https://api.mistral.ai/v1/chat/completions` ; pour la résidence
   UE : `https://api.eu.mistral.ai/v1/chat/completions`, +10 %, vérifier que
   `mistral-5-0-flash` y est listé via `GET /v1/models` avant de basculer.)
5. Test manuel PuTTY : `python3 harness.py --ask "uptime ?"` → doit afficher
   `🧭 routage auto (regles) : profil nano-low -> mistral-5-0-nano @ low`.
   Puis `python3 harness.py --ask "audit complet de la sécurité fail2ban, rapporte les sorties brutes"` →
   profil `flash-high`. Un ordre flou → `llm` ou `fallback`.
6. Test Telegram : ordre Bot-pi-agent « uptime ? » → le rapport doit contenir la ligne 🧭
   (le listener appelle `harness.py --ask`, le routage est interne, aucun changement côté Telegram).
7. Commit + push sur branche dédiée (jamais main) depuis le clone VPS, PR pour revue.
8. Surveiller la page Usage de La Plateforme les premiers jours (coût réel par profil).

## Notes

- Le REPL interactif (`python3 harness.py` sans --ask) reste sur `HARNESS_MODEL` fixe.
- Les sous-agents héritent du modèle routé du parent (inchangé).
- `reasoning_effort` n'est envoyé que si le modèle courant matche `HARNESS_REASONING_MODELS`
  (défaut : préfixe `mistral-5`), donc aucun risque d'erreur 400 avec un autre modèle.
