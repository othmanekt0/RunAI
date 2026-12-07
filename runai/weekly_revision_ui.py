"""Review a finished week and approve a proposed training revision."""
from dataclasses import asdict

import streamlit as st

from runai.program import format_seconds
from runai.program_revision import (
    COMPLETION_RATIO, RETURN_GROWTH_PERCENT, STATUSES, apply_proposal, ask_revision, closed_week_index, decode_plan,
    encode_plan, plan_fingerprint, revision_context, week_load, week_results,
)
from runai.revision_sources import cited_passages, find_revision_passages
from runai.workspace_client import request_workspace


def display_load(load, is_distance):
    return f"{load / 10:g} km" if is_distance else format_seconds(load)


def show_weekly_revision(state, start, weeks, distances, source, today, answers):
    if state.pop("revision_applied", False):
        st.success("Révision appliquée. Le calendrier affiche les séances mises à jour.")
    index = closed_week_index(weeks, today)
    if index is None:
        return
    week = weeks[index]
    week_id = week.start.isoformat()
    with st.expander(f"Bilan de la semaine du {week.start:%d/%m/%Y}", expanded=True):
        if week_id in state.get("reviewed_weeks", set()):
            st.caption("Une révision a déjà été appliquée pour cette semaine.")
            return
        entries = state.get("activity_log", {})
        amounts = distances[index] if distances is not None else None
        initial = week_results(week, amounts, entries, {})
        reports = {}
        for session in week.sessions:
            day = session.day
            label = f"{day:%d/%m} · {session.label}"
            if initial[day] is not None:
                st.write(f"{label} · {initial[day]}")
            else:
                outcome = st.selectbox(label, STATUSES, index=None, key=f"week_outcome_{day}",
                                       placeholder="Confirmer le résultat")
                if outcome is not None:
                    reports[day] = outcome
        results = week_results(week, amounts, entries, reports)
        if None in results.values():
            st.info("Confirme le résultat des séances dont l’activité ou la mesure manque.")
            return
        if all(value == "réalisée" for value in results.values()):
            st.success("Semaine respectée. Continue avec ton programme actuel.")
            return
        st.caption(f"Repère de ce prototype · une sortie sous {COMPLETION_RATIO:.0%} du volume prévu est considérée comme écourtée.")
        code = state.get("resume_code")
        base = plan_fingerprint(encode_plan(start, weeks, distances, source))
        signature = (base, today, week_id, tuple(results.items()))
        if st.button("Proposer une adaptation avec l’IA", type="primary", icon=":material/auto_awesome:"):
            try:
                with st.spinner("Préparation d’une révision…"):
                    if code:
                        draft = request_workspace(code, "/revision-proposals", {
                            "base": base, "week": week_id, "cutoff": today,
                            "reports": {day.isoformat(): result for day, result in reports.items()},
                        }, method="POST")
                    else:
                        passages = find_revision_passages(answers["level"], answers["distance"], results.values())
                        context = revision_context(weeks, distances, index, today, answers["date"], results, entries)
                        proposal = ask_revision(context, passages)
                        updated, updated_rows = apply_proposal(weeks, distances, index, today, proposal.change)
                        draft = {
                            "proposal": proposal.model_dump(), "plan": encode_plan(start, updated, updated_rows, "revision"),
                            "sources": [asdict(citation) for citation in cited_passages(passages, proposal.source_ids)],
                        }
            except OSError as error:
                st.warning(str(error) if code else "Ollama est indisponible. Ton programme reste disponible.")
            except (ValueError, KeyError, TypeError):
                st.warning("La proposition n’a pas pu être générée. Ton programme reste disponible.")
            else:
                state["pending_revision"] = (signature, draft)
        pending = state.get("pending_revision")
        if not pending or pending[0] != signature:
            return
        draft = pending[1]
        if not isinstance(draft, dict):
            state.pop("pending_revision", None)
            return
        updated, updated_rows, _ = decode_plan(draft["plan"])
        st.subheader("Révision proposée")
        choice = "reprise allégée" if draft["proposal"]["change"] == "ease" else "reprise avec récupération"
        st.caption(f"Option choisie par Ollama · {choice}. Séances et volumes recalculés par RunAI.")
        st.text(draft["proposal"]["reason"])
        citations = draft["sources"]
        if citations:
            with st.container(border=True):
                st.markdown("**Sources utilisées**")
                for citation in citations:
                    st.caption(citation["summary"])
                    st.link_button(f'{citation["title"]} · {citation["section"]}', citation["url"])
        else:
            st.caption("Aucun passage pertinent cité. La proposition s’appuie sur ton bilan et les règles internes de RunAI.")
        st.caption("Les seuils et pourcentages de la révision sont des réglages du prototype.")
        totals, comparison = [], []
        is_distance = distances is not None
        for position in range(index + 1, len(weeks)):
            before_week, after_week = weeks[position], updated[position]
            before_row = distances[position] if is_distance else None
            after_row = updated_rows[position] if is_distance else None
            if before_week == after_week and before_row == after_row:
                continue
            totals.append({
                "Semaine du": before_week.start.strftime("%d/%m/%Y"),
                "Volume actuel": display_load(week_load(before_week, before_row), is_distance),
                "Volume proposé": display_load(week_load(after_week, after_row), is_distance),
            })
            for slot, (before, after) in enumerate(zip(before_week.sessions, after_week.sessions, strict=True)):
                before_load = before_row[slot] if is_distance else before.planned_seconds
                after_load = after_row[slot] if is_distance else after.planned_seconds
                if before == after and before_load == after_load:
                    continue
                comparison.append({
                    "Date": before.day.strftime("%d/%m"),
                    "Programme actuel": f"{before.label} · {display_load(before_load, is_distance)}",
                    "Proposition": f"{after.label} · {display_load(after_load, is_distance)}",
                })
        st.subheader("Avant / après")
        if totals:
            first = totals[0]
            a, b = st.columns(2)
            a.metric("Volume actuel", first["Volume actuel"])
            b.metric("Volume proposé", first["Volume proposé"])
            st.caption(f"Première semaine modifiée · {first['Semaine du']}")
            st.table(totals)
        else:
            st.info("Aucune séance future ne change dans cette proposition.")
        st.caption(f"Reprise après allègement · hausse plafonnée à environ {RETURN_GROWTH_PERCENT} % "
                   "par semaine jusqu’au retour au volume prévu. Ce repère est à calibrer.")
        if comparison:
            st.write("**Séances modifiées**")
            st.table(comparison)
        accept, decline = st.columns(2)
        rejected = decline.button("Refuser la proposition")
        accepted = accept.button("Appliquer la révision", type="primary")
        if not rejected and not accepted:
            return
        plan = draft["plan"]
        if code:
            try:
                response = request_workspace(code, f"/revision-proposals/{draft['id']}/decision",
                                             {"accept": accepted}, method="POST")
            except OSError as error:
                st.error(str(error))
                return
            plan = response["plan"]
        state.pop("pending_revision", None)
        if accepted:
            state["active_training_plan"] = decode_plan(plan)
            state.setdefault("reviewed_weeks", set()).add(week_id)
            state["revision_applied"] = True
        st.rerun()
