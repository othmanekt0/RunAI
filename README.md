# RunAI

RunAI est un assistant pour préparer une course sur route et suivre ses entraînements. Il doit accueillir un débutant sans historique, répondre à ses questions avec des sources vérifiables et, dans les versions suivantes, proposer un plan puis des adaptations à valider.

## Progression

| Jalon | Période | Démonstration attendue |
| --- | --- | --- |
| V1 | Semaine 1 | Enregistrer un profil et un objectif, puis obtenir une réponse citant un document et une page |
| V2 | Semaines 2 et 3 | Importer une capture, vérifier les données extraites et rattacher l’activité à une séance |
| V3 | Semaine 4 | Générer un plan et activer une révision après approbation |
| V4 | Semaines 5 et 6 | Utiliser le tableau de bord et le bot, puis vérifier le déploiement |

## Semaine 1

La démonstration V1 couvre la saisie du profil, une réponse liée à sa source et une comparaison de deux semaines d’un plan publié.

| Étape | Action à montrer | Résultat attendu |
| --- | --- | --- |
| Profil | Sur le port 8501, créer un profil débutant sans record et enregistrer un objectif | Le formulaire affiche l’identifiant du profil enregistré |
| Réponse sourcée | Sur le port 8502, demander la baisse de volume et la durée de l’affûtage | Le résultat de l’étude mentionne une baisse de 41 à 60 % sur 21 jours, avec un lien vers la page 8 |
| Comparaison | Dans « Réponse sourcée », comparer le volume des semaines 3 et 4 du plan semi-marathon | 35,4 km puis 27,4 km, avec deux liens vers le plan original |
| Question hors corpus | Demander un plan personnalisé de 12 semaines pour un premier semi-marathon | RunAI signale que le corpus ne permet pas de répondre |

Vérification du prototype : 33 tests automatisés, 33 cas de recherche évalués sur le corpus enrichi et comparaison des deux semaines contrôlée dans Streamlit. Les 33 cas de recherche vérifient les références attendues, pas la fidélité de toutes les réponses générées. Le corpus pilote contient six PDF extraits, dont le document canadien pour le contrôle local, et 31 entrées dans l’index. Trois plans de référence sont consultables à part. L’objectif de 30 à 50 documents reste ouvert. La génération de plans personnalisés et l’analyse de captures correspondent aux prochains jalons.

Le formulaire Streamlit transmet le profil et l’objectif à FastAPI. L’API valide les données et les enregistre dans PostgreSQL. Un débutant choisit « Je commence ». Un coureur expérimenté peut indiquer ses records personnels au 5 km, 10 km, 15 km, semi-marathon et marathon. Les records sont facultatifs et stockés en secondes. L’objectif couvre le 5 km, le 10 km, le semi-marathon et le marathon, avec un temps cible facultatif. Le futur générateur proposera la fréquence et la durée des séances à partir du profil et de l’objectif.

Le socle documentaire de la V1 comprend six PDF extraits et un écran de contrôle sur le port 8502. La recherche pilote interroge Qdrant avec des filtres de séance et un modèle multilingue local pour les reformulations. Le mode « Réponse sourcée » transmet les passages retrouvés à un modèle Ollama local et affiche les liens vers les pages citées. La procédure est dans [corpus/README.md](corpus/README.md). Les nouveaux résultats couvrent le 10 km, le semi-marathon et le marathon. Le corpus reste limité à la démonstration.

### Lancer le formulaire en local

Prérequis pour cette configuration locale de développement — Python 3.12 et Docker Compose.

Dans PowerShell, depuis la racine du dépôt, lance PostgreSQL puis l’API.

```powershell
docker compose up -d --wait postgres
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn runai.api:app
```

Dans un deuxième terminal, depuis la même racine, lance l’interface.

```powershell
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
```

### Démontrer l’enregistrement

