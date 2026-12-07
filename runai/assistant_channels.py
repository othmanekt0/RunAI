"""Shared local assistant operations for messaging and MCP."""
from functools import lru_cache

from runai.preparation import local_today
from runai.program_revision import closed_week_index, decode_plan, plan_fingerprint
from runai.workspace_client import local_profile_path, request_workspace


def local_code():
    try:
        return local_profile_path().read_text(encoding="ascii").strip()
    except (OSError, ValueError) as error:
        raise OSError("Crée d’abord ton profil dans RunAI.") from error


def activities_of(workspace, limit=20):
    return [{"day": day, **{key: activity.get(key) for key in ("distance", "duration", "extra_seconds", "effort")}}
            for day, activity in sorted(workspace["activities"].items(), reverse=True)[:limit]]


def kpis_of(workspace, today=None):
    today = (today or local_today()).isoformat()
    active = workspace.get("plan") or {}
    due = {session["day"] for week in active.get("weeks", []) for session in week["sessions"] if session["day"] <= today}
    actual = {day: activity for day, activity in workspace["activities"].items() if day <= today}
    return {"due": len(due), "completed": len(due & actual.keys()), "activities": len(actual),
            "distance_km": round(sum(item.get("distance") or 0 for item in actual.values()), 2),
            "duration_seconds": sum(item["duration"] * 60 + item.get("extra_seconds", 0) for item in actual.values())}


def propose_from_workspace(code, workspace, reports):
    plan = workspace.get("plan")
    if not plan:
        raise ValueError("Aucun plan actif.")
    weeks, _, _ = decode_plan(plan)
    today = local_today()
    index = closed_week_index(weeks, today)
    if index is None:
        raise ValueError("Aucune semaine terminée à adapter.")
    return request_workspace(code, "/revision-proposals",
                             {"base": plan_fingerprint(plan), "week": weeks[index].start, "cutoff": today,
                              "reports": reports}, method="POST")


@lru_cache(maxsize=1)
def search_engine():
    from runai.document_search import DocumentSearch
    return DocumentSearch(semantic=True)


@lru_cache(maxsize=1)
def sourced_chain():
    from langchain_core.runnables import RunnableLambda
    from runai.sourced_answer import answer_question

    def retrieve(question):
        return {"question": question, "passages": search_engine().search(question)}

    def answer(context):
        response, sources = answer_question(context["question"], context["passages"])
        return {"answer": response,
                "sources": [{key: passage[key] for key in ("title", "url", "page")} for passage in sources]}

    return RunnableLambda(retrieve) | RunnableLambda(answer)


def sourced_question(question):
    if not question.strip() or len(question) > 300:
        raise ValueError("Écris une question de 1 à 300 caractères.")
    return sourced_chain().invoke(question)


def check_assistant():
    """Build the configured index and verify one real sourced answer."""
    search_engine()
    reply = sourced_question("Que prévoit la première séance de la semaine 2 du programme NHS ?")
    if not any(source["page"] == 1 and "Couch to 5K" in source["title"] for source in reply["sources"]):
        raise ValueError("La question de contrôle n’a pas produit la citation NHS attendue.")
