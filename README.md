# RunAI

RunAI est un assistant pour préparer une course sur route et suivre ses entraînements. Il doit accueillir un débutant sans historique, répondre à ses questions avec des sources vérifiables et, dans les versions suivantes, proposer un plan puis des adaptations à valider.

## Livrables de présentation

- [Rapport technique complet en PDF](docs/RAPPORT_PROJET.pdf)
- [Source LaTeX du rapport](docs/RAPPORT_PROJET.tex)
- [Guide de démarrage et de démonstration au professeur](docs/GUIDE_DEMARRAGE_ET_DEMO.md)

Le rapport décrit le prototype tel qu'il est implémenté et distingue les tests réussis des objectifs encore ouverts.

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

Pour « Améliorer mon temps », un chrono renseigné doit être strictement inférieur au PR de la même distance. « Viser un chrono » accepte un objectif égal ou plus lent. Sans PR sur cette distance, le chrono reste possible avec une indication que la comparaison est indisponible.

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
### Génération du programme et suivi

Les trois derniers jours avant la course, les sorties continues sont remplacées par un footing facile facultatif, plafonné à 20 minutes ou 3 km selon le mode d’affichage. Sous 1 km/semaine déclaré, RunAI propose la reprise au temps. La sortie longue progresse séparément par paliers d’au plus 0,5 km au-dessus de son maximum précédent. Pour un départ qui nécessiterait plus de 8 km en une sortie, RunAI demande facultativement la plus longue sortie récente et l’utilise comme plafond de départ. Sans réponse, il applique un plafond de départ prudent. Ces seuils sont des hypothèses à calibrer, pas une validation sportive.

Le formulaire réunit la charge récente, la fréquence actuelle et la fréquence souhaitée avant l’enregistrement. À 0 km, le programme débute en marche-course, y compris pour une reprise. Si une douleur gêne la course, l’objectif peut être enregistré mais les séances sont mises en pause. Le calendrier démarre à la fréquence actuelle ou à la fréquence souhaitée si elle est moindre, avec un maximum de trois séances. Chez un coureur régulier, le passage à une fréquence supérieure est proposé toutes les deux semaines, à volume égal et sous réserve que les semaines précédentes aient été bien tolérées.

Pour un profil expérimenté avec un volume positif, RunAI affiche les distances des séances et leur somme en kilomètres. La marche-course reste en minutes. Les paramètres du prototype incluent 85 % du kilométrage récent comme plafond de départ, un ajustement à la baisse si la fréquence diminue, un plafond initial de 30 km et un palier de progression de 1 km au-dessus du plus haut volume des quatre semaines précédentes. Ces valeurs sont des heuristiques à calibrer.

Le parcours débutant demande combien de temps la personne court déjà en aisance à plusieurs reprises. La découverte démarre au début, ou à une semaine ultérieure selon ce repère. Le calendrier affiche le volume prévu de marche et de course en minutes, avec l’écart par rapport à la semaine précédente et une baisse programmée de charge toutes les quatre semaines du bloc spécifique. Une semaine partielle avant la course est indiquée séparément. Cette adaptation suit les principes publics de progression de Runna. Les seuils et les séances restent des règles RunAI.

Après l’accueil, le formulaire demande si la personne débute ou court déjà. Les coureurs expérimentés peuvent renseigner leurs records avant de choisir la distance, la date et l’objectif. Après la découverte, les semaines disponibles du parcours débutant peuvent inclure un footing facile, une sortie longue facile et une séance facultative de fartlek doux ou d’intervalles courts. L’option de rester en footing est indiquée dans chaque séance plus rythmée. Les délais courts affichent le début du calendrier et un avertissement.

Dans la démo ou dans ton espace d’entraînement, clique sur « Générer le programme avec l’IA ». Ollama doit être lancé localement avec le modèle `qwen3:1.7b` ou le modèle défini par `RUNAI_OLLAMA_MODEL`.

Le modèle propose le type autorisé et la charge de chaque séance pour toutes les semaines. Python fixe les créneaux, les contraintes liées au profil et les consignes des séances structurées. Le plan entier est contrôlé avant d’être affiché dans le calendrier. Si Ollama ne répond pas ou produit un plan hors limites, le programme affiché reste disponible.

