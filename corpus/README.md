# Corpus documentaire - premier lot de contrôle

État au 30/11/2026 : 6 PDF extraits (71 pages), 2 sources candidates et 31 entrées dans l’index pilote. Le nouveau lot ajoute trois résumés vérifiés sur les habitudes des coureurs de 10 km, les facteurs associés à la performance au semi et le ralentissement en fin de marathon. Il s’agit de résultats d’études. Les plans complets de préparation à ces distances restent à documenter. L’usage du PDF Canada.ca est limité au contrôle local non commercial. La cible reste 30 à 50 documents distincts.

Le registre `sources.json` conserve les liens, la provenance, la langue, les droits et les limites. Le premier PDF est le programme NHS Couch to 5K, lié depuis sa page officielle. Les conditions NHS et leurs exclusions ont été consultées. Les textes sont réutilisables sous OGL v3.0 sous réserve des conditions indiquées ; le logo n’est pas une identité utilisable pour RunAI. Les sources BHF et Oxfam restent candidates et ne sont pas ingérées tant que leurs droits ne sont pas documentés.

## Reproduire la démonstration

Depuis la racine du dépôt, dans PowerShell :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-docs.txt
New-Item -ItemType Directory -Force corpus/raw | Out-Null
Invoke-WebRequest -Uri 'https://digitalcampaignsstorage.blob.core.windows.net/campaigns-cms-prod/documents/c25k_printable_plan.pdf' -OutFile 'corpus/raw/nhs-couch-to-5k.pdf'
Invoke-WebRequest -Uri 'https://www.canada.ca/content/dam/dnd-mdn/documents/health/programmes-pour-commencer-la-course-a-pied.pdf' -OutFile 'corpus/raw/canada-course-5km.pdf'
Invoke-WebRequest -Uri 'https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.0282838&type=printable' -OutFile 'corpus/raw/plos-affutage.pdf'
Invoke-WebRequest -Uri 'https://public-pages-files-2025.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2023.1269374/pdf' -OutFile 'corpus/raw/nurmi.pdf'
Invoke-WebRequest -Uri 'https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.0191688&type=printable' -OutFile 'corpus/raw/plos-semi.pdf'
Invoke-WebRequest -Uri 'https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.0251513&type=printable' -OutFile 'corpus/raw/plos-marathon.pdf'
.\.venv\Scripts\python.exe -m runai.documents
.\.venv\Scripts\python.exe -c "from fastembed import TextEmbedding; from runai.document_search import MODEL, ROOT; TextEmbedding(MODEL, cache_dir=str(ROOT / 'model-cache'))"
.\.venv\Scripts\python.exe -m streamlit run corpus_review.py --server.port 8502
```

Ouvrir http://localhost:8502. Sélectionner une page, puis une semaine et une séance. Comparer la cellule originale agrandie aux actions et durées affichées, ou au renvoi vers la séance de référence. Le pilote couvre 27 séances sur les deux pages. Les coordonnées du tableau sont liées à l’empreinte de cette édition. Un PDF modifié revient à l’extraction générique, à contrôler avant de définir de nouvelles coordonnées. Les résultats restent en revue et hors de l’index.

Information from the NHS website, as at 291126. Information from the NHS website is licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). [Source officielle](https://www.nhs.uk/better-health/get-active/get-running-with-couch-to-5k/couch-to-5k-running-plan/). RunAI n’est pas approuvé par le NHS. Pour une adaptation ou traduction, appliquer l’attribution distincte de la section 3.6(b) des conditions NHS.

## Ce que fait l’extraction

- Lecture locale avec PyMuPDF, sans appel à un modèle et sans exécuter le contenu du document.
- Texte conservé par page physique, numérotée à partir de 1.
- Passages provisoires de 180 mots avec chevauchement de 30 mots, sans traverser les pages.
- Empreinte SHA-256 du PDF pour identifier la version et éviter de mélanger texte extrait et PDF modifié.
- Pages pauvres en texte signalées `needs_ocr`, sans passage exploitable. L’OCR n’est pas encore implémenté.
- Le texte brut reste en revue. L’index pilote charge séparément les séances structurées et le résumé PLOS ONE vérifié.

Les PDF et résultats extraits sont ignorés par Git. Le registre, le code et la procédure sont versionnables. Le téléchargement est explicite et séparé de l’ingestion. Relancer l’ingestion remplace le résultat du même document au lieu de créer des doublons.

## Recherche et réponse sourcée

Le mode « Plans de référence » présente trois programmes de Patrick Wiloak sous licence CC BY 4.0, pour le 10 km (12 semaines), le semi (16) et le marathon (20). Le fichier `reference_plans.json` cite chaque semaine dans une révision Git précise. Les volumes viennent des titres de semaine, et les kilomètres sont des conversions arrondies. Lorsque le titre indique « + race », ce volume exclut la course. Les plans prévoient des prérequis de pratique, même au niveau débutant.

Dans « Réponse sourcée », choisir « Comment le volume évolue-t-il entre les semaines 3 et 4 du plan semi-marathon ? ». RunAI lit les deux lignes du catalogue, calcule l’écart et affiche deux liens vers le plan. La saisie libre accepte les comparaisons de volume indiquant une distance et deux numéros de semaine, sans appel à Ollama. Le programme personnalisé relève de la V3.

Le mode « Rechercher un passage » charge 27 séances NHS, le résumé sur l’affûtage et trois résumés vérifiés sur les nouvelles distances. Les versions PDF sont vérifiées par SHA-256. Le document canadien reste disponible en comparaison locale. Qdrant en mémoire utilise des filtres exacts pour les références de séances et une recherche sémantique pour les formulations libres. MiniLM encode ensuite les questions localement.

Pour utiliser « Réponse sourcée », lancer Ollama et installer le modèle avec `ollama pull qwen3:1.7b`. RunAI transmet la question et les passages au modèle via l’API locale Ollama. La variable `RUNAI_OLLAMA_MODEL` permet de choisir un autre modèle installé. RunAI vérifie que les numéros de source renvoyés désignent des passages retrouvés, puis construit les liens et les pages à partir des métadonnées. Cela contrôle la provenance des citations. La fidélité du texte doit être évaluée séparément. Sans passage, RunAI affiche un message sans appeler le modèle.

Dans le mode « Réponse sourcée », tester la première séance NHS de la semaine 2 (page 1), la question sur l’allègement de l’entraînement (PLOS ONE, page 8) et une question sur un plan marathon (aucune source).

Les trois questions ajoutées sur le 10 km, le semi et le marathon figurent dans la liste de démonstration. La recherche affiche jusqu’à trois passages. Lorsque le premier résultat est l’un des trois nouveaux résumés, la réponse s’appuie sur cette étude seule pour éviter de mélanger des populations ou des résultats différents.

## Évaluer le pilote

`python -m runai.evaluate_documents` compare les références retrouvées aux 33 cas décrits dans `search_cases.json` et `evaluation_cases.json`. Les cas marqués `top_only` vérifient la première référence et permettent des résultats secondaires. Ajouter `--answers` pour générer les huit réponses du sous-ensemble évalué avec Ollama. Chaque ligne JSON indique les références attendues, les résultats trouvés et, le cas échéant, la réponse et ses citations. Comparer la réponse aux faits attendus et au passage. Une bonne référence peut accompagner une réponse incorrecte.

Le premier essai a retrouvé les références attendues dans 29 cas sur 30. Le cas manqué concernait un plan semi-marathon, pour lequel le modèle a combiné des passages hors sujet. Un autre essai a montré qu’une citation correcte pouvait accompagner un kilométrage inventé. Le pilote filtre les demandes de plans pour les distances non couvertes et vérifie que les nombres écrits en chiffres figurent dans les passages cités. Les renvois entre séances et les enchaînements course–marche–course reconnus sont lus directement dans les fiches.

Lors de cette évaluation, 30 recherches sur 30 renvoient les références attendues et sept réponses sur huit remplissent le résultat attendu. La réponse sur le volume et la durée de l’affûtage omettait les 21 jours. Pour les formulations qui demandent les deux mesures et retrouvent le passage PLOS ONE, RunAI reprend désormais le résumé vérifié qui contient les deux valeurs. Cette correction cible la page 8 de cette étude. Les autres questions à plusieurs parties restent à évaluer sur un corpus élargi.

Élargir le corpus avec des documents narratifs et des sources françaises autorisées sur les débuts et les courses sur route. Vérifier les tableaux avant indexation, puis comparer MiniLM à BGE-M3, prévu dans la feuille de route, sur un jeu de questions plus varié. Le seuil de similarité de 0,52 sert au pilote et devra être réévalué lorsque le corpus changera.

## Évaluation des réponses et extension du corpus

Le corpus inclut la durée du programme NHS et un résumé original des repères
de durée et de fréquence du programme néerlandais présenté par le Canada.
Ces entrées citent la page 1 de chaque PDF. Le tableau tiers du PDF canadien
reste exclu. Les deux entrées complètent la couverture des débutants au 5 km.

La commande `python -m runai.evaluate_documents --encoder bge-m3 --answer-checks`
vérifie séparément la récupération des références, leurs pages, quelques faits
attendus et l’abstention. Les expressions régulières servent à repérer les faits
attendus. Relire les réponses et les sources pour vérifier le contexte et
l’attribution. Les questions et les attentes sont dans `answer_checks.json`.

Les questions personnalisées, les allures et les conseils d’achat restent hors
du périmètre évalué. Pour élargir le corpus, commencer par recenser les
questions réelles qui échouent, puis sélectionner des documents complémentaires
avec provenance, droits et pages vérifiés. Ajouter des cas indépendants avant
l’indexation pour mesurer le gain de couverture.
