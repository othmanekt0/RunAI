"""Daily activity journal and measured training indicators."""
from dataclasses import replace
from datetime import date, timedelta
from hashlib import sha256
from io import BytesIO
from subprocess import SubprocessError

import pandas as pd
import streamlit as st
from PIL import Image, UnidentifiedImageError

from runai.activity_ocr import scan_capture
from runai.activity_vision import scan_with_vision
from runai.program import format_seconds
from runai.workspace_client import persist_activity


def show_activity_log(state, sessions, start, today):
    entries = state.setdefault("activity_log", {})
    upload_version = state.get("activity_upload_version", 0)
    capture = st.file_uploader("Capture d’activité", type=["png", "jpg", "jpeg", "webp"],
                               key=f"activity_capture_{upload_version}")
    image_bytes = capture.getvalue() if capture else None
    capture_digest = sha256(image_bytes).hexdigest() if image_bytes else None
    pending = state.get("activity_scan")
    scan = pending[1] if pending and pending[0] == capture_digest else None
    if capture and st.button("Scanner la capture", icon=":material/document_scanner:"):
        try:
            with st.spinner("Lecture de la capture…"):
                scan = scan_capture(image_bytes)
        except ValueError as error:
            st.error(str(error))
        except (OSError, SubprocessError, Image.DecompressionBombError):
            st.warning("La capture n’a pas pu être lue par l’OCR local. Tu peux saisir les valeurs à la main.")
        else:
            state["activity_scan"] = (capture_digest, scan)
            if scan.day and date(1900, 1, 1) <= scan.day <= today:
                state["activity_log_date"] = scan.day
            if not any((scan.day, scan.distance, scan.duration_seconds)):
                st.info("Aucune valeur reconnue. Tu peux compléter les champs manuellement.")
    if scan and scan.duration_seconds is None and st.button("Essayer de lire la durée avec l’IA"):
        try:
            with st.spinner("Lecture de la durée par le modèle vision…"):
                suggested = scan_with_vision(image_bytes)
        except (OSError, ValueError, TypeError, KeyError, Image.DecompressionBombError):
            st.warning("Le modèle vision n’a pas fourni de durée exploitable. Tu peux la saisir à la main.")
        else:
            if suggested.duration_seconds is None:
                st.info("Le modèle n’a pas pu lire la durée. Tu peux la saisir à la main.")
            else:
                scan = replace(scan, duration_seconds=suggested.duration_seconds)
                state["activity_scan"] = (capture_digest, scan, "vision")
    pending = state.get("activity_scan")
    vision_duration = bool(scan and pending and pending[0] == capture_digest and len(pending) == 3)
    if vision_duration:
        st.info("Durée proposée par le modèle vision. Vérifie-la sur la capture avant de sauvegarder.")
    if scan:
        st.caption("Vérifie la date, la distance et le temps reconnus avant d’enregistrer.")
        if scan.day and not date(1900, 1, 1) <= scan.day <= today:
            st.warning("La date reconnue est hors limites. Choisis la date réelle de la sortie.")
        if scan.tagged:
            st.warning("La capture indique que tu as été identifié dans cette activité. Vérifie que les données correspondent à ta sortie.")

    day = st.date_input("Jour de l’activité", value=state.get("activity_log_date", today),
                        min_value=date(1900, 1, 1), max_value=today, format="DD/MM/YYYY",
                        help="Choisis aujourd’hui ou la date d’une sortie passée.")
    if day is None:
        return
    state["activity_log_date"] = day
    if session := sessions.get(day):
        with st.container(border=True):
            st.subheader(session.label)
            st.write(session.instructions)
    elif day < start:
        st.caption("Sortie antérieure au programme. Elle sera visible dans ton historique.")
    else:
        st.caption("Aucune séance prévue ce jour. Tu peux enregistrer une sortie libre.")

    entry = entries.get(day, {})
    if state.pop("activity_saved", None) == day:
        st.success("Sortie enregistrée.")
    if entry:
        st.button("Voir ma progression", icon=":material/monitoring:", on_click=state.update,
                  kwargs={"training_view": "progress"})
    if entry.get("image"):
        st.image(entry["image"], caption="Capture enregistrée", width=320)
    feel = ["Facile", "Modérée", "Difficile", "Très difficile"]
    st.subheader("Journal de la sortie")
    scanned_minutes, scanned_seconds = divmod(scan.duration_seconds, 60) if scan and scan.duration_seconds else (None, 0)
    with st.form(f"activity_{day}"):
        distance_column, duration_column, seconds_column = st.columns([2, 2, 1])
        distance = distance_column.number_input("Distance parcourue (km)", min_value=0.01, max_value=300.0,
                                   value=scan.distance if scan and scan.distance is not None else entry.get("distance"), step=0.01)
        duration = duration_column.number_input("Durée réelle (minutes)", min_value=0, max_value=1440,
                                   value=scanned_minutes if scanned_minutes is not None else entry.get("duration"), step=1)
        seconds = seconds_column.number_input("Secondes", min_value=0, max_value=59, step=1,
                                             value=scanned_seconds if scanned_minutes is not None else entry.get("extra_seconds", 0))
        effort = st.selectbox("Ressenti", feel, index=feel.index(entry["effort"]) if entry else None)
        note = st.text_area("Note sur la sortie", value=entry.get("note", ""), max_chars=1000)
        confirmed = st.checkbox("Je confirme que les données correspondent à ma sortie.") if scan and scan.tagged else True
        checked_duration = st.checkbox("J’ai vérifié la durée sur la capture.") if vision_duration else True
        submitted = st.form_submit_button("Enregistrer l’activité", type="primary")
    if not submitted:
        return
    if not confirmed:
        st.error("Confirme à qui correspondent les données avant d’enregistrer.")
        return
    if not checked_duration:
        st.error("Vérifie la durée proposée avant d’enregistrer.")
        return
    if duration is None or effort is None or not 0 < duration * 60 + seconds <= 86400:
        st.error("Renseigne la durée et le ressenti. La distance peut rester vide.")
        return
    image = image_bytes if capture else entry.get("image")
    digest = sha256(image).hexdigest() if image else None
    if capture:
        try:
            if len(image) > 10 * 1024 * 1024:
                st.error("Choisis une capture de 10 Mo maximum.")
                return
            with Image.open(BytesIO(image)) as decoded:
                decoded.verify()
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
            st.error("Cette capture ne peut pas être lue.")
            return
        if any(date != day and activity["digest"] == digest for date, activity in entries.items()):
            st.error("Cette capture est déjà associée à une autre date.")
            return
    updated = dict(distance=distance, duration=duration, extra_seconds=seconds, effort=effort,
                   note=note, image=image, digest=digest)
    if code := state.get("resume_code"):
        try:
            persist_activity(code, day, updated)
        except OSError as error:
            st.error(f"Activité non sauvegardée. {error}")
            return
    entries[day] = updated
    if capture:
        state.pop("activity_scan", None)
        state["activity_upload_version"] = upload_version + 1
    state["activity_saved"] = day
    st.rerun()


