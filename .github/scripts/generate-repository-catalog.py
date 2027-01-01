#!/usr/bin/env python3
"""Generate Catalog API v1 JSON payloads (and legacy repositories.json) for flynn0."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

API_URL = "https://api.github.com"
GRAPHQL_URL = "https://api.github.com/graphql"
OWNER = "flynn0"
API_SPEC_URL = "https://kreier.github.io/catalog/api/v1/openapi.yaml"
SCHEDULE = {"cadence": "monthly", "cron": "14 3 1 * *"}
USER_AGENT = "flynn0-catalog/1.1"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_utc_iso(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", text):
        return text
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def request_json(
    url: str,
    token: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
) -> tuple[Any, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.load(response), response.headers.get("Link", "")
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"GitHub API request failed ({error.code}) for {url}: {detail}"
        ) from error


def linked_page(link_header: str, relation: str) -> str | None:
    for link in link_header.split(","):
        match = re.search(r'<([^>]+)>;\s*rel="([^"]+)"', link.strip())
        if match and match.group(2) == relation:
            return match.group(1)
    return None


def get_owned_public_repositories(token: str) -> list[dict[str, Any]]:
    url: str | None = (
        f"{API_URL}/users/{OWNER}/repos?type=owner&visibility=public"
        "&sort=created&direction=desc&per_page=100"
    )
    repositories: list[dict[str, Any]] = []
    while url:
        page, links = request_json(url, token)
        repositories.extend(repo for repo in page if not repo.get("private"))
        url = linked_page(links, "next")
    return repositories


def count_default_branch_commits(repository: dict[str, Any], token: str) -> int:
    default_branch = urllib.parse.quote(repository.get("default_branch") or "main", safe="")
    url = (
        f"{API_URL}/repos/{urllib.parse.quote(repository['owner']['login'])}/"
        f"{urllib.parse.quote(repository['name'])}/commits?sha={default_branch}&per_page=1"
    )
    try:
        commits, links = request_json(url, token)
    except RuntimeError as error:
        cause = error.__cause__
        if (
            isinstance(cause, urllib.error.HTTPError)
            and cause.code == 409
            and "Git Repository is empty" in str(error)
        ):
            return 0
        raise

    last_page = linked_page(links, "last")
    if last_page:
        query = urllib.parse.parse_qs(urllib.parse.urlparse(last_page).query)
        return int(query["page"][0])

    next_page = linked_page(links, "next")
    if not next_page:
        return len(commits)

    count = len(commits)
    while next_page:
        commits, links = request_json(next_page, token)
        count += len(commits)
        next_page = linked_page(links, "next")
    return count


def fetch_latest_version(repository: dict[str, Any], token: str) -> str | None:
    owner = urllib.parse.quote(repository["owner"]["login"])
    name = urllib.parse.quote(repository["name"])
    try:
        release, _ = request_json(f"{API_URL}/repos/{owner}/{name}/releases/latest", token)
        tag = release.get("tag_name") if isinstance(release, dict) else None
        if isinstance(tag, str) and tag.strip():
            return tag.strip()
    except RuntimeError as error:
        cause = error.__cause__
        if not (isinstance(cause, urllib.error.HTTPError) and cause.code == 404):
            return None

    try:
        tags, _ = request_json(f"{API_URL}/repos/{owner}/{name}/tags?per_page=1", token)
        if isinstance(tags, list) and tags and isinstance(tags[0], dict):
            tag = tags[0].get("name")
            if isinstance(tag, str) and tag.strip():
                return tag.strip()
    except RuntimeError:
        return None
    return None


def compute_top_languages(repos: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for repo in repos:
        lang = repo.get("primary_language")
        if lang:
            counts[lang] = counts.get(lang, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:limit]
    return [
        {
            "name": name,
            "repository_count": count,
            "bytes": None,
            "loc": None,
            "percent": None,
        }
        for name, count in ranked
    ]


def compute_streaks(days_by_date: dict[str, int], today_iso: str) -> tuple[int, int]:
    if not days_by_date:
        return 0, 0
    filtered = sorted(d for d in days_by_date if d <= today_iso)
    if not filtered:
        return 0, 0

    longest = 0
    running = 0
    prev_date: date | None = None
    for ds in filtered:
        cur = date.fromisoformat(ds)
        if days_by_date[ds] > 0:
            running = running + 1 if (prev_date and (cur - prev_date) == timedelta(days=1)) else 1
            longest = max(longest, running)
            prev_date = cur
        else:
            running = 0
            prev_date = None

    today = date.fromisoformat(today_iso)
    cursor = today if days_by_date.get(today_iso, 0) > 0 else today - timedelta(days=1)
    current = 0
    while days_by_date.get(cursor.isoformat(), 0) > 0:
        current += 1
        cursor -= timedelta(days=1)
    return longest, current


def fetch_contributions(
    account_identity: dict[str, Any],
    created_at_iso: str | None,
    token: str,
) -> dict[str, Any] | None:
    now = datetime.now(timezone.utc)
    today_iso = now.date().isoformat()
    from_year = int(created_at_iso[:4]) if created_at_iso else now.year
    to_year = now.year

    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          totalIssueContributions
          totalPullRequestContributions
          totalPullRequestReviewContributions
          totalRepositoryContributions
          restrictedContributionsCount
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """

    years_data: list[dict[str, Any]] = []
    days_by_date: dict[str, int] = {}
    totals = {
        "total_contributions": 0,
        "commit_contributions": 0,
        "issue_contributions": 0,
        "pull_request_contributions": 0,
        "pull_request_review_contributions": 0,
        "repository_contributions": 0,
        "restricted_contributions": 0,
    }

    try:
        for year in range(from_year, to_year + 1):
            body, _ = request_json(
                GRAPHQL_URL,
                token,
                method="POST",
                payload={
                    "query": query,
                    "variables": {
                        "login": OWNER,
                        "from": f"{year}-01-01T00:00:00Z",
                        "to": f"{year}-12-31T23:59:59Z",
                    },
                },
            )
            if body.get("errors"):
                raise RuntimeError(f"GraphQL error for {year}: {body['errors']}")
            user_obj = (body.get("data") or {}).get("user")
            if not user_obj:
                raise RuntimeError(f"No GraphQL user returned for {OWNER}")

            cc = user_obj["contributionsCollection"]
            cal = cc["contributionCalendar"]
            month_totals: dict[str, dict[str, int]] = {}
            year_active_days = 0
            for week in cal.get("weeks") or []:
                for day in week.get("contributionDays") or []:
                    ds = day["date"]
                    if ds > today_iso or ds[:4] != str(year):
                        continue
                    count = int(day["contributionCount"])
                    days_by_date[ds] = count
                    m_entry = month_totals.setdefault(ds[:7], {"total_contributions": 0, "active_days": 0})
                    m_entry["total_contributions"] += count
                    if count > 0:
                        year_active_days += 1
                        m_entry["active_days"] += 1

            total_yr = int(cal.get("totalContributions") or 0)
            commit_yr = int(cc.get("totalCommitContributions") or 0)
            issue_yr = int(cc.get("totalIssueContributions") or 0)
            pr_yr = int(cc.get("totalPullRequestContributions") or 0)
            review_yr = int(cc.get("totalPullRequestReviewContributions") or 0)
            repo_yr = int(cc.get("totalRepositoryContributions") or 0)
            restricted_yr = int(cc.get("restrictedContributionsCount") or 0)

            totals["total_contributions"] += total_yr
            totals["commit_contributions"] += commit_yr
            totals["issue_contributions"] += issue_yr
            totals["pull_request_contributions"] += pr_yr
            totals["pull_request_review_contributions"] += review_yr
            totals["repository_contributions"] += repo_yr
            totals["restricted_contributions"] += restricted_yr

            years_data.append(
                {
                    "year": year,
                    "total_contributions": total_yr,
                    "commit_contributions": commit_yr,
                    "issue_contributions": issue_yr,
                    "pull_request_contributions": pr_yr,
                    "pull_request_review_contributions": review_yr,
                    "repository_contributions": repo_yr,
                    "restricted_contributions": restricted_yr,
                    "active_days": year_active_days,
                    "months": [
                        {
                            "month": mk,
                            "total_contributions": mv["total_contributions"],
                            "active_days": mv["active_days"],
                        }
                        for mk, mv in sorted(month_totals.items())
                    ],
                }
            )
    except Exception as error:
        print(f"Warning: skipping contributions.json: {error}", file=sys.stderr)
        return None

    longest_streak, current_streak = compute_streaks(days_by_date, today_iso)
    return {
        "schema_version": 1,
        "api_spec": API_SPEC_URL,
        "generated_at": utc_now_iso(),
        "account": account_identity,
        "auth_mode": "github_token",
        "has_restricted_contributions": totals["restricted_contributions"] > 0,
        "date_range": {
            "from_year": from_year,
            "to_year": to_year,
            "start_date": min(days_by_date.keys()) if days_by_date else f"{from_year}-01-01",
            "end_date": max(days_by_date.keys()) if days_by_date else today_iso,
        },
        "totals": {
            **totals,
            "active_days": sum(1 for c in days_by_date.values() if c > 0),
            "longest_streak_days": longest_streak,
            "current_streak_days": current_streak,
        },
        "years": years_data,
    }


