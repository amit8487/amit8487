#!/usr/bin/env python3
"""Generate an animated 3D Isometric Contribution City SVG for a GitHub profile."""

from __future__ import annotations

import argparse
import dataclasses
import html
import json
import math
import os
import random
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Iterable


DEFAULT_USERNAME = "amit8487"
DEFAULT_OUTPUT = Path("assets/contribution-city.svg")
GITHUB_GRAPHQL_URL = "https://api.github.com/graphql"
GITHUB_PUBLIC_CONTRIB_URL = "https://github.com/users/{username}/contributions"

# Animation cycle duration in seconds (builds -> holds -> resets -> loops)
CYCLE_DURATION_S = 9.5

# Canvas & layout geometry
WIDTH = 1200
HEIGHT = 520
CARD_RX = 20

# Isometric grid geometry (52 weeks x 7 days)
NUM_WEEKS = 52
NUM_DAYS = 7
STEP_X = 11.5
STEP_Y = 6.1
TILE_SCALE = 0.80
ORIGIN_X = 454.0
ORIGIN_Y = 436.0

MIN_BUILDING_HEIGHT = 7.0
MAX_BUILDING_HEIGHT = 92.0

# Color ramp stops: (t, top_hex, left_hex, right_hex) — Midnight Navy & Electric Blue/Indigo
COLOR_STOPS: list[tuple[float, str, str, str]] = [
    (0.00, "#2563eb", "#1d4ed8", "#172554"),
    (0.33, "#3b82f6", "#2563eb", "#1e3a8a"),
    (0.66, "#60a5fa", "#4361ee", "#283593"),
    (0.85, "#93c5fd", "#60a5fa", "#3730a3"),
    (1.00, "#bfdbfe", "#818cf8", "#3b42b8"),
]

ZERO_TILE_FILL = "#1a1d42"
ZERO_TILE_STROKE = "#131633"

GRAPHQL_QUERY = """
query($username: String!) {
  user(login: $username) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionCount
            weekday
            date
          }
        }
      }
    }
  }
}
"""


@dataclasses.dataclass(frozen=True)
class ContributionStats:
    """Normalized contribution grid and summary metrics."""

    username: str
    grid: list[list[int]]  # 52 weeks x 7 days (Sunday=0 .. Saturday=6)
    total_contributions: int
    active_days: int
    busiest_day: int


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    """Parse a #RRGGBB hex string into an (R, G, B) tuple."""
    stripped = color.lstrip("#")
    return (
        int(stripped[0:2], 16),
        int(stripped[2:4], 16),
        int(stripped[4:6], 16),
    )


def lerp_hex(c1: str, c2: str, t: float) -> str:
    """Linearly interpolate between two #RRGGBB colors."""
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    r = round(r1 + (r2 - r1) * t)
    g = round(g1 + (g2 - g1) * t)
    b = round(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def sample_building_colors(norm: float) -> tuple[str, str, str]:
    """Return (top, left, right) hex face colors for normalized intensity in [0, 1]."""
    clamped = max(0.0, min(1.0, norm))
    for i in range(len(COLOR_STOPS) - 1):
        t0, top0, left0, right0 = COLOR_STOPS[i]
        t1, top1, left1, right1 = COLOR_STOPS[i + 1]
        if clamped <= t1:
            local_t = 0.0 if t1 == t0 else (clamped - t0) / (t1 - t0)
            return (
                lerp_hex(top0, top1, local_t),
                lerp_hex(left0, left1, local_t),
                lerp_hex(right0, right1, local_t),
            )
    _, top, left, right = COLOR_STOPS[-1]
    return top, left, right


def format_total(total: int) -> str:
    """Format contribution total cleanly (e.g., 1.2K for >= 1000, exact below 1000)."""
    if total >= 1000:
        formatted = f"{total / 1000:.1f}"
        if formatted.endswith(".0"):
            formatted = formatted[:-2]
        return f"{formatted}K"
    return str(total)


def fmt_num(value: float) -> str:
    """Format coordinate concisely to 1 decimal place without trailing .0."""
    rounded = round(value, 1)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.1f}"


def fmt_points(coords: Iterable[tuple[float, float]]) -> str:
    """Serialize polygon vertices into an SVG points attribute string."""
    return " ".join(f"{fmt_num(x)},{fmt_num(y)}" for x, y in coords)


