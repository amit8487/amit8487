#!/usr/bin/env python3
"""Generate the dual-panel 'Profile Scan' About SVG (assets/terminal.svg)."""

from __future__ import annotations

import argparse
import html
import io
from pathlib import Path

import requests
from PIL import Image, ImageEnhance, ImageOps


DEFAULT_USERNAME = "amit8487"
DEFAULT_OUTPUT = Path("assets/terminal.svg")
AVATAR_URL_TEMPLATE = "https://github.com/{username}.png?size=256"

# Canvas dimensions (matches dual-panel Profile Scan card)
WIDTH = 1000
HEIGHT = 460
CARD_RX = 14

# ASCII portrait grid (accounts for ~0.55-0.60 monospace character aspect ratio)
ASCII_COLS = 52
ASCII_ROWS = 29
ASCII_RAMP = " .:-=+*#%@"

# Tier colors for ASCII density (deep royal blue -> electric blue -> bright ice-blue)
ASCII_TIER_COLORS = {
    1: "#2563eb",  # .:-
    2: "#60a5fa",  # =+*
    3: "#93c5fd",  # #%@
}


def fetch_avatar_image(username: str, avatar_path: Path | None = None) -> Image.Image:
    """Load the user's GitHub avatar via HTTP or an optional local image path."""
    if avatar_path is not None:
        return Image.open(avatar_path)

    url = AVATAR_URL_TEMPLATE.format(username=username)
    response = requests.get(
        url,
        timeout=20,
        headers={"User-Agent": f"{username}-profile-scan"},
    )
    response.raise_for_status()
    return Image.open(io.BytesIO(response.content))


def center_crop_square(img: Image.Image) -> Image.Image:
    """Center-crop an image to a 1:1 square before ASCII sampling."""
    w, h = img.size
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    return img.crop((left, top, left + side, top + side))


