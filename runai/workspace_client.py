"""Streamlit client for the private runner workspace API."""
from datetime import date
import base64
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from runai.program_revision import decode_plan, encode_plan


def local_profile_path():
    override = os.getenv("RUNAI_LOCAL_PROFILE_FILE")
    if override:
        return Path(override).expanduser()
    config = Path(os.getenv("LOCALAPPDATA") or os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    return config / "RunAI" / "local-profile"


def remember_local_profile(code):
    path = local_profile_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
        temporary.write(code)
    try:
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def load_local_workspace():
    try:
        code = local_profile_path().read_text(encoding="ascii").strip()
    except FileNotFoundError:
        return None
    return restore_workspace(code)


def request_workspace(code, path="", payload=None, *, method=None):
    base = os.getenv("RUNAI_API_URL", "http://127.0.0.1:8000").rstrip("/")
    data = json.dumps(payload, default=str).encode() if payload is not None else None
    request = Request(f"{base}/workspace{path}", data=data, method=method or ("PUT" if data is not None else "GET"),
                      headers={"Authorization": f"Bearer {code}", "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=75 if path == "/revision-proposals" else 15) as response:
            return json.load(response)
    except HTTPError as error:
        try:
            detail = json.load(error).get("detail")
        except (ValueError, TypeError):
            detail = None
        raise OSError(detail if isinstance(detail, str) else "La sauvegarde RunAI est indisponible.") from error


def persist_plan(code, start, weeks, rows, source):
    request_workspace(code, "/plan", encode_plan(start, weeks, rows, source))


def persist_activity(code, day, entry):
    payload = {key: value for key, value in entry.items() if key != "digest"}
    payload["image"] = base64.b64encode(entry["image"]).decode() if entry["image"] else None
    request_workspace(code, f"/activities/{day.isoformat()}", payload)


def restore_workspace(code):
    workspace = request_workspace(code)
    profile = workspace["profile"]
    goal = workspace["goal"]
    answers = {key: profile.get(key) for key in ("level", "weekly_km", "recent_long_km", "current_sessions",
                                               "desired_sessions", "recent_easy_minutes", "running_pain")}
    answers.update(distance=goal["distance"], date=date.fromisoformat(goal["race_date"]),
                   intent=goal.get("intent") or ("target_time" if goal.get("target_seconds") else "finish"),
                   target_seconds=goal.get("target_seconds"), records=profile.get("personal_records_seconds", {}))
    entries = {}
    for day, activity in workspace["activities"].items():
        activity["image"] = base64.b64decode(activity["image"]) if activity["image"] else None
        entries[date.fromisoformat(day)] = activity
    state = dict(runner_id=workspace["id"], resume_code=code, answers=answers, step="review",
                 saved_target_status=goal.get("assessment", {}).get("target_status"), show_program=True,
                 show_home=False, activity_log=entries, program_start=date.fromisoformat(workspace["start"]))
    if plan := workspace["plan"]:
        state.update(active_training_plan=decode_plan(plan), program_start=date.fromisoformat(plan["start"]))
    state["reviewed_weeks"] = set(workspace.get("reviewed_weeks", []))
    return state
