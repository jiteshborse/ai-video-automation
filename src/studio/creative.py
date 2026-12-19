"""Daily content research, 60-70 word script & storyboard generator with dated output."""

from __future__ import annotations

import hashlib
import json
import random
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from typing import Any

import requests

from studio.config import CATEGORIES, CONFIG
from studio.history import HistoryStore, compute_fingerprint
from studio.models import (
    ColorPalette,
    MetadataBundle,
    ProductionPackage,
    ResearchSource,
    StoryboardScene,
    validate_production_json,
)
from studio.research import fetch_wikipedia_summary, research_topic, search_wikipedia_topics
from studio.topics import PALETTES, TOPIC_BLUEPRINTS

AMERICAN_VOICES = ["am_michael", "am_onyx", "af_heart", "af_bella"]
DEFAULT_AMERICAN_NARRATOR = "am_michael"

DEFAULT_STYLE_BY_CATEGORY: dict[str, str] = {
    "Strange History": "Tall Tale 3D",
    "Business Stories": "Tall Tale 3D",
    "Science Explained": "Deep Dive 3D",
    "Mysteries": "Night File 3D",
    "Survival Scenarios": "Tall Tale 3D",
}

DISCOVERY_SEEDS: dict[str, list[str]] = {
    "Strange History": [
        "Great Molasses Flood",
        "Emu War",
        "Dancing plague of 1518",
        "Tarrare",
        "Operation Paul Bunyan",
    ],
    "Science Explained": [
        "Sonoluminescence",
        "Mpemba effect",
        "Tardigrade",
        "Cosmic microwave background",
        "Triboluminescence",
    ],
    "Mysteries": [
        "Wow! signal",
        "Bloop",
        "D. B. Cooper",
        "Lead Masks Case",
        "Sailing stones",
    ],
    "Business Stories": [
        "Tulip mania",
        "New Coke",
        "Kodak",
        "Sega Dreamcast",
        "BlackBerry",
    ],
    "Survival Scenarios": [
        "Juliane Koepcke",
        "Shackleton's Endurance expedition",
        "Steven Callahan",
        "Ada Blackjack",
        "Uruguayan Air Force Flight 571",
    ],
}

TRENDING_HYBRID_STYLES: dict[str, str] = {
    "Strange History": "ZackD X-Ray 3D",
    "Science Explained": "ZackD X-Ray 3D",
    "Mysteries": "GeoGlobe Map 3D",
    "Business Stories": "GeoGlobe Map 3D",
    "Survival Scenarios": "ZackD X-Ray 3D",
}


def _build_metadata(title: str, hook: str, category: str, tags: list[str]) -> MetadataBundle:
    clean_tags = [re.sub(r"[^a-z0-9]", "", t.lower()) for t in tags if t.strip()][:6]
    cat_tag = re.sub(r"[^a-z0-9]", "", category.lower())
    base_hashtags = [f"#{t}" for t in clean_tags] + [f"#{cat_tag}", "#shorts", "#reels", "#didyouknow"]
    seen: set[str] = set()
    hashtags: list[str] = []
    for h in base_hashtags:
        if h not in seen:
            seen.add(h)
            hashtags.append(h)

    yt_title = f"{title} #Shorts"
    if len(yt_title) > 100:
        yt_title = title[:92].rstrip() + " #Shorts"

    yt_desc = (
        f"{hook}\n\n"
        f"Category: {category}\n"
        f"In under 30 seconds: {title}.\n"
        f"Follow for one new {category.lower()} story every day!\n\n"
        + " ".join(hashtags[:10])
    )
    ig_caption = (
        f"{hook}\n\n"
        f"{title} — broken down in under 30 seconds.\n\n"
        f"Save this for later and follow for one new {category.lower()} story every day!\n\n"
        + " ".join(hashtags[:10])
    )
    return MetadataBundle(
        youtube_title=yt_title,
        youtube_description=yt_desc,
        youtube_tags=clean_tags + [cat_tag, "shorts", "reels"],
        instagram_caption=ig_caption,
        hashtags=hashtags[:10],
    )


def _calibrate_scene_durations(lines: list[str], target_total: float = 27.5) -> list[float]:
    """Compute realistic per-scene durations summing cleanly inside 25.0-30.0s."""
    weights = [max(4, len(ln.split())) + 1.5 for ln in lines]
    total_w = sum(weights)
    raw = [round(max(2.6, min(7.5, target_total * w / total_w)), 2) for w in weights]
    diff = round(target_total - sum(raw), 2)
    if raw:
        raw[-1] = round(max(2.6, min(8.0, raw[-1] + diff)), 2)
    return raw


