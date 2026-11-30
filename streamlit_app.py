import json
import os
from html import escape
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import streamlit as st
from runai.targets import target_record_error

from runai.preparation import (
    TARGET_NOTICE, GoalAssessment, assess_goal, local_today,
)

DISTANCES = {"5k": "5 km", "10k": "10 km", "half": "Semi-marathon", "marathon": "Marathon"}
RECORD_DISTANCES = {
    "5k": "5 km", "10k": "10 km", "15k": "15 km", "half": "Semi-marathon", "marathon": "Marathon"
}
LEVELS = {"beginner": "Oui, je commence", "experienced": "Non, je cours déjà"}
GOALS = {
    "finish": "Terminer la course",
    "target_time": "Viser un chrono",
    "improve": "Améliorer mon temps",
}
TITLES = {
    "level": "Est-ce ta première expérience en course à pied ?",
    "records": "Quels sont tes records personnels ?",
    "distance": "Quelle distance veux-tu courir ?",
    "date": "Quand a lieu ta course ?",
    "intent": "Quel est ton objectif ?",
    "target": "Quel chrono veux-tu viser ?",
    "target_check": "Ton chrono reste un souhait à confirmer",
    "review": "Ton prochain départ se précise",
}


def show_progress(step):
    groups = [
        ("Profil", ("level", "records")),
        ("Distance", ("distance",)),
        ("Date", ("date",)),
        ("Objectif", ("intent", "target", "target_check")),
        ("Validation", ("review",)),
    ]
    current = next(index for index, (_, steps) in enumerate(groups) if step in steps)
    items = []
    for index, (label, _) in enumerate(groups):
        status = "active" if index == current else ("done" if index < current else "pending")
        marker = "✓" if index < current else str(index + 1)
        aria = ' aria-current="step"' if index == current else ""
        items.append(
            f'<li class="{status}"{aria}><span class="step-marker">{marker}</span>'
            f'<span class="step-label">{label}</span></li>'
        )
    st.markdown(
        '<nav class="runai-progress" aria-label="Progression du formulaire">'
        f'<div class="progress-title"><strong>Étape {current + 1} <span>/ 5</span></strong>'
        f'<span>{groups[current][0]}</span></div>'
        '<ol>' + "".join(items) + '</ol></nav>',
        unsafe_allow_html=True,
    )


def duration_input(key, duration):
    """Keep empty durations optional while accepting any combination of units."""
    values = (None, None, None)
    if duration is not None:
        hours, remainder = divmod(duration, 3600)
        minutes, seconds = divmod(remainder, 60)
        values = (hours, minutes, seconds)
    with st.container(key=f"timer_{key}"):
        columns = st.columns(3, gap="small")
        units = ("Heures", "Minutes", "Secondes")
        maxima = (24 if key == "target" else 99, 59, 59)
        parts = [
            column.number_input(
                label, min_value=0, max_value=maximum, value=value,
                step=1, key=f"{key}_{label}", placeholder="00",
            )
            for column, label, maximum, value in zip(columns, units, maxima, values)
        ]
    if all(part is None for part in parts):
        return None
    hours, minutes, seconds = (part or 0 for part in parts)
    return hours * 3600 + minutes * 60 + seconds


def format_duration(duration):
    hours, remainder = divmod(duration, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours} h {minutes:02d} min {seconds:02d} s"


def show_preparation_warning(assessment: GoalAssessment, distance):
    if not assessment.preparation_warning:
        return
    weeks, days = divmod(assessment.available_days, 7)
    with st.container(key="preparation_notice"):
        st.warning(
            f"**Un délai de préparation court**\n\n"
            f"Il reste **{weeks} semaine(s) et {days} jour(s)** avant ton "
            f"{DISTANCES[distance].lower()}. Le repère RunAI pour débuter "
            f"sur cette distance est de **{assessment.minimum_weeks} semaines**.\n\n"
            "Tu peux conserver cette date et continuer.", icon="⚠️",
        )


