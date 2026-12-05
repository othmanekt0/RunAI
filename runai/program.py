"""Build a calendar from the saved goal without compressing the training phases."""
from dataclasses import dataclass, replace
from datetime import date, timedelta
from math import ceil
import re

from runai.preparation import DISTANCE_KM, assess_goal

NHS_PLAN = "https://www.nhs.uk/better-health/get-active/get-running-with-couch-to-5k/couch-to-5k-running-plan/"
SPECIFIC_WEEKS = {"5k": 6, "10k": 8, "half": 12, "marathon": 18}
RECORD_KM = {**DISTANCE_KM, "15k": 15.0}
# Running / walking intervals in seconds. Each session has a five-minute walk at each end.
WEEK_ONE = (60, 90) * 7 + (60,)
WEEK_TWO = (90, 120) * 5 + (90,)
WEEK_THREE = (90, 90, 180, 180, 90, 90, 180)
WEEK_FOUR = (180, 90, 300, 150, 180, 90, 300)
DISCOVERY = (
    (WEEK_ONE,) * 3,
    (WEEK_TWO,) * 3,
    (WEEK_THREE,) * 3,
    (WEEK_FOUR,) * 3,
    ((300, 180, 300, 180, 300), (480, 300, 480), (1200,)),
    ((300, 180, 480, 180, 300), (600, 180, 600), (1500,)),
    ((1500,),) * 3,
    ((1680,),) * 3,
    ((1800,),) * 3,
)
DISCOVERY_START = {0: 0, 10: 2, 20: 4, 30: 6}
MIN_DISTANCE_KM = 1
RACE_EASY_DAYS = 3
LONG_RUN_STEP_TENTHS = 5


@dataclass(frozen=True)
class Session:
    day: date
    label: str
    duration: str
    instructions: str
    quality_min_tenths: int = 0
    race_window: bool = False

    @property
    def planned_seconds(self):
        minutes, seconds = re.search(r"(\d+) min(?: (\d+) s)?", self.duration).groups()
        return int(minutes) * 60 + int(seconds or 0)


@dataclass(frozen=True)
class ProgramWeek:
    start: date
    phase: str
    sessions: tuple[Session, ...]

    @property
    def planned_seconds(self):
        return sum(session.planned_seconds for session in self.sessions)


@dataclass(frozen=True)
class ProgramPreview:
    weeks: tuple[ProgramWeek, ...] = ()
    warning: str | None = None
    reference: tuple[str, int] | None = None


def format_seconds(seconds):
    minutes, remainder = divmod(seconds, 60)
    return f"{minutes} min {remainder:02d} s" if remainder else f"{minutes} min"


def quality_distance_budget(minutes, pace):
    """Conservative distance budget using target pace for the whole timed block."""
    minutes_per_km, seconds = map(int, pace.removesuffix("/km").split(":"))
    return ceil(minutes * 600 / (minutes_per_km * 60 + seconds))


def fit_quality_to_distance(weeks, rows):
    return [replace(week, sessions=tuple(
        replace(session, label="Footing facile",
                instructions="La distance prévue laisse peu de place aux blocs et à leur récupération. "
                "Cours à un effort conversationnel.", quality_min_tenths=0)
        if amount < session.quality_min_tenths else session
        for session, amount in zip(week.sessions, row, strict=True)
    )) for week, row in zip(weeks, rows, strict=True)]


