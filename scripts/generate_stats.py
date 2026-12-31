#!/usr/bin/env python3
"""Generate dark & light GitHub stats and language DNA SVG cards for joydeep-pm."""

from __future__ import annotations

import argparse
import html
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    followers { totalCount }
    starredRepositories { totalCount }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalRepositoryContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionCount
            date
          }
        }
      }
    }
    repositories(first: 100, isFork: false, ownerAffiliations: OWNER) {
      totalCount
      nodes {
        name
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
      }
    }
    recentPushed: repositories(first: 10, isFork: false, privacy: PUBLIC, ownerAffiliations: OWNER, orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes {
        name
        description
        url
        pushedAt
        primaryLanguage { name }
      }
    }
    recentStarred: starredRepositories(first: 6, orderBy: {field: STARRED_AT, direction: DESC}) {
      edges {
        starredAt
        node {
          nameWithOwner
          description
          url
          stargazerCount
          primaryLanguage { name }
        }
      }
    }
  }
}
"""


def fetch_github_data(login: str, token: str) -> dict:
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": login}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "joydeep-pm-profile-stats",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL errors: {data['errors']}")
    return data


def compute_streaks(weeks: list[dict]) -> tuple[int, int]:
    days = []
    for w in weeks:
        for d in w["contributionDays"]:
            days.append((d["date"], d["contributionCount"]))
    days.sort(key=lambda x: x[0])

    longest = 0
    run = 0
    for _, count in days:
        if count > 0:
            run += 1
            longest = max(longest, run)
        else:
            run = 0

    # Current streak: allow today to be 0 if day hasn't finished yet
    current = 0
    idx = len(days) - 1
    if idx >= 0 and days[idx][1] == 0:
        idx -= 1
    while idx >= 0 and days[idx][1] > 0:
        current += 1
        idx -= 1
    return current, longest


def render_svg(metrics: dict, dark: bool) -> str:
    if dark:
        bg = "#0D1117"
        panel = "#111827"
        border = "#1F2937"
        title_col = "#F8FAFC"
        sub_col = "#94A3B8"
        val_col = "#F8FAFC"
        gold = "#FBBF24"
        blue = "#60A5FA"
        track = "#1E293B"
        bar_zero = "#1E293B"
        bar_low = "#1D4ED8"
        bar_mid = "#3B82F6"
        bar_high = "#FBBF24"
    else:
        bg = "#FAF9F6"
        panel = "#FFFFFF"
        border = "#E2E8F0"
        title_col = "#0F172A"
        sub_col = "#64748B"
        val_col = "#0F172A"
        gold = "#B45309"
        blue = "#2563EB"
        track = "#E2E8F0"
        bar_zero = "#E2E8F0"
        bar_low = "#93C5FD"
        bar_mid = "#3B82F6"
        bar_high = "#D97706"

    # Weekly sparkline bars (up to 52 weeks)
    week_totals = metrics["week_totals"][-52:]
    max_w = max(week_totals) if week_totals else 1
    max_w = max(max_w, 1)
    bars_svg = []
    bar_w = 7.2
    gap = 2.6
    start_x = 44
    base_y = 216
    max_h = 40
    for i, wt in enumerate(week_totals):
        h = 3 if wt == 0 else max(5, round((wt / max_w) * max_h))
        x = start_x + i * (bar_w + gap)
        y = base_y - h
        if wt == 0:
            col = bar_zero
        elif wt < max_w * 0.33:
            col = bar_low
        elif wt < max_w * 0.7:
            col = bar_mid
        else:
            col = bar_high
        bars_svg.append(f'<rect x="{x:.1f}" y="{y}" width="{bar_w}" height="{h}" rx="2" fill="{col}"/>')

    # Stacked language bar
    langs = metrics["languages"][:6]
    total_bytes = sum(l["size"] for l in langs) or 1
    bar_x = 640
    bar_y = 78
    bar_total_w = 516
    cur_x = bar_x
    seg_svg = []
    legend_svg = []

    for idx, lang in enumerate(langs):
        pct = (lang["size"] / total_bytes) * 100
        w = (lang["size"] / total_bytes) * bar_total_w
        if idx == len(langs) - 1:
            w = (bar_x + bar_total_w) - cur_x
        seg_svg.append(
            f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{max(w, 2):.2f}" height="12" fill="{lang["color"]}"/>'
        )
        cur_x += w

        col_idx = idx % 2
        row_idx = idx // 2
        lx = 640 + col_idx * 265
        ly = 118 + row_idx * 34
        name_esc = html.escape(lang["name"])
        legend_svg.append(
            f'<circle cx="{lx + 6}" cy="{ly - 4}" r="5" fill="{lang["color"]}"/>'
            f'<text x="{lx + 20}" y="{ly}" fill="{val_col}" font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif" font-size="13.5" font-weight="600">{name_esc}</text>'
            f'<text x="{lx + 235}" y="{ly}" text-anchor="end" fill="{sub_col}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12.5">{pct:.1f}%</text>'
        )

    updated = metrics["updated_at"]
    return f"""<svg width="1200" height="250" viewBox="0 0 1200 250" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <clipPath id="langBarClip">
      <rect x="640" y="78" width="516" height="12" rx="6"/>
    </clipPath>
  </defs>

  <rect width="1200" height="250" rx="14" fill="{bg}"/>

  <!-- Left Panel: Engineering Pulse -->
  <rect x="16" y="16" width="572" height="218" rx="12" fill="{panel}" stroke="{border}"/>
  <text x="44" y="48" fill="{title_col}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif" font-size="16" font-weight="700">Engineering Pulse (12M)</text>
  <text x="560" y="48" text-anchor="end" fill="{sub_col}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">Updated {updated}</text>

  <!-- 4 Stat KPIs -->
  <text x="44" y="92" fill="{gold}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif" font-size="28" font-weight="800">{metrics['total_contributions']}</text>
  <text x="44" y="112" fill="{sub_col}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif" font-size="12">Total Contributions</text>

  <text x="184" y="92" fill="{blue}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif" font-size="28" font-weight="800">{metrics['commits']}</text>
  <text x="184" y="112" fill="{sub_col}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif" font-size="12">Public Commits</text>

  <text x="324" y="92" fill="{val_col}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif" font-size="28" font-weight="800">{metrics['longest_streak']}d</text>
  <text x="324" y="112" fill="{sub_col}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif" font-size="12">Longest Streak</text>

  <text x="454" y="92" fill="{val_col}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif" font-size="28" font-weight="800">{metrics['own_repos']}</text>
  <text x="454" y="112" fill="{sub_col}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif" font-size="12">Original Repos</text>

  <!-- Secondary row -->
  <text x="44" y="148" fill="{sub_col}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">
    Current streak: {metrics['current_streak']}d  ·  PRs: {metrics['prs']}  ·  Starred repos: {metrics['starred']}
  </text>

  <!-- 52-week contribution sparkline -->
  {''.join(bars_svg)}

  <!-- Right Panel: Language DNA -->
  <rect x="612" y="16" width="572" height="218" rx="12" fill="{panel}" stroke="{border}"/>
  <text x="640" y="48" fill="{title_col}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif" font-size="16" font-weight="700">Language DNA (Original Repos)</text>
  <text x="1156" y="48" text-anchor="end" fill="{sub_col}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">By codebase size</text>

  <rect x="640" y="78" width="516" height="12" rx="6" fill="{track}"/>
  <g clip-path="url(#langBarClip)">
    {''.join(seg_svg)}
  </g>

  {''.join(legend_svg)}
