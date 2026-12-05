"""Shared presentation for the RunAI interfaces."""

from html import escape

import streamlit as st


def apply_runai_theme():
    st.markdown("""
    <style>
    :root {
        --runai-ink: #172923;
        --runai-muted: #52645a;
        --runai-line: #dbe6dc;
        --runai-paper: #fcfdf9;
        --runai-green: #d9f1df;
        --runai-sidebar: #152b22;
    }
    [data-testid="stAppViewContainer"] {
        background: radial-gradient(at 85% 0%, #e0f0e4 0%, transparent 39rem), #f1f5ef;
    }
    [data-testid="stHeader"] { background: transparent; }
    .stMainBlockContainer, .main .block-container { padding-inline: clamp(1rem, 4vw, 3rem); }
    h1, h2, h3 { letter-spacing: -.045em; }
    .runai-hero {
        background: linear-gradient(112deg, #152b22 12%, #274f3b 100%);
        color: #f7fff7; border-radius: 1.65rem; padding: clamp(1.4rem, 5vw, 3.4rem);
        overflow: hidden; isolation: isolate; position: relative;
    }
    .runai-hero::after {
        content: ""; position: absolute; z-index: -1; pointer-events: none;
        width: 26rem; height: 40rem; right: -14rem; top: -13rem;
        transform: rotate(31deg); border-radius: 14rem;
        border: 1px solid #bbf4b76b;
        box-shadow: 0 0 0 20px #bbf4b722, 0 0 0 40px #bbf4b722, 0 0 0 62px #bbf4b716;
    }
    .runai-hero h1 { color: #f7fff7; margin: 0; padding: .4rem 0; line-height: 1.05; }
    .runai-hero p { color: #e3f2e5; max-width: 35rem; margin: .65rem 0 0; }
    .runai-context { color: #cef0c3; font-weight: 650; font-size: .88rem; }
    .stApp:has(.runai-workspace-marker) .stMainBlockContainer, .stApp:has(.runai-workspace-marker) .main .block-container {
        max-width: 78rem; padding-top: 3rem;
    }
    .stApp:has(.runai-workspace-marker) [data-testid="stSidebar"] { background: var(--runai-sidebar); }
    .stApp:has(.runai-workspace-marker) [data-testid="stSidebar"] h2,
    .stApp:has(.runai-workspace-marker) [data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {
        color: #edf9ef;
    }
    .stApp:has(.runai-workspace-marker) [data-testid="stSidebar"] .stButton button {
        border-radius: .7rem; justify-content: flex-start; padding-inline: .85rem;
        background: #233d31; color: #f4fbf3; border: 1px solid #3d5748; min-height: 2.85rem;
    }
    .stApp:has(.runai-workspace-marker) [data-testid="stSidebar"] .stButton button[kind="primary"] {
        background: #c9f0c5; color: #162d21; border-color: #c9f0c5;
    }
    [data-testid="stMetric"] {
        padding: 1rem; border: 1px solid var(--runai-line); border-radius: 1rem;
        background: var(--runai-paper); min-height: 6.25rem;
    }
    [data-testid="stMetricLabel"] { color: var(--runai-muted); white-space: normal; }
    [data-testid="stMetricValue"] { color: var(--runai-ink); font-weight: 700; }
    [data-testid="stForm"], [data-testid="stVerticalBlockBorderWrapper"]:has(> div [data-testid="stHeading"]) {
        border-color: var(--runai-line);
    }
    .st-key-training_calendar .stButton button {
        border-radius: .75rem; min-height: 2.65rem; padding-inline: .35rem;
        border-color: var(--runai-line);
    }
    .st-key-training_calendar .stButton button[kind="primary"] {
        background: #286341; color: white; border-color: #286341;
    }
    .st-key-training_calendar [data-testid="stHorizontalBlock"] { gap: .5rem; }
    .runai-hero--compact { padding: clamp(1rem, 3vw, 1.8rem); }
    .runai-hero--compact h1 { font-size: clamp(1.55rem, 4vw, 2.45rem); }
    .st-key-home_choices [data-testid="stVerticalBlockBorderWrapper"] {
        background: var(--runai-paper); border-color: var(--runai-line); border-radius: 1rem;
    }
    .st-key-home_choices .stButton button { min-height: 2.8rem; }
    @media (max-width: 640px) {
        .st-key-training_calendar [data-testid="stHorizontalBlock"] { gap: .2rem; flex-wrap: nowrap; }
        .st-key-training_calendar [data-testid="stHorizontalBlock"] > div { min-width: 0; }
        .st-key-training_calendar .stButton button { padding-inline: .15rem; }
    }
    </style>
    """, unsafe_allow_html=True)


def workspace_shell():
    st.markdown('<span class="runai-workspace-marker" hidden></span>', unsafe_allow_html=True)


def page_heading(title, context="RunAI", description=None, *, compact=False):
    variant = " runai-hero--compact" if compact else ""
    intro = f"<p>{escape(description)}</p>" if description else ""
    st.markdown(
        f'<section class="runai-hero{variant}"><div class="runai-context">{escape(context)}</div>'
        f'<h1>{escape(title)}</h1>{intro}</section>',
        unsafe_allow_html=True,
    )
