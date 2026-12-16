"""Mode B Cinematic Planner: IDEA -> RESEARCH -> SCRIPT -> STORYBOARD -> CHARACTERS -> ENVIRONMENTS -> SCENES."""

from __future__ import annotations

import hashlib
import json
import random
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from studio.cinematic.analyzer import analyze_reference_channels, list_style_bibles, slugify_channel
from studio.cinematic.models import (
    CameraMove,
    CharacterBeatPlacement,
    CharacterSpec,
    CinematicProject,
    EnvironmentSetting,
    EnvironmentSpec,
    LightingSpec,
    PropSpec,
    SceneManifestItem,
)
from studio.config import CONFIG
from studio.research import fetch_wikipedia_summary, search_wikipedia_topics


def _infer_setting(idea: str, channel_slug: str) -> EnvironmentSetting:
    txt = f"{idea} {channel_slug}".lower()
    if any(k in txt for k in ("ocean", "sea", "ship", "storm", "wave", "sailor", "water", "island")):
        return "ocean_storm"
    if any(k in txt for k in ("brain", "heart", "sleep", "anatomy", "body", "zack", "medical", "cell", "lung", "pain")):
        return "medical_lab"
    if any(k in txt for k in ("engine", "steam", "drill", "gear", "factory", "locomotive", "machine", "robot")):
        return "factory_machine"
    if any(k in txt for k in ("space", "orbit", "moon", "mars", "planet", "rocket", "star")):
        return "orbital_space"
    if any(k in txt for k in ("rome", "medieval", "king", "war", "castle", "ancient", "history")):
        return "medieval_courtyard"
    if any(k in txt for k in ("city", "tokyo", "japan", "street", "zelva", "neon", "night", "school")):
        return "neon_city"
    return "dramatic_stage"


