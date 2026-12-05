"""Blind review of query-passage relevance labels for the pilot corpus."""
import csv
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import streamlit as st

from runai.document_search import ROOT, reviewed_passages
from scripts.export_annotation_queue import candidate_pairs


FIELDS = (
    "query_id", "query_split", "question", "passage_id", "document_family",
    "page", "source", "source_split", "same_split", "human_label", "comment", "reviewed",
)
LABELS = {"0": "Non pertinent", "1": "Partiellement pertinent", "2": "Pertinent"}
ANNOTATION_FILE = ROOT / "human_annotations.csv"


def load_annotations(path=ANNOTATION_FILE):
    path = Path(path)
    if not path.exists():
        return {}
    annotations = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("reviewed") != "yes":
                continue
            key = (row.get("query_id", ""), row.get("passage_id", ""))
            if not all(key) or row.get("human_label") not in LABELS:
                raise ValueError("Le fichier d’annotations contient une ligne invalide.")
            if key in annotations:
                raise ValueError("Le fichier contient deux jugements pour la même paire.")
            annotations[key] = row
    return annotations


def save_annotation(path, candidate, label, comment=""):
    label = str(label)
    if label not in LABELS:
        raise ValueError("Choisis une étiquette de pertinence valide.")
    if len(comment) > 500:
        raise ValueError("Le commentaire dépasse 500 caractères.")
    key = (str(candidate["query_id"]), candidate["passage_id"])
    annotations = load_annotations(path)
    annotations[key] = {
        field: str(candidate.get(field, "")) for field in FIELDS
        if field not in ("human_label", "comment", "reviewed")
    } | {"human_label": label, "comment": comment.strip(), "reviewed": "yes"}
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(annotations.values(), key=lambda item: (int(item["query_id"]), item["passage_id"]))
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="", dir=target.parent,
                                prefix=target.name + ".", suffix=".tmp", delete=False) as handle:
            temporary_path = Path(handle.name)
            writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(ordered)
        temporary_path.replace(target)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return len(annotations)


def _queue():
    cases = [case for name in ("search_cases.json", "evaluation_cases.json")
             for case in json.loads((ROOT / name).read_text(encoding="utf-8"))]
    passages = list(reviewed_passages())
    rows = list(candidate_pairs(cases, passages))
    return rows, {item["id"]: item for item in passages}


def show_annotation_review():
    st.subheader("Juger la pertinence des passages")
    st.write("Évalue chaque paire question-passage sans voir l’étiquette pilote. Les jugements sont enregistrés localement et exclus de Git.")
    try:
        rows, passages = _queue()
        saved = load_annotations()
    except (OSError, KeyError, ValueError) as error:
        st.error(f"File d’annotation indisponible. Prépare et vérifie le corpus. {error}")
        return

    columns = st.columns(4)
    columns[0].metric("Paires candidates", len(rows))
    columns[1].metric("Jugements enregistrés", len(saved))
    for column, split in zip(columns[2:], ("train", "validation"), strict=True):
        total = sum(row["query_split"] == split for row in rows)
        done = sum(key in saved for row in rows
                   if row["query_split"] == split
                   for key in [(str(row["query_id"]), row["passage_id"])])
        column.metric(f"{split.capitalize()} annoté", f"{done}/{total}")

    split_names = {"Toutes": "all", "Entraînement": "train", "Validation": "validation",
                   "Test": "test", "Mixte": "mixed"}
    split_label = st.selectbox("Partition des questions", list(split_names), key="annotation_split")
    include_reviewed = st.checkbox("Afficher aussi les paires déjà jugées", key="annotation_include_reviewed")
    eligible = [
        index for index, row in enumerate(rows)
        if (split_names[split_label] == "all" or row["query_split"] == split_names[split_label])
        and (include_reviewed or (str(row["query_id"]), row["passage_id"]) not in saved)
    ]
    if not eligible:
        st.success("Aucune paire ne reste à annoter dans cette partition.")
        if ANNOTATION_FILE.exists():
            st.download_button("Télécharger les jugements", ANNOTATION_FILE.read_bytes(),
                               file_name="runai-human-annotations.csv", mime="text/csv")
        return

    if st.session_state.get("annotation_selection") not in eligible:
        st.session_state["annotation_selection"] = eligible[0]
    selected = st.selectbox(
        "Paire à évaluer",
        eligible,
        format_func=lambda index: (
            f"Q{rows[index]['query_id']} · {rows[index]['document_family']} · "
            f"p. {rows[index]['page']} · {rows[index]['query_split']}"
        ),
        key="annotation_selection",
    )
    row = rows[selected]
    key = (str(row["query_id"]), row["passage_id"])
    previous = saved.get(key, {})
    st.caption(
        f"Partition question : {row['query_split']} · partition document : {row['source_split']} · "
        f"même partition : {row['same_split']}. Pour l’évaluation sans fuite, conserve les paires où la valeur est yes."
    )
    st.markdown("**Question**")
    st.write(row["question"])
    passage = passages.get(row["passage_id"])
    if passage is None:
        st.error("Le passage sélectionné n’existe plus dans le corpus préparé.")
        return
    st.markdown(f"**Passage candidat · {passage['title']} · page {passage['page']}**")
    st.info(passage["text"])
    st.link_button("Ouvrir le document source à la page", f"{passage['url']}#page={passage['page']}")
    st.caption("0 = sans réponse utile · 1 = sujet lié mais preuve partielle · 2 = répond directement à la question.")
    label_names = ["Choisir…", *LABELS.values()]
    saved_label = previous.get("human_label")
    default_index = 1 + int(saved_label) if saved_label in LABELS else 0
    with st.form("human_relevance_form"):
        label_name = st.selectbox("Pertinence humaine", label_names, index=default_index)
        comment = st.text_area("Commentaire facultatif", value=previous.get("comment", ""), max_chars=500)
        submitted = st.form_submit_button("Enregistrer et passer à la suivante", type="primary")
    if submitted:
        if label_name == "Choisir…":
            st.error("Choisis une étiquette avant d’enregistrer.")
            return
        label = next(code for code, name in LABELS.items() if name == label_name)
        try:
            save_annotation(ANNOTATION_FILE, row, label, comment)
        except (OSError, ValueError) as error:
            st.error(f"Le jugement n’a pas été enregistré. {error}")
            return
        updated = load_annotations()
        next_rows = [index for index in eligible if index != selected and
                     (str(rows[index]["query_id"]), rows[index]["passage_id"]) not in updated]
        st.session_state["annotation_selection"] = next_rows[0] if next_rows else selected
        st.rerun()
    if ANNOTATION_FILE.exists():
        st.download_button("Télécharger les jugements", ANNOTATION_FILE.read_bytes(),
                           file_name="runai-human-annotations.csv", mime="text/csv")