1. Ouvrir l’accueil Streamlit, cliquer sur « Commencer mon profil », sélectionner « Oui, je commence », puis « Continuer ».
2. Choisir une distance, puis saisir directement la date souhaitée. Aucun pays, ville, catalogue ou détail de course n’est demandé.
3. Choisir « Terminer la course » ou « Viser un chrono ». Dans le second cas, renseigner les champs heures, minutes et secondes. Le débutant voit « À confirmer après tes premières séances » puis choisit « Conserver ce souhait ». Vérifier le récapitulatif et enregistrer. L’interface affiche l’identifiant du profil créé.
4. Créer un autre profil, choisir « Non, je cours déjà » et saisir 24 dans « Minutes » et 30 dans « Secondes » pour le 5 km à l’étape des records. Les unités laissées vides valent zéro lorsqu’une durée est renseignée. Une ligne entièrement vide correspond à un record inconnu. Sélectionner la distance et la date, puis « Améliorer mon temps ». Le temps cible peut rester vide.
5. Vérifier les données dans PostgreSQL avec la commande suivante. Le record du 5 km apparaît sous la clé `5k` avec la valeur `1470` dans `personal_records_seconds`.

```powershell
docker compose exec postgres psql -U runai -d runai -c 'SELECT id, profile, goal FROM runners ORDER BY created_at DESC LIMIT 1;'
```

Pour la démonstration complète de la V1, le coureur posera aussi une question sur la préparation et ouvrira le PDF à la page citée dans la réponse.

Les cartes sont centrées et animées dans le sens de navigation. Le réglage système de réduction des animations est respecté. Les réponses saisies sont conservées pendant les retours entre étapes.

L’entrée se fait maintenant par une page d’accueil qui présente le concept RunAI et les trois temps du parcours : profil, course et objectif. « Commencer mon profil » ouvre le formulaire. Le lien « Accueil » permet de revenir à cette présentation puis de reprendre le brouillon dans la même session sans perdre ses réponses. Un formulaire déjà ouvert avant cette mise à jour reste sur son étape actuelle.

La validation présente la course en tête, puis le point de départ et l’objectif côte à côte, avec des boutons pour modifier chaque partie. Le record de la distance choisie est comparé au chrono visé ; le temps à gagner et le pourcentage d’amélioration sont affichés. Les autres records se consultent dans un volet repliable. Le bilan de préparation est présenté séparément ; l’avertissement de délai court reste non bloquant. L’accueil et la validation précisent que cette version enregistre le profil et l’objectif, et que le programme d’entraînement sera intégré ensuite.

Pour un coureur expérimenté, un chrono renseigné doit être strictement inférieur au PR de la même distance : égal ou plus lent, il est refusé par le formulaire et par l’API. Sans PR sur cette distance, le chrono reste possible avec une indication que la comparaison est indisponible. Cette règle vérifie une amélioration, sans garantir la faisabilité du chrono.

Le temps cible est enregistré en secondes dans `target_seconds` afin de conserver la précision du chrono. L’API accepte aussi l’ancien champ `target_minutes` et le convertit en secondes. Les anciens enregistrements PostgreSQL peuvent être lus avec le modèle `RaceGoal`, qui effectue cette conversion.

### Contrôler le délai de préparation d’un débutant

Le formulaire et l’API utilisent les mêmes règles dans `runai/preparation.py`. Une date passée est refusée pour tous les profils. Pour « Oui, je commence », une date plus proche que les repères ci-dessous déclenche un avertissement : le coureur peut continuer et enregistrer son objectif sans confirmation supplémentaire. La date courante est calculée dans le fuseau Africa/Casablanca. Le contrôle est répété à l’enregistrement, y compris après un changement de distance ou de jour.

| Distance | Repère de planification RunAI | Construction du repère |
| --- | --- | --- |
| 5 km | 9 semaines | Phase de découverte |
| 10 km | 17 semaines | 9 semaines de découverte + 8 semaines spécifiques |
| Semi-marathon | 21 semaines | 9 semaines de découverte + 12 semaines spécifiques |
| Marathon | 35 semaines | 9 semaines de découverte + 8 semaines vers le 10 km + 18 semaines spécifiques |

Ces seuils sont des choix de planification du prototype, obtenus en additionnant des durées de programmes. Leur validation reste à faire avec l’encadrant. Ils supposent une progression régulière et peuvent nécessiter un délai supplémentaire selon les capacités observées. Ils sont informatifs et ne bloquent ni la navigation ni l’enregistrement ; une réévaluation est prévue à partir des séances.

