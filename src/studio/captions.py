"""Word-level karaoke caption chunking for Canvas overlays and .ass subtitle burn-in.

Safe-zone geometry on 1080x1920 vertical Shorts/Reels:
- Avoids top UI (0-220px), bottom UI (1500-1920px), and right-side icons (920-1080px).
- Places bold white text with thick black outline and bright yellow active-word karaoke highlight.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

BRIGHT_YELLOW_HEX = "#FFE600"
BRIGHT_YELLOW_ASS_BGR = "&H0000E6FF"
SAFE_ZONE_CONFIG = {
    "width": 1080,
    "height": 1920,
    "center_x": 495,
    "center_y": 1290,
    "max_text_width": 740,
    "margin_left_px": 100,
    "margin_right_px": 180,
    "margin_bottom_px": 595,
}


def _ass_ts(seconds: float) -> str:
    t = max(0.0, seconds)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_caption_chunks(timing_payload: dict) -> list[dict]:
    """Group aligned words into mobile-readable 1-3 word karaoke chunks."""
    chunks: list[dict] = []
    lines = timing_payload.get("lines", [])
    for line in lines:
        words = [(w.strip(), float(a), float(b)) for w, a, b in line.get("words", []) if w.strip()]
        cur: list[tuple[str, float, float]] = []
        grouped: list[list[tuple[str, float, float]]] = []
        for item in words:
            cur.append(item)
            word_txt = item[0]
            too_long = len(cur) == 2 and (len(cur[0][0]) + len(cur[1][0]) > 13)
            if len(cur) == 3 or (word_txt and word_txt[-1] in ",.!?") or too_long:
                grouped.append(cur)
                cur = []
        if cur:
            grouped.append(cur)

        for gi, grp in enumerate(grouped):
            chunk_start = grp[0][1]
            chunk_end = grouped[gi + 1][0][1] if gi + 1 < len(grouped) else grp[-1][2] + 0.18
            chunks.append(
                {
                    "start": round(chunk_start, 3),
                    "end": round(chunk_end, 3),
                    "words": [
                        {
                            "text": re.sub(r"[,\.\!\?;:]+$", "", w).upper() or w.upper(),
                            "start": round(a, 3),
                            "end": round(
                                grp[wi + 1][1] if wi + 1 < len(grp) else chunk_end,
                                3,
                            ),
                        }
                        for wi, (w, a, b) in enumerate(grp)
                    ],
                }
            )
    return chunks


def write_ass_subtitles(
    timing_payload: dict,
    out_ass_path: Path,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Write a karaoke .ass file: bold white typography, black outline, bright yellow active word."""
    k = min(width, height) / 1080.0
    font_size = int(84 * k)
    margin_l = int(SAFE_ZONE_CONFIG["margin_left_px"] * k)
    margin_r = int(SAFE_ZONE_CONFIG["margin_right_px"] * k)
    margin_v = int(SAFE_ZONE_CONFIG["margin_bottom_px"] * (height / 1920.0))

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {width}\n"
        f"PlayResY: {height}\n"
        "WrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Cap,Arial Black,{font_size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,"
        f"1,0,0,0,100,100,2,0,1,{int(10 * k)},{int(4 * k)},2,{margin_l},{margin_r},{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    yel = rf"{{\c{BRIGHT_YELLOW_ASS_BGR}&}}"
    wht = r"{\c&HFFFFFF&}"
    chunks = build_caption_chunks(timing_payload)
    events: list[str] = []
    for ch in chunks:
        words = ch["words"]
        for wi, w in enumerate(words):
            txt = " ".join((yel if j == wi else wht) + x["text"] for j, x in enumerate(words))
            pop = r"{\fscx112\fscy112\t(0,90,\fscx100\fscy100)}" if wi == 0 else ""
            events.append(
                f"Dialogue: 0,{_ass_ts(w['start'])},{_ass_ts(w['end'])},Cap,,0,0,0,,{pop}{txt}"
            )

    out_ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_ass_path


def save_caption_artifacts(timing_payload: dict, out_dir: Path) -> tuple[Path, Path]:
    chunks = build_caption_chunks(timing_payload)
    chunks_path = out_dir / "captions_chunks.json"
    chunks_path.write_text(
        json.dumps(
            {
                "style": {
                    "active_color": BRIGHT_YELLOW_HEX,
                    "base_color": "#FFFFFF",
                    "outline_color": "#000000",
                    "safe_zone": SAFE_ZONE_CONFIG,
                },
                "chunks": chunks,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    ass_path = write_ass_subtitles(timing_payload, out_dir / "captions.ass")
    return chunks_path, ass_path
