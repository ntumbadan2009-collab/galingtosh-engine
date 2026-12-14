# Plan d'amélioration et état d'avancement

Ce document suit les objectifs proposés après le bilan du dépôt. Les validations de staging ou auprès de fournisseurs réels restent distinctes des tests hors ligne ; aucun résultat de production n'est présumé.

## 1. Parcours complet et critères de livraison

- [x] Vérifier les validations existantes : tests Python/Deno et fixture audiovisuelle hors ligne de 150 secondes.
- [x] Préserver et documenter les preuves de fixture (MP4, rapport technique et images) dans les artefacts CI.
- [ ] Exécuter en staging des rendus de 30, 60 et 180 secondes avec les fournisseurs configurés.
- [ ] Faire vérifier le son, les sous-titres, l'alignement narration-image et la lecture du fichier final avant une mise en production.

**Limite actuelle :** la fixture de 150 secondes utilise une voix hors ligne et ne réalise pas de jugement sémantique réel.

## 2. Reprise et bail du worker

- [x] Couvrir le renouvellement du bail pendant une tâche longue.
- [x] Inclure l'étape courante dans les journaux d'échec pour accélérer le diagnostic.
- [x] Conserver le test d'intégration de reprise après arrêt, avec vérification qu'une scène déjà encodée n'est pas recalculée.
- [ ] Vérifier en staging avec Supabase les expirations de bail, réattributions et interruptions réelles.

## 3. Migrations et portes de livraison

- [x] Les workflows actuels exécutent les tests Python et Deno ; le rendu long est également exécuté pour les PR vers `main`.
- [ ] Ajouter à la CI une validation PostgreSQL isolée des migrations et scénarios SQL de livraison.
- [ ] Exécuter ensemble les migrations, les Edge Functions et le worker dans un environnement de staging isolé avant toute publication.

## 4. Qualité éditoriale et preuves réelles

- [x] Maintenir les contrôles techniques et les garde-fous existants sur les médias et les rapports de revue.
- [ ] Valider avec les fournisseurs réels les preuves visuelles, la recherche documentaire et les sources sonores.
- [ ] Conserver une abstention ou une revue humaine lorsqu'une preuve est incertaine ; ne pas assimiler un test avec fixture à une validation sémantique.

## 5. Diagnostics et exploitation

- [x] Les logs de rendu contiennent déjà l'identifiant de tâche, l'étape de rendu, la progression et une mesure mémoire ; les échecs indiquent maintenant l'étape de traitement.
- [ ] Évaluer les journaux et les rapports sur plusieurs rendus de staging, puis définir des seuils d'alerte sur durée, mémoire, taille et taux d'échec.

## Changements réalisés dans cette révision

- Ajout de tests ciblés pour le renouvellement du bail pendant une tâche longue et pour le contexte d'étape dans les journaux d'échec.
- Amélioration du message de journalisation des échecs avec l'étape de traitement courante.
- Création de ce suivi pour distinguer les changements vérifiables dans le dépôt des validations qui nécessitent un environnement externe.
- Validation locale ciblée : `tests/test_repairs.py`, `tests/test_worker_heartbeat.py` et `tests/test_render_resume_integration.py` — 10 tests réussis. Pytest signale aussi que la classe `TestStorage` existante n'est pas collectable comme test, car elle définit un constructeur.