Le programme NHS propose 9 semaines ou davantage pour progresser vers 30 minutes de course continue. La distance réellement parcourue dépend de l’allure. [NHS Couch to 5K](https://www.nhs.uk/better-health/get-active/get-running-with-couch-to-5k/)

Les programmes Hal Higdon durent 8 semaines pour le 10 km, 12 pour le semi et 18 pour le marathon. Ils commencent avec des capacités préalables, notamment environ 4 km pour le 10 km, des sorties régulières d’environ 5 km pour le semi et une sortie longue d’environ 10 km dès la première semaine du marathon. La composition retenue par RunAI ajoute donc une phase préalable. [10 km](https://www.halhigdon.com/training-programs/10k-training/novice-10k/), [semi-marathon](https://www.halhigdon.com/training-programs/half-marathon-training/novice-1-half-marathon/), [marathon](https://www.halhigdon.com/training-programs/marathon-training/novice-1-marathon/)

Quel que soit le délai disponible, le chrono demandé par un débutant est conservé comme souhait avec le statut `needs_reference` et la mention « À confirmer après tes premières séances ». L’allure est calculée en secondes par kilomètre. L’évaluation individuelle du chrono nécessite des observations du niveau actuel, comme le temps de référence utilisé par le calculateur McMillan. [McMillan Running](https://www.mcmillanrunning.com/)

L’API recalcule et conserve dans `goal.assessment` la version des règles (`beginner-planning-v2-advisory`), la date du contrôle, le délai disponible, le repère, la date indicative, l’avertissement `preparation_warning` et le statut du chrono. `date_error` reste réservé aux dates passées. La réponse de création renvoie aussi cette évaluation. Les anciens objectifs restent lisibles sans appliquer rétroactivement les règles de création.

Pour tester l’avertissement, choisir un semi-marathon avec « Oui, je commence », puis saisir une date dans 9 semaines. Le message orange signale le délai court, mais « Continuer » reste actif jusqu’à l’enregistrement. L’avertissement reste visible au récapitulatif et est enregistré avec l’objectif. Une date passée reste refusée par l’API.

### Saisir la date de course

La progression comporte cinq rubriques : Profil, Distance, Date, Objectif et Validation. Le formulaire passe directement de la distance à la date. La recherche de courses et les champs de lieu ou de parcours ont été retirés de l’interface.

La date est vide au début d’un nouveau profil. Aucun avertissement de préparation ni proposition de date idéale n’apparaît avant la saisie. Après sélection, un encadré sous le champ signale immédiatement un délai court, sans attendre « Continuer ». Changer ou effacer la date actualise cet encadré ; une date choisie reste conservée lors des retours. Le bouton « Continuer » devient disponible dès qu’une date est renseignée.

L’avertissement de préparation utilise le même encadré sur Date, Objectif, Chrono et Validation : il apparaît après le contenu de l’étape, juste avant les boutons de navigation, sans bloquer la suite.

Les anciens brouillons sur une étape de recherche sont redirigés vers la date. La date déjà saisie est conservée, mais les anciens identifiants et informations de course ne sont plus envoyés à l’API. Le récapitulatif présente uniquement la distance et la date pour la course.

Le module de catalogue et l’endpoint historique GET /races restent disponibles côté backend pour compatibilité, sans être appelés par le formulaire actuel. Les objectifs déjà enregistrés ne sont pas modifiés.

Les 24 tests de régression couvrent chaque seuil à un jour près, les dates passées, le changement de distance, les anciens champs, les données historiques et le passage de minuit dans le fuseau utilisé. Ils vérifient aussi les objectifs plus rapides, égaux ou plus lents que le PR sur les quatre distances proposées, ainsi que l’absence de PR comparable.

Vérification finale locale du 29/11/2026 : parcours débutant avec délai court enregistré malgré l’avertissement ; parcours expérimenté avec chronos égal et plus lent refusés, puis chrono plus rapide enregistré. Les deux enregistrements ont été vérifiés dans PostgreSQL. La nouvelle présentation de validation a également été contrôlée dans le navigateur.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
