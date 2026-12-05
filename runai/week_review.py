"""Transparent rules for reviewing a completed or simulated week."""
from dataclasses import dataclass, replace

from runai.program import Session, format_seconds


@dataclass(frozen=True)
class WeekDecision:
    title: str
    reason: str
    next_sessions: int
    next_volume: int


def review_week(*, planned, completed, effort, pain, volume, next_planned, next_volume,
                previous_week_tolerated=False):
    """Volumes are seconds or tenths of a kilometre, consistently within one call."""
    if pain:
        return WeekDecision("Mettre en pause", "Une douleur a gêné la course. Les séances sont à suspendre.", 0, 0)
    if not next_planned:
        return WeekDecision("Fin du calendrier", "Il ne reste aucune semaine d’entraînement à ajuster.", 0, 0)
    if effort == "Trop difficile":
        return WeekDecision("Alléger", "L’effort a été trop élevé. Réduis le volume et garde un effort facile.",
                            min(planned, next_planned), min(volume * 4 // 5, next_volume))
    if completed < planned or effort == "Non évalué":
        return WeekDecision("Répéter", "La semaine n’a pas été entièrement réalisée ou évaluée. "
                            "Reste au plus au volume et à la fréquence de cette semaine.",
                            min(planned, next_planned), min(volume, next_volume))
    if next_planned > planned and not previous_week_tolerated:
        return WeekDecision("Répéter", "Une sortie supplémentaire demande deux semaines de suite bien tolérées.",
                            planned, min(volume, next_volume))
    return WeekDecision("Poursuivre", "Toutes les séances ont été réalisées et l’effort déclaré était gérable.",
                        next_planned, next_volume)


def apply_reviews(weeks, distance_rows, feedbacks):
    """Return the calendar and decisions derived from the feedback in this session."""
    original = tuple(weeks)
    weeks = list(original)
    rows = list(distance_rows) if distance_rows is not None else None
    decisions = {}
    paused = False
    previous_tolerated = False
    recovery_active = False
    discovery_source = {}
    for index, week in enumerate(weeks):
        key = f"weekly_review_{week.start.isoformat()}"
        if paused:
            weeks[index] = replace(week, phase="En pause", sessions=())
            if rows is not None:
                rows[index] = ()
            continue
        feedback = feedbacks.get(key)
        explicit_feedback = feedback is not None
        next_index = index + 1
        following = weeks[next_index] if next_index < len(weeks) else None
        if feedback is None:
            previous_tolerated = False
            if following and (recovery_active or len(following.sessions) > len(week.sessions)):
                feedback = (0, "Non évalué", False)
            else:
                continue
        planned_volume = sum(rows[index]) if rows is not None else week.planned_seconds
        volume = planned_volume
        completed, effort, pain = feedback[:3]
        actual_volume = feedback[3] if len(feedback) > 3 else None
        if actual_volume is not None and actual_volume > 0:
            # A planned total is not proof of a tolerated load.
            volume = min(volume, actual_volume)
            if actual_volume < planned_volume:
                completed = min(completed, len(week.sessions) - 1)
        next_volume = ((sum(rows[next_index]) if rows is not None else following.planned_seconds)
                       if following else 0)
        decision = review_week(
            planned=len(week.sessions), completed=completed, effort=effort, pain=pain,
            volume=volume, next_planned=len(following.sessions) if following else 0, next_volume=next_volume,
            previous_week_tolerated=previous_tolerated,
        )
        decisions[key] = decision
        previous_tolerated = (completed, effort, pain) == (len(week.sessions), "Gérable", False)
        if decision.title == "Mettre en pause":
            paused = True
        if explicit_feedback and decision.title in {"Répéter", "Alléger"}:
            recovery_active = True
        if following and recovery_active and decision.title == "Poursuivre":
            # Each completed, manageable week earns at most one small step.
            step = 10 if rows is not None else 5 * 60
            increase_frequency = decision.next_sessions > len(week.sessions)
            decision = replace(
                decision,
                reason="La semaine allégée ou répétée a été bien tolérée. La reprise reste progressive.",
                next_volume=min(decision.next_volume, volume + (0 if increase_frequency else step)),
            )
        if following and (decision.title in {"Répéter", "Alléger"}
                          or recovery_active and decision.title == "Poursuivre"):
            count = min(decision.next_sessions, decision.next_volume)
            next_slots = following.sessions[:count]
            # Respect short sessions already planned close to race day.
            limits = rows[next_index] if rows is not None else [s.planned_seconds for s in following.sessions]
            discovery = rows is None and bool(week.sessions) and all(
                session.label == "Marche et course" for session in week.sessions
            )
            sessions = ()
            if discovery and decision.title in {"Répéter", "Poursuivre"}:
                source_index = discovery_source.get(index, index)
                next_source = source_index + 1
                candidates = [source_index]
                if (decision.title == "Poursuivre" and next_source < len(original)
                        and original[next_source].phase == "Découverte"):
                    candidates.insert(0, next_source)
                for candidate in candidates:
                    source = week.sessions if candidate == source_index else original[candidate].sessions
                    suggested = tuple(
                        slot if slot.race_window else replace(template, day=slot.day)
                        for template, slot in zip(source, next_slots)
                    )
                    ceiling = volume + (5 * 60 if decision.title == "Poursuivre" else 0)
                    if (len(suggested) == count
                            and sum(session.planned_seconds for session in suggested) <= ceiling):
                        sessions = suggested
                        discovery_source[next_index] = candidate
                        break
            if sessions:
                amounts = [session.planned_seconds for session in sessions]
            else:
                amounts = [min(limits[i], (decision.next_volume + count - 1 - i) // count) for i in range(count)]
                sessions = tuple(
                    Session(slot.day, "Sortie facile ajustée", format_seconds(amount) if rows is None else "20 min",
                            "Reste en aisance. Alterne marche et course si nécessaire.",
                            race_window=slot.race_window)
                    for slot, amount in zip(next_slots, amounts, strict=True)
                )
            phase = "Reprise progressive" if decision.title == "Poursuivre" else decision.title
            weeks[next_index] = replace(following, phase=phase, sessions=sessions)
            if rows is not None:
                rows[next_index] = tuple(amounts)
            decisions[key] = replace(decision, next_sessions=count, next_volume=sum(amounts))
    return weeks, rows, decisions
