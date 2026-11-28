"""Live GitHub search and in-memory ranking for SkillFinder."""
import asyncio
import json
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from cachetools import TTLCache
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(ROOT_DIR / ".env")
GITHUB_API_BASE = "https://api.github.com"
CACHE_TTL = 600
_search_cache: TTLCache = TTLCache(maxsize=500, ttl=CACHE_TTL)
_CONFIG_PATH = BASE_DIR / "app" / "config"
_RANKING_PATH = _CONFIG_PATH / "ranking_config.json"


class GitHubRateLimitError(Exception):
    def __init__(self, message: str, retry_after: int = 60):
        super().__init__(message)
        self.retry_after = retry_after


class GitHubSearchError(Exception):
    pass


def load_agents_config() -> dict[str, Any]:
    path = BASE_DIR / "agents_config.json"
    with path.open(encoding="utf-8") as source:
        data = json.load(source)
    return data.get("agents", data)


def _load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as source:
        return json.load(source)


def _headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "SkillFinder/1.0"}
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = token if token.lower().startswith(("bearer ", "token ")) else f"Bearer {token}"
    return headers


def _retry_after(response: httpx.Response) -> int:
    value = response.headers.get("Retry-After")
    if value:
        try:
            return max(1, int(value))
        except ValueError:
            pass
    reset = response.headers.get("X-RateLimit-Reset")
    if reset:
        try:
            return max(1, int(reset) - int(time.time()))
        except ValueError:
            pass
    return 60


async def _request_search(client: httpx.AsyncClient, endpoint: str, query: str) -> list[dict[str, Any]]:
    if not query.strip():
        return []
    try:
        response = await client.get(f"{GITHUB_API_BASE}/search/{endpoint}",
                                    params={"q": query, "per_page": 100, "sort": "stars", "order": "desc"},
                                    headers=_headers())
    except httpx.RequestError as exc:
        raise GitHubSearchError(f"Network error contacting GitHub {endpoint} search: {exc}") from exc
    if response.status_code in (403, 429):
        retry = _retry_after(response)
        raise GitHubRateLimitError(f"GitHub rate limit reached. Retry after {retry} seconds.", retry)
    if response.status_code == 422:
        return []
    if response.status_code == 401:
        if endpoint == "code":
            raise GitHubSearchError("GitHub code search requires a valid GITHUB_TOKEN in backend/.env.")
        raise GitHubSearchError("GitHub rejected the token. Check GITHUB_TOKEN in backend/.env.")
    if response.status_code >= 400:
        raise GitHubSearchError(f"GitHub {endpoint} search failed ({response.status_code}): {response.text[:300]}")
    return response.json().get("items", [])


def _age_days(value: str | None) -> int | None:
    if not value:
        return None


def _matches_updated(value: str | None, updated: str) -> bool:
    age = _age_days(value)
    if updated == "unknown":
        return age is None
    if age is None:
        return False
    if updated == "30d":
        return age <= 30
    if updated == "1y":
        return age <= 365
    if updated == "2y":
        return age <= 730
    if updated == "older":
        return age > 730
    return True
    try:
        updated = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        return max(0, (datetime.now(timezone.utc) - updated.astimezone(timezone.utc)).days)
    except (ValueError, TypeError):
        return None


def _repo_record(item: dict[str, Any], agent: str, matched_file: str = "") -> dict[str, Any] | None:
    repo = item.get("repository", item)
    repo_id = repo.get("id")
    url = repo.get("html_url")
    if not repo_id or not url:
        return None
    owner = repo.get("owner") or {}
    return {"id": repo_id, "agent": agent, "category": None, "name": repo.get("name", ""),
            "owner": owner.get("login", ""), "description": repo.get("description") or "",
            "stars": int(repo.get("stargazers_count") or 0), "forks": int(repo.get("forks_count") or 0),
            "last_updated": repo.get("updated_at") or "", "archived": bool(repo.get("archived")),
            "html_url": url, "topics": repo.get("topics") or [],
            "matched_files": [item["path"]] if matched_file and item.get("path") else [], "score": 0.0,
            "why_matched": [], "score_breakdown": {}}


def _keyword_score(repo: dict[str, Any], keywords: str, synonyms: list[str]) -> float:
    terms = set(re.findall(r"[\w.-]+", f"{keywords} {' '.join(synonyms)}".lower()))
    if not terms:
        return 0.0
    corpus = " ".join([repo["name"], repo["description"], " ".join(repo["topics"]), " ".join(repo["matched_files"])]).lower()
    return sum(1 for term in terms if term in corpus) / len(terms)