def fetch_github_contributions(username: str, token: str) -> ContributionStats:
    """Fetch the last year of GitHub contributions via the GraphQL API."""
    payload = json.dumps(
        {"query": GRAPHQL_QUERY, "variables": {"username": username}}
    ).encode("utf-8")

    request = urllib.request.Request(
        GITHUB_GRAPHQL_URL,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{username}-contribution-city",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub GraphQL HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error calling GitHub GraphQL API: {exc}") from exc

    if body.get("errors"):
        raise RuntimeError(f"GitHub GraphQL returned errors: {body['errors']}")

    user_data = (body.get("data") or {}).get("user")
    if not user_data:
        raise RuntimeError(f"GitHub user '{username}' not found in GraphQL response")

    calendar = user_data["contributionsCollection"]["contributionCalendar"]
    raw_weeks = calendar["weeks"]

    # Compute summary metrics across the full calendar returned by GitHub
    all_counts = [
        day["contributionCount"]
        for week in raw_weeks
        for day in week["contributionDays"]
    ]
    total_contributions = int(calendar.get("totalContributions", sum(all_counts)))
    active_days = sum(1 for c in all_counts if c > 0)
    busiest_day = max(all_counts, default=0)

    # Normalize grid to the most recent 52 weeks x 7 weekdays
    recent_weeks = raw_weeks[-NUM_WEEKS:]
    grid: list[list[int]] = []
    for week in recent_weeks:
        row = [0] * NUM_DAYS
        for day in week["contributionDays"]:
            wd = int(day["weekday"])
            if 0 <= wd < NUM_DAYS:
                row[wd] = int(day["contributionCount"])
        grid.append(row)

    while len(grid) < NUM_WEEKS:
        grid.insert(0, [0] * NUM_DAYS)

    return ContributionStats(
        username=username,
        grid=grid,
        total_contributions=total_contributions,
        active_days=active_days,
        busiest_day=busiest_day,
    )


def fetch_public_github_contributions(username: str) -> ContributionStats:
    """Fetch live public contribution calendar HTML without requiring a token."""
    url = GITHUB_PUBLIC_CONTRIB_URL.format(username=username)
    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "User-Agent": f"{username}-contribution-city",
            "Accept": "text/html",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            page = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub contributions page HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error fetching public contributions: {exc}") from exc

    tips = dict(
        re.findall(
            r'<tool-tip[^>]*for="(contribution-day-component-\d+-\d+)"[^>]*>([^<]+)</tool-tip>',
            page,
        )
    )

    weeks_map: dict[int, list[int]] = {}
    all_counts: list[int] = []
    for td_attrs in re.findall(r"<td\b([^>]*)>", page):
        id_m = re.search(r'id="(contribution-day-component-(\d+)-(\d+))"', td_attrs)
        if not id_m:
            continue
        cid = id_m.group(1)
        weekday = int(id_m.group(2))
        week_idx = int(id_m.group(3))

        tip = tips.get(cid, "").strip()
        if tip.startswith("No ") or not tip:
            count = 0
        else:
            count_m = re.match(r"([\d,]+)\s+contribution", tip)
            count = int(count_m.group(1).replace(",", "")) if count_m else 0

        all_counts.append(count)
        if 0 <= weekday < NUM_DAYS:
            row = weeks_map.setdefault(week_idx, [0] * NUM_DAYS)
            row[weekday] = count

    if not weeks_map:
        raise RuntimeError(f"Could not parse contribution grid for '{username}'")

    sorted_week_indices = sorted(weeks_map.keys())[-NUM_WEEKS:]
    grid = [weeks_map[idx] for idx in sorted_week_indices]
    while len(grid) < NUM_WEEKS:
        grid.insert(0, [0] * NUM_DAYS)

    total_m = re.search(r"([\d,]+)\s+contributions?\s+in the last year", page)
    total_contributions = (
        int(total_m.group(1).replace(",", "")) if total_m else sum(all_counts)
    )
    active_days = sum(1 for c in all_counts if c > 0)
    busiest_day = max(all_counts, default=0)

    return ContributionStats(
        username=username,
        grid=grid,
        total_contributions=total_contributions,
        active_days=active_days,
        busiest_day=busiest_day,
    )