def _build_environment(setting: EnvironmentSetting, bible: dict[str, Any]) -> EnvironmentSpec:
    pal = bible.get("palette", {})
    key_accent = pal.get("key_accent", "#38BDF8")
    highlight = pal.get("highlight", "#F59E0B")

    presets: dict[EnvironmentSetting, dict[str, Any]] = {
        "ocean_storm": {
            "name": "Stormy Atlantic Deck & Open Sea",
            "sky_top": "#07101F",
            "sky_horizon": "#1C3B57",
            "ground_color": "#0A2A43",
            "fog_color": "#0F2236",
            "fog_density": 0.024,
            "hdri_preset": "ocean_dusk",
            "props": [
                PropSpec(prop_id="prop_ship", name="Oak Deck Cargo Chest", geometry="box", color="#7C4A2D", metalness=0.12, roughness=0.72, position=[-1.8, 0.38, -1.2], scale=[0.95, 0.76, 0.72]),
                PropSpec(prop_id="prop_beacon", name="Distant Lighthouse Beacon", geometry="beacon", color=highlight, metalness=0.3, roughness=0.3, position=[-4.2, 1.4, -7.5], scale=[0.8, 2.2, 0.8]),
            ],
        },
        "medical_lab": {
            "name": "Clinical 3D Anatomy & Cutaway Stage",
            "sky_top": "#08141E",
            "sky_horizon": "#17374A",
            "ground_color": "#0D1E2A",
            "fog_color": "#0B1D29",
            "fog_density": 0.018,
            "hdri_preset": "clinical_lab",
            "props": [
                PropSpec(prop_id="prop_pedestal", name="Diagnostic Pedestal", geometry="cylinder", color="#1E293B", metalness=0.65, roughness=0.25, position=[0.0, 0.03, 0.0], scale=[2.6, 0.06, 2.6]),
                PropSpec(prop_id="prop_core", name="Biometric Energy Sphere", geometry="sphere", color="#22D3EE", metalness=0.2, roughness=0.15, position=[1.6, 1.6, -1.2], scale=[0.45, 0.45, 0.45], spin_speed=1.1),
            ],
        },
        "factory_machine": {
            "name": "Mechanical Engineering & Gear Bay",
            "sky_top": "#12101A",
            "sky_horizon": "#33262A",
            "ground_color": "#1C1B22",
            "fog_color": "#1A1822",
            "fog_density": 0.022,
            "hdri_preset": "studio",
            "props": [
                PropSpec(prop_id="prop_gear_main", name="Primary Brass Drive Gear", geometry="gear", color="#D97706", metalness=0.82, roughness=0.28, position=[-1.8, 1.8, -2.5], scale=[1.4, 1.4, 0.4], spin_speed=1.4),
                PropSpec(prop_id="prop_gear_sec", name="Secondary Steel Pinion", geometry="gear", color="#94A3B8", metalness=0.85, roughness=0.25, position=[1.9, 1.3, -2.2], scale=[0.9, 0.9, 0.4], spin_speed=-2.1),
            ],
        },
        "neon_city": {
            "name": "Cinematic Dusk Urban Corridor",
            "sky_top": "#0D1326",
            "sky_horizon": "#3F2B46",
            "ground_color": "#141824",
            "fog_color": "#1D2033",
            "fog_density": 0.025,
            "hdri_preset": "golden_hour",
            "props": [
                PropSpec(prop_id="prop_arch", name="Urban Steel Frame", geometry="arch", color="#334155", metalness=0.55, roughness=0.4, position=[0.0, 1.8, -4.0], scale=[1.5, 1.4, 1.0]),
                PropSpec(prop_id="prop_console", name="Glowing Street Kiosk", geometry="console", color=key_accent, metalness=0.4, roughness=0.35, position=[1.8, 0.7, -1.4], scale=[0.8, 1.4, 0.6]),
            ],
        },
        "medieval_courtyard": {
            "name": "Ancient Stone Courtyard",
            "sky_top": "#141124",
            "sky_horizon": "#4D323A",
            "ground_color": "#262023",
            "fog_color": "#241D26",
            "fog_density": 0.022,
            "hdri_preset": "golden_hour",
            "props": [
                PropSpec(prop_id="prop_arch_stone", name="Roman Stone Arch", geometry="arch", color="#78716C", metalness=0.05, roughness=0.88, position=[0.0, 1.9, -3.5], scale=[1.6, 1.5, 1.2]),
                PropSpec(prop_id="prop_pillar", name="Marble Column", geometry="cylinder", color="#D6D3D1", metalness=0.05, roughness=0.75, position=[-2.4, 1.5, -2.0], scale=[0.45, 3.0, 0.45]),
            ],
        },
        "orbital_space": {
            "name": "Low-Earth Orbit Platform",
            "sky_top": "#02050D",
            "sky_horizon": "#0A1D3B",
            "ground_color": "#0D1424",
            "fog_color": "#040A18",
            "fog_density": 0.014,
            "hdri_preset": "midnight_noir",
            "props": [
                PropSpec(prop_id="prop_planet", name="Curved Earth Horizon", geometry="sphere", color="#1D4ED8", metalness=0.1, roughness=0.6, position=[0.0, -7.2, -10.0], scale=[8.5, 8.5, 8.5], spin_speed=0.08),
                PropSpec(prop_id="prop_sat", name="Orbital Relay Node", geometry="console", color="#38BDF8", metalness=0.75, roughness=0.22, position=[2.0, 2.2, -2.5], scale=[0.7, 0.7, 0.7], spin_speed=0.5),
            ],
        },
        "dramatic_stage": {
            "name": "Cinematic 3D Spotlight Diorama",
            "sky_top": "#090D1A",
            "sky_horizon": "#1E293B",
            "ground_color": "#0F172A",
            "fog_color": "#0B1120",
            "fog_density": 0.020,
            "hdri_preset": "studio",
            "props": [
                PropSpec(prop_id="prop_pedestal", name="Center Diorama Plinth", geometry="cylinder", color="#1E293B", metalness=0.45, roughness=0.35, position=[0.0, 0.03, 0.0], scale=[2.8, 0.06, 2.8]),
                PropSpec(prop_id="prop_monolith", name="Accent Data Monolith", geometry="box", color=highlight, metalness=0.5, roughness=0.3, position=[-2.0, 1.2, -2.4], scale=[0.7, 2.4, 0.4]),
            ],
        },
    }
    cfg = presets[setting]
    return EnvironmentSpec(
        environment_id=f"env_{setting}",
        name=cfg["name"],
        setting_type=setting,
        sky_top=cfg["sky_top"],
        sky_horizon=cfg["sky_horizon"],
        ground_color=cfg["ground_color"],
        fog_color=cfg["fog_color"],
        fog_density=cfg["fog_density"],
        hdri_preset=cfg["hdri_preset"],
        props=cfg["props"],
    )