Pour tester l’après-formulaire, ouvre « Tester le programme démo » depuis l’accueil. RunAI génère un plan de semi-marathon sur 12 semaines à partir d’un profil fictif de 34 km et trois sorties par semaine. La barre latérale sépare cinq vues accessibles sans enregistrement de profil : Vue d’ensemble, Calendrier, Programme, Activité du jour et Progression. Enregistre une activité avec sa durée, sa distance facultative, son ressenti et une capture facultative. Le journal et les KPI sont conservés dans la session de test. Sous Windows, « Scanner la capture » utilise le moteur OCR local pour préremplir la date, la distance et le temps en mouvement. Vérifie les valeurs avant de les enregistrer.

Une fois le profil et l’objectif enregistrés, l’espace « Mon entraînement » s’ouvre automatiquement. Il affiche la séance du jour, le compte à rebours, le nombre de séances et le volume prévus pour la semaine. Dans le calendrier mensuel, clique sur un jour pour consulter la séance, le repos ou la course. La découverte fait partie du plan débutant et reprend les neuf semaines du programme NHS Couch to 5K. Le calendrier enchaîne ensuite avec les blocs RunAI selon la distance et le délai. Pour les coureurs expérimentés, le PR sur la distance cible, ou le plus proche, donne un repère de durée initiale. Avec un PR et un objectif de chrono ou d’amélioration, des passages soutenus peuvent être proposés si le coureur pratique déjà ce type de séance. Les durées et la progression des blocs RunAI sont des règles du prototype. Elles ne remplacent pas la connaissance du volume récent.

Si le délai est court, un avertissement s’affiche avec le début du plan. Les séances qui tomberaient le jour de la course ou après sont retirées. Le calendrier ne garantit pas que le coureur sera prêt à la date choisie. Dans l’espace local, le plan actif et les activités enregistrées restent disponibles après redémarrage.


### Retrouver son espace sur une installation locale

Chaque installation est prévue pour un utilisateur. Après le premier formulaire, RunAI mémorise le lien d’accès dans le dossier de configuration du compte système et rouvre automatiquement le plan et le journal au lancement suivant. L’API FastAPI et PostgreSQL doivent fonctionner, et Streamlit doit écouter sur l’interface locale (`--server.address 127.0.0.1`). L’API conserve ses contrôles d’accès.

Sous Windows, le lien local est placé dans `%LOCALAPPDATA%/RunAI/local-profile`. Sur les autres systèmes, RunAI utilise `$XDG_CONFIG_HOME/RunAI/local-profile` ou `~/.config/RunAI/local-profile`. La variable `RUNAI_LOCAL_PROFILE_FILE` permet d’isoler une installation de test.

Pour vérifier la reprise, enregistre une activité, ferme la session Streamlit et rouvre l’application sur le même compte système. La démo reste temporaire. Un ancien profil est repris si sa session d’origine est encore ouverte lors de la mise à jour.


### Adapter une semaine non respectée

Dans **Activité du jour**, le bilan de la dernière semaine terminée apparaît tant que des séances de la semaine suivante sont encore à venir. Pour les sorties enregistrées, un volume strictement inférieur à 90 % de la distance ou de la durée prévue est un écart. Ce seuil est un réglage de prototype. Pour une mesure manquante, indique si la séance a été réalisée, écourtée ou manquée.

La génération reste indisponible si le bilan est incomplet ou si la semaine a été suivie. En cas d’écart, Ollama propose un allègement d’environ 10 % ou 20 %. RunAI retire l’intensité des séances modifiées et affiche la comparaison avant décision. Seules les séances après aujourd’hui peuvent changer. Si la reprise du volume prévu dépasse d’environ 10 % la charge de la semaine réduite, le plan allège aussi les semaines suivantes jusqu’au retour à la trajectoire prévue. Ce plafond est un réglage du prototype. Une acceptation sauvegarde la version et l’historique dans l’espace local. Dans la démo, utilise **Simuler la fin de la semaine 1** dans le menu, puis ouvre **Activité du jour** pour essayer le bilan. Le raccourci est aussi disponible dans **Progression** en mode démo.

