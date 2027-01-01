#!/usr/bin/env python3
"""Generate static metadata for flynn0's public repositories."""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


API_URL = "https://api.github.com"
OWNER = "flynn0"


def get_json(url, token):
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "flynn0-catalog",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response), response.headers.get("Link", "")
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"GitHub API request failed ({error.code}) for {url}: {detail}"
        ) from error


def linked_page(link_header, relation):
    for link in link_header.split(","):
        match = re.search(r'<([^>]+)>;\s*rel="([^"]+)"', link.strip())
        if match and match.group(2) == relation:
            return match.group(1)
    return None


def get_owned_public_repositories(token):
    url = (
        f"{API_URL}/users/{OWNER}/repos?type=owner&visibility=public"
        "&sort=created&direction=desc&per_page=100"
    )
    repositories = []
    while url:
        page, links = get_json(url, token)
        repositories.extend(repository for repository in page if not repository["private"])
        url = linked_page(links, "next")
    return repositories


def count_default_branch_commits(repository, token):
    url = (
        f"{API_URL}/repos/{urllib.parse.quote(repository['owner']['login'])}/"
        f"{urllib.parse.quote(repository['name'])}/commits?per_page=1"
    )
    try:
        commits, links = get_json(url, token)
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
        commits, links = get_json(next_page, token)
        count += len(commits)
        next_page = linked_page(links, "next")
    return count


def build_catalog(token):
    repositories = get_owned_public_repositories(token)
    catalog = []
    for repository in repositories:
        catalog.append(
            {
                "name": repository["name"],
                "html_url": repository["html_url"],
                "created_at": repository["created_at"],
                "size_kb": repository["size"],
                "commit_count": count_default_branch_commits(repository, token),
            }
        )
    return {
        "account": OWNER,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repositories": catalog,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        parser.error("GITHUB_TOKEN is required to query the GitHub API")

    catalog = build_catalog(token)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(f"{json.dumps(catalog, indent=2)}\n", encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