def _build_characters(channel_slug: str, setting: EnvironmentSetting, bible: dict[str, Any]) -> list[CharacterSpec]:
    archetype = bible.get("character_style", "cinematic_stylized")
    if archetype not in ("cinematic_stylized", "stickman_3d", "voxel_pixel", "glb_custom"):
        archetype = "cinematic_stylized"

    acc_lead: str = "none"
    outfit_lead = "#38BDF8"
    if setting == "ocean_storm":
        acc_lead = "captain_hat"
        outfit_lead = "#2563EB"
    elif setting == "factory_machine":
        acc_lead = "hard_hat"
        outfit_lead = "#F59E0B"
    elif setting == "medical_lab":
        acc_lead = "xray_core"
        outfit_lead = "#22D3EE"
    elif setting == "neon_city":
        acc_lead = "glasses"
        outfit_lead = "#60A5FA"

    lead = CharacterSpec(
        character_id="char_lead",
        name="Alex",
        role="Protagonist / Narrated Subject",
        archetype=archetype,  # type: ignore[arg-type]
        height_m=1.78,
        skin_color="#FCD5B5" if archetype != "stickman_3d" else "#FFFFFF",
        outfit_primary=outfit_lead,
        outfit_secondary="#0F172A",
        hair_color="#1E293B",
        accessory=acc_lead,  # type: ignore[arg-type]
        pbr_roughness=0.45,
        pbr_metalness=0.15,
    )
    companion = CharacterSpec(
        character_id="char_observer",
        name="Sam",
        role="Secondary Specialist / Foil",
        archetype=archetype,  # type: ignore[arg-type]
        height_m=1.68,
        skin_color="#F1C27D" if archetype != "stickman_3d" else "#FFFFFF",
        outfit_primary="#10B981" if setting != "ocean_storm" else "#E2E8F0",
        outfit_secondary="#1E293B",
        hair_color="#334155",
        accessory="visor" if setting == "orbital_space" else "none",
        pbr_roughness=0.52,
        pbr_metalness=0.10,
    )
    return [lead, companion]