def show_beginner_assessment(assessment: GoalAssessment):
    if assessment.date_error:
        st.error(assessment.date_error)
        return
    if not assessment.preparation_warning:
        weeks, days = divmod(assessment.available_days, 7)
        st.info(
            f"Tu disposes de {weeks} semaine(s) et {days} jour(s). "
            f"Le repère de planification RunAI pour cette distance est de "
            f"{assessment.minimum_weeks} semaines."
        )
    if assessment.target_status == "needs_reference":
        pace_minutes, pace_seconds = divmod(round(assessment.target_pace_seconds_per_km), 60)
        st.text(f"Allure demandée · {pace_minutes} min {pace_seconds:02d} s / km")
        st.warning(TARGET_NOTICE)
        st.caption(
            "Le réalisme de ton chrono dépend de ton niveau et de ta progression. Tes premières séances permettront "
            "de le réévaluer."
        )


def register(answers):
    onboarding = {
        "profile": {
            "level": answers["level"],
            "personal_records_seconds": (
                {key: value for key, value in answers["records"].items() if value is not None}
                if answers["level"] == "experienced" else {}
            ),
        },
        "goal": {
            "distance": answers["distance"],
            "race_date": answers["date"].isoformat(),
            "intent": answers["intent"],
            "target_seconds": None if answers["intent"] == "finish" else answers["target_seconds"],
        },
    }
    api_url = os.getenv("RUNAI_API_URL", "http://127.0.0.1:8000").rstrip("/")
    request = Request(
        f"{api_url}/runners",
        data=json.dumps(onboarding).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=10) as response:
        return json.load(response)


