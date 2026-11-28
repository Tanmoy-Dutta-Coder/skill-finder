from fastapi import APIRouter, HTTPException, Query

from github_search import GitHubRateLimitError, GitHubSearchError, load_agents_config, search_skills, suggest_skills
from ..services.query_understanding import understand

router = APIRouter(prefix="/api")


@router.get("/agents")
async def get_agents():
    return [
        {"id": agent_id, "name": config.get("name", config.get("display_name", agent_id.title())),
         "display_name": config.get("name", config.get("display_name", agent_id.title())),
         "description": config.get("description", ""), "badge_color": config.get("badge_color", "indigo"),
         "icon": config.get("icon", "Sparkles"), "file_patterns": config.get("file_patterns", []),
         "repo_topics": config.get("repo_topics", []), "install_path_hint": config.get("install_path_hint", ""),
         "sample_queries": config.get("sample_queries", [])}
        for agent_id, config in load_agents_config().items()
    ]


@router.get("/search")
async def search_endpoint(
    agent: str = Query(default="all"), q: str = Query(default=""),
    min_stars: int | None = Query(default=None, ge=0),
    updated: str | None = Query(default=None), sort: str = Query(default="relevance"),
    page: int = Query(default=1, ge=1), per_page: int = Query(default=20, ge=1, le=20),
):
    intent = understand(q)
    query = intent["core"]
    if not query:
        raise HTTPException(400, "Enter at least one search term.")
    agent_id = agent.strip().lower()
    if agent_id == "all" and intent.get("agent"):
        agent_id = intent["agent"]
    if agent_id != "all" and agent_id not in load_agents_config():
        raise HTTPException(400, f"Invalid agent. Supported agents: {', '.join(load_agents_config())}")
    try:
        return await search_skills(agent_id, query, synonyms=intent["synonyms"], page=page,
                                   per_page=per_page, min_stars=min_stars,
                                   updated=updated, sort=sort)
    except GitHubRateLimitError as exc:
        raise HTTPException(429, str(exc), headers={"Retry-After": str(exc.retry_after)}) from exc
    except GitHubSearchError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/suggest")
async def suggest_endpoint(q: str = Query(default="", max_length=100), limit: int = Query(default=10, ge=1, le=20)):
    return {"query": q, "suggestions": suggest_skills(q, limit)}
