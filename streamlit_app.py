import json
import os
from datetime import timedelta
from html import escape
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import streamlit as st
from runai.targets import target_record_error
from runai.program import MIN_DISTANCE_KM, NHS_PLAN, format_seconds, propose_program, weekly_distances, fit_quality_to_distance
from runai.program_ai import over_budget_example, plan_with_fallback
from runai.baseline import baseline_error
from runai.week_review import apply_reviews
from runai.training_dashboard import show_training_dashboard
from runai.ui import apply_runai_theme, page_heading, workspace_shell
from runai.assistant_channels import sourced_question
from runai.weekly_revision_ui import show_weekly_revision
from runai.workspace_client import load_local_workspace, persist_plan, remember_local_profile
from runai.activity_log import show_activity_log, show_activity_progress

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
    "baseline": "D’où pars-tu pour ce programme ?",
    "distance": "Quelle distance veux-tu courir ?",
    "date": "Quand a lieu ta course ?",
    "intent": "Quel est ton objectif ?",
    "target": "Quel chrono veux-tu viser ?",
    "target_check": "Ton chrono reste un souhait à confirmer",
    "review": "Ton prochain départ se précise",
}


def show_progress(step, step_index, total):
    groups = [
        ("Profil", ("level", "records", "baseline")),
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
        f'<div class="progress-title"><strong>Étape {step_index + 1} <span>/ {total}</span></strong>'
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
            "weekly_km": answers.get("weekly_km"),
            "recent_long_km": answers.get("recent_long_km"),
            "desired_sessions": answers.get("desired_sessions"),
            "current_sessions": answers.get("current_sessions"),
            "recent_easy_minutes": answers.get("recent_easy_minutes"),
            "running_pain": answers.get("running_pain", False),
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
    .stMainBlockContainer {
        max-width: 48rem; padding-top: 3.5rem; padding-bottom: 4rem;
    }
    .eyebrow { text-transform: uppercase; letter-spacing: .12em; font-size: .78rem; font-weight: 700; }
    .review-hero { border-radius: 1rem; background: #1b2420; padding: 1.5rem; color: #fff; }
    .review-hero .eyebrow { color: #ffad88; }
    .review-hero strong { display: block; font-size: 1.8rem; line-height: 1.2; margin: .7rem 0; }
    .review-hero p { color: #e1e8e2; margin: .3rem 0 0; }
    .review-card { padding: 1.2rem; border: 1px solid #e8ded4; border-radius: .9rem; background: var(--runai-paper); margin-top: .6rem; }
    [data-testid="stForm"] .review-card h4 { text-align: left; font-size: 1.05rem; color: #263e30; padding: 0 0 .8rem; }
    .review-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; margin: 0; }
    .review-grid dt { font-size: .8rem; color: #746457; }
    .review-grid dd { margin: .2rem 0 0; color: #263e30; font-weight: 600; overflow-wrap: anywhere; }
    [data-testid="stColumn"] .review-grid { grid-template-columns: 1fr; }
    .review-note { white-space: pre-wrap; overflow-wrap: anywhere; font-size: .9rem; color: #4e594f; margin: .8rem 0 0; }
    @media (max-width: 480px) {
        .review-grid { grid-template-columns: 1fr; }
    }
    .runai-progress {
        background: var(--runai-paper); border: 1px solid var(--runai-line); border-radius: 1rem;
        padding: 1.1rem 1.2rem; margin: .6rem 0 1rem;
    }
    .progress-title { display: flex; justify-content: space-between; align-items: center; }
    .progress-title strong { font-size: 1.25rem; color: #286341; }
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
    .runai-progress .done::before, .runai-progress .active::before { background: #286341; }
    .step-marker {
        position: relative; z-index: 1; display: grid; place-items: center;
        width: 34px; height: 34px; margin: 0 auto .45rem; border-radius: 50%;
        background: #eee8df; color: #665e55; font-weight: 700;
    }
    .done .step-marker { background: #e9efe8; color: #28523a; }
    .active .step-marker {
        background: #286341; color: white;
        box-shadow: 0 0 0 4px #d9edda; transition: box-shadow 300ms ease;
    }
    .step-label { font-size: .8rem; color: #665e55; }
    .active .step-label { color: #286341; font-weight: 700; }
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
    .stApp:has(.runai-form-marker) [data-testid="stForm"], .stApp:has(.runai-form-marker) .st-key-date_card {
        background: #ffffffed; padding: clamp(1.25rem, 4vw, 2.5rem);
        border: 1px solid var(--runai-line);
        border-radius: 1.15rem;
        box-shadow: 0 12px 24px -20px #1e423b55;
        transform-origin: center center;
    }
    .stApp:has(.runai-form-marker) [data-testid="stForm"] h3, .stApp:has(.runai-form-marker) .st-key-date_card h3 {
        text-align: left; font-size: clamp(1.35rem, 4vw, 1.75rem);
        line-height: 1.3; letter-spacing: -.035em; padding: .25rem 0 1.2rem;
    }
    .stApp:has(.runai-form-marker) [data-testid="stForm"] h4 { text-align: left; font-size: 1rem; padding: .3rem 0; }
    .stApp:has(.runai-form-marker) [data-testid="stForm"] [data-testid="stCaptionContainer"],
    .stApp:has(.runai-form-marker) [data-testid="stForm"] [data-testid="stText"],
    .stApp:has(.runai-form-marker) [data-testid="stProgress"] p { text-align: left; }
    .stApp:has(.runai-form-marker) [data-testid="stProgress"] [role="progressbar"] > div {
        transition: width 600ms cubic-bezier(.2,.75,.22,1);
    }
    .stApp:has(.runai-form-marker) [data-testid="stRadio"] [role="radiogroup"] { gap: .65rem; }
    .stApp:has(.runai-form-marker) [data-testid="stRadio"] label[data-baseweb="radio"] {
        padding: .9rem 1rem; width: 100%; margin: 0;
        border: 1px solid var(--runai-line); border-radius: .75rem;
        background: #fff; justify-content: flex-start;
        transition: background 180ms ease, transform 180ms ease, border-color 180ms ease;
    }
    .stApp:has(.runai-form-marker) [data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) {
        background: #fff0e6; border-color: #286341;
        box-shadow: 0 3px 10px #28634110;
    }
    .stApp:has(.runai-form-marker) [data-testid="stRadio"] label[data-baseweb="radio"]:hover { transform: translateY(-2px); }
    .stApp:has(.runai-form-marker) [data-testid="stWidgetLabel"] { justify-content: flex-start; }
    .stApp:has(.runai-form-marker) [data-testid="stNumberInput"] input {
        text-align: left; font-size: 1.25rem; font-variant-numeric: tabular-nums;
    }
    .stApp:has(.runai-form-marker) [data-testid="stDateInput"] input { text-align: left; }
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
    .stApp:has(.runai-form-marker) .st-key-date_card > [data-testid="stElementContainer"],
    .stApp:has(.runai-form-marker) .st-key-date_card [data-testid="stDateInput"] { width: 100% !important; max-width: 100%; }
    .st-key-preparation_notice [data-testid="stAlert"] p { color: #654a23; line-height: 1.6; }
    .stApp:has(.runai-form-marker) .st-key-date_card button { min-height: 2.75rem; border-radius: .6rem; }
    @media (max-width: 480px) {
        .stApp:has(.runai-form-marker) [data-testid="stNumberInput"] button { display: none; }
        .stApp:has(.runai-form-marker) [data-testid="stForm"], .stApp:has(.runai-form-marker) .st-key-date_card { padding: 1.1rem; }
        .stApp:has(.runai-form-marker) [data-testid="stNumberInput"] input { font-size: 1.15rem; }
    }
    .stApp:has(.runai-form-marker) [data-testid="stFormSubmitButton"] button {
        min-height: 2.75rem; border-radius: .6rem; font-weight: 700;
        transition: transform 150ms ease, box-shadow 150ms ease;
    }
    .stApp:has(.runai-form-marker) [data-testid="stFormSubmitButton"] button:hover {
        transform: translateY(-2px); box-shadow: 0 5px 12px #5c312c26;
    }
    @media (prefers-reduced-motion: reduce) {
        .stApp:has(.runai-form-marker) [data-testid="stForm"], .stApp:has(.runai-form-marker) [data-testid="stForm"] > div, .stApp:has(.runai-form-marker) .st-key-date_card { animation: none !important; }
        .stApp:has(.runai-form-marker) [data-testid="stFormSubmitButton"] button,
        .stApp:has(.runai-form-marker) [data-testid="stRadio"] label[data-baseweb="radio"],
        .stApp:has(.runai-form-marker) [data-testid="stProgress"] [role="progressbar"] > div { transition: none; }
        .stApp:has(.runai-form-marker) [data-testid="stFormSubmitButton"] button:hover { transform: none; }
        .stApp:has(.runai-form-marker) [data-testid="stRadio"] label[data-baseweb="radio"]:hover { transform: none; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

apply_runai_theme()
state = st.session_state
if not state.get("local_workspace_checked") and "answers" not in state and "demo_program" not in state:
    state.local_workspace_checked = True
    try:
        restored = load_local_workspace()
    except (OSError, ValueError):
        state.local_workspace_unavailable = True
    else:
        state.pop("local_workspace_unavailable", None)
        if restored:
            state.update(restored)
            state.local_profile_saved = True

if state.get("show_home", "answers" not in state):
    page_heading("Prépare ta prochaine course",
                 description="Crée ton programme, retrouve tes séances et suis tes sorties au même endroit.")
    with st.container(key="home_choices"):
        profile_action, demo_action = st.columns(2, gap="medium")
        with profile_action, st.container(border=True):
            st.subheader("Mon programme")
            st.write("Choisis une course et construis ton plan à partir de ton niveau et de ton objectif.")
            if state.get("local_workspace_unavailable"):
                st.warning("Impossible d’ouvrir ton espace local. Vérifie que l’API et PostgreSQL sont démarrés.")
            action_label = ("Réessayer" if state.get("local_workspace_unavailable") else
                            "Ouvrir mon espace" if "runner_id" in state else
                            "Reprendre mon profil" if "answers" in state else "Commencer mon profil")
            if st.button(action_label, icon=":material/arrow_forward:", type="primary",
                         use_container_width=True, key="start_profile"):
                if state.get("local_workspace_unavailable"):
                    state.pop("local_workspace_checked", None)
                    st.rerun()
                state.show_home = False
                st.rerun()
        with demo_action, st.container(border=True):
            st.subheader("Explorer la démo")
            st.write("Découvre le calendrier et teste le suivi d’un semi-marathon avec un profil déjà rempli.")
            if st.button("Tester le programme démo", icon=":material/play_arrow:", use_container_width=True):
                state.demo_program = {"program_start": local_today()}
                state.show_home = False
                st.rerun()
    st.stop()

if st.button("← Accueil", key="back_home"):
    state.pop("demo_program", None)
    state.show_home = True
    st.rerun()


def show_program_proposal(answers, state, *, demo=False):
    level = answers["level"]
    distance = answers["distance"]
    race_date = answers["date"]
    target = answers.get("target_seconds") if answers["intent"] != "finish" else None
    today = local_today()
    existing_draft = state.get("program_draft")
    start = state.setdefault("program_start", existing_draft[3] if existing_draft else today)
    simulation = demo and state.get("simulate_end_of_week", False)
    if simulation:
        today = start + timedelta(days=7)
    workspace_shell()
    views = (
        ("overview", "Vue d’ensemble", ":material/dashboard:"),
        ("calendar", "Calendrier", ":material/calendar_month:"),
        ("plan", "Programme", ":material/route:"),
        ("activity", "Activité du jour", ":material/directions_run:"),
        ("progress", "Progression", ":material/monitoring:"),
        ("assistant", "Assistant sourcé", ":material/chat:"),
    )
    view = state.get("training_view", "overview")
    with st.sidebar:
        st.header("RunAI")
        st.caption("Espace d’entraînement")
        for value, title, icon in views:
            if st.button(title, icon=icon, key=f"training_nav_{value}",
                         type="primary" if view == value else "secondary", use_container_width=True):
                state["training_view"] = value
                st.rerun()
        if demo:
            st.button("Revenir au jour réel" if simulation else "Simuler la fin de la semaine 1",
                      icon=":material/event:", use_container_width=True, on_click=state.update,
                      kwargs={"simulate_end_of_week": not simulation})
    title = next(title for value, title, _ in views if value == view)
    race_context = f"{DISTANCES[distance]} · {race_date:%d/%m/%Y}" + (" · Démo" if demo else "")
    page_heading(title, race_context)
    if simulation:
        st.caption(f"Date simulée pour la démo · {today:%d/%m/%Y}")
    if view in ("overview", "plan") and target is not None:
        st.caption(f"Chrono visé · {format_duration(target)}")
    if view == "assistant":
        if st.button("Vérifier le corpus et les modèles"):
            from runai.assistant_channels import check_assistant

            try:
                with st.spinner("Vérification de l’index et d’une citation NHS…"):
                    check_assistant()
            except (OSError, RuntimeError, ValueError, TypeError, KeyError) as error:
                st.warning(f"L’assistant n’est pas prêt. {error}")
            else:
                st.success("Assistant prêt. Citation NHS, page 1, vérifiée.")
        with st.form("assistant_question_form"):
            question = st.text_input("Ta question sur la préparation", max_chars=300)
            submitted = st.form_submit_button("Chercher une réponse", type="primary")
        if submitted:
            try:
                with st.spinner("Recherche dans le corpus et rédaction…"):
                    state["assistant_reply"] = sourced_question(question)
            except (OSError, ValueError, TypeError, KeyError):
                state.pop("assistant_reply", None)
                st.warning("La réponse est indisponible. Vérifie le corpus local et Ollama.")
        if reply := state.get("assistant_reply"):
            st.write(reply["answer"])
            for reference in reply["sources"]:
                st.link_button(f"{reference['title']} · page {reference['page']}",
                               f"{reference['url']}#page={reference['page']}")
        return
    recent_easy_minutes = answers.get("recent_easy_minutes") or 0
    weekly_km = answers.get("weekly_km")
    desired = answers.get("desired_sessions")
    proposal = propose_program(
        level, distance, race_date, today=start,
        records=answers["records"], intent=answers["intent"], target_seconds=target,
        recent_easy_minutes=recent_easy_minutes,
        desired_sessions=answers.get("desired_sessions"),
        current_sessions=answers.get("current_sessions"), weekly_km=weekly_km,
        running_pain=answers.get("running_pain", False),
    )
    if proposal.warning and (view in ("overview", "plan") or answers.get("running_pain")):
        st.warning(proposal.warning)
    if answers.get("running_pain"):
        st.markdown("[Quand demander un avis professionnel · NHS](https://www.nhs.uk/live-well/exercise/knee-pain-and-other-running-injuries/)")
        return
    current = answers.get("current_sessions")
    if view == "plan":
        if proposal.reference:
            record_distance, record_seconds = proposal.reference
            st.caption(f"Record utilisé comme repère de départ · {RECORD_DISTANCES[record_distance]} "
                       f"en {format_duration(record_seconds)}")
        if desired and desired > 3:
            st.info("Tu souhaites quatre séances ou plus. RunAI propose actuellement jusqu’à trois séances par semaine.")
        if current and desired and min(desired, 3) > current:
            transition = next((i for i, week in enumerate(proposal.weeks, 1)
                               if week.phase == "Transition de fréquence"), None)
            if transition:
                st.info(f"Le calendrier démarre à {current} sortie(s) par semaine. "
                        f"La semaine {transition} propose une sortie facile supplémentaire, à volume égal, "
                        "si les deux semaines précédentes ont été bien tolérées.")
            elif proposal.weeks:
                st.info(f"Le calendrier conserve {current} sortie(s) par semaine sur cette proposition.")
        if weekly_km and weekly_km >= 60:
            st.info("Le programme ne répartit pas automatiquement tout ton kilométrage sur trois séances. "
                    "Pour viser le maintien de ce volume, il faudrait connaître ta sortie longue habituelle.")
        if target is not None and (level == "beginner" or weekly_km == 0
                                   or not proposal.reference or proposal.reference[0] != distance):
            st.info("Chrono à confirmer après tes premières séances. Les séances suivent ton effort ressenti.")
        if level == "beginner" or (weekly_km is not None and weekly_km < MIN_DISTANCE_KM):
            st.write("La découverte démarre au niveau que tu as indiqué. Répète une semaine si tu ne te sens pas "
                     "prêt à progresser, même si la date approche.")
        else:
            st.write("Le programme commence directement vers ton objectif. Choisis jusqu’à trois créneaux "
                     "par semaine, dans la limite de tes habitudes récentes. Garde un effort facile "
                     "et raccourcis les séances si elles dépassent ce que tu fais habituellement.")
    distance_rows = None
    if proposal.weeks and level == "experienced" and weekly_km is not None and weekly_km >= MIN_DISTANCE_KM:
        recent_long_km = answers.get("recent_long_km", state.get("training_long_km"))
        distance_rows = weekly_distances(proposal.weeks, weekly_km, current, recent_long_km=recent_long_km)
    weeks = fit_quality_to_distance(proposal.weeks, distance_rows) if distance_rows is not None else proposal.weeks
    code = state.get("resume_code")
    active_plan = state.get("active_training_plan")
    if code and active_plan is None:
        try:
            persist_plan(code, start, weeks, distance_rows, "reference")
        except OSError as error:
            st.error(f"Programme non sauvegardé. {error}")
        else:
            state.active_training_plan = (weeks, distance_rows, "reference")
    if (view in ("overview", "plan") and weeks and today < min(race_date, start + timedelta(days=7))
            and not any(day >= start for day in state.get("activity_log", {}))
            and not state.get("reviewed_weeks")):
        if st.button("Générer le programme avec l’IA", icon=":material/auto_awesome:"):
            with st.spinner("Le modèle prépare les séances, puis RunAI vérifie le plan…"):
                generated, amounts, error = plan_with_fallback(answers, weeks, distance_rows)
            if isinstance(error, OSError):
                st.warning("Ollama est indisponible ou n’a pas répondu à temps. Ton programme actuel reste affiché.")
            elif error is not None:
                st.warning("Le plan de l’IA n’a pas passé les contrôles. Ton programme actuel reste affiché.")
            else:
                try:
                    if code:
                        persist_plan(code, start, generated, amounts, "llm")
                except OSError as error:
                    st.error(f"Programme IA non sauvegardé. {error}")
                else:
                    if code:
                        state.active_training_plan = (generated, amounts, "llm")
                    else:
                        state["llm_training_plan"] = (generated, amounts)
    if demo and view == "plan" and weeks:
        with st.expander("Démontrer le contrôle des propositions"):
            st.caption("Le scénario utilise une proposition fictive dont une séance dépasse son plafond.")
            if st.button("Tester une proposition hors limites", key="demo_reject_plan"):
                kept, kept_rows, reason = plan_with_fallback(
                    answers, weeks, distance_rows, generate=over_budget_example,
                )
                if reason is not None and kept == weeks and kept_rows == distance_rows:
                    st.warning(f"Proposition de test rejetée. {reason}")
                    st.info("Le programme affiché est conservé.")
                else:
                    st.error("Le test n’a pas confirmé le rejet attendu.")
    source = "reference"
    if active_plan := state.get("active_training_plan"):
        weeks, distance_rows, source = active_plan
    elif "llm_training_plan" in state:
        weeks, distance_rows = state["llm_training_plan"]
        source = "llm"
    if source == "llm" and view in ("overview", "plan"):
        st.caption("Programme généré par le LLM et contrôlé par RunAI.")
    elif source == "revision" and view in ("overview", "plan"):
        st.caption("Programme ajusté après un bilan hebdomadaire.")
    elif view == "plan":
        st.caption("Programme de référence de RunAI.")
    active_weeks, active_distances = weeks, distance_rows
    weeks, distance_rows, _ = apply_reviews(weeks, distance_rows, state.get("program_reviews", {}))
    if view == "activity":
        show_weekly_revision(state, start, active_weeks, active_distances, source, today, answers)
        sessions = {session.day: session for week in weeks for session in week.sessions}
        show_activity_log(state, sessions, start, today)
        return
    if view == "progress":
        if demo:
            show_weekly_revision(state, start, active_weeks, active_distances, source, today, answers)
        show_activity_progress(state, weeks, distance_rows, race_date, today)
        return
    if weeks:
        if view == "plan" and distance_rows is not None and weekly_km and len(weeks[0].sessions):
            first_km = sum(distance_rows[0]) / 10
            if first_km < weekly_km * 0.7:
                st.info(f"Le calendrier commence à {first_km:g} km contre {weekly_km:g} km par semaine déclarés. "
                        "Cette proposition réduit la charge de départ et ne vise pas à maintenir ton volume habituel.")
        if view == "plan" and target is not None and not any(session.quality_min_tenths for week in weeks for session in week.sessions):
            st.info("Le calendrier ne propose actuellement aucun bloc à l’allure cible. Le chrono reste à confirmer.")
        if view in ("overview", "calendar"):
            show_training_dashboard(weeks, distance_rows, race_date, today, state,
                                    calendar_view=view == "calendar")
            return
        selected = st.selectbox(
            "Semaine du programme", range(len(weeks)), key="program_week",
            format_func=lambda index: (
                f"Semaine {index + 1} · {weeks[index].start:%d/%m/%Y} · {weeks[index].phase}"
            ),
        )
        week = weeks[selected]
        def km(tenths):
            return f"{tenths / 10:.1f}".replace(".", ",") + " km"

        amounts = distance_rows[selected] if distance_rows is not None else None
        format_load = km if amounts is not None else format_seconds
        load = sum(amounts) if amounts is not None else week.planned_seconds
        st.metric("Volume prévu · course" if amounts is not None else "Volume prévu · marche et course",
                  format_load(load))
        if selected and (len(week.sessions) == len(weeks[selected - 1].sessions)
                         or week.phase == "Transition de fréquence"):
            previous_load = (sum(distance_rows[selected - 1]) if distance_rows is not None
                             else weeks[selected - 1].planned_seconds)
            change = load - previous_load
            if change:
                direction = "de plus" if change > 0 else "de moins"
                st.caption(f"{format_load(abs(change))} {direction} que la semaine précédente.")
            elif week.phase == "Transition de fréquence":
                st.caption("Même volume que la semaine précédente, réparti sur davantage de sorties.")
        if (race_date - week.start).days < 7 and level == "beginner":
            st.caption("Semaine partielle avant la course.")
        with st.container(border=True):
            for index, session in enumerate(week.sessions):
                quantity = km(amounts[index]) if amounts is not None else session.duration
                st.markdown(f"**{session.day:%d/%m} · {session.label} · {quantity}**")
                st.write(session.instructions)
        if not week.sessions:
            st.warning("Séances en pause à la suite d’un signalement de douleur.")
    else:
        if view in ("overview", "calendar"):
            show_training_dashboard((), None, race_date, today, state, calendar_view=view == "calendar")
        st.info("Aucun créneau d’entraînement ne reste avant la date de la course.")
    if view != "plan":
        return
    st.write(f"**Fin du calendrier · {race_date:%d/%m/%Y}**")
    if level == "beginner":
        st.markdown(f"Phase de découverte adaptée du [programme Couch to 5K]({NHS_PLAN}). "
                    "Contains public sector information licensed under the "
                    "[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).")



if "demo_program" in state:
    demo_state = state.demo_program
    show_program_proposal({
        "level": "experienced",
        "distance": "half",
        "date": demo_state["program_start"] + timedelta(weeks=12),
        "intent": "improve",
        "target_seconds": 1 * 3600 + 45 * 60,
        "records": {"half": 1 * 3600 + 49 * 60},
        "weekly_km": 34,
        "recent_long_km": 12,
        "current_sessions": 3,
        "desired_sessions": 3,
    }, demo_state, demo=True)
    st.stop()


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
    if state.get("resume_code") and not state.get("local_profile_saved"):
        try:
            remember_local_profile(state.resume_code)
        except OSError:
            st.error("L’espace est ouvert, mais son lien local n’a pas pu être enregistré. Vérifie les droits d’écriture.")
        else:
            state.local_profile_saved = True
    if state.get("saved_target_status") == "needs_reference":
        st.warning(TARGET_NOTICE)
    if state.answers.get("date") is not None:
        if not state.get("show_program") and st.button("Voir mon entraînement", type="primary"):
            state.show_program = True
        if state.get("show_program"):
            show_program_proposal(state.answers, state)
    st.stop()

st.markdown('<span class="runai-form-marker" hidden></span>', unsafe_allow_html=True)
page_heading("Ton profil de course", compact=True)
answers = state.answers
step = state.step
steps = ["level"]
if answers["level"] == "experienced":
    steps.append("records")
steps.append("baseline")
steps.extend(["distance", "date"])
steps.append("intent")
if answers["intent"] != "finish":
    steps.append("target")
    if answers["level"] == "beginner":
        steps.append("target_check")
steps.append("review")
step_index = steps.index(step)
show_progress(step, step_index, len(steps))

# A new animation name on navigation restarts the transition even when Streamlit reuses the card.
transition = state.get("transition", 0)
offset = -12 if state.get("direction") == "back" else 12
st.markdown(
    f"""
    <style>
    @keyframes runai-step-{transition} {{
        from {{ opacity: 0; transform: translateX({offset}px); }}
        to {{ opacity: 1; transform: translateX(0); }}
    }}
    @keyframes runai-content-{transition} {{
        from {{ opacity: 0; transform: translateY(10px); }}
        to {{ opacity: 1; transform: translateY(0); }}
    }}
    [data-testid="stForm"], .st-key-date_card {{
        animation: runai-step-{transition} 270ms ease-out both;
    }}
    [data-testid="stForm"] > div {{
        animation: runai-content-{transition} 200ms ease-out both;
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

with (st.container(key="baseline_card") if step == "baseline"
      else st.form(f"step_{step}", enter_to_submit=False)):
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
    elif step == "baseline":
        updates["weekly_km"] = st.number_input(
            "Distance moyenne par semaine (km)", min_value=0.0, max_value=300.0,
            value=answers.get("weekly_km"), step=0.1,
            help="Moyenne des quatre dernières semaines. Indique 0 si tu ne cours pas encore.",
        )
        desired = answers.get("desired_sessions")
        updates["desired_sessions"] = st.selectbox(
            "Nombre de séances souhaitées par semaine", [1, 2, 3, 4],
            index=min(desired, 4) - 1 if desired else None,
            format_func=lambda count: "4 et plus" if count == 4 else str(count),
            help="Le calendrier actuel propose jusqu’à trois séances.",
        )
        if updates["desired_sessions"] == 4:
            st.info("RunAI propose actuellement jusqu’à trois séances par semaine.")
        updates["current_sessions"] = 0
        updates["recent_easy_minutes"] = 0
        if updates["weekly_km"]:
            updates["current_sessions"] = st.number_input(
                "Sorties actuelles par semaine", min_value=1, max_value=7, step=1,
                value=answers.get("current_sessions") or None,
                help="Moyenne arrondie sur les quatre dernières semaines.",
            )
        updates["recent_long_km"] = None
        if answers["level"] == "experienced" and (updates["weekly_km"] or 0) >= MIN_DISTANCE_KM:
            updates["recent_long_km"] = st.number_input(
                "Plus longue sortie récente (km, facultatif)", min_value=0.5,
                max_value=float(min(50, updates["weekly_km"] * 4)),
                value=min(answers["recent_long_km"], updates["weekly_km"] * 4)
                if answers.get("recent_long_km") is not None else None,
                step=0.5,
                help="Indique une sortie des quatre dernières semaines que tu pourrais refaire.",
            )
        if answers["level"] == "beginner" and updates["weekly_km"]:
            easy_labels = {0: "Je ne sais pas ou moins de 10 min", 10: "10 à 19 min",
                           20: "20 à 29 min", 30: "30 min ou plus"}
            updates["recent_easy_minutes"] = st.selectbox(
                "Course continue en aisance à plusieurs reprises sur les quatre dernières semaines",
                list(easy_labels), index=list(easy_labels).index(answers.get("recent_easy_minutes") or 0),
                format_func=easy_labels.get,
            )
        updates["running_pain"] = st.checkbox(
            "Une douleur ou une blessure me gêne actuellement pour courir",
            value=answers.get("running_pain", False),
        )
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
            if record is None:
                st.caption("Aucun record renseigné sur cette distance : la comparaison du chrono n’est pas disponible.")
            else:
                rule = (" Vise un temps strictement inférieur." if answers["intent"] == "improve" else "")
                st.info(f"Ton record sur {DISTANCES[answers['distance']]} : **{format_duration(record)}**.{rule}")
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
        edits = [("Modifier ma course", "distance"), ("Modifier mon profil", "baseline"),
                 ("Modifier mon objectif", "intent")]
        for column, (label, destination) in zip(st.columns(len(edits)), edits):
            if column.form_submit_button(label, use_container_width=True):
                edit_step = destination
        target = None if answers["intent"] == "finish" else answers["target_seconds"]
        record = answers["records"].get(answers["distance"]) if answers["level"] == "experienced" else None
        profile_fields = [("Expérience", "Je débute" if answers["level"] == "beginner" else "Je cours déjà")]
        if answers.get("weekly_km") is not None:
            profile_fields.append(("Volume récent", f"{answers['weekly_km']:g} km/semaine"))
        if answers.get("desired_sessions") is not None:
            profile_fields.append(("Séances souhaitées", str(answers["desired_sessions"])))
        if answers.get("current_sessions") is not None:
            profile_fields.append(("Sorties actuelles", str(answers["current_sessions"])))
        if answers.get("running_pain"):
            profile_fields.append(("Programme", "Séances en pause"))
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
                elif answers["intent"] == "improve":
                    st.error(target_record_error(answers["level"], answers["distance"], target, answers["records"],
                                                 intent=answers["intent"]))
        assessment = assess_goal(answers["level"], answers["distance"], answers["date"], target)
        weeks, days = divmod(assessment.available_days, 7)
        review_card("Le point sur ta préparation", [("Temps avant la course", f"{weeks} sem. et {days} j."),
            ("Repère de préparation", f"{assessment.minimum_weeks} semaines" if assessment.minimum_weeks else "Selon ton niveau")],
            "Ces repères aident à préparer ton objectif. Ton niveau et ta progression permettront de l’affiner.")
        if assessment.date_error:
            st.error(assessment.date_error)
        if assessment.target_status == "needs_reference":
            st.info(f"Chrono souhaité · {TARGET_NOTICE}.")
        st.caption("Après l’enregistrement, tu pourras consulter une proposition de programme jusqu’à ta course.")

    if step in ("intent", "target", "target_check", "review") and answers["date"]:
        show_preparation_warning(
            assess_goal(answers["level"], answers["distance"], answers["date"]), answers["distance"],
        )

    with st.container(key="navigation"):
        back_column, next_column = st.columns(2)
        previous_button = back_column.button if step == "baseline" else back_column.form_submit_button
        next_button = next_column.button if step == "baseline" else next_column.form_submit_button
        previous = previous_button("Retour", disabled=step_index == 0, use_container_width=True)
        advance = next_button(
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
    if step == "baseline":
        if (updates["weekly_km"] is None or updates["desired_sessions"] is None
                or updates["current_sessions"] is None):
            st.error("Indique le kilométrage moyen, la fréquence actuelle si tu cours, et les séances souhaitées.")
            st.stop()
        error = baseline_error(updates["weekly_km"], updates["current_sessions"],
                               updates.get("recent_easy_minutes"))
        if error:
            st.error(error)
            st.stop()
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
            candidate["records"], intent=candidate["intent"],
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
        state.step = "records" if answers["level"] == "experienced" else "baseline"
    elif step == "intent":
        state.step = "review" if answers["intent"] == "finish" else "target"
    elif step == "review":
        try:
            saved = register(answers)
            state.runner_id = saved["id"]
            if saved.get("resume_code"):
                state.resume_code = saved["resume_code"]
            state.saved_target_status = saved["assessment"]["target_status"]
            state.show_program = True
            state.program_start = local_today()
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