def show_activity_progress(state, weeks, distance_rows, race_date, today):
    entries = state.get("activity_log", {})
    due = {session.day for week in weeks for session in week.sessions if session.day <= today}
    distance = sum(entry["distance"] or 0 for entry in entries.values())
    total_seconds = sum(entry["duration"] * 60 + entry.get("extra_seconds", 0) for entry in entries.values())
    first, second, third, fourth = st.columns(4)
    first.metric("Séances réalisées / attendues", f"{len(due.intersection(entries))} / {len(due)}" if due else "—")
    second.metric("Sorties enregistrées", len(entries))
    third.metric("Distance renseignée", f"{distance:.1f} km" if any(e["distance"] for e in entries.values()) else "—")
    fourth.metric("Temps couru ou marché", format_seconds(total_seconds) if entries else "—")
    remaining = (race_date - today).days
    if remaining >= 0:
        st.caption(f"{remaining} jour(s) avant la course")
    if not entries:
        with st.container(border=True):
            st.subheader("Ta progression commence avec une sortie")
            st.write("Enregistre une activité pour suivre ton volume et comparer tes sorties au programme.")
            st.button("Enregistrer une sortie", icon=":material/add:", type="primary",
                      on_click=state.update, kwargs={"training_view": "activity", "activity_log_date": today})
        return
    longest = max((entry["distance"] for entry in entries.values() if entry["distance"]), default=None)
    if longest is not None:
        st.caption(f"Plus longue sortie renseignée · {longest:g} km")
    st.subheader("Volume par semaine du programme")
    rows = []
    for index, week in enumerate(weeks):
        if week.start > today:
            break
        end = week.start + timedelta(days=7)
        actual = [entry for day, entry in entries.items() if week.start <= day < end]
        row = {"Semaine": week.start, "Sorties": len(actual),
               "Minutes réalisées": round(sum(entry["duration"] * 60 + entry.get("extra_seconds", 0) for entry in actual) / 60, 2)}
        row["Km réalisés"] = round(sum(e["distance"] for e in actual if e["distance"] is not None), 2) if any(
            e["distance"] is not None for e in actual) else None
        if distance_rows is not None:
            row["Km prévus"] = sum(distance_rows[index]) / 10
        else:
            row["Minutes prévues"] = round(week.planned_seconds / 60, 1)
        rows.append(row)
    if rows:
        table = pd.DataFrame(rows)
        columns = ["Km prévus", "Km réalisés"] if distance_rows is not None else ["Minutes prévues", "Minutes réalisées"]
        st.line_chart(table.set_index("Semaine")[columns].astype(float))
        st.dataframe(table, hide_index=True, use_container_width=True)
    st.subheader("Historique des sorties")
    for day, entry in sorted(entries.items(), reverse=True):
        km = f' · {entry["distance"]:g} km' if entry["distance"] else ""
        with st.container(border=True):
            summary, action = st.columns([3, 2], vertical_alignment="center")
            duration_text = format_seconds(entry["duration"] * 60 + entry.get("extra_seconds", 0))
            summary.write(f'**{day:%d/%m/%Y}** · {duration_text}{km} · {entry["effort"]}')
            if entry["note"]:
                summary.text(entry["note"])
            action.button("Modifier", key=f"edit_activity_{day}", icon=":material/edit:",
                          on_click=state.update, kwargs={"training_view": "activity", "activity_log_date": day})
    st.caption("Journal sauvegardé dans ton espace." if state.get("resume_code") else
               "Le journal et ces indicateurs sont conservés pendant la session.")