### Comparer l’OCR et un modèle vision-langage

Le banc de test compare la date, la distance, le temps en mouvement et le signal d’activité partagée avec une transcription de référence. Le champ masqué doit rester vide. Les durées sont comparées à la seconde près, et les temps de réponse sont mesurés côté application.

```powershell
ollama pull qwen2.5vl:3b
.\.venv\Scripts\python.exe -m scripts.benchmark_activity_scan <dossier-captures-de-test> <capture-reelle-partagee> <capture-reelle-simple> --output comparatif-scan.json
```

Les six captures fictives sont numérotées de 01 à 06. Les deux captures réelles attendues par ce scénario sont celles de 8,44 km et de 5,01 km, dans cet ordre. Les images sont lues sur la machine locale et le rapport contient uniquement les champs comparés et les mesures. Pour mesurer seulement l’OCR Windows, ajoute `--ocr-only`.


Résultat sur huit captures, sur une seule machine. L’OCR Windows a lu 31 champs sur 32 correctement, contre 23 sur 32 pour Qwen2.5-VL 3B. Une réponse vision invalide compte pour quatre champs incorrects. La médiane était de 1,03 s pour l’OCR et 1,87 s pour les lectures vision après chargement du modèle. Un premier essai sans recadrage avait dépassé 120 s.

L’OCR reste le lecteur principal. Quand il reconnaît une capture mais laisse la durée vide, **Essayer de lire la durée avec l’IA** lance le modèle local à la demande. Il propose uniquement la durée. La date, la distance et le signal d’activité partagée restent ceux de l’OCR. Vérifie explicitement la durée proposée avant d’enregistrer. Le champ reste vide si la lecture est invalide ou si le modèle indique que la durée est illisible.

### Adaptation sourcée

Le bilan interroge un catalogue local de passages relus, filtré selon le profil, la distance et l’écart confirmé. Le modèle reçoit les résumés admissibles et peut citer leurs identifiants. RunAI vérifie ces identifiants, affiche les liens officiels et conserve les références avec la révision acceptée. Un scénario sans source pertinente garde une proposition à partir du bilan et des règles internes. Les seuils numériques du programme restent des paramètres du prototype.

Dans la démo, simule la fin de la première semaine. Importe la capture fictive du 7 décembre à 7,20 km dans **Activité du jour**, confirme les autres séances et demande une adaptation. Pour rejouer les dates des fichiers d’essai, utilise un programme de démo démarré le 5 décembre 2026.

### Démonstration de la V3 · décider avant d’appliquer

Dans **Activité du jour**, confirme les séances sans mesure dans le bilan d’une semaine terminée. Une semaine complète ou un bilan incomplet ne lance pas Ollama. Une séance écourtée ou manquée permet de demander une proposition.

- `POST /workspace/revision-proposals` recharge le plan et le journal, recherche les sources pertinentes, demande une proposition à Ollama et fournit un aperçu identifié. Le plan actif reste disponible pendant le calcul.
- `POST /workspace/revision-proposals/{draft_id}/decision` enregistre le refus ou applique exactement le plan présenté. L’API refuse une proposition déjà décidée ou devenue périmée après un changement du bilan.
- PostgreSQL conserve les décisions, le plan précédent et les sources de chaque révision acceptée. Seul un accord accepté change le plan actif.

Pour la démo visuelle, ouvre la démo, clique sur **Simuler la fin de la semaine 1**, puis teste une semaine complète et une semaine avec une séance manquée. Compare l’aperçu après un refus et après une acceptation. La démo reste en session. Un profil local enregistré utilise la sauvegarde et le workflow API.

Pour rejouer la matrice de validation avec l’API et PostgreSQL, lance PostgreSQL puis exécute :

```powershell
.\.venv\Scripts\python.exe -m scripts.test_revision_workflow
```

