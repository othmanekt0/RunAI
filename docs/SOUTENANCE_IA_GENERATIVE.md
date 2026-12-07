# RunAI — résultats pour la soutenance

## Génération sur douze scénarios

| Configuration | Résultat | Temps médian |
|---|---|---:|
| Règles seules | 12/12 calendriers passent les contrôles du banc | 1,00 ms |
| Ollama avant validation | 12/12 propositions structurées ont été produites et acceptées par le validateur | 2,78 s |
| RunAI complet | 12/12 calendriers passent les contrôles. 7/12 diffèrent du plan de référence sur au moins une séance | 2,79 s |

Le banc utilise le modèle local **qwen3:1.7b**, avec un décodage contraint par des options de type et de charge. La mesure Ollama concerne donc un brouillon structuré, avant le contrôle du calendrier. Le même brouillon alimente RunAI. Les temps mesurent une exécution sur cette machine et excluent les interactions d’interface et la sauvegarde.

| Profil | Séances prévues | Séances modifiées par RunAI | Durée RunAI |
|---|---:|---:|---:|
| Débutant 5 km | 24 | 0 | 12.85 s |
| Débutant 5 km à une sortie | 12 | 0 | 2.05 s |
| Débutant avec aisance de 20 min | 17 | 0 | 2.39 s |
| Débutant 10 km | 27 | 0 | 3.70 s |
| Reprise sans volume | 16 | 0 | 2.36 s |
| 10 km en délai court | 6 | 4 | 1.06 s |
| 10 km avec chrono | 30 | 2 | 3.65 s |
| Semi régulier | 36 | 34 | 4.45 s |
| Semi à deux sorties | 20 | 19 | 2.75 s |
| Marathon habitué | 48 | 45 | 6.21 s |
| Marathon en délai court | 15 | 13 | 1.99 s |
| 5 km avec chrono | 21 | 2 | 2.83 s |

## Révision et rejet

Les quatre bilans sont simulés et comparés à plan de départ identique. La référence déterministe du banc choisit l’option la plus prudente après au moins deux séances manquées ou écourtées. Ollama a choisi cette option sur **4/4** bilans. Les choix concordent dans **2/4** cas. La semaine déjà effectuée est préservée dans **4/4** cas.

- **Semi-marathon avec une séance écourtée et une manquée.** La semaine suivante passe de **23,5 à 18,8 km** avec les deux approches. Dans RunAI, deux footings passent chacun de **7,5 à 6 km**. Ollama cite le passage sur l’adaptation flexible du plan de Hal Higdon. Les règles internes fixent l’ampleur de l’allègement.
- **10 km avec une séance manquée.** La semaine suivante passe de **20,4 à 18,3 km** avec la règle du banc, et de **20,4 à 16,3 km** avec l’option choisie par Ollama. Le footing avec accélérations passe de **5,9 km à 4,7 km** et devient un footing facile.
- **Rejet reproductible.** Le cas fictif augmente la charge d’une séance au-delà de son plafond. Le validateur le rejette et conserve le plan de référence. Sur les douze appels réels, le repli a été utilisé **0 fois**.

La grille de relecture est prête. Aucun évaluateur indépendant n’a encore comparé les résultats, et l’essai ne mesure pas de bénéfice sportif. Pour la grille à l’aveugle, la clé est A = règles pour le 5 km et le semi-marathon, B = règles pour le 10 km et le marathon.

## Recherche et réponses documentaires

| Mesure | Jeu initial | Jeu additionnel |
|---|---:|---:|
| Références attendues retrouvées quand la question est couverte | 4/4 | 4/4 |
| Bonnes références et pages citées | 4/4 | 4/4 |
| Faits attendus repérés dans la réponse | 4/4 | 4/4 |
| Abstentions sans citation sur les questions hors périmètre | 4/4 | 3/4 |
| Réussite globale | **8/8** | **7/8** |

Le modèle a correctement répondu « six semaines ». Le score du jeu additionnel a été recalculé sur les réponses enregistrées après avoir corrigé le critère qui ne reconnaissait que le chiffre 6. Sur la question de VO₂ max, le modèle a dit que la valeur manquait, mais a quand même cité une fiche NHS. Ce cas échoue au critère d’abstention sans citation. Les deux jeux ont été construits pour le projet et la vérification des faits attendus est partielle.

## Déroulé conseillé

1. Montrer le plan de référence, puis un exemple mesuré où Ollama modifie une séance.
2. Saisir ou simuler une semaine difficile. Afficher les volumes avant et après, lire le motif et montrer ce que l’approbation change dans le calendrier.
3. Dans la vue Programme de la démo, lancer le cas de rejet. Dans l’Assistant, poser la comparaison entre les programmes néerlandais et NHS et ouvrir les deux pages citées.
4. Conclure sur les différences observées. Le modèle modifie 7 des 12 plans sous contraintes et a choisi l’option de récupération sur les quatre bilans. Les essais montrent un comportement, sans établir une supériorité sur le moteur à règles.

La suite du projet compte **74 tests réussis**. Le parcours automatisé avec Ollama, BGE-M3 et PostgreSQL a également réussi, y compris l’affichage de l’avant/après, le refus puis l’acceptation d’une révision et la réponse citée.

## Fichiers de l’expérience

- [Données des 12 scénarios](resultats/resultats-generation.jsonl)
- [Données de l’évaluation RAG](resultats/resultats-rag.jsonl)
- [Grille de relecture à l’aveugle](resultats/grille-relecture-aveugle.md)
