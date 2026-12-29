#!/usr/bin/env python3
"""Refresh the recently updated public repository list in README.md."""

from __future__ import annotations

import html
import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_ROOT = "https://api.github.com"
README_PATH = Path(__file__).resolve().parents[1] / "README.md"
START_MARKER = "<!-- RECENT_REPOS:START -->"
END_MARKER = "<!-- RECENT_REPOS:END -->"
REPOSITORY_LIMIT = 6
NEXT_LINK_PATTERN = re.compile(r'<([^>]+)>;\s*rel="next"')


def fetch_public_repositories(username: str, token: str | None) -> list[dict[str, Any]]:
    query = urlencode(
        {
            "type": "owner",
            "sort": "pushed",
            "direction": "desc",
            "per_page": 100,
        }
    )
    url: str | None = f"{API_ROOT}/users/{username}/repos?{query}"
    repositories: list[dict[str, Any]] = []
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{username}-profile-readme-updater",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    while url:
        request = Request(url, headers=headers)
        with urlopen(request, timeout=30) as response:
            page = json.load(response)
            if not isinstance(page, list):
                raise ValueError("GitHub API returned an unexpected repository payload")
            repositories.extend(page)
            link_header = response.headers.get("Link", "")
        next_link = NEXT_LINK_PATTERN.search(link_header)
        url = next_link.group(1) if next_link else None

    return repositories


def select_recent_repositories(
    repositories: list[dict[str, Any]], username: str
) -> list[dict[str, Any]]:
    eligible = [
        repository
        for repository in repositories
        if repository.get("name") != username
        and not repository.get("fork")
        and not repository.get("archived")
        and not repository.get("disabled")
        and not repository.get("private")
        and repository.get("pushed_at")
    ]
    eligible.sort(key=lambda repository: repository["pushed_at"], reverse=True)
    return eligible[:REPOSITORY_LIMIT]


def clean_text(value: str) -> str:
    return " ".join(value.split())


def render_repository(repository: dict[str, Any]) -> str:
    name = repository["name"]
    url = repository["html_url"]
    language = repository.get("language")
    pushed_at = repository["pushed_at"][:10]
    metadata = [f"`{language}`"] if language else []
    metadata.append(pushed_at)

    line = f"- **[{name}]({url})** · {' · '.join(metadata)}"
    description = clean_text(repository.get("description") or "")
    if description:
        line += f"<br><sub>{html.escape(description, quote=False)}</sub>"
    return line


def update_readme(repositories: list[dict[str, Any]]) -> bool:
    readme = README_PATH.read_text(encoding="utf-8")
    if readme.count(START_MARKER) != 1 or readme.count(END_MARKER) != 1:
        raise ValueError("README.md must contain each recent-repositories marker once")

    start = readme.index(START_MARKER) + len(START_MARKER)
    end = readme.index(END_MARKER)
    if start > end:
        raise ValueError("README.md recent-repositories markers are out of order")

    rendered = "\n".join(render_repository(repository) for repository in repositories)
    replacement = f"\n{rendered}\n" if rendered else "\n"
    updated = f"{readme[:start]}{replacement}{readme[end:]}"
    if updated == readme:
        return False

    README_PATH.write_text(updated, encoding="utf-8")
    return True


def main() -> int:
    username = os.environ.get("GITHUB_USERNAME", "amazingcoderpro").strip()
    token = os.environ.get("GITHUB_TOKEN")
    try:
        repositories = fetch_public_repositories(username, token)
        recent = select_recent_repositories(repositories, username)
        if not recent:
            raise ValueError("No eligible public repositories were returned")
        changed = update_readme(recent)
    except (HTTPError, URLError, TimeoutError, ValueError, OSError) as error:
        print(f"Failed to refresh README: {error}", file=sys.stderr)
        return 1

    state = "updated" if changed else "already up to date"
    print(f"README {state} with {len(recent)} repositories.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