def _research_idea(idea: str) -> tuple[list[dict[str, Any]], list[str]]:
    sources: list[dict[str, Any]] = []
    notes: list[str] = []
    try:
        hits = search_wikipedia_topics(idea, limit=3)
        for title in hits:
            src = fetch_wikipedia_summary(title)
            if src:
                sources.append(src.model_dump())
                for sent in src.summary.split(". "):
                    clean = sent.strip().rstrip(".")
                    if len(clean) >= 22:
                        notes.append(clean + ".")
                break
    except Exception:
        pass

    if not sources:
        slug = "_".join(re.findall(r"[A-Za-z0-9]+", idea)[:5]) or "Short_film"
        sources.append(
            {
                "title": idea.strip().title(),
                "url": f"https://en.wikipedia.org/wiki/{slug}",
                "publisher": "Local Reference Brief",
                "summary": f"Original cinematic 3D narrative exploring: {idea}.",
                "verified": False,
                "http_status": None,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        notes.append(f"Visual narrative grounded in the core mechanics and drama of {idea}.")
    return sources, notes[:4]


def _compose_cinematic_beats(
    idea: str,
    notes: list[str],
    target_duration_s: float,
    archetype: str,
) -> list[dict[str, Any]]:
    """Build 5-6 original story beats calibrated to target_duration_s (e.g., 12s demo or 26s short)."""
    short_mode = target_duration_s <= 16.5
    clean_idea = idea.strip().rstrip(".")
    fact_line = notes[0] if notes else f"Beneath the surface of {clean_idea}, one hidden force drives everything."
    if len(fact_line.split()) > 13:
        fact_line = " ".join(fact_line.split()[:12]).rstrip(",;:") + "."

    if short_mode:
        # 5 snappy scenes (~11-15s demo)
        raw_beats = [
            ("hook", f"Look closely at {clean_idea}—this changes fast.", "establishing_wide", "dolly_in", "point", "riser", "crossfade"),
            ("setup", fact_line, "medium_shot", "orbit_left", "inspect", "pop", "cut"),
            ("escalation", "Watch what happens the moment pressure builds up.", "close_up", "push_in", "react_shock", "whoosh", "whip"),
            ("twist", "One tiny adjustment flips the entire outcome instantly.", "low_angle_hero", "orbit_right", "build_operate", "impact", "flash"),
            ("payoff", "That hidden mechanism makes all the difference.", "high_angle_diorama", "crane_up", "idle_breathe", "ding", "crossfade"),
        ]
    else:
        # 6 cinematic scenes (~25-28s)
        raw_beats = [
            ("hook", f"Most people completely miss what happens during {clean_idea}.", "establishing_wide", "dolly_in", "look_around", "riser", "crossfade"),
            ("setup", fact_line, "medium_shot", "orbit_left", "inspect", "pop", "cut"),
            ("escalation", "At first, everything looks steady and completely under control.", "over_shoulder", "truck_right", "walk", "whoosh", "crossfade"),
            ("escalation", "Then hidden forces compound until the whole balance tilts.", "macro_cutaway", "push_in", "react_shock", "pop", "whip"),
            ("twist", "Watch how one decisive move reverses the danger in seconds.", "low_angle_hero", "orbit_right", "build_operate", "impact", "flash"),
            ("payoff", f"Seeing {clean_idea} in 3D makes that invisible rule unforgettable.", "high_angle_diorama", "crane_up", "point", "ding", "crossfade"),
        ]

    weights = [max(4, len(b[1].split())) + 1.5 for b in raw_beats]
    tot_w = sum(weights)
    durations = [round(max(1.8, target_duration_s * w / tot_w), 2) for w in weights]
    diff = round(target_duration_s - sum(durations), 2)
    durations[-1] = round(max(1.8, durations[-1] + diff), 2)

    out: list[dict[str, Any]] = []
    t_cur = 0.0
    for idx, (beat, dur) in enumerate(zip(raw_beats, durations)):
        role, nar, shot, move, action, sfx, trans = beat
        out.append(
            {
                "beat_index": idx,
                "role": role,
                "narration": nar,
                "duration": dur,
                "start_s": round(t_cur, 2),
                "end_s": round(t_cur + dur, 2),
                "shot_type": shot,
                "movement": move,
                "action": action,
                "sfx_cue": sfx,
                "transition": trans,
            }
        )
        t_cur += dur
    return out


def _camera_coords_for_shot(shot_type: str, movement: str, beat_idx: int) -> CameraMove:
    presets: dict[str, tuple[list[float], list[float], list[float], float]] = {
        "establishing_wide": ([0.0, 2.5, 6.2], [0.4, 2.0, 4.6], [0.0, 1.25, 0.0], 45.0),
        "medium_shot": ([-1.8, 1.85, 4.2], [1.0, 1.75, 3.8], [0.0, 1.35, 0.0], 40.0),
        "close_up": ([0.5, 1.78, 3.0], [0.0, 1.72, 2.2], [0.0, 1.52, 0.0], 35.0),
        "over_shoulder": ([-1.3, 1.8, 2.6], [-0.8, 1.85, 2.1], [0.4, 1.38, -0.4], 38.0),
        "low_angle_hero": ([1.2, 0.72, 3.4], [-0.7, 1.1, 2.9], [0.0, 1.42, 0.0], 42.0),
        "high_angle_diorama": ([0.0, 2.9, 4.4], [0.0, 3.9, 5.5], [0.0, 1.15, 0.0], 44.0),
        "macro_cutaway": ([0.0, 1.55, 3.4], [0.0, 1.45, 2.1], [0.0, 1.3, 0.0], 34.0),
    }
    s_pos, e_pos, look, fov = presets.get(shot_type, presets["medium_shot"])
    if beat_idx % 2 == 1 and shot_type == "medium_shot":
        s_pos = [-s_pos[0], s_pos[1], s_pos[2]]
    return CameraMove(
        shot_type=shot_type,  # type: ignore[arg-type]
        movement=movement,  # type: ignore[arg-type]
        fov=fov,
        start_pos=s_pos,
        end_pos=e_pos,
        look_at=look,
    )


def plan_cinematic_project(
    idea: str,
    reference_channel: str | None = None,
    target_duration_s: float = 26.0,
    voice: str | None = None,
    speed: float | None = None,
    output_root: Path | None = None,
) -> CinematicProject:
    """Execute Mode B planning stages (IDEA -> ... -> SCENE MANIFEST) and write stage files."""
    bibles = list_style_bibles()
    if not bibles:
        analyze_reference_channels(frames_per_clip=4)
        bibles = list_style_bibles()

    chosen_bible: dict[str, Any] = {}
    if reference_channel and bibles:
        req_slug = slugify_channel(reference_channel)
        for b in bibles:
            if b["channel_slug"] == req_slug or reference_channel.lower() in b["channel_name"].lower():
                chosen_bible = b
                break
    if not chosen_bible and bibles:
        chosen_bible = random.choice(bibles)
    if not chosen_bible:
        chosen_bible = {
            "channel_name": reference_channel or "Cinematic Default",
            "channel_slug": slugify_channel(reference_channel or "cinematic-default"),
            "archetype": "cinematic_2d_3d_hybrid",
            "character_style": "cinematic_stylized",
            "lighting_mood": "dramatic_rim",
            "palette": {"key_accent": "#38BDF8", "highlight": "#F59E0B"},
        }

    ch_slug = chosen_bible["channel_slug"]
    setting = _infer_setting(idea, ch_slug)
    env = _build_environment(setting, chosen_bible)
    chars = _build_characters(ch_slug, setting, chosen_bible)
    sources, notes = _research_idea(idea)
    beats = _compose_cinematic_beats(idea, notes, target_duration_s, chosen_bible.get("archetype", ""))

    key_accent = chosen_bible.get("palette", {}).get("key_accent", "#38BDF8")
    highlight = chosen_bible.get("palette", {}).get("highlight", "#F59E0B")

    scenes: list[SceneManifestItem] = []
    for b in beats:
        idx = b["beat_index"]
        use_both = idx in (1, 4) and b["shot_type"] not in ("close_up", "macro_cutaway")
        lead_x = -0.52 if use_both else 0.0
        placements = [
            CharacterBeatPlacement(
                character_id=chars[0].character_id,
                action=b["action"],  # type: ignore[arg-type]
                position=[lead_x, 0.0, 0.0],
                yaw_deg=18.0 if use_both else 6.0,
            )
        ]
        if use_both:
            placements.append(
                CharacterBeatPlacement(
                    character_id=chars[1].character_id,
                    action="look_around" if idx == 1 else "inspect",
                    position=[0.72, 0.0, -0.35],
                    yaw_deg=-24.0,
                )
            )

        is_twist = b["role"] == "twist"
        lighting = LightingSpec(
            mood=chosen_bible.get("lighting_mood", "dramatic_rim"),
            key_color="#FFE4C4" if not is_twist else "#FCA5A5",
            key_intensity=2.7 if is_twist else 2.2,
            fill_color=key_accent,
            fill_intensity=0.95,
            rim_color=highlight if not is_twist else "#EF4444",
            rim_intensity=2.4 if is_twist else 1.7,
            ambient_intensity=0.52,
        )
        cam = _camera_coords_for_shot(b["shot_type"], b["movement"], idx)
        scenes.append(
            SceneManifestItem(
                scene_id=f"scene_{idx + 1:02d}",
                beat_index=idx,
                role=b["role"],
                duration=b["duration"],
                start_s=b["start_s"],
                end_s=b["end_s"],
                environment_id=env.environment_id,
                characters=[p.character_id for p in placements],
                actions=placements,
                camera=cam,
                lighting=lighting,
                narration=b["narration"],
                visual_description=f"{b['shot_type']} in {env.name} ({chosen_bible['channel_name']} inspired)",
                sound_effects=f"{b['sfx_cue']} cue synced to {b['transition']} transition",
                sfx_cue=b["sfx_cue"],
                transition=b["transition"],
            )
        )

    now_utc = datetime.now(timezone.utc)
    date_str = now_utc.strftime("%Y-%m-%d")
    slug_idea = re.sub(r"[^a-z0-9]+", "-", idea.lower()).strip("-")[:36] or "cinematic"
    project_id = f"cin3d-{slug_idea}-{uuid.uuid4().hex[:6]}"
    proj_dir = (output_root or (CONFIG.output_dir / "cinematic")) / date_str / project_id
    proj_dir.mkdir(parents=True, exist_ok=True)

    full_script = " ".join(s.narration for s in scenes)
    title = idea.strip().rstrip(".").title()[:88]
    tags = [w for w in re.findall(r"[a-z]+", idea.lower()) if len(w) > 3][:5] + ["3danimation", "shorts"]
    hashtags = [f"#{t}" for t in tags] + ["#shorts", "#3d", "#storytelling"]

    project = CinematicProject(
        project_id=project_id,
        idea=idea,
        title=title,
        reference_channel=chosen_bible["channel_name"],
        channel_slug=ch_slug,
        archetype=chosen_bible.get("archetype", "cinematic_2d_3d_hybrid"),
        target_duration_s=round(sum(s.duration for s in scenes), 2),
        word_count=len(full_script.split()),
        creation_date=now_utc.isoformat(),
        project_dir=str(proj_dir),
        voice=voice or CONFIG.default_voice,
        speed=float(speed if speed is not None else 1.10),
        music_mood="tension_drop" if setting in ("ocean_storm", "medical_lab") else "kinetic_pulse",
        background_music_instructions=f"Cinematic 3D score inspired by {chosen_bible['channel_name']} pacing ({chosen_bible.get('lighting_mood', 'dramatic')}).",
        research_sources=sources,
        characters=chars,
        environments=[env],
        scenes=scenes,
        metadata={
            "youtube_title": f"{title} #Shorts"[:100],
            "youtube_description": f"{scenes[0].narration}\n\nInspired by {chosen_bible['channel_name']} 3D visual grammar.\n\n" + " ".join(hashtags[:8]),
            "youtube_tags": tags,
            "instagram_caption": f"{scenes[0].narration}\n\nFollow for daily 3D stories!\n\n" + " ".join(hashtags[:10]),
            "hashtags": hashtags[:10],
        },
        approved_for_final=False,
        production_status="planned",
    )

    save_cinematic_stage_files(project)
    return project


def save_cinematic_stage_files(project: CinematicProject) -> Path:
    proj_dir = Path(project.project_dir)
    proj_dir.mkdir(parents=True, exist_ok=True)
    (proj_dir / "01_idea_research.json").write_text(
        json.dumps(
            {
                "project_id": project.project_id,
                "idea": project.idea,
                "reference_channel": project.reference_channel,
                "research_sources": project.research_sources,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (proj_dir / "02_script_storyboard.json").write_text(
        json.dumps(
            {
                "title": project.title,
                "target_duration_s": project.target_duration_s,
                "word_count": project.word_count,
                "background_music_instructions": project.background_music_instructions,
                "beats": [
                    {
                        "scene_id": s.scene_id,
                        "role": s.role,
                        "duration": s.duration,
                        "narration": s.narration,
                        "visual_description": s.visual_description,
                    }
                    for s in project.scenes
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (proj_dir / "03_characters.json").write_text(
        json.dumps([c.model_dump() for c in project.characters], indent=2),
        encoding="utf-8",
    )
    (proj_dir / "04_environments.json").write_text(
        json.dumps([e.model_dump() for e in project.environments], indent=2),
        encoding="utf-8",
    )
    (proj_dir / "05_scene_manifest.json").write_text(
        json.dumps([s.model_dump() for s in project.scenes], indent=2),
        encoding="utf-8",
    )
    proj_path = proj_dir / "cinematic_project.json"
    proj_path.write_text(project.model_dump_json(indent=2), encoding="utf-8")
    return proj_path