def _rank(repo: dict[str, Any], keywords: str, synonyms: list[str], requested_agent: str,
          config: dict[str, Any]) -> None:
    weights = config["weights"]
    normalization = config["normalization"]
    text = _keyword_score(repo, keywords, synonyms)
    stars = min(1.0, math.log1p(repo["stars"]) / math.log1p(max(1, normalization["stars_log_max"])))
    age = _age_days(repo["last_updated"])
    recency = math.exp(-math.log(2) * age / max(1, normalization["recency_half_life_days"])) if age is not None else 0.0
    agent_match = float(requested_agent != "all" and repo["agent"] == requested_agent)
    parts = {"keyword_match": text, "log_scaled_stars": stars, "recency": recency, "agent_match": agent_match}
    score = sum(weights[name] * parts[name] for name in weights)
    if repo["archived"]:
        score = max(0.0, score - float(config["penalties"]["archived"]))
        repo["why_matched"].append("Archived repository penalty applied")
    if text:
        repo["why_matched"].append(f"Keyword match: {text:.0%}")
    if repo["stars"]:
        repo["why_matched"].append(f"Popularity: {repo['stars']:,} stars")
    if agent_match:
        repo["why_matched"].append(f"Agent matches {requested_agent}")
    repo["score"] = round(score, 6)
    repo["score_breakdown"] = parts


def suggest_skills(query: str, limit: int = 10) -> list[dict[str, Any]]:
    synonyms = _load_json(_CONFIG_PATH / "synonyms.json")
    query = " ".join(query.lower().split())
    matches = []
    for term, values in synonyms.items():
        options = [values] if isinstance(values, str) else values if isinstance(values, list) else []
        for value in options:
            if query and (term.lower().startswith(query) or str(value).lower().startswith(query)):
                matches.append({"text": str(value), "type": "tag", "count": 1})
    return matches[:limit]


async def search_skills(agent: str, keywords: str, *, synonyms: list[str] | None = None,
                        page: int = 1, per_page: int = 20,
                        min_stars: int | None = None, updated: str | None = None,
                        sort: str = "relevance") -> dict[str, Any]:
    synonyms = synonyms or []
    normalized = " ".join(keywords.lower().split())
    cache_key = (agent, normalized)
    agents = load_agents_config()
    selected = list(agents) if agent == "all" else [agent]
    unknown = [value for value in selected if value not in agents]
    if unknown:
        raise ValueError(f"Unknown agent '{unknown[0]}'. Supported agents: {', '.join(agents)}")
    if cache_key not in _search_cache:
        config = _load_json(_RANKING_PATH)
        search_terms = normalized
        jobs: list[tuple[str, str, str]] = []
        for agent_id in selected:
            agent_config = agents[agent_id]
            topics = agent_config.get("repo_topics", [])
            repo_query = f"topic:{topics[0]} {search_terms}" if topics else search_terms
            jobs.append((agent_id, "repositories", repo_query.strip()))
            patterns = agent_config.get("file_patterns", [])
            if patterns:
                jobs.append((agent_id, "code", f"filename:{patterns[0]} {search_terms}".strip()))
        async with httpx.AsyncClient(timeout=20.0) as client:
            responses = await asyncio.gather(*(_request_search(client, endpoint, query)
                                                for _, endpoint, query in jobs), return_exceptions=True)
        results: dict[int, dict[str, Any]] = {}
        errors = [result for result in responses if isinstance(result, Exception)]
        rate_errors = [error for error in errors if isinstance(error, GitHubRateLimitError)]
        for (agent_id, endpoint, _), items in zip(jobs, responses):
            if isinstance(items, Exception):
                continue
            for item in items:
                record = _repo_record(item, agent_id, endpoint == "code")
                if not record:
                    continue
                record["install_path"] = agents[agent_id].get("install_path_hint", "")
                existing = results.get(record["id"])
                if existing:
                    existing["matched_files"] = sorted(set(existing["matched_files"] + record["matched_files"]))
                    existing["topics"] = sorted(set(existing["topics"] + record["topics"]))
                    if record["stars"] > existing["stars"]:
                        for key in ("stars", "last_updated", "description", "archived"):
                            existing[key] = record[key]
                else:
                    results[record["id"]] = record
        if not results and errors:
            if rate_errors:
                raise rate_errors[0]
            raise GitHubSearchError(str(errors[0]))
        for record in results.values():
            _rank(record, normalized, synonyms, agent, config)
        _search_cache[cache_key] = list(results.values())
    ranked = list(_search_cache[cache_key])
    candidate_count = len(ranked)
    if min_stars is not None:
        ranked = [result for result in ranked if result["stars"] >= min_stars]
    if updated:
        ranked = [result for result in ranked if _matches_updated(result["last_updated"], updated)]
    if sort == "stars":
        ranked.sort(key=lambda result: (result["stars"], result["score"]), reverse=True)
    elif sort == "recent":
        ranked.sort(key=lambda result: (result["last_updated"], result["score"]), reverse=True)
    else:
        ranked.sort(key=lambda result: (result["score"], result["stars"]), reverse=True)
    start = (page - 1) * per_page
    response = {"agent": agent, "keywords": normalized.split(),
                "query": {"core": normalized, "synonyms": synonyms, "category": None, "agent": None},
                "count": len(ranked), "total_count": len(ranked), "candidate_count": candidate_count,
                "page": page, "per_page": per_page,
                "suggestions": [], "results": ranked[start:start + per_page]}
    if not ranked:
        response["suggestions"] = [item["text"] for item in suggest_skills(normalized, 4)]
    return response