</svg>
"""


FALLBACK_DESCRIPTIONS = {
    "optimizer-website": "Web companion for Vaco (Card Co-Pilot) — compare Indian credit card rewards in the browser",
    "Redesigned-portfolio-website": "Personal portfolio, fintech case studies, and threads at joydeepsarkar.me",
    "my-lenny-graph": "Interactive PM philosophy discovery quiz built from 295 episodes of Lenny's Podcast",
    "lenny-mcp-server": "MCP server indexing frameworks and insights from Lenny's Podcast for Claude Code",
    "Daily_Brief": "Automated 10 AM IST content aggregation engine synthesizing ~40 sources",
    "personal-wiki": "File-first personal wiki builder syncing Markdown notes, Notion, and X bookmarks",
    "Portfolio-Tracker": "Indian Thematic Market Tracker modeling 2,486 stocks across 26 themes & 175 micro-clusters",
    "Product-Council": "Multi-persona AI Product Council with vector-search citation and source attribution",
    "product-command-center": "Core Lending executive operating room tracking execution posture and quarter risk",
    "x-harvester": "X/Twitter bookmarks ingestion pipeline syncing saved threads into Notion & MCP",
    "Voice-Journal": "Mobile-first Expo voice journaling app turning spoken notes into a searchable memory log",
}


def update_readme_activity(readme_path: Path, user: dict, login: str) -> bool:
    content = readme_path.read_text(encoding="utf-8")
    start_marker = "<!-- LIVE-ACTIVITY:START -->"
    end_marker = "<!-- LIVE-ACTIVITY:END -->"
    if start_marker not in content or end_marker not in content:
        return False

    recent_repos = [
        r for r in user.get("recentPushed", {}).get("nodes", [])
        if r["name"] != login
    ][:4]
    recent_stars = [
        e["node"] for e in user.get("recentStarred", {}).get("edges", [])
    ][:4]

    shipped_items = []
    for r in recent_repos:
        desc = (r.get("description") or FALLBACK_DESCRIPTIONS.get(r["name"]) or "Active build").strip()
        if len(desc) > 95:
            desc = desc[:92].rstrip() + "..."
        lang = (r.get("primaryLanguage") or {}).get("name")
        lang_tag = f" <code>{html.escape(lang)}</code>" if lang else ""
        date_str = (r.get("pushedAt") or "")[:10]
        shipped_items.append(
            f'<li><a href="{html.escape(r["url"])}"><strong>{html.escape(r["name"])}</strong></a>{lang_tag} · <sub>{date_str}</sub><br/><sub>{html.escape(desc)}</sub></li>'
        )

    starred_items = []
    for s in recent_stars:
        desc = (s.get("description") or "Curated open-source pick").strip()
        if len(desc) > 95:
            desc = desc[:92].rstrip() + "..."
        lang = (s.get("primaryLanguage") or {}).get("name")
        lang_tag = f" <code>{html.escape(lang)}</code>" if lang else ""
        stars_cnt = f"{s.get('stargazerCount', 0):,}"
        starred_items.append(
            f'<li><a href="{html.escape(s["url"])}"><strong>{html.escape(s["nameWithOwner"])}</strong></a>{lang_tag} · <sub>★ {stars_cnt}</sub><br/><sub>{html.escape(desc)}</sub></li>'
        )

    block = (
        f"{start_marker}\n"
        f"<table>\n"
        f"  <tr>\n"
        f'    <td width="50%" valign="top">\n'
        f"      <h4>🚀 Recently Shipped</h4>\n"
        f"      <ul>\n        " + "\n        ".join(shipped_items) + "\n      </ul>\n"
        f"    </td>\n"
        f'    <td width="50%" valign="top">\n'
        f"      <h4>⭐ Newly Starred</h4>\n"
        f"      <ul>\n        " + "\n        ".join(starred_items) + "\n      </ul>\n"
        f"    </td>\n"
        f"  </tr>\n"
        f"</table>\n"
        f"{end_marker}"
    )

    before = content.split(start_marker, 1)[0]
    after = content.split(end_marker, 1)[1]
    updated = before + block + after
    if updated != content:
        readme_path.write_text(updated, encoding="utf-8")
        return True
    return False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--login", default="joydeep-pm")
    parser.add_argument("--input", help="Optional local JSON file from GitHub GraphQL")
    parser.add_argument("--out-dir", default="assets")
    parser.add_argument("--readme", help="Optional README.md path to update live activity markers")
    args = parser.parse_args()

    if args.input:
        raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
    else:
        token = os.environ.get("PROFILE_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not token:
            raise SystemExit("GITHUB_TOKEN or PROFILE_TOKEN is required when --input is not provided")
        raw = fetch_github_data(args.login, token)

    user = raw["data"]["user"]
    contrib = user["contributionsCollection"]
    cal = contrib["contributionCalendar"]
    weeks = cal["weeks"]
    week_totals = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in weeks]
    current_streak, longest_streak = compute_streaks(weeks)

    lang_totals: dict[str, dict] = {}
    for repo in user["repositories"]["nodes"]:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            color = edge["node"]["color"] or "#64748B"
            if name not in lang_totals:
                lang_totals[name] = {"name": name, "color": color, "size": 0}
            lang_totals[name]["size"] += edge["size"]

    sorted_langs = sorted(lang_totals.values(), key=lambda x: x["size"], reverse=True)

    metrics = {
        "total_contributions": cal["totalContributions"],
        "commits": contrib["totalCommitContributions"],
        "prs": contrib["totalPullRequestContributions"],
        "own_repos": user["repositories"]["totalCount"],
        "starred": user.get("starredRepositories", {}).get("totalCount", 74),
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "week_totals": week_totals,
        "languages": sorted_langs,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "stats-dark.svg").write_text(render_svg(metrics, dark=True), encoding="utf-8")
    (out_dir / "stats-light.svg").write_text(render_svg(metrics, dark=False), encoding="utf-8")
    print(f"Generated stats SVGs in {out_dir}: {metrics['total_contributions']} contributions, {len(sorted_langs)} languages")

    if args.readme:
        changed = update_readme_activity(Path(args.readme), user, args.login)
        print(f"Updated README live activity ({args.readme}): changed={changed}")


if __name__ == "__main__":
    main()

