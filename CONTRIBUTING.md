# Contribuer à pi-harness

Merci de votre intérêt ! Ce harness est volontairement **100 % stdlib Python**
(>= 3.10) : aucune dépendance à ajouter, aucun `pip install`.

## Avant de proposer une changement

1. **Lisez le README** : il décrit les 9 couches et le rôle de chaque fichier.
2. **Lisez `AGENTS.md`** : les règles durables du projet.
3. **Gardez la philosophie** : le modèle ne touche jamais au VPS directement,
   tout passe par les gardes-fous. Aucune exception.

## Lancer les tests (obligatoire)

```bash
python3 -m unittest discover -s tests -v
```

Tous les tests doivent passer. Ajoutez des tests pour toute nouvelle
functionalité — en particulier pour toute règle de sécurité dans
`harness/guardrails.py`.

## Proposer une Pull Request

1. Forkez le dépôt, créez une branche descriptive :
   `git checkout -b feat/mon-amelioration`
2. Un commit = une idée, avec un message explicite.
3. Poussez et ouvrez une PR avec :
   - **quoi** : ce que ça change et pourquoi ;
   - **sécurité** : si la PR touche aux gardes-fous, listez les nouveaux
     scénarios testés ;
   - **tests** : résultat de `python3 -m unittest discover -s tests`.

## Règles de sécurité (non négociables)

- Jamais de `shell=True`, jamais de ré-interprétation de commande.
- Jamais de secret dans le code ou dans un commit (`.env` est bloqué).
- Toute erreur d'outil doit rester une chaîne pour le modèle,
  jamais un crash du harness.

## Ajouter un outil

Voir la section « Ajouter un outil » du README : un `register()` dans
`_register_all()` + la gardes-fou adaptée + un test.
