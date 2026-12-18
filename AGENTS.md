# Pi Harness — rappels durables (rechargés à chaque tour)

Ce fichier est injecté dans le contexte de l'agent à CHAQUE tour (étape 7).
Modifie-le pour donner à l'agent des règles ou des connaissances persistantes.

## Architecture du VPS rennesdev.fr (rappel permanent)

- VPS-1 : 4 vCores, 8 Go RAM, 75 Go disque. Ressources limitées : prudence.
- Aucun LLM auto-hébergé (Ollama abandonné le 31/10/2026) : l'IA passe par l'API Mistral.
- Services en place : n8n, PostgreSQL, Caddy (reverse proxy), Cloudflare devant.
- Agent web existant : agent.rennesdev.fr (FastAPI, port 5000) — repo Ruaudel-Emmanuel/agent-rennesdev.
- Passerelle API : repo Ruaudel-Emmanuel/API_VPS (JWT, Tailscale only).

## Règles métier

- Ne jamais redémarrer n8n ni PostgreSQL sans confirmation explicite.
- Toute modification de fichier de config (Caddy, systemd) : faire une copie
  .bak avant, et signaler le rollback à l'utilisateur.
- Les secrets vivent dans les .env du serveur : ne jamais les afficher en entier.
- Après une action destructive, toujours vérifier l'état du service concerné.

Lire /home/ubuntu/MEMOIRE-AGENT.md en début de session, l'enrichir en fin de session.


Règle : hébergement des fronts — JAMAIS sur le VPS 

Statut : règle durable, non négociable.
Pour tout nouveau projet (créé après le 04/11/2026), l'interface/front ne doit pas être hébergée sur le VPS rennesdev.fr. Le VPS reste réservé aux backends, bases de données et services d'infrastructure.
Ce que tu dois faire
Défaut systématique : tout front statique (HTML/CSS/JS, build Vite/Astro/Next export, etc.) va sur Cloudflare Pages (ou à défaut Netlify/Infomaniak hosting). Le domaine ou sous-domaine pointe vers cet hébergement externe via DNS Cloudflare.
Annonce obligatoire : avant de créer tout nouveau site/front, déclare dans ta réponse où tu comptes l'héberger. Si tu envisages le VPS, tu dois le signaler explicitement et proposer l'alternative externe — jamais déployer un front sur le VPS de ta propre initiative.
Fronts existants : les sites déjà servis par le VPS (agent, fichiers, n8n, photo, www, surveillance) ne sont PAS concernés. Ne les migre pas sans ordre explicite d'Emmanuel.
APIs et backends : restent sur le VPS comme aujourd'hui. Un front externe peut bien sûr appeler un backend VPS (via son sous-domaine proxifié Cloudflare).
Pourquoi
Le VPS (4 vCores / 8 Go / 75 Go) est un point de défaillance unique déjà chargé (n8n, PostgreSQL, services). Chaque front ajouté aggrave le risque mutualisé de panne et la contention disque/RAM. Un front statique coûte 0 ressource sur Cloudflare Pages.
Exception
Un front peut être temporairement servi par le VPS uniquement si Emmanuel le demande explicitement dans l'ordre du projet (ex. test rapide). Dans ce cas, le mentionner dans ETAT-VPS.md avec la mention « à migrer ».




## Agent gestionnaire UI (ui-lab)

- Toute tâche UI (mot-clé : UI, interface, design, front, css, composant, thème) suit
  `/home/ubuntu/ui-lab/AGENTS-UI.md` : ui_search d'abord, web_get/sources ensuite,
  copier-adapter en vanilla (zéro build), proposition dans `ui-lab/staging/<site>/`,
  jamais d'écriture directe dans un dossier live de site.
- Déploiement d'une UI = ordre SÉPARÉ supervisé : .bak avant, sudo explicité dans l'ordre,
  vérifs HTTP brutes après (ss, curl codes, systemctl status), rollback .bak si échec,
  branche dédiée + PR (jamais main).
- Auto-documenter chaque composant maison dans `ui-lab/components/` + `index.json`.


## Routage des modèles (18/12/2026) — toujours 100 % API Mistral

- Jamais d'autre fournisseur que l'API Mistral (api.mistral.ai, ou api.eu.mistral.ai
  pour la résidence UE, +10 %). HARNESS_STRICT_MISTRAL=1 bloque tout autre endpoint
  au démarrage (plan de secours OpenRouter uniquement sur ordre explicite d'Emmanuel).
- Chaque ordre reçu en --ask est routé automatiquement vers un profil :
  nano-low (mistral-5-0-nano @ low) pour les tâches courtes du quotidien,
  flash-low (mistral-5-0-flash @ low) par défaut,
  flash-high (mistral-5-0-flash @ high) pour diagnostic/audit/recherche/code,
  flash-max (@ max) réservé aux demandes explicites.
- La compaction de contexte reste TOUJOURS sur HARNESS_SUMMARY_MODEL (petit modèle).
- Ne jamais proposer OpenRouter ou un modèle non-Mistral dans un ordre.
