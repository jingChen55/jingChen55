#!/usr/bin/env python3
"""Sync recent public GitHub releases, projects, and local notes into README.md."""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
README_PATH = ROOT / "README.md"
NOTES_DIR = ROOT / "notes"
USERNAME = os.environ.get("GITHUB_REPOSITORY_OWNER", "jingChen55")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
DEFAULT_BRANCH = os.environ.get("DEFAULT_BRANCH", "主要")

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(
      first: 30
      privacy: PUBLIC
      isFork: false
      ownerAffiliations: OWNER
      orderBy: { field: PUSHED_AT, direction: DESC }
    ) {
      nodes {
        name
        url
        description
        pushedAt
        isArchived
        primaryLanguage {
          name
        }
        releases(first: 5, orderBy: { field: CREATED_AT, direction: DESC }) {
          nodes {
            name
            tagName
            url
            publishedAt
            isDraft
          }
        }
      }
    }
  }
}
"""


def fetch_github_data() -> list[dict]:
    if not GITHUB_TOKEN:
        raise RuntimeError("GITHUB_TOKEN is required")

    payload = json.dumps(
        {"query": GRAPHQL_QUERY, "variables": {"login": USERNAME}}
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "readme-auto-sync",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL errors: {data['errors']}")

    return data["data"]["user"]["repositories"]["nodes"]


def format_date(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    return iso_str[:10]


def build_recent_releases(repos: list[dict], limit: int = 6) -> str:
    releases: list[dict] = []
    for repo in repos:
        for rel in repo.get("releases", {}).get("nodes", []):
            if rel.get("isDraft"):
                continue
            releases.append(
                {
                    "repo_name": repo["name"],
                    "tag": rel["tagName"],
                    "title": (rel.get("name") or "").strip(),
                    "url": rel["url"],
                    "published_at": rel.get("publishedAt") or "",
                }
            )

    releases.sort(key=lambda item: item["published_at"], reverse=True)
    if not releases:
        return "_No public releases yet._"

    lines = []
    for rel in releases[:limit]:
        date_str = format_date(rel["published_at"])
        title = rel["title"]
        if title and title != rel["tag"]:
            desc = f" — {title}"
        else:
            desc = ""
        lines.append(
            f"- [**{rel['repo_name']}** `{rel['tag']}`]({rel['url']}){desc} *({date_str})*"
        )
    return "\n".join(lines)


def build_recent_projects(repos: list[dict], limit: int = 6) -> str:
    items = []
    for repo in repos:
        if repo["name"].lower() == USERNAME.lower() or repo.get("isArchived"):
            continue
        items.append(repo)

    if not items:
        return "_No public repositories yet._"

    lines = []
    for repo in items[:limit]:
        lang = (repo.get("primaryLanguage") or {}).get("name")
        lang_badge = f" (`{lang}`)" if lang else ""
        desc = (repo.get("description") or "").strip()
        desc_part = f" — {desc}" if desc else ""
        date_str = format_date(repo.get("pushedAt"))
        lines.append(
            f"- [**{repo['name']}**]({repo['url']}){lang_badge}{desc_part} *(Updated {date_str})*"
        )
    return "\n".join(lines)


def get_file_git_date(path: Path) -> str:
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", path.name)
    if match:
        return match.group(1)
    try:
        out = subprocess.check_output(
            ["git", "log", "-1", "--format=%cs", "--", str(path)],
            cwd=ROOT,
            text=True,
        ).strip()
        if out:
            return out
    except Exception:
        pass
    return ""


def extract_note_title(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            return stripped.lstrip("#").strip()
    return path.stem


def build_recent_notes(limit: int = 6) -> str:
    if not NOTES_DIR.exists():
        return "_Add Markdown files to `notes/` to publish notes here automatically._"

    entries = []
    for md_file in NOTES_DIR.glob("*.md"):
        if md_file.name.lower() == "readme.md":
            continue
        title = extract_note_title(md_file)
        date_str = get_file_git_date(md_file)
        encoded_branch = quote(DEFAULT_BRANCH, safe="")
        encoded_name = quote(md_file.name, safe="")
        url = f"https://github.com/{USERNAME}/{USERNAME}/blob/{encoded_branch}/notes/{encoded_name}"
        entries.append((date_str, md_file.name, title, url))

    entries.sort(key=lambda item: (item[0], item[1]), reverse=True)
    if not entries:
        return "_Add Markdown files to `notes/` to publish notes here automatically._"

    lines = []
    for date_str, _, title, url in entries[:limit]:
        date_part = f" *({date_str})*" if date_str else ""
        lines.append(f"- [{title}]({url}){date_part}")
    return "\n".join(lines)


def replace_section(content: str, marker: str, body: str) -> str:
    pattern = re.compile(
        rf"(<!-- {re.escape(marker)} starts -->).*?(<!-- {re.escape(marker)} ends -->)",
        re.DOTALL,
    )
    replacement = f"\\1\n{body}\n\\2"
    new_content, count = pattern.subn(replacement, content)
    if count == 0:
        raise RuntimeError(f"Marker '{marker}' not found in README.md")
    return new_content


def main() -> None:
    repos = fetch_github_data()
    readme = README_PATH.read_text(encoding="utf-8")

    readme = replace_section(readme, "recent_releases", build_recent_releases(repos))
    readme = replace_section(readme, "recent_projects", build_recent_projects(repos))
    readme = replace_section(readme, "recent_notes", build_recent_notes())

    README_PATH.write_text(readme, encoding="utf-8")
    print("README.md updated successfully.")


if __name__ == "__main__":
    main()
