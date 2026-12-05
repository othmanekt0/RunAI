"""Separate development screen: compare PDF pages with extracted text."""
import hashlib
import json

import pymupdf
import streamlit as st

from runai.ui import apply_runai_theme, page_heading

from runai.documents import ROOT
from runai.plan_comparison import DEMO_QUESTION, compare_plan_weeks

PLAN_CATALOG = ROOT / "corpus/reference_plans.json"


@st.cache_resource
def load_semantic_search(corpus_versions):
    from runai.document_search import DocumentSearch

    return DocumentSearch(semantic=True)

st.set_page_config(page_title="RunAI | Contrôle documentaire", layout="wide")
apply_runai_theme()
page_heading("Contrôle documentaire")
view = st.radio(
    "Mode", ["Comparer les PDF", "Rechercher un passage", "Réponse sourcée", "Plans de référence",
             "Chercher une figure", "Annoter les passages"],
    horizontal=True,
)
if view == "Annoter les passages":
    from runai.annotation_review import show_annotation_review
    show_annotation_review()
    st.stop()
if view == "Chercher une figure":
    from runai.visual_retrieval import visual_index

    with st.form("visual_corpus_search"):
        question = st.text_input("Décris le tableau ou la figure", max_chars=300)
        submitted = st.form_submit_button("Rechercher une figure")
    if submitted and question.strip():
        try:
            with st.spinner("Recherche dans les pages illustrées…"):
                results = visual_index().search(question)
        except (OSError, ValueError, RuntimeError):
            st.warning("Prépare le corpus et les encodeurs CLIP avec la procédure du README.")
        else:
            for result in results:
                st.subheader(f"{result.title} · page {result.page}")
                st.caption(result.caption)
                st.image(result.image, width=550)
                st.link_button("Ouvrir la page du PDF", result.url)
    st.stop()

if view == "Plans de référence":
    catalog = json.loads(PLAN_CATALOG.read_text(encoding="utf-8"))
    plans = {plan["distance"]: plan for plan in catalog["plans"]}
    distance = st.selectbox("Distance", list(plans))
    plan = plans[distance]
    weeks = plan["weeks"]
    st.subheader(f"{distance} · {len(weeks)} semaines")
    st.markdown(f"**Prérequis du plan publié** · {plan['prerequisites']}")
    st.caption("Le tableau reprend le volume annoncé dans les titres du plan. Les kilomètres sont des conversions arrondies.")
    st.dataframe([
        {"Semaine": item["week"], "Miles": item["miles"], "Kilomètres (≈)": round(item["miles"] * 1.609344, 1),
         "Course à ajouter": "Oui" if item["race_extra"] else ""}
        for item in weeks
    ], hide_index=True)
    week = st.selectbox("Semaine à vérifier dans le document", range(1, len(weeks) + 1))
    st.link_button("Ouvrir la semaine dans le plan original", f"{plan['url']}#L{weeks[week - 1]['line']}")
    st.markdown(f"Plan de {catalog['author']} · [plan complet]({plan['url']}) · "
                f"[{catalog['license']}]({catalog['license_url']}). Prérequis résumés en français par RunAI.")
    st.stop()
if view != "Comparer les PDF":
    st.caption("Recherche dans les séances NHS et des résultats vérifiés d’études sur la course à pied.")
    examples = json.loads((ROOT / "corpus/search_cases.json").read_text(encoding="utf-8"))
    questions = ["Saisie libre"] + [case["question"] for case in examples]
    if view == "Réponse sourcée":
        questions.append(DEMO_QUESTION)
    example = st.selectbox("Questions de démonstration", questions)
    if example == "Saisie libre":
        question = st.text_input("Ta question", max_chars=300)
    else:
        question = example
    generate_answer = view == "Réponse sourcée"
    submitted = st.button("Générer la réponse", type="primary", disabled=not question.strip()) if generate_answer else True
    if question.strip() and submitted:
        if generate_answer:
            catalog = json.loads(PLAN_CATALOG.read_text(encoding="utf-8"))
            comparison = compare_plan_weeks(question, catalog)
            if comparison is not None:
                answer, references = comparison
                st.subheader("Réponse de RunAI")
                st.text(answer)
                for reference in references:
                    st.link_button(f"Semaine {reference['week']} · {reference['volume']}", reference["url"])
                if references:
                    st.markdown(f"Plan de {catalog['author']} · [{catalog['license']}]({catalog['license_url']}).")
                st.stop()
        try:
            from runai.document_search import REVIEWED_FILES, reviewed_sources

            corpus = ROOT / "corpus"
            source_ids = [*REVIEWED_FILES, *(source["id"] for source in reviewed_sources())]
            files = [corpus / "processed" / f"{name}.json" for name in source_ids]
            files += [
                corpus / "raw" / json.loads(path.read_text(encoding="utf-8"))["source"]["filename"]
                for path in files
            ]
            versions = tuple((str(path), path.stat().st_mtime_ns) for path in [*files, corpus / "sources.json"])
            results = load_semantic_search(versions).search(question)
        except (OSError, KeyError, ValueError) as error:
            st.error(f"Recherche indisponible. Vérifie le corpus et le modèle local selon le README. {error}")
            st.stop()
        if generate_answer:
            from runai.sourced_answer import answer_question

            try:
                with st.spinner("Rédaction à partir des passages retrouvés…"):
                    answer, citations = answer_question(question, results)
            except (OSError, KeyError, ValueError):
                st.error("Le modèle local n’a pas répondu. Vérifie qu’Ollama est lancé et que le modèle est disponible.")
                st.stop()
            st.subheader("Réponse de RunAI")
            st.text(answer)
            results = citations
        elif not results:
            st.info("Aucun passage trouvé dans le corpus de démonstration.")
        for result in results:
            st.subheader(f"{result['title']} · page {result['page']}")
            st.write(result["text"])
            if result.get("attribution"):
                st.caption(result["attribution"])
            st.link_button("Ouvrir le PDF à la page citée", f"{result['url']}#page={result['page']}")
        st.caption("Contains public sector information licensed under the Open Government Licence v3.0. Étude PLOS ONE : Wang et al. (2023), CC BY.")
    st.stop()