def _trim_to_word_budget(text: str, max_words: int = 13) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words]).rstrip(",;:") + "."


def _blueprint_to_package(
    bp: dict[str, Any],
    sources: list[ResearchSource],
    notes: list[str],
    dated_root: Path,
    creation_iso: str,
    voice_override: str | None = None,
    style_override: str | None = None,
) -> ProductionPackage:
    pal = ColorPalette(**PALETTES[bp["palette"]])
    lines = [b[1] for b in bp["beats"]]
    script_text = " ".join(lines)
    word_count = len(script_text.split())
    durations = _calibrate_scene_durations(lines, target_total=27.5)
    total_dur = round(sum(durations), 2)

    storyboard: list[StoryboardScene] = []
    cursor_t = 0.0
    for idx, (beat, dur) in enumerate(zip(bp["beats"], durations)):
        (
            role,
            narration,
            template,
            headline,
            sublabel,
            m_from,
            m_to,
            m_unit,
            cam_motion,
            trans,
            sfx_cue,
            vis_desc,
            char_act,
            cam_desc,
            sfx_desc,
        ) = beat
        storyboard.append(
            StoryboardScene(
                beat_index=idx,
                role=role,
                narration=narration,
                scene_duration=dur,
                visual_description=vis_desc,
                character_actions=char_act,
                camera_movements=cam_desc,
                sound_effects=sfx_desc,
                background_music_instructions=bp["music_instructions"],
                visual_template=template,
                headline=headline,
                sublabel=sublabel,
                metric_from=float(m_from),
                metric_to=float(m_to),
                metric_unit=m_unit,
                accent_color=pal.primary if idx % 2 == 0 else pal.secondary,
                camera_motion=cam_motion,
                transition=trans,
                sfx_cue=sfx_cue,
                start_s=round(cursor_t, 2),
                end_s=round(cursor_t + dur, 2),
            )
        )
        cursor_t += dur

    topic_slug = bp["topic_slug"]
    concept_id = f"{topic_slug}-{uuid.uuid4().hex[:6]}"
    prod_folder = dated_root / concept_id
    fp = compute_fingerprint(topic_slug, script_text)
    metadata = _build_metadata(bp["concept_title"], lines[0], bp["category"], bp["tags"])

    return ProductionPackage(
        concept_id=concept_id,
        topic_slug=topic_slug,
        concept_title=bp["concept_title"],
        category=bp["category"],
        creation_date=creation_iso,
        dated_folder=str(prod_folder),
        research_sources=sources,
        research_notes=notes,
        script=script_text,
        script_lines=lines,
        word_count=word_count,
        target_duration_s=total_dur,
        voice=voice_override or CONFIG.default_voice,
        speed=CONFIG.default_speed,
        visual_style=style_override or bp.get("visual_style") or DEFAULT_STYLE_BY_CATEGORY.get(bp["category"], "Tall Tale 3D"),
        music_mood=bp.get("music_mood", "kinetic_pulse"),
        background_music_instructions=bp["music_instructions"],
        palette=pal,
        storyboard=storyboard,
        metadata=metadata,
        production_status="script_ready",
        publishing_status="unpublished",
        fingerprint=fp,
    )


