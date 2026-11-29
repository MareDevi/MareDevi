#!/usr/bin/env python3
"""Generate Catppuccin Macchiato (dark) & Latte (light) Ratatui-style GitHub activity SVGs.

Uses GitHub GraphQL API when GITHUB_TOKEN is set (inside GitHub Actions),
with a zero-dependency fallback to public GitHub endpoints for local runs.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

USER = os.environ.get("GITHUB_USER", "MareDevi")
BLOG_FEED_URL = os.environ.get("BLOG_FEED_URL", "https://www.maredevi.moe/feed.xml")
BLOG_POST_LIMIT = int(os.environ.get("BLOG_POST_LIMIT", "4"))
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
README = ROOT / "README.md"

THEMES = {
    "dark": {
        # Catppuccin Macchiato
        "base": "#24273a",
        "mantle": "#1e2030",
        "border": "#5b6078",
        "text": "#cad3f5",
        "sub": "#a5adcb",
        "muted": "#6e738d",
        "teal": "#8bd5ca",
        "pink": "#f5bde6",
        "green": "#a6da95",
        "levels": ["#1e2030", "#29424b", "#3c6970", "#61a29e", "#8bd5ca"],
        "cell_stroke": "#363a4f",
    },
    "light": {
        # Catppuccin Latte
        "base": "#eff1f5",
        "mantle": "#e6e9ef",
        "border": "#acb0be",
        "text": "#4c4f69",
        "sub": "#6c6f85",
        "muted": "#8c8fa1",
        "teal": "#179299",
        "pink": "#ea76cb",
        "green": "#40a02b",
        "levels": ["#e6e9ef", "#badcdf", "#82c4c9", "#42a8b0", "#179299"],
        "cell_stroke": "#ccd0da",
    },
}


def fetch_graphql(token: str) -> tuple[list[tuple[str, int]], int, int, int]:
    query = """
    query($login: String!) {
      user(login: $login) {
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
          totalCount
          nodes { stargazerCount }
        }
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                contributionLevel
              }
            }
          }
        }
      }
    }
    """
    level_map = {
        "NONE": 0,
        "FIRST_QUARTILE": 1,
        "SECOND_QUARTILE": 2,
        "THIRD_QUARTILE": 3,
        "FOURTH_QUARTILE": 4,
    }
    payload = json.dumps({"query": query, "variables": {"login": USER}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "maredevi-profile-activity",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))["data"]["user"]

    cal = data["contributionsCollection"]["contributionCalendar"]
    days: list[tuple[str, int]] = []
    for week in cal["weeks"]:
        for d in week["contributionDays"]:
            days.append((d["date"], level_map.get(d["contributionLevel"], 0)))
    total_contribs = int(cal["totalContributions"])
    repos = data["repositories"]["nodes"]
    total_stars = sum(int(r["stargazerCount"]) for r in repos)
    repo_count = int(data["repositories"]["totalCount"])
    return days, total_contribs, total_stars, repo_count


def fetch_public() -> tuple[list[tuple[str, int]], int, int, int]:
    req = urllib.request.Request(
        f"https://github.com/users/{USER}/contributions",
        headers={"User-Agent": "Mozilla/5.0"},
    )
    html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", errors="replace")
    raw_days = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', html)
    days = sorted(((d, int(lvl)) for d, lvl in raw_days), key=lambda x: x[0])
    m = re.search(r"([\d,]+)\s+contributions?\s+in the last year", html)
    total_contribs = int(m.group(1).replace(",", "")) if m else sum(1 for _, l in days if l > 0)

    req2 = urllib.request.Request(
        f"https://api.github.com/users/{USER}/repos?per_page=100",
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/vnd.github+json"},
    )
    repos = json.loads(urllib.request.urlopen(req2, timeout=15).read().decode("utf-8"))
    orig = [r for r in repos if not r.get("fork")]
    total_stars = sum(int(r.get("stargazers_count", 0)) for r in orig)
    return days, total_contribs, total_stars, len(orig)


def build_svg(theme_name: str, days: list[tuple[str, int]], total_contribs: int, total_stars: int, repo_count: int) -> str:
    t = THEMES[theme_name]

    parsed = [(dt.date.fromisoformat(d), lvl) for d, lvl in days]
    parsed.sort(key=lambda x: x[0])
    if not parsed:
        raise RuntimeError("No contribution days found")

    first_date = parsed[0][0]
    first_sunday = first_date - dt.timedelta(days=(first_date.weekday() + 1) % 7)
    active_days = sum(1 for _, lvl in parsed if lvl > 0)

    cell = 11.5
    gap = 4.0
    step = cell + gap
    max_col = max((d - first_sunday).days // 7 for d, _ in parsed)
    cols = max_col + 1
    grid_w = cols * step - gap
    x0 = round((880 - grid_w) / 2, 1)
    y0 = 46

    rects = []
    month_labels = []
    seen_months: set[tuple[int, int]] = set()
    last_label_x = -100.0
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

    for d, lvl in parsed:
        col = (d - first_sunday).days // 7
        row = (d.weekday() + 1) % 7
        x = round(x0 + col * step, 1)
        y = round(y0 + row * step, 1)
        fill = t["levels"][min(max(lvl, 0), 4)]
        stroke_attr = f' stroke="{t["cell_stroke"]}" stroke-width="0.6"' if lvl == 0 else ""
        rects.append(f'    <rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2.5" fill="{fill}"{stroke_attr}/>')
        ym = (d.year, d.month)
        if ym not in seen_months and d.day <= 7 and (x - last_label_x) >= 46:
            seen_months.add(ym)
            last_label_x = x
            month_labels.append(
                f'    <text x="{x}" y="{y0 - 9}" class="mono" font-size="9" fill="{t["muted"]}">{month_names[d.month - 1]}</text>'
            )

    legend_x = round(x0 + grid_w - 108, 1)
    legend_y = 161
    legend_parts = [
        f'    <text x="{legend_x - 8}" y="{legend_y + 8}" text-anchor="end" class="mono" font-size="9" fill="{t["muted"]}">less</text>'
    ]
    for i, col_hex in enumerate(t["levels"]):
        lx = round(legend_x + i * 13, 1)
        legend_parts.append(f'    <rect x="{lx}" y="{legend_y}" width="9.5" height="9.5" rx="2" fill="{col_hex}"/>')
    legend_parts.append(
        f'    <text x="{round(legend_x + 5 * 13 + 5, 1)}" y="{legend_y + 8}" class="mono" font-size="9" fill="{t["muted"]}">more</text>'
    )

    updated = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d")

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 184" width="880" height="184" role="img" aria-label="GitHub Activity Heatmap">
  <defs>
    <style>
      .mono {{ font-family: 'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
    </style>
  </defs>

  <!-- Flat Catppuccin base canvas -->
  <rect x="0" y="0" width="880" height="184" rx="8" fill="{t["base"]}"/>

  <!-- Ratatui-style 1px bordered panel with title embedded into top border -->
  <rect x="10" y="12" width="860" height="162" rx="5" fill="none" stroke="{t["border"]}" stroke-width="1"/>

  <!-- Embedded left border title -->
  <rect x="22" y="5" width="76" height="14" fill="{t["base"]}"/>
  <text x="60" y="15.5" text-anchor="middle" class="mono" font-size="10.5" fill="{t["sub"]}">activity</text>

  <!-- Embedded right border summary -->
  <rect x="556" y="5" width="302" height="14" fill="{t["base"]}"/>
  <text x="850" y="15.5" text-anchor="end" class="mono" font-size="10">
    <tspan fill="{t["text"]}" font-weight="600">{total_contribs:,}</tspan><tspan dx="4" fill="{t["muted"]}">commits</tspan>
    <tspan dx="8" fill="{t["border"]}">·</tspan>
    <tspan dx="8" fill="{t["text"]}" font-weight="600">{active_days}</tspan><tspan dx="4" fill="{t["muted"]}">days</tspan>
    <tspan dx="8" fill="{t["border"]}">·</tspan>
    <tspan dx="8" fill="{t["green"]}" font-weight="600">{total_stars}★</tspan><tspan dx="4" fill="{t["muted"]}">({repo_count} repos)</tspan>
  </text>

  <!-- Month labels -->
{chr(10).join(month_labels)}

  <!-- Contribution cells -->
{chr(10).join(rects)}

  <!-- Bottom inside metadata -->
  <text x="{x0}" y="169" class="mono" font-size="9" fill="{t["muted"]}">synced {updated} · github.com/{USER}</text>
{chr(10).join(legend_parts)}
</svg>
'''


def fetch_blog_posts(url: str, limit: int = 4) -> list[tuple[str, str]]:
    """Fetch latest (title, url) entries from an Atom or RSS feed."""
    req = urllib.request.Request(url, headers={"User-Agent": "maredevi-profile-sync"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read()

    root = ET.fromstring(raw)
    posts: list[tuple[str, str, str]] = []  # (sort_key, title, href)

    atom_ns = {"atom": "http://www.w3.org/2005/Atom"}
    atom_entries = root.findall("atom:entry", atom_ns)
    if atom_entries:
        for entry in atom_entries:
            title = (entry.findtext("atom:title", default="", namespaces=atom_ns) or "").strip()
            link_el = entry.find("atom:link[@rel='alternate']", atom_ns) or entry.find("atom:link", atom_ns)
            href = link_el.attrib.get("href", "").strip() if link_el is not None else ""
            date_str = (
                entry.findtext("atom:updated", default="", namespaces=atom_ns)
                or entry.findtext("atom:published", default="", namespaces=atom_ns)
                or ""
            ).strip()
            if title and href:
                posts.append((date_str, title, href))
    else:
        for item in root.findall("./channel/item"):
            title = (item.findtext("title") or "").strip()
            href = (item.findtext("link") or "").strip()
            date_str = (item.findtext("pubDate") or "").strip()
            if title and href:
                posts.append((date_str, title, href))

    if any(p[0] for p in posts):
        posts.sort(key=lambda p: p[0], reverse=True)
    return [(title, href) for _, title, href in posts[:limit]]


def update_readme_blog(posts: list[tuple[str, str]]) -> bool:
    """Replace the <!--START_SECTION:blog-->...<!--END_SECTION:blog--> block in README.md."""
    if not posts or not README.exists():
        return False

    content = README.read_text(encoding="utf-8")
    pattern = re.compile(
        r"(<!--START_SECTION:blog-->).*?(<!--END_SECTION:blog-->)",
        re.DOTALL,
    )
    if not pattern.search(content):
        return False

    links = " &nbsp;·&nbsp;\n    ".join(
        f'<a href="{html.escape(href, quote=True)}">{html.escape(title)}</a>'
        for title, href in posts
    )
    replacement = f"\\1\n    {links}\n    \\2"
    updated = pattern.sub(replacement, content, count=1)
    if updated != content:
        README.write_text(updated, encoding="utf-8")
        return True
    return False


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        days, total_contribs, total_stars, repo_count = fetch_graphql(token)
    else:
        days, total_contribs, total_stars, repo_count = fetch_public()

    ASSETS.mkdir(parents=True, exist_ok=True)
    for mode in ("dark", "light"):
        svg = build_svg(mode, days, total_contribs, total_stars, repo_count)
        (ASSETS / f"activity-{mode}.svg").write_text(svg, encoding="utf-8")
    print(f"Generated Catppuccin Ratatui activity SVGs: {total_contribs} contributions, {total_stars} stars, {repo_count} repos")

    try:
        posts = fetch_blog_posts(BLOG_FEED_URL, BLOG_POST_LIMIT)
        changed = update_readme_blog(posts)
        print(f"Synced {len(posts)} blog posts from {BLOG_FEED_URL} (readme updated: {changed})")
    except Exception as exc:
        print(f"Warning: skipped blog feed sync ({exc})", file=sys.stderr)


if __name__ == "__main__":
    main()