def generate_demo_contributions(username: str) -> ContributionStats:
    """Generate deterministic realistic mock contribution data for local previews."""
    rng = random.Random(8487)
    grid: list[list[int]] = []

    for week in range(NUM_WEEKS):
        week_counts: list[int] = []
        # Simulate realistic coding sprints and quieter exam/break weeks
        sprint_wave = 0.65 + 0.55 * math.sin(week * 0.35) + 0.35 * math.cos(week * 0.14)
        quiet_week = week in (14, 15, 31)

        for day in range(NUM_DAYS):
            is_weekend = day in (0, 6)
            active_prob = 0.42 if is_weekend else 0.78
            if quiet_week:
                active_prob *= 0.35

            if rng.random() > active_prob:
                week_counts.append(0)
                continue

            base = rng.gammavariate(2.0, 2.75) * max(0.35, sprint_wave)
            if is_weekend:
                base *= 0.65
            count = max(1, round(base))
            # Sprinkle occasional peak hackathon / release days
            if rng.random() < 0.045:
                count += rng.randint(8, 15)
            week_counts.append(count)

        grid.append(week_counts)

    all_counts = [c for week in grid for c in week]
    return ContributionStats(
        username=username,
        grid=grid,
        total_contributions=sum(all_counts),
        active_days=sum(1 for c in all_counts if c > 0),
        busiest_day=max(all_counts, default=0),
    )


def compute_intensity(count: int, busiest: int) -> float:
    """Map contribution count to [0, 1] using a smooth power curve."""
    if count <= 0 or busiest <= 0:
        return 0.0
    if busiest == 1:
        return 1.0
    exponent = 0.42
    numerator = math.pow(count, exponent) - 1.0
    denominator = math.pow(busiest, exponent) - 1.0
    return max(0.0, min(1.0, numerator / denominator))


def grid_to_screen(week: float, day: float) -> tuple[float, float]:
    """Project isometric (week, day) coordinates onto 2D SVG canvas coordinates."""
    cx = ORIGIN_X + (week + day) * STEP_X
    cy = ORIGIN_Y + (day - week) * STEP_Y
    return cx, cy


def render_base_slab() -> list[str]:
    """Render a subtle 3D isometric plinth beneath the 52x7 city grid."""
    pad = 0.9
    p_back = grid_to_screen(NUM_WEEKS - 1 + pad, -pad)
    p_right = grid_to_screen(NUM_WEEKS - 1 + pad, NUM_DAYS - 1 + pad)
    p_front = grid_to_screen(-pad, NUM_DAYS - 1 + pad)
    p_left = grid_to_screen(-pad, -pad)

    slab_depth = 10.0
    p_right_b = (p_right[0], p_right[1] + slab_depth)
    p_front_b = (p_front[0], p_front[1] + slab_depth)
    p_left_b = (p_left[0], p_left[1] + slab_depth)

    return [
        '    <g id="city-plinth">',
        f'      <polygon points="{fmt_points([p_left, p_front, p_front_b, p_left_b])}" fill="#131633" stroke="#232654" stroke-width="0.7" stroke-linejoin="round"/>',
        f'      <polygon points="{fmt_points([p_front, p_right, p_right_b, p_front_b])}" fill="#090a1d" stroke="#1a1d42" stroke-width="0.7" stroke-linejoin="round"/>',
        f'      <polygon points="{fmt_points([p_back, p_right, p_front, p_left])}" fill="#0d0f28" stroke="#2c2e63" stroke-width="1"/>',
        "    </g>",
    ]