st.write("Première étape du socle documentaire : comparer chaque page au texte extrait avant de préparer les réponses de l’assistant.")
files = sorted((ROOT / "corpus/processed").glob("*.json"))
if not files:
    st.info("Lance d’abord : python -m runai.documents")
    st.stop()
records = [json.loads(path.read_text(encoding="utf-8")) for path in files]
choice = st.selectbox("Document", range(len(records)), format_func=lambda i: records[i]["source"]["title"])
record = records[choice]
source = record["source"]
st.caption(f"{source['publisher']} · Langue : {source['language']} · Copie du {source['retrieved_on']}")
st.markdown(f"[Source officielle]({source['source_url']}) · [Conditions de réutilisation]({source['rights_url']})")
st.caption(source["attribution"])
st.warning("Extraction à vérifier : les colonnes d’un tableau peuvent être mélangées. Ces passages ne sont pas encore utilisés par un assistant.")
pdf_path = ROOT / "corpus/raw" / source["filename"]
data = pdf_path.read_bytes()
if hashlib.sha256(data).hexdigest() != record["sha256"]:
    st.error("Le PDF a changé depuis l’extraction. Relance l’ingestion avant de comparer les pages.")
    st.stop()
st.download_button("Télécharger le PDF original", data, file_name=source["filename"], mime="application/pdf")
page_number = st.selectbox("Page", range(1, len(record["pages"]) + 1))
page = record["pages"][page_number - 1]
left, right = st.columns(2)
with left:
    st.subheader(f"PDF original · page {page_number}")
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        st.image(pdf[page_number - 1].get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5)).tobytes("png"), use_column_width=True)
with right:
    sessions = page.get("sessions", [])
    if sessions:
        st.subheader("Séances extraites")
        selected = st.selectbox(
            "Semaine et séance", range(len(sessions)), key=f"{source['id']}-{page_number}",
            format_func=lambda i: f"Semaine {sessions[i]['week']} · Séance {sessions[i]['session']}",
        )
        session = sessions[selected]
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            cell = pdf[page_number - 1].get_pixmap(
                matrix=pymupdf.Matrix(3, 3), clip=pymupdf.Rect(session["bounds"])
            )
            st.image(cell.tobytes("png"), caption=f"Cellule originale · page {page_number}")
        if session["repeat"]:
            reference = session["repeat"]
            st.info(f"Répéter la séance {reference['session']} de la semaine {reference['week']}.")
        else:
            actions = {"Warm-up": "Échauffement", "Run": "Course", "Walk": "Marche",
                       "Repeat": "Répétitions", "Final run": "Dernière course",
                       "Cool-down": "Retour au calme"}
            st.table([{"Action": actions[step["action"]], "Valeur du PDF": step["value"]}
                      for step in session["steps"]])
    st.subheader("Texte extrait")
    if page["status"] == "needs_ocr":
        st.error("Page avec trop peu de texte : OCR ou contrôle manuel nécessaire.")
    st.text_area("Contenu de la page", page["text"], height=420, disabled=True)
    st.caption(f"{len(page['passages'])} passages proposés · découpage provisoire, non validé")
    for i, passage in enumerate(page["passages"], start=1):
        with st.expander(f"Passage {i} · page {page_number}"):
            st.text(passage["text"])
st.caption("Ce contrôle documentaire reste séparé de l’espace d’entraînement et sert à vérifier les sources, les extractions et les réponses.")