def _synthesize_researched_blueprint(
    topic_hint: str,
    category: str,
    used_slugs: set[str],
    require_live: bool = False,
) -> tuple[dict[str, Any], list[ResearchSource], list[str]]:
    """Research a fresh topic on Wikipedia and build a ~65-word 6-beat storyboard."""
    hits = search_wikipedia_topics(topic_hint, limit=5)
    src: ResearchSource | None = None
    for title in hits:
        slug_cand = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:42]
        if slug_cand in used_slugs:
            continue
        fetched = fetch_wikipedia_summary(title)
        if fetched:
            src = fetched
            break

    if not src:
        if require_live:
            raise RuntimeError(f"Could not find live Wikipedia research for '{topic_hint}'")
        clean_title = topic_hint.strip().title()
        slug = re.sub(r"[^a-z0-9]+", "-", topic_hint.lower()).strip("-")[:42] or f"topic-{uuid.uuid4().hex[:6]}"
        quote_title = quote("_".join(clean_title.split()), safe="")
        src = ResearchSource(
            title=clean_title,
            url=f"https://en.wikipedia.org/wiki/{quote_title}",
            publisher="Wikipedia Reference (offline fallback)",
            summary=f"Factual overview exploring the verified mechanisms and surprising history of {clean_title}.",
            verified=False,
            http_status=None,
            fetched_at=datetime.now(timezone.utc).isoformat(),
        )
        sentences = [
            f"Most people overlook the true story behind {clean_title}.",
            f"Behind the surface, {clean_title} reveals a sharp hidden pattern.",
            "Small structural forces compound quietly until everything flips unexpectedly.",
        ]
    else:
        slug = re.sub(r"[^a-z0-9]+", "-", src.title.lower()).strip("-")[:42]
        raw_sents = [s.strip().rstrip(".") + "." for s in src.summary.split(". ") if len(s.strip()) > 20]
        sentences = raw_sents[:3] if len(raw_sents) >= 2 else [src.summary[:140]]

    fact1 = _trim_to_word_budget(sentences[0], 11)
    fact2 = _trim_to_word_budget(sentences[1] if len(sentences) > 1 else sentences[0], 12)
    short_name = src.title[:22].upper()

    rng = random.Random(hashlib.md5(slug.encode()).hexdigest())
    pal_name = rng.choice(list(PALETTES.keys()))
    voice = DEFAULT_AMERICAN_NARRATOR
    mood = rng.choice(["ambient_cosmos", "kinetic_pulse", "tension_drop"])
    music_inst = "Minimalist documentary synth pulse at low volume under clear voiceover, swelling softly on the twist."

    frames = [
        [
            f"Most people have no idea how surprising {src.title} really is.",
            fact1,
            fact2,
            f"At first glance, {src.title} looks ordinary and predictable.",
            "Yet one overlooked detail completely flips how the story unfolds.",
            f"That single insight makes {src.title} unforgettable once spotted.",
        ],
        [
            f"Few stories illustrate hidden cause and effect better than {src.title}.",
            fact1,
            fact2,
            f"Observers initially misread what drove {src.title} forward.",
            "Closer evidence exposed a sharp turning point nobody expected.",
            f"Remember {src.title} next time surface appearances look obvious.",
        ],
        [
            f"Here is why {src.title} still fascinates researchers around the world.",
            fact1,
            fact2,
            f"Standard explanations could not account for every clue in {src.title}.",
            "Only careful measurement revealed the real mechanism underneath.",
            f"And that discovery permanently reshaped how experts view {src.title}.",
        ],
    ]
    lines = rng.choice(frames)
    # Keep total word count strictly inside 58-70 words
    if len(" ".join(lines).split()) < 58 and len(sentences) > 2:
        lines[3] = _trim_to_word_budget(sentences[2], 12) + " " + lines[3]
    for _ in range(12):
        if len(" ".join(lines).split()) >= 58:
            break
        lines[4] = lines[4].rstrip(".") + " right before your eyes."
        if len(" ".join(lines).split()) < 58:
            lines[0] = lines[0].rstrip(".") + " today."
    for _ in range(12):
        if len(" ".join(lines).split()) <= 70:
            break
        lines[1] = _trim_to_word_budget(lines[1], max(5, len(lines[1].split()) - 2))
        lines[2] = _trim_to_word_budget(lines[2], max(5, len(lines[2].split()) - 2))
        if len(" ".join(lines).split()) > 70:
            lines[3] = _trim_to_word_budget(lines[3], max(5, len(lines[3].split()) - 2))

    beats = [
        ("hook", lines[0], "pulse_orbit", short_name, category.upper(), 0, 100, "%", "zoom_in", "crossfade", "riser",
         f"Glowing orbital emblem introducing {src.title}.", "Narrator silhouette highlights primary focal ring.", "Smooth push-in toward title ring.", "Soft synth riser"),
        ("setup", lines[1], "network_nodes", "KEY CONTEXT", "VERIFIED FACT", 0, 60, "%", "pan_right", "wipe_up", "pop",
         f"Connected fact nodes illustrating context of {src.title}.", "Researcher silhouette connects archival clues.", "Pan right across node diagram.", "Crisp UI pop"),
        ("mechanism", lines[2], "wave_signal", "CORE MECHANISM", "FACTUAL DETAIL", 15, 85, "%", "dolly_push", "crossfade", "whoosh",
         "Dynamic waveform illustrating cause-and-effect progression.", "Analyst character tracks shifting signal lines.", "Dolly push along wave crest.", "Smooth air whoosh"),
        ("mechanism", lines[3], "split_compare", "MYTH VS FACT", "CLOSER LOOK", 30, 80, "%", "pan_left", "cut", "pop",
         "Side-by-side comparison contrasting assumption against evidence.", "Observer silhouette tilts scale toward evidence.", "Pan left across split cards.", "Clean pop cue"),
        ("twist", lines[4], "timeline_counter", "THE TURNING POINT", "CRITICAL SHIFT", 0, 95, "%", "impact_shake", "flash", "impact",
         "Circular highlight ring locking onto critical turning point.", "Subject reacts as pivotal detail illuminates.", "Micro impact shake on reveal.", "Deep impact thump"),
        ("payoff", lines[5], "spotlight_quote", "KEY TAKEAWAY", category.upper(), 0, 100, "%", "zoom_out", "zoom_through", "chime",
         "Minimalist takeaway quote card summarizing the verified insight.", "Silhouette steps back as full picture resolves.", "Slow zoom out to final frame.", "Warm resolution chime"),
    ]

    notes = [s for s in sentences[:4]]
    bp = {
        "topic_slug": slug,
        "category": category,
        "concept_title": f"The Surprising Truth About {src.title}"[:95],
        "music_mood": mood,
        "music_instructions": music_inst,
        "palette": pal_name,
        "voice": voice,
        "tags": list(dict.fromkeys([w for w in re.findall(r"[a-z]+", src.title.lower()) if len(w) > 3][:4] + ["facts", "shorts", "explained"])),
        "beats": beats,
    }
    return bp, [src], notes


