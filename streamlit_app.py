import json
import os
from datetime import date, timedelta
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import streamlit as st

DAYS = {
    "lun": "Lundi",
    "mar": "Mardi",
    "mer": "Mercredi",
    "jeu": "Jeudi",
    "ven": "Vendredi",
    "sam": "Samedi",
    "dim": "Dimanche",
}
DISTANCES = {"5k": "5 km", "10k": "10 km", "half": "Semi-marathon", "marathon": "Marathon"}

st.title("RunAI")
st.header("Mon profil et mon objectif")

with st.form("onboarding"):
    level = st.radio(
        "Niveau",
        ["beginner", "experienced"],
        format_func={"beginner": "Je commence", "experienced": "Je cours déjà"}.get,
    )
    habits = st.text_area("Habitudes de course (facultatif)", max_chars=1000)
    days = st.multiselect("Jours disponibles", list(DAYS), format_func=DAYS.get)
    session_minutes = st.number_input("Temps disponible par séance (min)", 1, 1440, 30)
    performance = st.text_input(
        "Performance passée (facultatif)", placeholder="Je ne sais pas", max_chars=300
    )

    distance = st.selectbox("Distance", list(DISTANCES), format_func=DISTANCES.get)
    race_date = st.date_input(
        "Date de la course", date.today() + timedelta(weeks=12), min_value=date.today()
    )
    finish_only = st.checkbox("Mon objectif est de finir", value=True)
    target_minutes = st.number_input("Temps cible (min), si souhaité", 1, 1440, 120)
    location = st.text_input("Lieu (facultatif)", max_chars=300)
    course_notes = st.text_area("Informations sur le parcours (facultatif)", max_chars=1000)

    submitted = st.form_submit_button("Enregistrer")

if submitted:
    if not days:
        st.error("Choisis au moins un jour disponible.")
        st.stop()

    onboarding = {
        "profile": {
            "level": level,
            "habits": habits.strip() or None,
            "available_days": days,
            "session_minutes": session_minutes,
            "past_performance": performance.strip() or None,
        },
        "goal": {
            "distance": distance,
            "race_date": race_date.isoformat(),
            "target_minutes": None if finish_only else target_minutes,
            "location": location.strip() or None,
            "course_notes": course_notes.strip() or None,
        },
    }
    api_url = os.getenv("RUNAI_API_URL", "http://127.0.0.1:8000").rstrip("/")
    request = Request(
        f"{api_url}/runners",
        data=json.dumps(onboarding).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=10) as response:
            runner = json.load(response)
    except HTTPError as error:
        if error.code == 422:
            st.error("Vérifie les informations du profil et de la course.")
        else:
            st.error("L’enregistrement est indisponible. Réessaie dans un instant.")
    except (URLError, TimeoutError):
        st.error("Impossible de joindre l’API RunAI.")
    else:
        st.success(f"Profil et objectif enregistrés. Identifiant {runner['id']}.")