def render_building(
    week: int,
    day: int,
    count: int,
    busiest: int,
) -> list[str]:
    """Render one isometric grid tile or animated 3D skyscraper."""
    cx, cy = grid_to_screen(week, day)
    hx = STEP_X * TILE_SCALE
    hy = STEP_Y * TILE_SCALE

    top_v = (cx, cy - hy)
    right_v = (cx + hx, cy)
    bot_v = (cx, cy + hy)
    left_v = (cx - hx, cy)

    flat_top = fmt_points([top_v, right_v, bot_v, left_v])

    if count <= 0:
        return [
            f'    <polygon points="{flat_top}" fill="{ZERO_TILE_FILL}" stroke="{ZERO_TILE_STROKE}" stroke-width="0.5" stroke-linejoin="round"/>'
        ]

    norm = compute_intensity(count, busiest)
    height = MIN_BUILDING_HEIGHT + norm * (MAX_BUILDING_HEIGHT - MIN_BUILDING_HEIGHT)
    top_color, left_color, right_color = sample_building_colors(norm)

    # Raised vertices (extruded upward along negative screen-Y)
    top_up = (top_v[0], top_v[1] - height)
    right_up = (right_v[0], right_v[1] - height)
    bot_up = (bot_v[0], bot_v[1] - height)
    left_up = (left_v[0], left_v[1] - height)

    flat_left = fmt_points([left_v, bot_v, bot_v, left_v])
    flat_right = fmt_points([bot_v, right_v, right_v, bot_v])

    tall_top = fmt_points([top_up, right_up, bot_up, left_up])
    tall_left = fmt_points([left_up, bot_up, bot_v, left_v])
    tall_right = fmt_points([bot_up, right_up, right_v, bot_v])

    # Looping build-hold-rebuild SMIL animation so visitors always see live construction
    begin_s = 0.20 + (week / max(1, NUM_WEEKS - 1)) * 1.30 + (day / max(1, NUM_DAYS - 1)) * 0.20
    rise_dur = 0.90 + norm * 0.35
    end_s = begin_s + rise_dur

    t1 = begin_s / CYCLE_DURATION_S
    t2 = end_s / CYCLE_DURATION_S
    t3 = 7.60 / CYCLE_DURATION_S
    t4 = 8.70 / CYCLE_DURATION_S

    key_times = f"0;{t1:.4f};{t2:.4f};{t3:.4f};{t4:.4f};1"
    key_splines = "0 0 1 1; 0.22 1 0.36 1; 0 0 1 1; 0.65 0 0.35 1; 0 0 1 1"
    anim_attrs = (
        f'attributeName="points" dur="{CYCLE_DURATION_S:.1f}s" repeatCount="indefinite" '
        f'calcMode="spline" keyTimes="{key_times}" keySplines="{key_splines}"'
    )

    return [
        "    <g>",
        f'      <polygon points="{flat_left}" fill="{left_color}" stroke="{left_color}" stroke-width="0.4" stroke-linejoin="round">',
        f'        <animate {anim_attrs} values="{flat_left};{flat_left};{tall_left};{tall_left};{flat_left};{flat_left}"/>',
        "      </polygon>",
        f'      <polygon points="{flat_right}" fill="{right_color}" stroke="{right_color}" stroke-width="0.4" stroke-linejoin="round">',
        f'        <animate {anim_attrs} values="{flat_right};{flat_right};{tall_right};{tall_right};{flat_right};{flat_right}"/>',
        "      </polygon>",
        f'      <polygon points="{flat_top}" fill="{top_color}" stroke="{top_color}" stroke-width="0.4" stroke-linejoin="round">',
        f'        <animate {anim_attrs} values="{flat_top};{flat_top};{tall_top};{tall_top};{flat_top};{flat_top}"/>',
        "      </polygon>",
        "    </g>",
    ]


