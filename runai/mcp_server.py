"""RunAI MCP server for a locally trusted host, over stdio."""
from uuid import UUID

from mcp.server.fastmcp import Context, FastMCP
from pydantic import BaseModel

from runai.assistant_channels import activities_of, kpis_of, local_code, propose_from_workspace, sourced_question
from runai.workspace_client import request_workspace

mcp = FastMCP("RunAI")


@mcp.tool()
def get_runner_profile() -> dict:
    """Return the locally configured runner profile and race goal."""
    workspace = request_workspace(local_code())
    return {"profile": workspace["profile"], "goal": workspace["goal"]}


@mcp.tool()
def get_active_plan() -> dict:
    """Return the active plan and its sessions."""
    return request_workspace(local_code())["plan"] or {}


@mcp.tool()
def get_activity_history() -> list[dict]:
    """Return the latest activity measurements without attached images."""
    return activities_of(request_workspace(local_code()))


@mcp.tool()
def get_preparation_kpis() -> dict:
    """Return recorded volume and planned-session adherence."""
    return kpis_of(request_workspace(local_code()))


@mcp.tool()
def ask_sourced_question(question: str) -> dict:
    """Answer from the reviewed corpus and return source references."""
    return sourced_question(question)


@mcp.tool()
def propose_plan_revision(reports: dict[str, str]) -> dict:
    """Build a reviewable draft; reports maps missing activity dates to confirmed outcomes."""
    code = local_code()
    return propose_from_workspace(code, request_workspace(code), reports)


class Approval(BaseModel):
    confirm: bool


@mcp.tool()
async def apply_plan_revision(draft_id: UUID, ctx: Context) -> dict:
    """Apply the specified draft only if the MCP host obtains direct human confirmation."""
    code = local_code()
    draft = request_workspace(code, f"/revision-proposals/{draft_id}")
    current = request_workspace(code)["plan"]
    summary = []
    for index, (before, after) in enumerate(zip(current["weeks"], draft["plan"]["weeks"], strict=True)):
        original_rows = current["distance_rows"]
        revised_rows = draft["plan"]["distance_rows"]
        if before == after and (original_rows is None or original_rows[index] == revised_rows[index]):
            continue
        if original_rows is not None:
            load = f"{sum(original_rows[index]) / 10:g} → {sum(revised_rows[index]) / 10:g} km"
        else:
            load = "durées des séances réduites"
        summary.append(f"{before['start']} · {load}")
    if not summary:
        return {"decision": "unchanged"}
    result = await ctx.elicit(
        f"Appliquer la proposition RunAI {draft_id} ? {draft['proposal']['reason']} "
        + " ; ".join(summary), Approval,
    )
    if result.action != "accept" or not result.data.confirm:
        return {"decision": "unchanged"}
    return request_workspace(code, f"/revision-proposals/{draft_id}/decision", {"accept": True}, method="POST")


if __name__ == "__main__":
    mcp.run(transport="stdio")
