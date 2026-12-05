"""Session dashboard for the current training proposal."""
from calendar import Calendar
from datetime import timedelta

import streamlit as st

from runai.program import format_seconds

MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin",
          "juillet", "août", "septembre", "octobre", "novembre", "décembre")
WEEKDAYS = ("Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim")


def show_training_dashboard(weeks, distance_rows, race_date, today, state, *, calendar_view=False):
    sessions = {}
    phase_by_day = {}
    for index, week in enumerate(weeks):
        for offset in range(7):
            phase_by_day[week.start + timedelta(days=offset)] = week.phase
        for session_index, session in enumerate(week.sessions):
            distance = distance_rows[index][session_index] if distance_rows is not None else None
            quantity = f"{distance / 10:.1f}".replace(".", ",") + " km" if distance is not None else session.duration
            sessions[session.day] = (session, quantity)

    def show_day(day):
        if day == race_date:
            st.write("**Jour de course**")
        elif day in sessions:
            session, quantity = sessions[day]
            st.write(f"**{session.label} · {quantity}**")
            st.write(session.instructions)
        elif day < (weeks[0].start if weeks else today) or day > race_date:
            st.write("En dehors du calendrier de préparation.")
        elif phase_by_day.get(day) == "En pause":
            st.write("Séances en pause.")
        else:
            st.write("Jour sans séance prévue.")

    if not calendar_view:
        current_index = next((index for index, week in enumerate(weeks)
                              if week.start <= today < week.start + timedelta(days=7)), None)
        with st.container(border=True, key="today_workout"):
            st.subheader("Ta séance du jour")
            st.caption(f"{WEEKDAYS[today.weekday()]} · {today:%d/%m/%Y}")
            show_day(today)
            recorded = today in state.get("activity_log", {})
            st.button("Modifier ma sortie" if recorded else "Enregistrer ma sortie",
                      icon=":material/edit:" if recorded else ":material/add:", type="primary",
                      on_click=state.update, kwargs={"training_view": "activity", "activity_log_date": today})

        first, second, third = st.columns(3)
        remaining = (race_date - today).days
        first.metric("Avant la course", f"{remaining} j" if remaining > 0 else "Aujourd’hui" if not remaining else "Terminée")
        week = weeks[current_index] if current_index is not None else None
        second.metric("Séances prévues cette semaine", len(week.sessions) if week else 0)
        volume = "—"
        if week:
            volume = (format_seconds(week.planned_seconds) if distance_rows is None
                      else f"{sum(distance_rows[current_index]) / 10:.1f}".replace(".", ",") + " km")
        third.metric("Volume prévu cette semaine", volume)

        st.subheader("Sur les 7 prochains jours")
        upcoming = [day for day in sorted(sessions) if today <= day < today + timedelta(days=7)]
        if not upcoming:
            st.caption("Aucune séance prévue sur cette période.")
        with st.container():
            for day in upcoming:
                session, quantity = sessions[day]
                with st.container(border=True):
                    label, action = st.columns([3, 2], vertical_alignment="center")
                    label.markdown(f"**{session.label} · {quantity}**")
                    label.caption(f"{WEEKDAYS[day.weekday()]} · {day:%d/%m}")
                    action.button("Voir la séance", icon=":material/arrow_forward:",
                                  key=f"agenda_{day}", use_container_width=True,
                                  on_click=state.update, kwargs={"training_view": "calendar",
                                                                 "training_day": day,
                                                                 "training_month": day.replace(day=1)})
        return

    entries = state.get("activity_log", {})
    previous_to_today = today.replace(day=1) - timedelta(days=1)
    minimum_month = min(weeks[0].start if weeks else today, race_date,
                        min(entries, default=today), previous_to_today).replace(day=1)
    maximum_month = max(today, race_date).replace(day=1)
    month = min(max(state.get("training_month", today.replace(day=1)), minimum_month), maximum_month)
    selected = state.get("training_day", today)

    def change_month(month_start):
        state["training_month"] = month_start
        state["training_day"] = today if today.replace(day=1) == month_start else month_start

    calendar, details = st.columns([3, 2], gap="medium")
    with calendar, st.container(key="training_calendar", border=True):
        previous_month = (month - timedelta(days=1)).replace(day=1)
        next_month = (month + timedelta(days=32)).replace(day=1)
        previous, title, following = st.columns([1, 2, 1], vertical_alignment="center")
        previous.button("‹", help="Mois précédent", key="training_previous_month", disabled=month <= minimum_month, on_click=change_month,
                        args=(previous_month,), use_container_width=True)
        title.markdown(f"**{MONTHS[month.month - 1].capitalize()} {month.year}**")
        following.button("›", help="Mois suivant", key="training_next_month", disabled=month >= maximum_month, on_click=change_month,
                         args=(next_month,), use_container_width=True)
        st.button("Revenir à aujourd’hui", on_click=change_month, args=(today.replace(day=1),))
        st.caption("● Séance prévue · ✓ Sortie enregistrée · ◆ Course")
        for column, weekday in zip(st.columns(7), WEEKDAYS, strict=True):
            column.caption(weekday)
        for days in Calendar().monthdatescalendar(month.year, month.month):
            for column, day in zip(st.columns(7), days, strict=True):
                if day.month != month.month:
                    continue
                mark = ("◆" if day == race_date else "✓" if day in entries
                        else "●" if day in sessions else "")
                label = f"{day.day} {mark}".strip()
                detail = ("Course" if day == race_date else sessions[day][0].label
                          if day in sessions else "Aucune séance prévue")
                column.button(label, key=f"training_day_{day}", help=f"{day:%d/%m/%Y} · {detail}",
                              type="primary" if day == selected else "secondary", use_container_width=True,
                              on_click=lambda value=day: state.update(training_day=value))
    with details, st.container(border=True, key="calendar_details"):
        st.subheader(f"{WEEKDAYS[selected.weekday()]} {selected:%d/%m/%Y}")
        show_day(selected)
        if selected <= today:
            recorded = selected in entries
            st.button("Modifier cette sortie" if recorded else "Enregistrer cette sortie",
                      type="primary", use_container_width=True,
                      on_click=state.update, kwargs={"training_view": "activity", "activity_log_date": selected})