def build_svg(stats: ContributionStats) -> str:
    """Assemble the complete GitHub-safe animated 3D Contribution City SVG."""
    safe_user = html.escape(stats.username)
    total_text = html.escape(format_total(stats.total_contributions))
    active_text = html.escape(f"{stats.active_days:,}")
    busiest_text = html.escape(f"{stats.busiest_day:,}")

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" role="img" aria-label="3D Isometric Contribution City for @{safe_user}: {total_text} contributions in the last year">',
        f"  <title>@{safe_user} — Contribution City ({total_text} contributions in the last year)</title>",
        "  <defs>",
        '    <linearGradient id="card-bg" x1="0" y1="0" x2="1" y2="1">',
        '      <stop offset="0%" stop-color="#0b0c22"/>',
        '      <stop offset="55%" stop-color="#131233"/>',
        '      <stop offset="100%" stop-color="#18173d"/>',
        "    </linearGradient>",
        '    <radialGradient id="city-glow" cx="0.68" cy="0.54" r="0.46">',
        '      <stop offset="0%" stop-color="#3b82f6" stop-opacity="0.18"/>',
        '      <stop offset="55%" stop-color="#6366f1" stop-opacity="0.07"/>',
        '      <stop offset="100%" stop-color="#0b0c22" stop-opacity="0"/>',
        "    </radialGradient>",
        '    <radialGradient id="corner-glow" cx="0.12" cy="0.16" r="0.42">',
        '      <stop offset="0%" stop-color="#3b82f6" stop-opacity="0.10"/>',
        '      <stop offset="100%" stop-color="#0b0c22" stop-opacity="0"/>',
        "    </radialGradient>",
        '    <clipPath id="card-clip">',
        f'      <rect x="0" y="0" width="{WIDTH}" height="{HEIGHT}" rx="{CARD_RX}"/>',
        "    </clipPath>",
        "  </defs>",
        "  <style>",
        "    .sans { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif; }",
        "  </style>",
        '  <g clip-path="url(#card-clip)">',
        f'    <rect width="{WIDTH}" height="{HEIGHT}" fill="url(#card-bg)"/>',
        f'    <rect width="{WIDTH}" height="{HEIGHT}" fill="url(#city-glow)"/>',
        f'    <rect width="{WIDTH}" height="{HEIGHT}" fill="url(#corner-glow)"/>',
    ]

    lines.extend(render_base_slab())

    # Painter's algorithm: render strictly back-to-front by screen Y depth (day - week)
    lines.append('  <g id="contribution-city">')
    coords = sorted(
        ((w, d) for w in range(NUM_WEEKS) for d in range(NUM_DAYS)),
        key=lambda item: (item[1] - item[0], item[0]),
    )
    for w, d in coords:
        count = stats.grid[w][d]
        lines.extend(render_building(w, d, count, stats.busiest_day))
    lines.append("  </g>")

    # Left-side stats overlay
    lines.extend(
        [
            '  <g class="sans">',
            '    <text x="56" y="88" font-size="13" font-weight="700" letter-spacing="3.2" fill="#60a5fa" fill-opacity="0.82">CONTRIBUTION CITY</text>',
            f'    <text x="56" y="172" font-size="76" font-weight="800" letter-spacing="-1.5" fill="#f8fafc">{total_text}</text>',
            '    <text x="58" y="204" font-size="16" font-weight="500" fill="#93c5fd" fill-opacity="0.82">contributions in the last year</text>',
            '    <rect x="58" y="230" width="44" height="2.5" rx="1.25" fill="#3b82f6" fill-opacity="0.75"/>',
            f'    <text x="58" y="272" font-size="16"><tspan font-weight="700" fill="#f8fafc">{active_text}</tspan><tspan fill="#94a3b8"> active days</tspan></text>',
            f'    <text x="58" y="302" font-size="16"><tspan fill="#94a3b8">Busiest day: </tspan><tspan font-weight="700" fill="#f8fafc">{busiest_text}</tspan></text>',
            f'    <text x="58" y="466" font-size="14" font-weight="600" letter-spacing="0.4" fill="#94a3b8" fill-opacity="0.72">@{safe_user}</text>',
            "  </g>",
            "  </g>",
            f'  <rect x="0.75" y="0.75" width="{WIDTH - 1.5}" height="{HEIGHT - 1.5}" rx="{CARD_RX - 0.5}" fill="none" stroke="#2c2e63" stroke-width="1.5"/>',
            "</svg>",
        ]
    )

    return "\n".join(lines) + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Generate an animated 3D Isometric Contribution City SVG."
    )
    parser.add_argument(
        "--username",
        default=DEFAULT_USERNAME,
        help=f"GitHub username to fetch contributions for (default: {DEFAULT_USERNAME})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output SVG file path (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Use deterministic mock data instead of querying the GitHub GraphQL API.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Entry point for generating the Contribution City SVG."""
    args = parse_args(argv)
    token = os.environ.get("GITHUB_TOKEN", "").strip()

    if args.demo:
        print(f"Generating Contribution City SVG in demo mode for @{args.username}...")
        stats = generate_demo_contributions(args.username)
    elif token:
        print(f"Fetching GitHub GraphQL contributions for @{args.username}...")
        stats = fetch_github_contributions(args.username, token)
    else:
        print(
            f"GITHUB_TOKEN not set; fetching live public contributions for @{args.username}..."
        )
        try:
            stats = fetch_public_github_contributions(args.username)
        except Exception as exc:
            print(
                f"Live public fetch failed ({exc}); falling back to demo data.",
                file=sys.stderr,
            )
            stats = generate_demo_contributions(args.username)

    svg_content = build_svg(stats)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(svg_content, encoding="utf-8")

    print(
        f"Wrote {args.output} ({stats.total_contributions} total, "
        f"{stats.active_days} active days, busiest day {stats.busiest_day})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