Le script utilise une réponse modèle déterministe pour tester les décisions, crée deux profils fictifs (semi-marathon et 10 km sans source dédiée) et les supprime à la fin. Il vérifie le bilan incomplet, la semaine respectée, la sortie écourtée, le refus, une modification du journal pendant une proposition et le refus de réappliquer la même décision.

#### Test de robustesse sur 20 images

Ajoute `--stress` à la commande de comparaison pour tester les huit images initiales et douze variantes déterministes des six captures fictives. Les variantes couvrent le redimensionnement, la compression JPEG, le contraste réduit et le flou. Le rapport distingue les images initiales des variantes.

| Lecture | Dates | Distances | Durées | Activités partagées | Temps médian |
| --- | ---: | ---: | ---: | ---: | ---: |
| OCR Windows | 20/20 | 20/20 | 15/20 | 20/20 | 1,08 s |
| Qwen2.5-VL 3B | 5/20 | 17/20 | 17/20 | 16/20 | 1,96 s |
| OCR avec secours vision pour la durée | 20/20 | 20/20 | 19/20 | 20/20 | 1,34 s |

Le secours vision a récupéré quatre des cinq durées visibles manquées par l’OCR. Les trois durées masquées sont restées vides. La durée de la capture d’1 h 06 min 12 s écrite avec unités et dégradée par flou est restée illisible. Le temps du mode hybride additionne les délais des deux moteurs uniquement quand l’OCR laisse la durée vide. Les variantes partagent leurs données de référence avec les captures fictives. Les résultats décrivent ce jeu d’essai, avec deux captures réelles.

## Installation et validation locale

Prérequis Windows. Installe Python 3.12, Docker Desktop et Ollama, puis démarre Docker et Ollama. Depuis la racine du dépôt, la procédure crée un environnement Python isolé, installe les dépendances, initialise PostgreSQL et prépare le corpus. L’accès réseau est nécessaire pour une première installation. Utilise `-SourceDirectory` si tu disposes déjà des PDF relus.

```powershell
.\scripts\setup_local.ps1 -PrepareVisionSearch
```

Lance ensuite l’API et l’interface dans deux terminaux PowerShell. Le contrôle documentaire est un troisième processus facultatif.

```powershell
.\.venv\Scripts\python.exe -m uvicorn runai.api:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
.\.venv\Scripts\python.exe -m streamlit run corpus_review.py --server.port 8502
```

L’onglet **Assistant sourcé** est disponible dans l’espace d’entraînement. Dans le **Contrôle documentaire**, **Chercher une figure** classe les pages illustrées par similarité avec leur légende et avec l’image, puis fournit les liens vers les PDF.

### Sauvegarde et restauration

Exécute `.\scripts\backup_local.ps1 -OutputDirectory C:\chemin\sauvegarde-runai` avec un nouveau dossier de destination. Le dossier inclut la base PostgreSQL et, si présent, le fichier privé qui associe l’installation au profil local. Protège les deux fichiers comme des données personnelles. Restaure d’abord le dump dans une base PostgreSQL vide avec `pg_restore --exit-on-error`. Configure `RUNAI_DATABASE_URL` pour pointer vers cette base et remets le fichier `local-profile` à son emplacement habituel. Une restauration de contrôle dans une seconde base préserve la base courante.

### MCP et Telegram

Pour un client MCP local de confiance, configure l’exécutable Python absolu du venv et les arguments `-m runai.mcp_server`, avec la racine du dépôt comme dossier courant. Le serveur utilise le transport stdio et le profil local. Il offre la consultation du profil, du plan, des activités et des KPI, la réponse sourcée et la proposition d’adaptation. L’application d’une révision exige une confirmation via l’interface d’élicitation du client MCP. Si le client ne gère pas cette interface, valide dans RunAI.

Telegram est facultatif et passe par le service Telegram. L’application principale reste locale. Après création du bot, configure `RUNAI_TELEGRAM_TOKEN` et `RUNAI_TELEGRAM_CHAT_ID` avec le chat privé autorisé dans l’environnement du processus, puis lance `.\.venv\Scripts\python.exe -m runai.telegram_bot`. Utilise `/help` pour les commandes. Le compte autorisé peut importer une capture et en confirmer les valeurs, consulter son suivi ou décider d’une révision identifiée. Garde les identifiants hors de Git.

