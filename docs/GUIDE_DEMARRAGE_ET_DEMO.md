# Démarrer RunAI et le présenter

Ce guide accompagne l'archive ZIP du prototype. La procédure a été conçue pour Windows avec Python 3.12, Docker Desktop et Ollama. L'application fonctionne localement et vise un seul utilisateur par installation.

## 1. Prérequis

Installe puis démarre :

- Python 3.12;
- Docker Desktop, avec le moteur Docker en fonctionnement;
- Ollama pour Windows.

La première installation a besoin d'Internet pour récupérer les dépendances, les PDF autorisés du corpus et les modèles locaux. Prévois plusieurs gigaoctets libres pour les modèles Ollama. Les originaux du corpus et les caches de modèles ne sont pas inclus dans le ZIP.

## 2. Préparer l'installation

Décompresse l'archive dans son dossier parent, par exemple **C:\**. L'archive crée alors **C:\RunAI**. Ouvre PowerShell dans ce dossier (celui qui contient le fichier README.md), puis exécute :

~~~powershell
.\scripts\setup_local.ps1
~~~

Le script crée l'environnement Python, installe les versions verrouillées, démarre PostgreSQL, prépare le corpus et son encodeur, puis télécharge les modèles Ollama nécessaires au plan et à la lecture de capture.

La recherche de figures est une fonction facultative qui télécharge son propre modèle. Pour la préparer aussi, utilise :

~~~powershell
.\scripts\setup_local.ps1 -PrepareVisionSearch
~~~

Ne lance cette commande qu'avec une connexion réseau et assez d'espace disque. Le démarrage standard suffit pour montrer le plan, le suivi, le scan et l'assistant sourcé.

## 3. Démarrer RunAI

Laisse Docker Desktop et Ollama ouverts. Ouvre deux terminaux PowerShell supplémentaires dans le dossier RunAI.

Terminal 1 - API :

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn runai.api:app --host 127.0.0.1 --port 8000
~~~

Terminal 2 - application :

~~~powershell
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py --server.address 127.0.0.1
~~~