def image_to_ascii_rows(
    img: Image.Image,
    cols: int = ASCII_COLS,
    rows: int = ASCII_ROWS,
) -> list[str]:
    """Convert an image into a fixed-size grid of contrast-enhanced ASCII rows."""
    # Composite transparency over deep midnight background before luminance conversion
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        base = Image.new("RGBA", img.size, (9, 10, 29, 255))
        img = Image.alpha_composite(base, img.convert("RGBA"))

    gray = center_crop_square(img).convert("L")
    gray = ImageOps.autocontrast(gray, cutoff=(9, 1))
    gray = ImageEnhance.Contrast(gray).enhance(1.45)
    gray = ImageEnhance.Sharpness(gray).enhance(1.35)
    sampled = gray.resize((cols, rows), Image.Resampling.LANCZOS)

    ramp_len = len(ASCII_RAMP)
    ascii_rows: list[str] = []
    for y in range(rows):
        chars: list[str] = []
        for x in range(cols):
            val = sampled.getpixel((x, y))
            idx = min(ramp_len - 1, val * ramp_len // 256)
            chars.append(ASCII_RAMP[idx])
        ascii_rows.append("".join(chars))
    return ascii_rows


def char_tier(ch: str) -> int:
    """Map an ASCII ramp character to its blue shade tier (0 for space, 1..3 otherwise)."""
    if ch == " ":
        return 0
    if ch in ".:-":
        return 1
    if ch in "=+*":
        return 2
    return 3


def render_ascii_panel_rows(ascii_rows: list[str]) -> list[str]:
    """Render ASCII rows with run-length <tspan> grouping to keep SVG compact."""
    start_x = 76
    start_y = 118
    line_step = 11.0

    svg_lines: list[str] = []
    for row_idx, row in enumerate(ascii_rows):
        y = start_y + row_idx * line_step
        runs: list[tuple[int, str]] = []

        # Group consecutive characters sharing a shade tier; spaces piggyback on current run
        cur_tier = 1
        cur_buf: list[str] = []
        for ch in row:
            t = char_tier(ch)
            effective_tier = cur_tier if t == 0 else t
            if cur_buf and effective_tier != cur_tier:
                runs.append((cur_tier, "".join(cur_buf)))
                cur_buf = [ch]
                cur_tier = effective_tier
            else:
                if not cur_buf:
                    cur_tier = effective_tier
                cur_buf.append(ch)
        if cur_buf:
            runs.append((cur_tier, "".join(cur_buf)))

        spans = "".join(
            f'<tspan fill="{ASCII_TIER_COLORS[tier]}">{html.escape(chunk)}</tspan>'
            for tier, chunk in runs
        )
        svg_lines.append(
            f'    <text class="ascii" x="{start_x}" y="{y:.1f}" xml:space="preserve">{spans}</text>'
        )

    return svg_lines


def build_about_svg(username: str, ascii_rows: list[str]) -> str:
    """Assemble the complete GitHub-safe Profile Scan dual-panel SVG."""
    safe_user = html.escape(username)

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" role="img" aria-label="Profile Scan terminal introducing @{safe_user}: avatar ASCII map, stack, projects, goals">',
        f"  <title>@{safe_user} — Profile Scan</title>",
        "  <defs>",
        '    <linearGradient id="card-bg" x1="0" y1="0" x2="1" y2="1">',
        '      <stop offset="0%" stop-color="#0b0c22"/>',
        '      <stop offset="55%" stop-color="#131233"/>',
        '      <stop offset="100%" stop-color="#18173d"/>',
        "    </linearGradient>",
        '    <radialGradient id="ambient-left" cx="0.24" cy="0.54" r="0.38">',
        '      <stop offset="0%" stop-color="#3b82f6" stop-opacity="0.11"/>',
        '      <stop offset="100%" stop-color="#0b0c22" stop-opacity="0"/>',
        "    </radialGradient>",
        '    <radialGradient id="ambient-right" cx="0.72" cy="0.50" r="0.42">',
        '      <stop offset="0%" stop-color="#6366f1" stop-opacity="0.09"/>',
        '      <stop offset="100%" stop-color="#0b0c22" stop-opacity="0"/>',
        "    </radialGradient>",
        '    <linearGradient id="scan-glow" x1="0" y1="0" x2="0" y2="1">',
        '      <stop offset="0%" stop-color="#3b82f6" stop-opacity="0"/>',
        '      <stop offset="38%" stop-color="#3b82f6" stop-opacity="0.14"/>',
        '      <stop offset="50%" stop-color="#60a5fa" stop-opacity="0.25"/>',
        '      <stop offset="62%" stop-color="#3b82f6" stop-opacity="0.14"/>',
        '      <stop offset="100%" stop-color="#3b82f6" stop-opacity="0"/>',
        "    </linearGradient>",
        '    <linearGradient id="scan-core" x1="0" y1="0" x2="1" y2="0">',
        '      <stop offset="0%" stop-color="#60a5fa" stop-opacity="0.1"/>',
        '      <stop offset="12%" stop-color="#93c5fd" stop-opacity="0.8"/>',
        '      <stop offset="50%" stop-color="#bfdbfe" stop-opacity="0.88"/>',
        '      <stop offset="88%" stop-color="#93c5fd" stop-opacity="0.8"/>',
        '      <stop offset="100%" stop-color="#60a5fa" stop-opacity="0.1"/>',
        "    </linearGradient>",
        '    <clipPath id="card-clip">',
        f'      <rect x="0" y="0" width="{WIDTH}" height="{HEIGHT}" rx="{CARD_RX}"/>',
        "    </clipPath>",
        '    <clipPath id="panels-clip">',
        '      <rect x="18" y="62" width="396" height="380" rx="10"/>',
        '      <rect x="430" y="62" width="552" height="380" rx="10"/>',
        "    </clipPath>",
        "  </defs>",
        "  <style>",
        "    text { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, 'Liberation Mono', monospace; }",
        "    .hdr { fill: #94a3b8; font-size: 12.5px; }",
        "    .live-txt { fill: #93c5fd; font-size: 11px; font-weight: 700; letter-spacing: 1.4px; }",
        "    .panel-lbl-blue { fill: #60a5fa; font-size: 11px; font-weight: 700; letter-spacing: 1.8px; }",
        "    .panel-lbl-indigo { fill: #818cf8; font-size: 11px; font-weight: 700; letter-spacing: 1.8px; }",
        "    .panel-meta { fill: #64748b; font-size: 11px; }",
        "    .ascii { font-size: 9.8px; white-space: pre; }",
        "    .term-body text { font-size: 14px; }",
        "    .pr { fill: #a78bfa; font-weight: 700; }",
        "    .cmd { fill: #e2e8f0; }",
        "    .out { fill: #94a3b8; }",
        "    .cur { fill: #a78bfa; }",
        "    .blink { animation: blink 1.05s steps(1,end) infinite; }",
        "    @keyframes blink { 0% { opacity: 1 } 50% { opacity: 0 } 100% { opacity: 1 } }",
        "    @keyframes w0 { 0% { width: 0 } 5.0704% { width: 0 } 7.4366% { width: 50.4px } 100% { width: 50.4px } }",
        "    @keyframes c0 { 0% { opacity: 0; transform: translateX(0) } 5.07% { opacity: 0; transform: translateX(0) } 5.0704% { opacity: 1; transform: translateX(0) } 7.4366% { opacity: 1; transform: translateX(50.4px) } 9.9714% { opacity: 1; transform: translateX(50.4px) } 9.9718% { opacity: 0; transform: translateX(50.4px) } 100% { opacity: 0; transform: translateX(50.4px) } }",
        "    @keyframes s0 { 0% { opacity: 0 } 5.07% { opacity: 0 } 5.0704% { opacity: 1 } 100% { opacity: 1 } }",
        "    @keyframes o0 { 0% { opacity: 0 } 9.1268% { opacity: 0 } 11.0986% { opacity: 1 } 100% { opacity: 1 } }",
        "    .w0 { animation: w0 17.75s steps(6,end) infinite } .c0 { animation: c0 17.75s steps(6,end) infinite } .s0 { animation: s0 17.75s linear infinite } .o0 { animation: o0 17.75s linear infinite }",
        "    @keyframes w1 { 0% { width: 0 } 14.7606% { width: 0 } 19.8873% { width: 109.2px } 100% { width: 109.2px } }",
        "    @keyframes c1 { 0% { opacity: 0; transform: translateX(0) } 14.7602% { opacity: 0; transform: translateX(0) } 14.7606% { opacity: 1; transform: translateX(0) } 19.8873% { opacity: 1; transform: translateX(109.2px) } 22.4221% { opacity: 1; transform: translateX(109.2px) } 22.4225% { opacity: 0; transform: translateX(109.2px) } 100% { opacity: 0; transform: translateX(109.2px) } }",
        "    @keyframes s1 { 0% { opacity: 0 } 14.7602% { opacity: 0 } 14.7606% { opacity: 1 } 100% { opacity: 1 } }",
        "    @keyframes o1 { 0% { opacity: 0 } 21.5775% { opacity: 0 } 23.5493% { opacity: 1 } 100% { opacity: 1 } }",
        "    .w1 { animation: w1 17.75s steps(13,end) infinite } .c1 { animation: c1 17.75s steps(13,end) infinite } .s1 { animation: s1 17.75s linear infinite } .o1 { animation: o1 17.75s linear infinite }",
        "    @keyframes w2 { 0% { width: 0 } 27.2113% { width: 0 } 31.9437% { width: 100.8px } 100% { width: 100.8px } }",
        "    @keyframes c2 { 0% { opacity: 0; transform: translateX(0) } 27.2109% { opacity: 0; transform: translateX(0) } 27.2113% { opacity: 1; transform: translateX(0) } 31.9437% { opacity: 1; transform: translateX(100.8px) } 34.4785% { opacity: 1; transform: translateX(100.8px) } 34.4789% { opacity: 0; transform: translateX(100.8px) } 100% { opacity: 0; transform: translateX(100.8px) } }",
        "    @keyframes s2 { 0% { opacity: 0 } 27.2109% { opacity: 0 } 27.2113% { opacity: 1 } 100% { opacity: 1 } }",
        "    @keyframes o2 { 0% { opacity: 0 } 33.6338% { opacity: 0 } 35.6056% { opacity: 1 } 100% { opacity: 1 } }",
        "    .w2 { animation: w2 17.75s steps(12,end) infinite } .c2 { animation: c2 17.75s steps(12,end) infinite } .s2 { animation: s2 17.75s linear infinite } .o2 { animation: o2 17.75s linear infinite }",
        "    @keyframes w3 { 0% { width: 0 } 39.2676% { width: 0 } 44.0% { width: 100.8px } 100% { width: 100.8px } }",
        "    @keyframes c3 { 0% { opacity: 0; transform: translateX(0) } 39.2672% { opacity: 0; transform: translateX(0) } 39.2676% { opacity: 1; transform: translateX(0) } 44.0% { opacity: 1; transform: translateX(100.8px) } 46.5348% { opacity: 1; transform: translateX(100.8px) } 46.5352% { opacity: 0; transform: translateX(100.8px) } 100% { opacity: 0; transform: translateX(100.8px) } }",
        "    @keyframes s3 { 0% { opacity: 0 } 39.2672% { opacity: 0 } 39.2676% { opacity: 1 } 100% { opacity: 1 } }",
        "    @keyframes o3 { 0% { opacity: 0 } 45.6901% { opacity: 0 } 47.662% { opacity: 1 } 100% { opacity: 1 } }",
        "    .w3 { animation: w3 17.75s steps(12,end) infinite } .c3 { animation: c3 17.75s steps(12,end) infinite } .s3 { animation: s3 17.75s linear infinite } .o3 { animation: o3 17.75s linear infinite }",
        "    @keyframes w4 { 0% { width: 0 } 51.3239% { width: 0 } 56.0563% { width: 100.8px } 100% { width: 100.8px } }",
        "    @keyframes c4 { 0% { opacity: 0; transform: translateX(0) } 51.3235% { opacity: 0; transform: translateX(0) } 51.3239% { opacity: 1; transform: translateX(0) } 56.0563% { opacity: 1; transform: translateX(100.8px) } 58.5911% { opacity: 1; transform: translateX(100.8px) } 58.5915% { opacity: 0; transform: translateX(100.8px) } 100% { opacity: 0; transform: translateX(100.8px) } }",
        "    @keyframes s4 { 0% { opacity: 0 } 51.3235% { opacity: 0 } 51.3239% { opacity: 1 } 100% { opacity: 1 } }",
        "    @keyframes o4 { 0% { opacity: 0 } 57.7465% { opacity: 0 } 59.7183% { opacity: 1 } 100% { opacity: 1 } }",
        "    .w4 { animation: w4 17.75s steps(12,end) infinite } .c4 { animation: c4 17.75s steps(12,end) infinite } .s4 { animation: s4 17.75s linear infinite } .o4 { animation: o4 17.75s linear infinite }",
        "    @keyframes sf { 0% { opacity: 0 } 63.3799% { opacity: 0 } 63.3803% { opacity: 1 } 100% { opacity: 1 } }",
        "    .sf { animation: sf 17.75s linear infinite }",
        "    @keyframes bodyfade { 0% { opacity: 1 } 93.2394% { opacity: 1 } 97.1831% { opacity: 0 } 100% { opacity: 0 } }",
        "    .bodyfade { animation: bodyfade 17.75s linear infinite }",
        "    @media (prefers-reduced-motion: reduce) { * { animation: none !important } .cur { opacity: 0 } }",
        "  </style>",
        '  <g clip-path="url(#card-clip)">',
        f'    <rect width="{WIDTH}" height="{HEIGHT}" fill="url(#card-bg)"/>',
        f'    <rect width="{WIDTH}" height="{HEIGHT}" fill="url(#ambient-left)"/>',
        f'    <rect width="{WIDTH}" height="{HEIGHT}" fill="url(#ambient-right)"/>',
        "",
        "    <!-- Top Window Bar -->",
        f'    <line x1="0" y1="46" x2="{WIDTH}" y2="46" stroke="#2c2e63" stroke-width="1"/>',
        '    <circle cx="26" cy="23" r="6" fill="#ff5f56"/>',
        '    <circle cx="48" cy="23" r="6" fill="#ffbd2e"/>',
        '    <circle cx="70" cy="23" r="6" fill="#27c93f"/>',
        f'    <text class="hdr" x="{WIDTH // 2}" y="27" text-anchor="middle">{safe_user}@github ~ $ ./profile-scan --live</text>',
        '    <circle cx="928" cy="23" r="4" fill="none" stroke="#60a5fa" stroke-width="1.5" opacity="0">',
        '      <animate attributeName="r" values="4;10" dur="2s" repeatCount="indefinite"/>',
        '      <animate attributeName="opacity" values="0.75;0" dur="2s" repeatCount="indefinite"/>',
        "    </circle>",
        '    <circle cx="928" cy="23" r="4" fill="#60a5fa">',
        '      <animate attributeName="opacity" values="1;0.45;1" dur="2s" repeatCount="indefinite"/>',
        "    </circle>",
        '    <text class="live-txt" x="939" y="27">LIVE</text>',
        "",
        "    <!-- Left Panel: VISUAL.MAP (GitHub Avatar ASCII) -->",
        '    <rect x="18" y="62" width="396" height="380" rx="10" fill="#090a1d" stroke="#232654" stroke-width="1.2"/>',
        '    <text class="panel-lbl-blue" x="34" y="84">VISUAL.MAP</text>',
        f'    <text class="panel-meta" x="398" y="84" text-anchor="end">{ASCII_COLS}x{ASCII_ROWS}</text>',
        '    <line x1="32" y1="96" x2="400" y2="96" stroke="#232654" stroke-width="1" stroke-dasharray="3 4"/>',
    ]

    lines.extend(render_ascii_panel_rows(ascii_rows))

    lines.extend(
        [
            "",
            "    <!-- Right Panel: TERMINAL.SH (Preserved Typing Animation) -->",
            '    <rect x="430" y="62" width="552" height="380" rx="10" fill="#090a1d" stroke="#232654" stroke-width="1.2"/>',
            '    <text class="panel-lbl-indigo" x="448" y="84">TERMINAL.SH</text>',
            '    <text class="panel-meta" x="964" y="84" text-anchor="end">amit@rjit: ~/backend</text>',
            '    <line x1="444" y1="96" x2="968" y2="96" stroke="#232654" stroke-width="1" stroke-dasharray="3 4"/>',
            '    <g class="term-body" transform="translate(406, 26)">',
            '      <g class="bodyfade">',
            '        <clipPath id="clip0"><rect class="w0" x="60.8" y="88" width="0" height="24"/></clipPath>',
            '        <g class="s0"><text class="pr" x="44" y="104">$</text></g>',
            '        <text class="cmd" x="60.8" y="104" textLength="50.4" lengthAdjust="spacing" clip-path="url(#clip0)">whoami</text>',
            '        <rect class="cur c0" x="60.8" y="91" width="8" height="17" rx="1"/>',
            '        <text class="out o0" x="60.8" y="126" textLength="420.0" lengthAdjust="spacing">amit — backend dev · B.Tech CSE \'28 · RJIT Gwalior</text>',
            '        <clipPath id="clip1"><rect class="w1" x="60.8" y="146" width="0" height="24"/></clipPath>',
            '        <g class="s1"><text class="pr" x="44" y="162">$</text></g>',
            '        <text class="cmd" x="60.8" y="162" textLength="109.2" lengthAdjust="spacing" clip-path="url(#clip1)">cat stack.txt</text>',
            '        <rect class="cur c1" x="60.8" y="149" width="8" height="17" rx="1"/>',
            '        <text class="out o1" x="60.8" y="184" textLength="436.8" lengthAdjust="spacing">python · fastapi · postgresql · redis · docker · c++</text>',
            '        <clipPath id="clip2"><rect class="w2" x="60.8" y="204" width="0" height="24"/></clipPath>',
            '        <g class="s2"><text class="pr" x="44" y="220">$</text></g>',
            '        <text class="cmd" x="60.8" y="220" textLength="100.8" lengthAdjust="spacing" clip-path="url(#clip2)">ls projects/</text>',
            '        <rect class="cur c2" x="60.8" y="207" width="8" height="17" rx="1"/>',
            '        <text class="out o2" x="60.8" y="242" textLength="310.8" lengthAdjust="spacing">sharelabs/   x-post-bot/   portfolio/</text>',
            '        <clipPath id="clip3"><rect class="w3" x="60.8" y="262" width="0" height="24"/></clipPath>',
            '        <g class="s3"><text class="pr" x="44" y="278">$</text></g>',
            '        <text class="cmd" x="60.8" y="278" textLength="100.8" lengthAdjust="spacing" clip-path="url(#clip3)">cat goals.md</text>',
            '        <rect class="cur c3" x="60.8" y="265" width="8" height="17" rx="1"/>',
            '        <text class="out o3" x="60.8" y="300" textLength="386.4" lengthAdjust="spacing">internships  ·  open source  ·  LeetCode 1600+</text>',
            '        <clipPath id="clip4"><rect class="w4" x="60.8" y="320" width="0" height="24"/></clipPath>',
            '        <g class="s4"><text class="pr" x="44" y="336">$</text></g>',
            '        <text class="cmd" x="60.8" y="336" textLength="100.8" lengthAdjust="spacing" clip-path="url(#clip4)">echo $STATUS</text>',
            '        <rect class="cur c4" x="60.8" y="323" width="8" height="17" rx="1"/>',
            '        <text class="out o4" x="60.8" y="358" textLength="369.6" lengthAdjust="spacing">learning in public. building the next thing.</text>',
            '        <g class="sf"><text class="pr" x="44" y="394">$</text><rect class="cur blink" x="60.8" y="381" width="8" height="17" rx="1"/></g>',
            "      </g>",
            "    </g>",
            "",
            "    <!-- Sweeping Horizontal Scanner Beam (Clipped to Dual Panels) -->",
            '    <g clip-path="url(#panels-clip)">',
            "      <g>",
            '        <rect x="18" y="-42" width="964" height="84" fill="url(#scan-glow)"/>',
            '        <rect x="18" y="-1" width="964" height="2" fill="url(#scan-core)"/>',
            '        <animateTransform attributeName="transform" type="translate" values="0 56; 0 448; 0 56" keyTimes="0;0.5;1" calcMode="spline" keySplines="0.45 0 0.55 1; 0.45 0 0.55 1" dur="4.5s" repeatCount="indefinite"/>',
            "      </g>",
            "    </g>",
            "  </g>",
            f'  <rect x="0.75" y="0.75" width="{WIDTH - 1.5}" height="{HEIGHT - 1.5}" rx="{CARD_RX - 0.5}" fill="none" stroke="#2c2e63" stroke-width="1.5"/>',
            "</svg>",
        ]
    )

    return "\n".join(lines) + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Generate the dual-panel Profile Scan About SVG."
    )
    parser.add_argument(
        "--username",
        default=DEFAULT_USERNAME,
        help=f"GitHub username to fetch avatar for (default: {DEFAULT_USERNAME})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output SVG file path (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--avatar",
        type=Path,
        default=None,
        help="Optional local avatar image path (for offline testing).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Entry point for generating assets/terminal.svg."""
    args = parse_args(argv)
    img = fetch_avatar_image(args.username, args.avatar)
    ascii_rows = image_to_ascii_rows(img)
    svg_content = build_about_svg(args.username, ascii_rows)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(svg_content, encoding="utf-8")
    print(f"Wrote {args.output} ({len(svg_content):,} bytes) for @{args.username}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