def weekly_distances(weeks, weekly_km, current_sessions, *, recent_long_km=None):
    """Allocate a kilometre budget in tenths, keeping the displayed sum exact."""
    first = weeks[0]
    frequency_ratio = min(1, len(first.sessions) / (current_sessions or len(first.sessions)))
    first_budget = min(30, weekly_km * 0.85 * frequency_ratio)
    previous_total = 0
    distances = []
    long_peak = None
    initial_cap = round(10 * (recent_long_km if recent_long_km is not None else min(8, weekly_km * 0.35)))
    for index, week in enumerate(weeks):
        if week.phase == "Transition de fréquence" and distances:
            row = list(distances[-1])
            shortest = min(range(len(row)), key=row.__getitem__)
            if row[shortest] >= 2:
                added = min(20, row[shortest] // 2)
                row[shortest] -= added
                row.insert(len(row) - 1, added)
                for position, session in enumerate(week.sessions):
                    if session.label == "Footing avant la course":
                        row[position] = min(row[position], 30)
                distances.append(tuple(row))
                previous_total = sum(row)
                continue
        if week.phase == "Transition de fréquence":
            total = previous_total
        else:
            target = first_budget * week.planned_seconds / first.planned_seconds
            recent_peak = max((sum(row) for row in distances[-4:]), default=round(first_budget * 10))
            total = min(round(target * 10), recent_peak + 10, round((first_budget + index) * 10))
        total = max(len(week.sessions), total)
        accrued = 0
        allocated = 0
        row = []
        for position, session in enumerate(week.sessions):
            accrued += session.planned_seconds
            through_session = round(total * accrued / week.planned_seconds)
            through_session = max(allocated + 1, min(through_session, total - len(week.sessions) + position + 1))
            row.append(through_session - allocated)
            allocated = through_session
        long_cap = initial_cap if long_peak is None else long_peak + LONG_RUN_STEP_TENTHS
        if week.phase == "Transition de fréquence" and long_peak is not None:
            long_cap = long_peak
        for position, session in enumerate(week.sessions):
            if session.label == "Footing avant la course":
                row[position] = min(row[position], 30)
            else:
                # An easy session also respects the longest-session cap.
                row[position] = min(row[position], max(1, long_cap))
            if session.label == "Sortie longue facile":
                long_peak = max(long_peak or 0, row[position])
        distances.append(tuple(row))
        previous_total = sum(row)
    return distances


def discovery_session(day, intervals):
    steps = " · ".join(
        f"{'Course' if i % 2 == 0 else 'Marche'} {format_seconds(seconds)}"
        for i, seconds in enumerate(intervals)
    )
    return Session(day, "Marche et course", format_seconds(600 + sum(intervals)),
                   f"Marche 5 min · {steps} · Marche 5 min.")


def beginner_variety(day, step, recovery):
    if step < 1 or recovery:
        return Session(day, "Footing facile", "Jusqu’à 30 min", "Cours à un effort qui te permet de parler.")
    if step < 4 or step % 2 == 0:
        return Session(day, "Fartlek doux", "Jusqu’à 30 min",
                       "Si tu cours déjà 30 min en aisance : après 10 min faciles, "
                       "alterne 4 fois 30 s un peu plus vite et 90 s très faciles. Termine tranquillement. "
                       "Sinon, reste en marche-course ou en footing facile.")
    return Session(day, "Intervalles courts contrôlés", "Jusqu’à 30 min",
                   "Si tu cours déjà 30 min en aisance et tolères le fartlek : après 10 min faciles, "
                   "alterne 4 fois 1 min à effort modéré et 2 min faciles. Termine tranquillement. "
                   "Sinon, reste en footing facile.")


def experienced_base_session(day, slot, week, easy, long_cap, timed_goal):
    recovery = week % 4 == 3
    if slot == 2:
        build = min(25, (week - week // 4) * 5)
        duration = min(long_cap, easy + 10 + build - (10 if recovery else 0))
        return Session(day, "Sortie longue facile", f"Jusqu’à {duration} min",
                       "Garde une allure conversationnelle et limite la durée à ce que tes sorties récentes permettent.")
    if slot == 1 and timed_goal and week >= 1 and not recovery:
        repetitions = 3 + min(week // 3, 2)
        return Session(day, "Footing avec accélérations courtes", f"Jusqu’à {easy} min",
                       f"Après un échauffement facile, fais {repetitions} accélérations souples de 20 s, "
                       "avec 1 min facile entre elles, si tu as déjà l’habitude de ces exercices. Sinon, garde le footing.")
    return Session(day, "Footing facile", f"Jusqu’à {max(15, easy - 5) if recovery else easy} min",
                   "Cours à un effort qui te permet de parler.")


def drafted_session(day, slot, last_slot, week, settings, long_cap, taper, specific, target_pace):
    recovery = (week + 1) % 4 == 0
    easy = settings.easy_minutes
    if taper:
        return Session(day, "Footing allégé", f"Jusqu’à {max(10, easy * 2 // 3)} min", "Reste en aisance.")
    if slot == last_slot:
        # No increase in a recovery week, and resume from the prior build, not the reduced load.
        build = week - week // 4 - int(recovery)
        peak = max(settings.long_minutes, long_cap)
        duration = min(peak, settings.long_minutes + min(30, build * settings.progression_minutes))
        if recovery:
            duration = max(easy, duration * 4 // 5)
        return Session(day, "Sortie longue facile", f"Jusqu’à {duration} min",
                       "Reste à un effort conversationnel et réduis la durée si tes sorties récentes le demandent.")
    if slot == 1 and not recovery and week >= settings.quality_after_weeks and specific and target_pace and easy >= 25:
        return Session(day, "Blocs à l’allure cible", f"Jusqu’à {easy} min",
                       f"Si cet effort t’est familier, après 10 min faciles, essaie 3 × 2 min à {target_pace}, "
                       "avec 2 min faciles entre les blocs et 5 min de retour au calme. Sinon, fais un footing facile.",
                       quality_min_tenths=quality_distance_budget(25, target_pace))
    return Session(day, "Footing facile", f"Jusqu’à {max(10, easy - 5) if recovery else easy} min",
                   "Cours à un effort qui te permet de parler.")


def propose_program(level, distance, race_date, *, today, records=None, intent=None, target_seconds=None,
                    draft=None, recent_runs=None, recent_easy_minutes=0,
                    desired_sessions=None, current_sessions=None, weekly_km=None, running_pain=False):
    assessment = assess_goal(level, distance, race_date, today=today)
    if assessment.date_error:
        return ProgramPreview(warning=assessment.date_error)
    if running_pain:
        return ProgramPreview(warning="Séances en pause tant qu’une douleur ou une blessure gêne la course.")
    if assessment.available_days == 0:
        return ProgramPreview(warning="Aucun créneau d’entraînement restant avant la course.")

    beginner = level == "beginner" or (weekly_km is not None and weekly_km < MIN_DISTANCE_KM)
    if beginner:
        draft = None
    starting_frequency = current_sessions if current_sessions is not None else recent_runs
    if starting_frequency == 0:
        starting_frequency = 2
    target_frequency = min(desired_sessions or 3, 3)
    limit = min(target_frequency, starting_frequency or 3)
    schedules = {1: (0,), 2: (0, 4), 3: (0, 2, 4)}
    discovery = [session for week in DISCOVERY[DISCOVERY_START[recent_easy_minutes]:]
                 for session in week] if beginner else []
    discovery_count = (len(discovery) + limit - 1) // limit
    specific_count = ({"5k": 0, "10k": 8, "half": 12, "marathon": 26}[distance]
                      if beginner else SPECIFIC_WEEKS[distance])
    recommended = discovery_count + specific_count
    warning = None
    if assessment.available_days < recommended * 7:
        warning = (
            f"Il reste {assessment.available_days} jours avant la course, pour un repère de "
            f"{recommended} semaines. Le calendrier garde le début de la progression et coupe les séances "
            "qui tomberaient à partir du jour de la course. Cette échéance ne confirme pas que tu seras prêt."
        )

    reference = None
    if not beginner and records:
        valid_records = {key: value for key, value in records.items() if key in RECORD_KM and value}
        if valid_records:
            key = min(valid_records, key=lambda key: abs(RECORD_KM[key] - DISTANCE_KM[distance]))
            reference = (key, valid_records[key])

    # A record informs the starting suggestion, but does not establish current training load.
    easy = 25
    if reference:
        # Approximate time for 5 km at that recorded pace, used only as a bounded duration hint.
        easy = min(40, max(20, round(reference[1] * 5 / (60 * RECORD_KM[reference[0]]))))
    if weekly_km and not beginner:
        # Use volume bands as starting hints instead of inferring pace from mileage.
        easy = min(easy, 20) if weekly_km < 15 else max(easy, 30) if weekly_km >= 30 else easy
    if beginner:
        easy = 30
    long_cap = {"5k": 45, "10k": 65, "half": 105, "marathon": 150}[distance]
    timed_goal = not beginner and reference is not None and (target_seconds is not None or intent == "improve")
    target_pace = None
    if timed_goal and target_seconds and reference[0] == distance and target_seconds < reference[1]:
        seconds = round(target_seconds / DISTANCE_KM[distance])
        if seconds >= 120 and target_seconds >= reference[1] * 0.85:
            target_pace = f"{seconds // 60}:{seconds % 60:02d}/km"
    training_weeks = (assessment.available_days + 6) // 7
    if beginner and distance == "5k":
        specific_count = max(0, training_weeks - discovery_count)
    specific_start = max(discovery_count, training_weeks - specific_count)
    weeks = []
    for index in range(training_weeks):
        start = today + timedelta(weeks=index)
        if (not beginner and limit < target_frequency and index and index % 2 == 0
                and index < training_weeks - 1 and weeks and (weekly_km is None or weekly_km >= 4)):
            old = weeks[-1].sessions
            # Redistribute part of an existing session, preserving the previous week's load.
            shortest = min(range(len(old)), key=lambda i: old[i].planned_seconds)
            durations = [session.planned_seconds for session in old]
            added = min(10 * 60, durations[shortest] // 2)
            durations[shortest] -= added
            durations.insert(len(durations) - 1, added)
            limit += 1
            sessions = tuple(
                Session(start + timedelta(days=offset),
                        "Footing supplémentaire" if slot == len(durations) - 2 else
                        "Sortie longue facile" if len(old) > 1 and slot == len(durations) - 1 else "Footing facile",
                        format_seconds(duration),
                        "Garde un effort conversationnel. Fais la sortie supplémentaire seulement "
                        "si les deux dernières semaines ont été bien tolérées.")
                for slot, (offset, duration) in enumerate(zip(schedules[limit], durations, strict=True))
            )
            weeks.append(ProgramWeek(start, "Transition de fréquence", sessions))
            continue
        offsets = schedules[limit]
        sessions = []
        for slot, offset in enumerate(offsets):
            day = start + timedelta(days=offset)
            if day >= race_date:
                break
            if index < discovery_count and index * limit + slot >= len(discovery):
                break
            if draft is not None:
                taper = index == training_weeks - 1 and assessment.available_days >= recommended * 7
                specific = index >= specific_start
                if taper:
                    phase = "Allègement"
                elif (index + 1) % 4 == 0:
                    phase = "Semaine de récupération"
                else:
                    phase = "Préparation spécifique" if specific else "Construction de l’endurance"
                session = drafted_session(day, slot, len(offsets) - 1, index, draft, long_cap, taper, specific, target_pace)
            elif index < discovery_count:
                phase = "Découverte"
                session = discovery_session(day, discovery[index * limit + slot])
            elif not beginner and index < specific_start:
                phase = "Semaine de récupération" if index % 4 == 3 else "Construction de l’endurance"
                session = experienced_base_session(day, 2 if slot == limit - 1 else slot, index, easy, long_cap, timed_goal)
            elif index < specific_start or specific_count == 0:
                phase = "Endurance facile"
                session = Session(day, "Footing facile", f"Jusqu’à {easy} min",
                                  "Effort conversationnel. Garde un jour de repos entre les sorties.")
            else:
                step = index - specific_start
                taper = (step >= specific_count - 1 and assessment.available_days >= recommended * 7
                         and (not beginner or step > 0))
                phase = "Allègement" if taper else "Préparation spécifique"
                recovery = beginner and not taper and step % 4 == 3
                if taper:
                    session = Session(day, "Footing allégé", f"Jusqu’à {max(15, easy - 10)} min",
                                      "Reste en aisance. Privilégie le repos à l’approche de la course.")
                elif recovery:
                    phase = "Semaine de récupération"
                    session = Session(day, "Footing facile raccourci", f"Jusqu’à {easy - 5} min",
                                      "Garde un effort conversationnel. Cette semaine réduit le volume.")
                elif slot == limit - 1:
                    base = min(30, (specific_start - specific_start // 4) * 5) if not beginner else 0
                    growth = base + (step - step // 4) * 5
                    long = min(long_cap, easy + 5 + growth)
                    if step % 4 == 3:
                        long = max(easy, long - 10)
                    session = Session(day, "Sortie longue facile", f"Jusqu’à {long} min",
                                      "Allonge progressivement si tes sorties récentes le permettent.")
                elif beginner and slot == 1:
                    session = beginner_variety(day, step, step % 4 == 3)
                elif slot == 1 and timed_goal and step >= 2 and step % 4 != 3:
                    if target_pace:
                        count = min(5, 3 + step // 4)
                        instructions = (
                            f"Après 10 min faciles, fais jusqu’à {count} passages de 2 min, "
                            f"séparés par 2 min faciles. L’allure cible de {target_pace} sert de repère "
                            "si l’effort reste contrôlé et si tu pratiques déjà ce type de séance. "
                            "Sinon, ralentis ou reste en footing. Termine par 5 min en aisance."
                        )
                        duration = 10 + 2 * count + 2 * (count - 1) + 5
                        session = Session(day, "Intervalles à l’allure cible", f"Jusqu’à {duration} min", instructions,
                                          quality_min_tenths=quality_distance_budget(duration, target_pace))
                    else:
                        session = Session(day, "Footing avec passages soutenus", f"Jusqu’à {easy} min",
                                          "Si tu pratiques déjà ce type de séance, insère 3 passages de 1 min "
                                          "à effort soutenu contrôlé, séparés par 2 min faciles. Sinon, reste en footing.")
                else:
                    session = Session(day, "Footing facile", f"Jusqu’à {easy} min",
                                      "Cours à un effort qui te permet de parler.")
            sessions.append(session)
        if sessions:
            weeks.append(ProgramWeek(start, phase, tuple(sessions)))
    def before_race(session):
        remaining = (race_date - session.day).days
        if session.label == "Marche et course" and remaining <= 7:
            return Session(session.day, "Marche et course", "20 min",
                           "Marche 5 min, puis alterne 1 min de course facile et 1 min de marche cinq fois. "
                           "Termine par 5 min de marche. Tu peux aussi marcher ou te reposer.", race_window=True)
        if remaining <= RACE_EASY_DAYS:
            return Session(session.day, "Footing avant la course",
                           format_seconds(min(session.planned_seconds, 20 * 60)),
                           "Séance facultative à effort facile. Tu peux la remplacer par du repos.", race_window=True)
        return session

    # Protect the end of both the regular and AI-assisted calendars.
    weeks = [
        replace(week, sessions=tuple(map(before_race, week.sessions)))
        for week in weeks
    ]
    return ProgramPreview(tuple(weeks), warning, reference)
