"""Checks shared by the onboarding form and API."""


def baseline_error(weekly_km, current_sessions, recent_easy_minutes):
    if weekly_km is None:
        return None
    if current_sessions is not None and (weekly_km == 0) != (current_sessions == 0):
        return "Vérifie le kilométrage et la fréquence sur les mêmes quatre dernières semaines."
    if weekly_km == 0 and recent_easy_minutes:
        return "Tu as indiqué 0 km sur les quatre dernières semaines. Vérifie la durée courue en continu sur cette même période."
    return None