### Rejouer les tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
.\.venv\Scripts\python.exe -m scripts.check_plan_matrix
.\.venv\Scripts\python.exe -m scripts.test_revision_workflow
.\.venv\Scripts\python.exe -m scripts.e2e_local
.\.venv\Scripts\python.exe -m runai.evaluate_documents
.\.venv\Scripts\python.exe -m scripts.evaluate_figures --download
```

Le test applicatif utilise une capture fictive versionnée et une base en fonctionnement. Il vérifie d’abord le formulaire débutant de l’accueil au récapitulatif. Il lance ensuite le scénario semi-marathon à partir du récapitulatif, exécute les vrais modèles locaux et efface ses profils de test. Le contrôle Telegram vérifie l’adaptateur et le filtrage des chats avec des messages simulés. Pour une exécution isolée, démarre Compose avec un nom de projet différent et `RUNAI_DB_PORT=55432`, puis pointe `RUNAI_DATABASE_URL` vers ce port.

### Bilan d’évaluation

- 72 tests unitaires passent. La génération du plan passe par un graphe LangGraph qui prépare le contexte, appelle Ollama et valide chaque séance avant d’accepter le résultat.
- 192 scénarios vérifient le calendrier pour quatre profils, quatre distances, trois fréquences et quatre délais.
- 20 cas de scan comparent l’OCR, le modèle vision et leur combinaison. Ils incluent seulement deux captures réelles.
- Le pilote de recherche multimodale indexe sept pages illustrées. Il compare la recherche par légende, la fusion avec CLIP, un reranker pré-entraîné et une fusion ajustée sur des paires. Les documents du test sont distincts des documents d’entraînement. Les quatre méthodes ont placé la page attendue en tête sur les quatre questions de test. Cet échantillon ne démontre pas un gain du reranker.
- La feuille de route reste ouverte sur les 30 à 50 documents relus, les 800 à 1 500 exemples annotés avec évaluation indépendante, et la validation du bot avec un vrai compte Telegram. L’installation propre a été vérifiée sur le PC Windows de développement dans un dossier, un environnement Python et une base isolés.

Pour préparer l’annotation humaine, `python -m scripts.export_annotation_queue file.csv` exporte 1 023 couples question–passage à vérifier. La colonne `pilot_label` reprend les jugements du pilote. Les champs `human_label` et `reviewed` sont à remplir. Pour un entraînement avec séparation documentaire, sélectionne uniquement les lignes où `same_split=yes` après revue. Les autres lignes restent utiles comme file d’annotation, mais mélangent les partitions. Le nombre de couples candidats n’est pas une mesure de couverture des annotations validées.


### Annoter les passages du corpus

Pour annoter dans l’interface, ouvre le contrôle documentaire sur le port 8502 et sélectionne **Annoter les passages**. Les jugements sont faits à l’aveugle, sauvegardés dans corpus/human_annotations.csv et exclus de Git. Télécharge le CSV depuis l’écran pour l’examiner ou l’archiver. La cible de 800 à 1 500 exemples vérifiés n’est atteinte qu’après saisie et contrôle des jugements humains.

### Vérifications automatiques sur GitHub

Le workflow .github/workflows/verify.yml installe les dépendances verrouillées, prépare les PDF depuis le registre de sources, lance les tests unitaires et contrôle la matrice des 192 scénarios de plan sur chaque push et pull request vers main.

### Comparer MiniLM à BGE-M3

```powershell
ollama pull bge-m3
.\.venv\Scripts\python.exe -m runai.evaluate_documents --encoder bge-m3
```

Sur les 33 questions pilotes, MiniLM atteint 33/33 et BGE-M3 32/33 avec les mêmes règles de recherche. BGE-M3 a bien placé la source sur l’affûtage en tête pour le cas manqué, puis renvoyé deux fiches NHS superflues. MiniLM reste le choix par défaut. Pour essayer BGE-M3 dans l’assistant, définis `RUNAI_SEARCH_ENCODER=bge-m3` avant de démarrer l’application.