Ouvre ensuite [http://localhost:8501](http://localhost:8501). Pour le contrôle documentaire séparé, ouvre un troisième terminal et lance :

~~~powershell
.\.venv\Scripts\python.exe -m streamlit run corpus_review.py --server.address 127.0.0.1 --server.port 8502
~~~

Le contrôle documentaire sera sur [http://localhost:8502](http://localhost:8502).

## 4. Démonstration conseillée au professeur

Durée indicative : 7 à 10 minutes.

### A. Présenter le besoin

Explique que le but est de relier la création d'un plan à son suivi réel. Un plan doit tenir compte du profil, du volume récent, de la fréquence, de la course et de la date. L'application doit aussi permettre de consigner une sortie et de réagir à une semaine non respectée.

### B. Ouvrir le scénario prêt à l'emploi

Sur l'accueil, choisis **Tester le programme démo**. Ce scénario fictif permet de visiter l'application sans remplir le formulaire ni créer un compte. Il utilise un objectif semi-marathon et un profil d'entraînement préparé pour la démonstration.

Dans **Programme**, clique sur **Générer le programme avec l'IA**. La génération utilise Ollama et le modèle local. Montre ensuite **Calendrier**, **Activité du jour** et **Progression**.

À expliquer : le modèle génère des propositions; le code Python vérifie la structure, les dates, la fréquence et les limites du plan avant de l'afficher. Le modèle ne décide pas seul de l'application d'une adaptation.

### C. Scanner et enregistrer une activité

Dans **Activité du jour**, importe le fichier de démonstration :

**tests/fixtures/2026-12-07-activity-fr.png**

Clique sur **Scanner la capture**. Le résultat attendu est le 7 décembre 2026, 7,20 km et 42 min 15 s. Vérifie les champs avant de cliquer sur **Enregistrer l'activité**.

À expliquer : l'OCR Windows lit d'abord la capture. Un modèle vision-langage local peut seulement proposer la durée si celle-ci n'a pas été reconnue. La personne confirme toujours les valeurs. La capture fournie est fictive.

### D. Montrer l'adaptation avec accord humain

Dans le menu de la démo, active **Simuler la fin de la semaine 1**, puis reviens dans **Activité du jour**. Complète le bilan en indiquant quelles séances ont été réalisées, écourtées ou manquées. Une semaine entièrement respectée ne doit pas déclencher une adaptation. Une séance manquée ou écourtée permet de demander une proposition.

Affiche le brouillon, compare les changements avec le plan actif et montre les deux décisions possibles. Pour démontrer le contrôle humain, refuse d'abord une proposition : le plan reste identique. Demande ensuite une nouvelle proposition et accepte-la : le calendrier et l'historique sont mis à jour.

À expliquer : le modèle propose une révision; LangGraph organise la lecture du bilan, la génération et la sauvegarde du brouillon. L'API et PostgreSQL empêchent d'appliquer une proposition périmée ou deux fois. C'est l'utilisateur qui décide.

### E. Montrer l'assistant documentaire

Dans **Assistant sourcé**, pose une question sur la première séance de la semaine 2 du programme NHS ou demande une information sur l'affûtage. Montre le titre, la page et le lien affichés à côté de la réponse.

Dans le **Contrôle documentaire** facultatif, tu peux demander : « Comment le volume évolue-t-il entre les semaines 3 et 4 du plan semi-marathon ? » Le plan de référence indique environ 35,4 km en semaine 3 et 27,4 km en semaine 4. La réponse cite les deux semaines du document original.

À expliquer : RunAI recherche d'abord des passages dans son corpus local, puis transmet ces passages au modèle. S'il ne trouve pas de source exploitable, il doit dire que le corpus ne permet pas de répondre.

## 5. Présenter les choix techniques

Tu peux résumer l'architecture ainsi :

1. **Streamlit** fournit les pages du formulaire, du calendrier et du suivi.
2. **FastAPI** reçoit les actions et valide les données.
3. **Ollama** exécute les modèles génératifs sur la machine locale.
4. **Python** applique les règles déterministes et contrôle les réponses du modèle.
5. **PostgreSQL** conserve le profil, le plan, les activités et les décisions.
6. **Qdrant et FastEmbed** retrouvent les passages documentaires.
7. **LangGraph** orchestre la génération initiale du programme puis la proposition de révision; **MCP** et Telegram sont des canaux complémentaires.

Message de conclusion à donner : RunAI est un prototype local d'IA générative qui produit des plans et des propositions, puis les place sous contrôles logiciels et validation humaine. Les modèles ne sont pas fine-tunés, et les plans ne sont pas certifiés comme équivalents à ceux d'un coach.

## 6. Limites à annoncer clairement

- Les règles de charge et de progression sont des heuristiques à calibrer avec un spécialiste.
- Le corpus est pilote : les 30 à 50 documents prévus dans la feuille de route ne sont pas encore réunis.
- Les 1 023 paires exportables sont des candidates à annoter, pas 1 023 annotations humaines déjà validées.
- Le test de recherche de figures n'a que quatre questions de test; il ne démontre pas la supériorité d'un reranker.
- Les tests Telegram simulent les messages et les réponses. Le bot n'a pas été validé avec un compte réel.
- Les essais de bout en bout et l'installation propre ont été vérifiés sur le PC Windows de développement, pas sur un parc de machines.

Pour contribuer à la validation documentaire, le contrôle séparé sur le port 8502 contient **Annoter les passages**. L'écran masque les étiquettes pilotes, distingue les partitions et sauvegarde les jugements dans un fichier CSV local ignoré par Git. La file compte des candidats; elle ne compte pas comme annotée avant qu'une personne les ait évalués.

Présente donc RunAI comme un prototype fonctionnel testé, et non comme un service médical, un coach certifié ou un produit déployé à grande échelle.

## 7. Tests reproductibles

Après la préparation de l'environnement et le démarrage de PostgreSQL, les commandes suivantes rejouent les principaux contrôles :

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
.\.venv\Scripts\python.exe -m scripts.check_plan_matrix
.\.venv\Scripts\python.exe -m scripts.test_revision_workflow
~~~

Le parcours complet de démonstration automatisé utilise un profil temporaire, les services locaux et les vrais modèles configurés :

~~~powershell
.\.venv\Scripts\python.exe -m scripts.e2e_local
~~~

Il vérifie l'accueil et le formulaire, le plan généré, le scan, l'enregistrement, le refus puis l'acceptation d'une adaptation, les KPI, l'assistant sourcé, le client MCP et le filtrage du bot Telegram simulé.


### Vérifier l’assistant avant la soutenance

Avec Ollama démarré, préparer le corpus puis vérifier l’index et une vraie réponse
citée. Les commandes ci-dessous utilisent BGE-M3, déjà disponible sur la machine
de démonstration. Pour utiliser MiniLM, supprimer la variable et préparer
l’encodeur avec `--prepare-encoder`.

~~~powershell
$env:RUNAI_SEARCH_ENCODER = "bge-m3"
.\.venv\Scripts\python.exe -m scripts.prepare_local_corpus
.\.venv\Scripts\python.exe -m scripts.check_rag_readiness
.\.venv\Scripts\python.exe -m runai.evaluate_documents --encoder bge-m3 --answer-checks
~~~

L’écran Assistant propose aussi « Vérifier le corpus et les modèles ».
Pour la démonstration, comparer le programme néerlandais présenté par le Canada
au NHS, ouvrir les deux pages citées, puis demander l’allure par kilomètre de la
première séance de la semaine 2 du NHS. Le corpus ne fournit pas cette allure.
En cas de téléchargement interrompu, relancer la préparation. Les fichiers
déjà téléchargés sont réutilisés après vérification.

## 8. Arrêter et sauvegarder

Dans chaque terminal Streamlit/API, utilise Ctrl+C. PostgreSQL peut rester disponible entre les sessions; pour arrêter les conteneurs tout en conservant les données, exécute :

~~~powershell
docker compose down
~~~

Pour créer une sauvegarde de la base et du lien vers le profil local :

~~~powershell
.\scripts\backup_local.ps1 -OutputDirectory C:\RunAI-sauvegarde
~~~

La sauvegarde contient des données personnelles. Ne la partage pas publiquement et ne publie jamais un token Telegram.

## Expériences pour le jury

Le scénario « Tester une proposition hors limites » se trouve dans la vue
Programme de la démo. Une séance fictive excède son plafond d’une unité
interne. Le validateur refuse la proposition et le calendrier reste affiché.
Le bilan hebdomadaire affiche l’option choisie par Ollama, le volume avant et
après recalcul, les séances modifiées et les références disponibles.

~~~powershell
$env:RUNAI_OLLAMA_MODEL = "qwen3:1.7b"
.\.venv\Scripts\python.exe -m scripts.compare_generation
.\.venv\Scripts\python.exe -m runai.evaluate_documents --encoder bge-m3 --answer-checks
.\.venv\Scripts\python.exe -m runai.evaluate_documents --encoder bge-m3 --holdout
~~~

La comparaison génère un seul brouillon Ollama par scénario. Ce même brouillon
est observé après le décodage contraint, avant validation, puis transmis au
validateur de RunAI. La comparaison des révisions utilise un même plan de
départ. La règle de référence du banc choisit l’option de récupération à
partir de deux écarts constatés. Les quatre bilans sont simulés.
L’évaluation RAG publie les passages cités avec les pages et sépare la
récupération, les citations, les faits attendus et l’abstention. Le jeu
additionnel est un jeu de difficulté élaboré pour l’expérience.
