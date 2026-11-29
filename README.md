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

Le formulaire Streamlit transmet le profil et l’objectif à FastAPI. L’API valide les données et les enregistre dans PostgreSQL. Le profil peut être créé avec la réponse « Je commence » et sans performance passée. L’objectif couvre le 5 km, le 10 km, le semi-marathon et le marathon, avec un temps cible facultatif.

Le socle documentaire de la V1 reste à intégrer. Le périmètre prévu regroupe des PDF autorisés sur la course à pied, l’extraction des passages avec leur provenance, l’index Qdrant et une réponse sourcée.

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

1. Ouvrir l’interface Streamlit et sélectionner « Je commence ».
2. Choisir des jours disponibles et laisser la performance passée vide.
3. Sélectionner « Semi-marathon » et une date à venir. Pour viser moins de deux heures, décocher « Mon objectif est de finir » et saisir 119 minutes.
4. Enregistrer. L’interface affiche l’identifiant du profil créé.
5. Vérifier les données dans PostgreSQL avec la commande suivante.

```powershell
docker compose exec postgres psql -U runai -d runai -c 'SELECT id, profile, goal FROM runners ORDER BY created_at DESC LIMIT 1;'
```

Pour la démonstration complète de la V1, le coureur posera aussi une question sur la préparation et ouvrira le PDF à la page citée dans la réponse.