def derive_site_url(owner: str, repo_name: str) -> str:
    if repo_name.lower() == f"{owner.lower()}.github.io":
        return f"https://{owner}.github.io/"
    return f"https://{owner}.github.io/{repo_name}/"


def build_payloads(token: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None]:
    user, _ = request_json(f"{API_URL}/users/{OWNER}", token)
    created_at = normalize_utc_iso(user.get("created_at"))
    account_identity: dict[str, Any] = {
        "login": user["login"],
        "id": user.get("id"),
        "name": user.get("name") or "Flynn Rider",
        "html_url": user.get("html_url") or f"https://github.com/{OWNER}",
        "catalog_url": f"https://{OWNER}.github.io/catalog/",
        "created_at": created_at,
    }

    repositories = get_owned_public_repositories(token)
    legacy_repos: list[dict[str, Any]] = []
    v1_repos: list[dict[str, Any]] = []

    for repo in repositories:
        commit_count = count_default_branch_commits(repo, token)
        version = fetch_latest_version(repo, token)
        has_pages = bool(repo.get("has_pages"))
        lic_obj = repo.get("license") or {}
        lic_id = lic_obj.get("spdx_id")
        if lic_id in ("", "NOASSERTION"):
            lic_id = None

        legacy_repos.append(
            {
                "name": repo["name"],
                "html_url": repo["html_url"],
                "created_at": normalize_utc_iso(repo.get("created_at")) or utc_now_iso(),
                "size_kb": int(repo.get("size") or 0),
                "commit_count": commit_count,
            }
        )
        v1_repos.append(
            {
                "name": repo["name"],
                "full_name": repo.get("full_name") or f"{OWNER}/{repo['name']}",
                "html_url": repo["html_url"],
                "description": repo.get("description"),
                "default_branch": repo.get("default_branch") or "main",
                "created_at": normalize_utc_iso(repo.get("created_at")) or utc_now_iso(),
                "updated_at": normalize_utc_iso(repo.get("updated_at")),
                "pushed_at": normalize_utc_iso(repo.get("pushed_at")),
                "last_commit_at": normalize_utc_iso(repo.get("pushed_at")),
                "size_kb": int(repo.get("size") or 0),
                "commit_count": commit_count,
                "stars": int(repo.get("stargazers_count") or 0),
                "forks": int(repo.get("forks_count") or 0),
                "open_issues": int(repo.get("open_issues_count") or 0),
                "primary_language": repo.get("language"),
                "languages": [],
                "license": lic_id,
                "version": version,
                "archived": bool(repo.get("archived")),
                "fork": bool(repo.get("fork")),
                "has_pages": has_pages,
                "site_url": derive_site_url(OWNER, repo["name"]) if has_pages else None,
                "status_url": None,
                "pages_stats": None,
                "topics": sorted(str(t) for t in (repo.get("topics") or [])),
                "data_source": "github_api",
            }
        )

    generated_at = utc_now_iso()
    contributions = fetch_contributions(account_identity, created_at, token)

    legacy_payload = {
        "account": OWNER,
        "generated_at": generated_at,
        "repositories": legacy_repos,
    }
    sources = [
        {
            "name": "github_rest_api",
            "url": API_URL,
            "generated_at": generated_at,
            "status": "ok",
            "note": f"Fetched {len(v1_repos)} public owned repositories.",
        },
        {
            "name": "github_graphql_api",
            "url": GRAPHQL_URL,
            "generated_at": generated_at,
            "status": "ok" if contributions else "skipped",
            "note": (
                f"Fetched {len(contributions['years'])} calendar year(s)."
                if contributions
                else "Contributions query unavailable."
            ),
        },
    ]
    v1_payload = {
        "schema_version": 1,
        "api_spec": API_SPEC_URL,
        "generated_at": generated_at,
        "account": account_identity,
        "schedule": SCHEDULE,
        "links": {
            "self": "api/v1/catalog.json",
            "status": "api/v1/status.json",
            "contributions": "api/v1/contributions.json" if contributions else None,
            "accounts": None,
            "openapi": API_SPEC_URL,
        },
        "summary": {
            "public_repositories": len(v1_repos),
            "archived_repositories": sum(1 for r in v1_repos if r["archived"]),
            "fork_repositories": sum(1 for r in v1_repos if r["fork"]),
            "pages_enabled_repositories": sum(1 for r in v1_repos if r["has_pages"]),
            "total_commits_default_branch": sum(r["commit_count"] for r in v1_repos),
            "total_size_kb": sum(r["size_kb"] for r in v1_repos),
            "total_stars": sum(r["stars"] for r in v1_repos),
            "total_forks": sum(r["forks"] for r in v1_repos),
            "total_pages_size_bytes": None,
            "contributions_all_years": (
                contributions["totals"]["total_contributions"] if contributions else None
            ),
            "top_languages": compute_top_languages(v1_repos, limit=10),
        },
        "repositories": v1_repos,
        "sources": sources,
    }
    return legacy_payload, v1_payload, contributions


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{json.dumps(payload, indent=2)}\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Legacy repositories.json path.")
    parser.add_argument("--api-dir", type=Path, help="Directory for Catalog API v1 JSON files.")
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        parser.error("GITHUB_TOKEN is required to query the GitHub API")

    legacy_payload, v1_payload, contributions = build_payloads(token)
    write_json(args.output, legacy_payload)
    if args.api_dir:
        write_json(args.api_dir / "catalog.json", v1_payload)
        if contributions:
            write_json(args.api_dir / "contributions.json", contributions)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
