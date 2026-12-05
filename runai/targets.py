"""Compare a target only with a record over the same distance."""


def target_record_error(level, distance, target_seconds, records, *, intent=None):
    record = records.get(distance)
    if intent == "target_time" or level != "experienced" or target_seconds is None or record is None:
        return None
    if target_seconds >= record:
        hours, remainder = divmod(record, 3600)
        minutes, seconds = divmod(remainder, 60)
        return (
            f"Ton record sur cette distance est de {hours} h {minutes:02d} min {seconds:02d} s. "
            "Choisis un chrono strictement plus rapide pour viser une amélioration."
        )
    return None