def save_dated_production(pkg: ProductionPackage) -> Path:
    """Write validated JSON files & script brief into the dated production folder."""
    prod_dir = Path(pkg.dated_folder)
    prod_dir.mkdir(parents=True, exist_ok=True)

    pkg_json_path = prod_dir / "concept_package.json"
    pkg_json_path.write_text(pkg.model_dump_json(indent=2), encoding="utf-8")

    # Validate round-trip JSON before returning
    validate_production_json(pkg_json_path)

    (prod_dir / "research.json").write_text(
        json.dumps(
            {
                "concept_id": pkg.concept_id,
                "concept_title": pkg.concept_title,
                "category": pkg.category,
                "research_notes": pkg.research_notes,
                "sources": [s.model_dump() for s in pkg.research_sources],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (prod_dir / "storyboard.json").write_text(
        json.dumps(
            {
                "concept_id": pkg.concept_id,
                "target_duration_s": pkg.target_duration_s,
                "word_count": pkg.word_count,
                "background_music_instructions": pkg.background_music_instructions,
                "scenes": [s.model_dump() for s in pkg.storyboard],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (prod_dir / "metadata.json").write_text(pkg.metadata.model_dump_json(indent=2), encoding="utf-8")

    md = [
        f"# {pkg.concept_title}",
        "",
        f"- **Concept ID:** `{pkg.concept_id}`",
        f"- **Category:** `{pkg.category}`",
        f"- **Creation Date:** `{pkg.creation_date}`",
        f"- **Word Count:** `{pkg.word_count}` words (~`{pkg.target_duration_s}s`)",
        f"- **Background Music:** {pkg.background_music_instructions}",
        "",
        "## Research Sources",
        *[f"- [{s.title}]({s.url}) (verified={s.verified}, status={s.http_status})" for s in pkg.research_sources],
        "",
        "## Narration Script",
        *[f"{i}. {line}" for i, line in enumerate(pkg.script_lines, 1)],
        "",
        "## Scene-by-Scene Storyboard",
    ]
    for s in pkg.storyboard:
        md.extend(
            [
                f"### Scene {s.beat_index + 1} ({s.role}, {s.scene_duration}s)",
                f"- **Narration:** {s.narration}",
                f"- **Visual:** {s.visual_description}",
                f"- **Character Actions:** {s.character_actions}",
                f"- **Camera:** {s.camera_movements}",
                f"- **SFX:** {s.sound_effects}",
                "",
            ]
        )
    (prod_dir / "script.md").write_text("\n".join(md), encoding="utf-8")
    return pkg_json_path


def generate_daily_concept(
    history: HistoryStore | None = None,
    category: str | None = None,
    topic_hint: str | None = None,
    voice: str | None = None,
    style: str | None = None,
    output_root: Path | None = None,
    require_live_research: bool = False,
    record: bool = True,
    save_files: bool = True,
) -> ProductionPackage:
    """Research, generate, validate, and save one original 25-30s production package."""
    if category is not None and category not in CATEGORIES:
        raise ValueError(f"Category must be one of {CATEGORIES}, got {category!r}")

    store = history or HistoryStore()
    now_dt = datetime.now(timezone.utc)
    creation_iso = now_dt.isoformat()
    date_folder = now_dt.strftime("%Y-%m-%d")
    dated_root = (output_root or CONFIG.output_dir) / date_folder

    used_slugs = store.used_topic_slugs()
    candidates = [
        bp for bp in TOPIC_BLUEPRINTS
        if bp["topic_slug"] not in used_slugs and (category is None or bp["category"] == category)
    ]

    if topic_hint:
        hint_l = topic_hint.lower()
        matched = [
            bp for bp in candidates
            if hint_l in bp["topic_slug"] or hint_l in bp["concept_title"].lower() or any(hint_l in t for t in bp["tags"])
        ]
        candidates = matched
    elif style:
        style_matched = [bp for bp in candidates if bp.get("visual_style") == style]
        if style_matched:
            candidates = style_matched

    rng = random.Random()
    if candidates:
        rng.shuffle(candidates)
        selected_pkg: ProductionPackage | None = None
        for bp in candidates:
            sources, notes = research_topic(
                wiki_titles=bp["wiki_titles"],
                fallback_url=bp["fallback_url"],
                fallback_title=bp["concept_title"],
                fallback_summary=bp["fallback_summary"],
                require_live=require_live_research,
            )
            pkg = _blueprint_to_package(
                bp, sources, notes, dated_root, creation_iso, voice_override=voice, style_override=style
            )
            is_dup, _ = store.check_duplicate(
                pkg.topic_slug,
                pkg.concept_title,
                pkg.script,
                source_urls=[s.url for s in pkg.research_sources],
            )
            if not is_dup:
                selected_pkg = pkg
                break
        if selected_pkg is None:
            candidates = []
        else:
            pkg = selected_pkg

    if not candidates:
        chosen_cat = category or rng.choice(CATEGORIES)
        seed_pool = list(DISCOVERY_SEEDS.get(chosen_cat, []))
        rng.shuffle(seed_pool)
        attempts = [topic_hint] if topic_hint else seed_pool + [f"{chosen_cat} landmark event {uuid.uuid4().hex[:4]}"]
        selected_pkg: ProductionPackage | None = None
        last_reason = ""
        for hint in attempts:
            if not hint:
                continue
            bp, sources, notes = _synthesize_researched_blueprint(
                topic_hint=hint,
                category=chosen_cat,
                used_slugs=used_slugs,
                require_live=require_live_research,
            )
            cand_pkg = _blueprint_to_package(
                bp, sources, notes, dated_root, creation_iso, voice_override=voice, style_override=style
            )
            is_dup, reason = store.check_duplicate(
                cand_pkg.topic_slug,
                cand_pkg.concept_title,
                cand_pkg.script,
                source_urls=[s.url for s in cand_pkg.research_sources],
            )
            if not is_dup:
                selected_pkg = cand_pkg
                break
            last_reason = reason or "duplicate"
        if selected_pkg is None:
            raise RuntimeError(f"Generated concept collided with history: {last_reason}")
        pkg = selected_pkg

    # Strict schema validation before saving or passing to video engine
    pkg = ProductionPackage.model_validate(pkg.model_dump())

    if save_files:
        save_dated_production(pkg)

    if record:
        store.record_production(
            concept_id=pkg.concept_id,
            topic_slug=pkg.topic_slug,
            concept_title=pkg.concept_title,
            category=pkg.category,
            research_sources=[s.model_dump() for s in pkg.research_sources],
            script=pkg.script,
            creation_date=pkg.creation_date,
            production_status=pkg.production_status,
            publishing_status=pkg.publishing_status,
            output_dir=pkg.dated_folder,
        )
    return pkg


# Backwards-compatible wrapper for Stage 2-4 tests
def generate_unique_concept(
    history: HistoryStore | None = None,
    pillar: str | None = None,
    topic_hint: str | None = None,
    voice: str | None = None,
    record: bool = True,
) -> ProductionPackage:
    return generate_daily_concept(
        history=history,
        category=pillar if pillar in CATEGORIES else None,
        topic_hint=topic_hint,
        voice=voice,
        record=record,
        save_files=False,
    )