st.set_page_config(page_title="RunAI | Ton prochain départ", layout="centered")
st.markdown(
    """
    <style>
    .stApp {
        background: radial-gradient(ellipse at 50% 5%, #ffe7d7 0, transparent 55%), #f7f5f1;
    }
    .stMainBlockContainer {
        max-width: 44rem; padding-top: 4.5rem; padding-bottom: 4rem;
    }
    .welcome { position: relative; overflow: hidden; isolation: isolate; padding: 2.7rem 2rem;
        border-radius: 1.5rem; color: #fff; background: #1b2420; animation: welcome-in 650ms ease both; }
    .welcome::after { content: ""; position: absolute; z-index: -1; width: 24rem; height: 38rem;
        border: 2px solid #ed8757; border-radius: 50%; right: -18rem; top: -5rem;
        box-shadow: 0 0 0 18px #ed875733, 0 0 0 36px #ed875722, 0 0 0 54px #ed875711; transform: rotate(30deg); }
    .eyebrow { text-transform: uppercase; font-size: .75rem; letter-spacing: .16em; font-weight: 700; color: #9b3513; }
    .welcome .eyebrow { color: #ffad88; }
    .welcome h1 { color: white; font-size: clamp(2.3rem, 6vw, 3.5rem); line-height: 1.03;
        letter-spacing: -.045em; padding: 1.2rem 0; max-width: 28rem; }
    .welcome p { color: #e1e8e2; max-width: 29rem; line-height: 1.7; margin: 0; }
    .welcome-tags { display: flex; flex-wrap: wrap; gap: .5rem; margin-top: 1.5rem; }
    .welcome-tags span { border: 1px solid #657166; border-radius: 2rem; padding: .35rem .7rem; font-size: .75rem; }
    .intro-copy { margin: 1rem 0; color: #4e594f; line-height: 1.7; }
    .intro-steps { display: grid; grid-template-columns: repeat(3, 1fr); gap: .8rem; margin: 1rem 0; }
    .intro-step { border: 1px solid #e8ded4; border-radius: 1rem; padding: 1rem; background: #fffaf6; }
    .intro-step strong { display: block; margin: .5rem 0; color: #263e30; }
    .intro-step p { font-size: .85rem; color: #665e55; margin: 0; }
    .intro-step small { color: #b63c13; font-weight: 700; }
    .st-key-start_profile button { min-height: 3.4rem; border-radius: .8rem; font-weight: 700; font-size: 1.1rem; }
    .review-hero { border-radius: 1rem; background: #1b2420; padding: 1.5rem; color: #fff; }
    .review-hero .eyebrow { color: #ffad88; }
    .review-hero strong { display: block; font-size: 1.8rem; line-height: 1.2; margin: .7rem 0; }
    .review-hero p { color: #e1e8e2; margin: .3rem 0 0; }
    .review-card { padding: 1.2rem; border: 1px solid #e8ded4; border-radius: .9rem; background: #fffaf6; margin-top: .6rem; }
    [data-testid="stForm"] .review-card h4 { text-align: left; font-size: 1.05rem; color: #263e30; padding: 0 0 .8rem; }
    .review-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; margin: 0; }
    .review-grid dt { font-size: .8rem; color: #746457; }
    .review-grid dd { margin: .2rem 0 0; color: #263e30; font-weight: 600; overflow-wrap: anywhere; }
    [data-testid="stColumn"] .review-grid { grid-template-columns: 1fr; }
    .review-note { white-space: pre-wrap; overflow-wrap: anywhere; font-size: .9rem; color: #4e594f; margin: .8rem 0 0; }
    @keyframes welcome-in { from { opacity: 0; transform: translateY(18px); } to { opacity: 1; transform: translateY(0); } }
    @media (max-width: 480px) {
        .welcome { padding: 2rem 1.3rem; }
        .intro-steps { grid-template-columns: 1fr; }
        .review-grid { grid-template-columns: 1fr; }
    }
    @media (prefers-reduced-motion: reduce) { .welcome { animation: none; } }
    .runai-progress {
        background: #fffaf6; border: 1px solid #e9ded2; border-radius: 1rem;
        padding: 1.1rem 1.2rem; margin: .6rem 0 1rem;
    }
    .progress-title { display: flex; justify-content: space-between; align-items: center; }
    .progress-title strong { font-size: 1.25rem; color: #9b3513; }
    .progress-title strong span { color: #746a62; font-size: .95rem; font-weight: 500; }
    .progress-title > span { font-weight: 600; color: #3c463e; }
    .runai-progress ol {
        display: grid; grid-template-columns: repeat(5, 1fr);
        padding: 0; margin: 1rem 0 0; list-style: none;
    }
    .runai-progress li { text-align: center; position: relative; margin: 0; }
    .runai-progress li::before {
        content: ""; position: absolute; top: 16px; left: -50%; width: 100%;
        height: 2px; background: #e1d9cf;
    }
    .runai-progress li:first-child::before { display: none; }
    .runai-progress .done::before, .runai-progress .active::before { background: #b63c13; }
    .step-marker {
        position: relative; z-index: 1; display: grid; place-items: center;
        width: 34px; height: 34px; margin: 0 auto .45rem; border-radius: 50%;
        background: #eee8df; color: #665e55; font-weight: 700;
    }
    .done .step-marker { background: #e9efe8; color: #28523a; }
    .active .step-marker {
        background: #b63c13; color: white;
        box-shadow: 0 0 0 4px #f8dfcd; transition: box-shadow 300ms ease;
    }
    .step-label { font-size: .8rem; color: #665e55; }
    .active .step-label { color: #9b3513; font-weight: 700; }
    .race-summary {
        border: 1px solid #eadbcf; border-radius: .85rem;
        padding: 1.3rem; background: linear-gradient(135deg, #fff7ef, #fffdf9);
    }
    [data-testid="stForm"] .race-summary h4 {
        text-align: left; font-size: 1.35rem; line-height: 1.3; padding: 0 0 1rem;
    }
    .race-facts { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; margin: 0; }
    .race-facts dt { font-size: .8rem; color: #746457; margin-bottom: .2rem; }
    .race-facts dd { font-weight: 600; color: #263e30; margin: 0; }
    .race-facts .race-date { grid-column: 1 / -1; border-top: 1px solid #eadbcf; padding-top: .8rem; }
    .runai-banner {
        position: relative; overflow: hidden; isolation: isolate;
        padding: clamp(1.2rem, 4vw, 2rem) clamp(1.2rem, 5vw, 2.4rem); text-align: center;
        border-radius: 1.35rem; background: #1b2420; color: #fff;
    }
    .runai-banner::after {
        content: ""; position: absolute; z-index: -1;
        width: 21rem; height: 21rem; right: -9rem; top: -12rem;
        border: 2px solid #ff986b; border-radius: 50%;
        box-shadow: 0 0 0 14px #f3713850, 0 0 0 28px #f3713833, 0 0 0 42px #f3713822;
        transform: rotate(-22deg) scaleY(.75);
    }
    .runai-banner strong { color: #ffad88; font-size: 1rem; }
    .runai-banner h1 {
        color: #fff; margin: .3rem 0 0; padding: 0;
        font-size: clamp(1.65rem, 5vw, 2.5rem); line-height: 1.1; letter-spacing: -.04em;
    }
    [data-testid="stForm"], .st-key-date_card {
        background: #ffffffed; padding: clamp(1.25rem, 4vw, 2.5rem);
        border: 1px solid #e8ded4; border-bottom: 4px solid #e4d8ca;
        border-radius: 1.15rem;
        box-shadow: 0 8px 0 -3px #f2e4d6, 0 20px 40px -22px #5c312c66;
        transform-origin: center center;
    }
    [data-testid="stForm"] h3, .st-key-date_card h3 {
        text-align: center; font-size: clamp(1.35rem, 4vw, 1.75rem);
        line-height: 1.3; letter-spacing: -.035em; padding: .25rem 0 1.2rem;
    }
    [data-testid="stForm"] h4 { text-align: center; font-size: 1rem; padding: .3rem 0; }
    [data-testid="stForm"] [data-testid="stCaptionContainer"],
    [data-testid="stForm"] [data-testid="stText"],
    [data-testid="stProgress"] p { text-align: center; }
    [data-testid="stProgress"] [role="progressbar"] > div {
        transition: width 600ms cubic-bezier(.2,.75,.22,1);
    }
    [data-testid="stRadio"] [role="radiogroup"] { gap: .65rem; }
    [data-testid="stRadio"] label[data-baseweb="radio"] {
        padding: .9rem 1rem; width: 100%; margin: 0;
        border: 1px solid #e5ded5; border-radius: .75rem;
        background: #fff; justify-content: center;
        transition: background 180ms ease, transform 180ms ease, border-color 180ms ease;
    }
    [data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) {
        background: #fff0e6; border-color: #b63c13;
        box-shadow: 0 3px 10px #b63c1310;
    }
    [data-testid="stRadio"] label[data-baseweb="radio"]:hover { transform: translateY(-2px); }
    [data-testid="stWidgetLabel"] { justify-content: center; }
    [data-testid="stNumberInput"] input {
        text-align: center; font-size: 1.25rem; font-variant-numeric: tabular-nums;
    }
    [data-testid="stDateInput"] input { text-align: center; }
    [class*="st-key-timer_"] [data-testid="stHorizontalBlock"] {
        flex-wrap: nowrap; gap: .5rem;
    }
    [class*="st-key-timer_"] [data-testid="stColumn"] {
        min-width: 0; flex: 1 1 0;
    }
    .st-key-navigation { margin-top: 1.2rem; }
    .st-key-navigation [data-testid="stHorizontalBlock"] { flex-wrap: nowrap; }
    .st-key-navigation [data-testid="stColumn"] { min-width: 0; flex: 1 1 0; }
    .st-key-preparation_notice [data-testid="stAlert"] {
        margin-top: .8rem; border: 1px solid #efd5a9; border-left: 4px solid #b87c19;
        border-radius: .8rem; background: #fff7e9;
    }
    .st-key-date_card > [data-testid="stElementContainer"],
    .st-key-date_card [data-testid="stDateInput"] { width: 100% !important; max-width: 100%; }
    .st-key-preparation_notice [data-testid="stAlert"] p { color: #654a23; line-height: 1.6; }
    .st-key-date_card button { min-height: 2.75rem; border-radius: .6rem; }
    @media (max-width: 480px) {
        [data-testid="stNumberInput"] button { display: none; }
        [data-testid="stForm"], .st-key-date_card { padding: 1.1rem; }
        [data-testid="stNumberInput"] input { font-size: 1.15rem; }
    }
    [data-testid="stFormSubmitButton"] button {
        min-height: 2.75rem; border-radius: .6rem; font-weight: 700;
        transition: transform 150ms ease, box-shadow 150ms ease;
    }
    [data-testid="stFormSubmitButton"] button:hover {
        transform: translateY(-2px); box-shadow: 0 5px 12px #5c312c26;
    }
    @media (prefers-reduced-motion: reduce) {
        [data-testid="stForm"], [data-testid="stForm"] > div, .st-key-date_card { animation: none !important; }
        [data-testid="stFormSubmitButton"] button,
        [data-testid="stRadio"] label[data-baseweb="radio"],
        [data-testid="stProgress"] [role="progressbar"] > div { transition: none; }
        [data-testid="stFormSubmitButton"] button:hover { transform: none; }
        [data-testid="stRadio"] label[data-baseweb="radio"]:hover { transform: none; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

state = st.session_state
if state.get("show_home", "answers" not in state):
    st.markdown(
        '<section class="welcome"><div class="eyebrow">RunAI · Chaque départ a une histoire</div>'
        '<h1>Ta prochaine course commence ici.</h1>'
        '<p>Ton premier 5 km ou un nouveau record : donne une direction à tes envies. '
        'RunAI t’aide à poser les bases d’une préparation qui part de toi.</p>'
        '<div class="welcome-tags"><span>Du premier pas au marathon</span>'
        '<span>Débutants & coureurs réguliers</span></div></section>'
        '<p class="intro-copy">Le concept : un compagnon de course qui réunit ton profil, '
        'tes objectifs et, à terme, un programme personnalisé et le suivi de ta progression. '
        'Commence aujourd’hui par définir ton prochain défi.</p>'
        '<div class="intro-steps">'
        '<article class="intro-step"><small>01 / TOI</small><strong>Ton point de départ</strong><p>Ton expérience et tes records, si tu en as.</p></article>'
        '<article class="intro-step"><small>02 / TA COURSE</small><strong>Un défi qui te motive</strong><p>Une distance et la date à laquelle tu souhaites courir.</p></article>'
        '<article class="intro-step"><small>03 / TON CAP</small><strong>Un objectif clair</strong><p>Finir, viser un chrono ou améliorer ton temps.</p></article></div>',
        unsafe_allow_html=True,
    )
    if st.button("Reprendre mon profil" if "answers" in state else "Commencer mon profil", type="primary", use_container_width=True, key="start_profile"):
        state.show_home = False
        st.rerun()
    st.caption("Quelques étapes, à ton rythme. Tu peux revenir sur tes réponses avant de valider.")
    st.stop()

if st.button("← Accueil", key="back_home"):
    state.show_home = True
    st.rerun()
st.markdown('<section class="runai-banner"><strong>RunAI</strong><h1>Prépare ta prochaine course</h1></section>', unsafe_allow_html=True)
if "answers" not in state:
    state.answers = {
        "level": "beginner",
        "records": {},
        "distance": "5k",
        "date": None,
        "intent": "finish",
        "target_seconds": None,
    }
    state.step = "level"

# Keep the chosen date, but detach old drafts from the retired race catalogue.
for legacy_key in ("race_mode", "country", "city", "event_id", "event_day", "event_name", "event_source", "location", "notes"):
    state.answers.pop(legacy_key, None)
if state.step in ("race_location", "race_city", "race", "race_details", "details"):
    state.step = "date"

# Convert drafts opened before separate time fields were introduced.
if "target_seconds" not in state.answers:
    legacy_minutes = state.answers.pop("target", None)
    state.answers["target_seconds"] = None if legacy_minutes is None else legacy_minutes * 60
for record_key, record_value in state.answers["records"].items():
    if isinstance(record_value, str):
        parts = [int(part) for part in record_value.split(":")] if record_value.strip() else []
        state.answers["records"][record_key] = sum(
            part * 60 ** index for index, part in enumerate(reversed(parts))
        ) or None

if "runner_id" in state:
    st.success(f"Profil et objectif enregistrés. Identifiant {state.runner_id}.")
    if state.get("saved_target_status") == "needs_reference":
        st.warning(TARGET_NOTICE)
    if st.button("Créer un autre profil"):
        del state.answers, state.runner_id
        state.pop("saved_target_status", None)
        st.rerun()
    st.stop()

answers = state.answers
step = state.step
steps = ["level"]
if answers["level"] == "experienced":
    steps.append("records")
steps.extend(["distance", "date"])
steps.append("intent")
if answers["intent"] != "finish":
    steps.append("target")
    if answers["level"] == "beginner":
        steps.append("target_check")
steps.append("review")
step_index = steps.index(step)
show_progress(step)

# A new animation name on navigation restarts the transition even when Streamlit reuses the card.
transition = state.get("transition", 0)
offset = -32 if state.get("direction") == "back" else 32
st.markdown(
    f"""
    <style>
    @keyframes runai-step-{transition} {{
        from {{ opacity: 0; transform: perspective(1000px) translateX({offset}px) rotateY({-offset / 4}deg) scale(.97); }}
        to {{ opacity: 1; transform: perspective(1000px) translateX(0) rotateY(0) scale(1); }}
    }}
    @keyframes runai-content-{transition} {{
        from {{ opacity: 0; transform: translateY(10px); }}
        to {{ opacity: 1; transform: translateY(0); }}
    }}
    [data-testid="stForm"], .st-key-date_card {{
        animation: runai-step-{transition} 620ms cubic-bezier(.16,1,.3,1) both;
    }}
    [data-testid="stForm"] > div {{
        animation: runai-content-{transition} 440ms 120ms ease-out both;
    }}
    </style>
    """,
    unsafe_allow_html=True,
)

updates = {}
choose_finish = False
edit_step = None

# The date is reactive: feedback appears immediately, before pressing Continue.
if step == "date":
    with st.container(key="date_card"):
        st.subheader(TITLES[step])
        st.caption("Choisis la date à laquelle tu souhaites courir.")
        selected_date = answers["date"]
        if selected_date is not None and selected_date < local_today():
            selected_date = None
        if "race_date_input" not in state:
            state.race_date_input = selected_date
        selected_date = st.date_input(
            "Date de la course", value=None, min_value=local_today(),
            format="DD/MM/YYYY", key="race_date_input",
        )
        answers["date"] = selected_date
        if selected_date is not None:
            assessment = assess_goal(answers["level"], answers["distance"], selected_date)
            if assessment.preparation_warning:
                show_preparation_warning(assessment, answers["distance"])
            else:
                weeks, days = divmod(assessment.available_days, 7)
                st.caption(f"Ta course est dans {weeks} semaine(s) et {days} jour(s).")
        with st.container(key="navigation"):
            back_column, next_column = st.columns(2)
            back = back_column.button("Retour", use_container_width=True)
            forward = next_column.button("Continuer", type="primary", use_container_width=True,
                                         disabled=selected_date is None)
        if back or forward:
            state.step = "distance" if back else "intent"
            state.direction = "back" if back else "forward"
            state.transition = transition + 1
            st.rerun()
    st.stop()

with st.form(f"step_{step}", enter_to_submit=False):
    st.subheader(TITLES[step])
    if step == "level":
        updates["level"] = st.radio(
            "Expérience", list(LEVELS), index=list(LEVELS).index(answers["level"]),
            format_func=LEVELS.get, label_visibility="collapsed",
        )
    elif step == "records":
        st.caption("Renseigne les temps que tu connais. Laisse les autres lignes vides.")
        updates["records"] = {}
        for key, label in RECORD_DISTANCES.items():
            st.markdown(f"#### {label}")
            updates["records"][key] = duration_input(f"record_{key}", answers["records"].get(key))
    elif step == "distance":
        updates["distance"] = st.radio(
            "Distance", list(DISTANCES), index=list(DISTANCES).index(answers["distance"]),
            format_func=DISTANCES.get, label_visibility="collapsed",
        )
    elif step == "intent":
        options = list(GOALS) if answers["level"] == "experienced" else ["finish", "target_time"]
        updates["intent"] = st.radio(
            "Objectif", options, index=options.index(answers["intent"]),
            format_func=GOALS.get, label_visibility="collapsed",
        )
    elif step == "target":
        if answers["level"] == "experienced":
            record = answers["records"].get(answers["distance"])
            if record is not None:
                st.info(f"Ton record sur {DISTANCES[answers['distance']]} : **{format_duration(record)}**. Vise un temps strictement inférieur.")
            else:
                st.caption("Aucun record renseigné sur cette distance : la comparaison du chrono n’est pas disponible.")
        if answers["level"] == "beginner":
            st.caption("Ton chrono sera conservé comme souhait, à confirmer après tes premières séances.")
        if answers["intent"] == "improve":
            st.caption("Facultatif. Tu peux laisser les trois champs vides.")
        updates["target_seconds"] = duration_input("target", answers["target_seconds"])
    elif step == "target_check":
        st.text(f"Chrono souhaité · {format_duration(answers['target_seconds'])}")
        show_beginner_assessment(assess_goal(
            answers["level"], answers["distance"], answers["date"], answers["target_seconds"]
        ))
        choose_finish = st.form_submit_button(
            "Choisir plutôt « Terminer la course »", use_container_width=True
        )
    else:
        def review_card(title, fields, note=""):
            facts = "".join(f'<div><dt>{escape(label)}</dt><dd>{escape(value)}</dd></div>' for label, value in fields)
            st.markdown(
                f'<section class="review-card"><h4>{escape(title)}</h4><dl class="review-grid">{facts}</dl>'
                + (f'<p class="review-note">{escape(note)}</p>' if note else "") + '</section>',
                unsafe_allow_html=True,
            )

        st.markdown(
            '<section class="review-hero"><div class="eyebrow">Ton prochain objectif</div>'
            f'<strong>{escape(DISTANCES[answers["distance"]])}</strong>'
            f'<p>Ton défi personnel · {answers["date"]:%d/%m/%Y}</p></section>', unsafe_allow_html=True,
        )
        st.caption("Tout est réuni ici. Vérifie tes choix, puis enregistre ton objectif.")
        edit_columns = st.columns(3)
        for column, label, destination in zip(edit_columns,
                ("Modifier ma course", "Modifier mon profil", "Modifier mon objectif"),
                ("distance", "level", "intent")):
            if column.form_submit_button(label, use_container_width=True):
                edit_step = destination
        target = None if answers["intent"] == "finish" else answers["target_seconds"]
        record = answers["records"].get(answers["distance"]) if answers["level"] == "experienced" else None
        profile_fields = [("Expérience", "Je débute" if answers["level"] == "beginner" else "Je cours déjà")]
        goal_fields = [("Objectif", GOALS[answers["intent"]])]
        if target is not None:
            goal_fields.append(("Chrono visé", format_duration(target)))
        if record is not None:
            profile_fields.append((f"Record sur {DISTANCES[answers['distance']]}", format_duration(record)))
        profile_column, goal_column = st.columns(2)
        with profile_column:
            review_card("Ton point de départ", profile_fields)
        with goal_column:
            review_card("Ton objectif", goal_fields)
        if answers["level"] == "experienced":
            other_records = [(RECORD_DISTANCES[key], format_duration(value))
                             for key, value in answers["records"].items()
                             if value is not None and key != answers["distance"]]
            if other_records:
                with st.expander("Mes autres records"):
                    review_card("Records de référence", other_records)
            if target is not None:
                if record is None:
                    st.info("Aucun PR sur cette distance : comparaison indisponible.")
                elif target < record:
                    review_card("La progression que tu vises", [
                        ("Temps à gagner", format_duration(record - target)),
                        ("Amélioration visée", f"{(record - target) / record * 100:.1f} %"),
                    ], "Un objectif plus rapide que ton record ; sa faisabilité reste à évaluer pendant la préparation.")
                else:
                    st.error(target_record_error(answers["level"], answers["distance"], target, answers["records"]))
        assessment = assess_goal(answers["level"], answers["distance"], answers["date"], target)
        weeks, days = divmod(assessment.available_days, 7)
        review_card("Le point sur ta préparation", [("Temps avant la course", f"{weeks} sem. et {days} j."),
            ("Repère de préparation", f"{assessment.minimum_weeks} semaines" if assessment.minimum_weeks else "Selon ton niveau")],
            "Ces repères aident à préparer ton objectif. Ton niveau et ta progression permettront de l’affiner.")
        if assessment.date_error:
            st.error(assessment.date_error)
        if assessment.target_status == "needs_reference":
            st.info(f"Chrono souhaité · {TARGET_NOTICE}.")
        st.caption("La validation enregistre ton profil et ton objectif. Le programme d’entraînement viendra dans la suite du projet.")

    if step in ("intent", "target", "target_check", "review") and answers["date"]:
        show_preparation_warning(
            assess_goal(answers["level"], answers["distance"], answers["date"]), answers["distance"],
        )

    with st.container(key="navigation"):
        back_column, next_column = st.columns(2)
        previous = back_column.form_submit_button("Retour", disabled=step_index == 0, use_container_width=True)
        advance = next_column.form_submit_button(
            "Enregistrer mon objectif" if step == "review" else (
                "Conserver ce souhait" if step == "target_check" else "Continuer"
            ),
            type="primary", use_container_width=True,
        )

if edit_step:
    state.step = edit_step
    state.direction = "back"
    state.transition = transition + 1
    st.rerun()

if choose_finish:
    answers["intent"] = "finish"
    answers["target_seconds"] = None
    state.step = "review"
    state.direction = "forward"
    state.transition = transition + 1
    st.rerun()

if previous:
    answers.update(updates)
    state.step = steps[step_index - 1]
    state.direction = "back"
    state.transition = transition + 1
    st.rerun()

if advance:
    if step == "records":
        if any(value == 0 for value in updates["records"].values()):
            st.error("Un record doit dépasser zéro seconde. Efface les trois champs pour laisser une ligne vide.")
            st.stop()
    if step == "date" and updates.get("date") is None:
        st.error("Choisis la date de ta course.")
        st.stop()
    if step == "target":
        duration = updates["target_seconds"]
        if answers["intent"] == "target_time" and duration is None:
            st.error("Indique le temps que tu veux viser.")
            st.stop()
        if duration is not None and not 0 < duration <= 86400:
            st.error("Choisis un temps supérieur à zéro et inférieur ou égal à 24 heures.")
            st.stop()

    if step in ("date", "target", "target_check", "review"):
        candidate = answers | updates
        target_error = target_record_error(
            candidate["level"], candidate["distance"],
            None if candidate["intent"] == "finish" else candidate["target_seconds"],
            candidate["records"],
        )
        if target_error:
            st.error(target_error)
            st.stop()
        assessment = assess_goal(
            candidate["level"], candidate["distance"], candidate["date"],
            None if candidate["intent"] == "finish" else candidate["target_seconds"],
        )
        if assessment.date_error:
            st.error(assessment.date_error)
            st.stop()

    answers.update(updates)
    if step == "level":
        if answers["level"] == "beginner" and answers["intent"] == "improve":
            answers["intent"] = "finish"
        state.step = "records" if answers["level"] == "experienced" else "distance"
    elif step == "intent":
        state.step = "review" if answers["intent"] == "finish" else "target"
    elif step == "review":
        try:
            saved = register(answers)
            state.runner_id = saved["id"]
            state.saved_target_status = saved["assessment"]["target_status"]
        except HTTPError as error:
            if error.code == 422:
                detail = json.load(error).get("detail", "Vérifie les informations saisies.")
                if isinstance(detail, list):
                    detail = " ".join(item["msg"].removeprefix("Value error, ") for item in detail)
                st.error(detail)
            else:
                st.error("L’enregistrement est indisponible. Réessaie dans un instant.")
            st.stop()
        except (URLError, TimeoutError):
            st.error("Impossible de joindre l’API RunAI.")
            st.stop()
    else:
        state.step = steps[step_index + 1]
    state.direction = "forward"
    state.transition = transition + 1
    st.rerun()
