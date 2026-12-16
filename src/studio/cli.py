"""CLI entrypoint for AI Shorts Studio."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

from studio.audio import mix_audio_track
from studio.automation import now_ist_iso, run_daily_production, run_publish_queue
from studio.captions import save_caption_artifacts
from studio.cinematic import (
    analyze_reference_channels,
    approve_cinematic_project,
    list_style_bibles,
    plan_cinematic_project,
    render_cinematic_project,
    run_cinematic_qc,
    update_style_bible,
)
from studio.config import CATEGORIES, CONFIG
from studio.creative import generate_daily_concept, save_dated_production
from studio.dashboard import serve_dashboard
from studio.history import HistoryStore
from studio.models import ProductionPackage, validate_production_json
from studio.publishers.instagram import export_instagram_manual_bundle
from studio.publishers.youtube import authorize_youtube_client, publish_youtube_short
from studio.video import render_video, verify_production_completeness
from studio.voiceover import generate_voiceover

console = Console()


def _render_from_package(
    pkg: ProductionPackage,
    store: HistoryStore,
    speed_override: float | None = None,
    music_path: Path | None = None,
    preview: bool = False,
    style_override: str | None = None,
) -> dict:
    """Validate structured package JSON and run the full audio/video render pipeline."""
    prod_dir = Path(pkg.dated_folder) if pkg.dated_folder else (CONFIG.output_dir / pkg.concept_id)
    prod_dir.mkdir(parents=True, exist_ok=True)
    pkg_json_path = save_dated_production(pkg)
    validated = validate_production_json(pkg_json_path)

    console.print("[cyan]1/4[/] Generating Kokoro voiceover & Whisper word timestamps...")
    timing = generate_voiceover(validated, prod_dir, voice=validated.voice, speed=speed_override)
    save_dated_production(validated)
    console.print(f"    Duration: {timing['duration_s']}s | Alignment: {timing['alignment_mode']}")

    console.print("[cyan]2/4[/] Generating kinetic caption chunks & .ass subtitles...")
    chunks_path, _ = save_caption_artifacts(timing, prod_dir)

    console.print("[cyan]3/4[/] Synthesizing/mixing ducked music bed & synced SFX cues...")
    mixed_audio = mix_audio_track(
        vo_wav=prod_dir / "vo.wav",
        scenes=validated.storyboard,
        music_mood=validated.music_mood,
        duration_s=float(timing["duration_s"]),
        out_audio_path=prod_dir / "mixed_audio.m4a",
        timing_payload=timing,
        music_path=music_path,
    )

    mode_label = "preview (540x960 @ 15fps)" if preview else "final (1080x1920 @ 30fps)"
    console.print(f"[cyan]4/4[/] Rendering {mode_label} [{style_override or validated.visual_style}]...")
    out_mp4 = prod_dir / ("preview_short.mp4" if preview else "final_short.mp4")
    render_info = render_video(
        concept=validated,
        timing_payload=timing,
        captions_chunks_path=chunks_path,
        mixed_audio_path=mixed_audio,
        out_mp4_path=out_mp4,
        make_sheet=True,
        preview=preview,
        style_override=style_override,
    )

    if not preview:
        verify_production_completeness(prod_dir, preview=False)
        yt_plan = publish_youtube_short(out_mp4, validated.metadata, prod_dir, confirm_publish=False)
        ig_bundle = export_instagram_manual_bundle(out_mp4, validated.metadata, prod_dir)
    else:
        yt_plan = {"plan_path": None}
        ig_bundle = {"caption_path": None}

    store.update_status(
        validated.concept_id,
        production_status="preview_ready" if preview else "rendered",
        publishing_status="unpublished" if preview else "youtube:dry_run_ready | instagram:manual_ready",
        output_dir=str(prod_dir),
    )
    summary = {
        "concept_id": validated.concept_id,
        "category": validated.category,
        "visual_style": render_info["visual_style"],
        "preview": preview,
        "dated_folder": str(prod_dir),
        "package_json": str(pkg_json_path),
        "mp4_path": str(out_mp4),
        "duration_s": timing["duration_s"],
        "encoder": render_info["encoder"],
        "validation": render_info["validation"],
        "sheet_path": render_info["sheet_path"],
        "youtube_plan": yt_plan["plan_path"],
        "instagram_caption_path": ig_bundle["caption_path"],
    }
    (prod_dir / "production_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    console.print(f"[bold green]Done![/] Video written to [underline]{out_mp4}[/]")
    return summary


def cmd_research(args: argparse.Namespace) -> int:
    CONFIG.ensure_dirs()
    store = HistoryStore()
    pkg = generate_daily_concept(
        history=store,
        category=args.category,
        topic_hint=args.topic,
        voice=args.voice,
        style=args.style,
        require_live_research=args.live_research,
        record=True,
        save_files=True,
    )
    console.print(f"[bold green]Research & Storyboard Ready:[/] {pkg.concept_title}")
    console.print(f"  Category:  {pkg.category} | Style: {pkg.visual_style}")
    console.print(f"  Folder:    {pkg.dated_folder}")
    console.print(f"  Words:     {pkg.word_count} (~{pkg.target_duration_s}s)")
    console.print(f"  Sources:   {', '.join(s.url for s in pkg.research_sources)}")
    return 0


def cmd_produce(args: argparse.Namespace) -> int:
    CONFIG.ensure_dirs()
    store = HistoryStore()
    pkg = generate_daily_concept(
        history=store,
        category=args.category,
        topic_hint=args.topic,
        voice=args.voice,
        style=args.style,
        require_live_research=args.live_research,
        record=True,
        save_files=True,
    )
    console.print(f"[bold cyan]Concept:[/] {pkg.concept_title} ([green]{pkg.concept_id}[/]) [{pkg.category}]")
    music_p = Path(args.music) if args.music else None
    _render_from_package(
        pkg, store, speed_override=args.speed, music_path=music_p, preview=args.preview, style_override=args.style
    )
    return 0


def cmd_render_package(args: argparse.Namespace) -> int:
    CONFIG.ensure_dirs()
    store = HistoryStore()
    pkg = validate_production_json(Path(args.package_json))
    console.print(f"[bold cyan]Validated Package:[/] {pkg.concept_title} ([green]{pkg.concept_id}[/])")
    music_p = Path(args.music) if args.music else None
    _render_from_package(
        pkg, store, speed_override=args.speed, music_path=music_p, preview=args.preview, style_override=args.style
    )
    return 0


def cmd_daily_produce(args: argparse.Namespace) -> int:
    res = run_daily_production(
        category=args.category,
        topic_hint=args.topic,
        style=args.style,
        speed=args.speed,
        require_live_research=args.live_research,
    )
    console.print_json(data=res)
    return 0


def cmd_publish_queue(args: argparse.Namespace) -> int:
    res = run_publish_queue(
        confirm_publish=args.confirm_publish and not args.dry_run,
        privacy_status=args.privacy,
        now_iso=now_ist_iso() if args.force_now else None,
    )
    console.print_json(data=res)
    return 0


def cmd_auth_youtube(_: argparse.Namespace) -> int:
    CONFIG.ensure_dirs()
    authorize_youtube_client(interactive=True)
    console.print("[bold green]YouTube OAuth2 token authorized and saved securely.[/]")
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    CONFIG.ensure_dirs()
    serve_dashboard(host=args.host, port=args.port)
    return 0


def cmd_automation(args: argparse.Namespace) -> int:
    store = HistoryStore()
    if args.action == "pause":
        store.set_paused(True, reason=args.reason or "Paused by user")
        console.print("[yellow]Automation PAUSED.[/]")
    elif args.action == "resume":
        store.set_paused(False, reason="Resumed by user")
        console.print("[green]Automation RESUMED.[/]")
    elif args.action == "status":
        paused, reason = store.is_paused()
        console.print(f"Paused: {paused} ({reason})" if paused else "Paused: False (ACTIVE)")
        console.print(f"Timezone: {CONFIG.timezone_name} | Now: {now_ist_iso()}")
        console.print(f"Schedule: Produce {CONFIG.daily_produce_hhmm} IST | Publish {CONFIG.daily_publish_hhmm} IST")
    elif args.action == "queue":
        rows = store.list_queue(limit=20)
        table = Table(title="Publishing Queue (content_history.db)")
        table.add_column("Concept ID", style="cyan")
        table.add_column("Scheduled (IST)")
        table.add_column("YouTube", style="green")
        table.add_column("Instagram", style="magenta")
        table.add_column("Video ID / URL")
        for r in rows:
            table.add_row(
                r["concept_id"],
                r["scheduled_for"],
                r["youtube_status"],
                r["instagram_status"],
                r["youtube_url"] or r["youtube_video_id"] or "-",
            )
        console.print(table)
    elif args.action == "logs":
        rows = store.list_logs(limit=25)
        for r in rows:
            console.print(f"[{r['created_at']}] [{r['platform']}:{r['event_type']}] {r['concept_id']} - {r['message']}")
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    store = HistoryStore()
    rows = store.list_recent(limit=args.limit)
    table = Table(title="AI Shorts Studio — Content History (content_history.db)")
    table.add_column("Concept ID", style="cyan")
    table.add_column("Category", style="magenta")
    table.add_column("Title")
    table.add_column("Production", style="green")
    table.add_column("Publishing", style="yellow")
    for r in rows:
        table.add_row(
            r["concept_id"],
            r["category"],
            r["concept_title"],
            r["production_status"],
            r["publishing_status"],
        )
    console.print(table)
    return 0


def cmd_publish(args: argparse.Namespace) -> int:
    prod_dir = Path(args.production_dir)
    pkg = validate_production_json(prod_dir / "concept_package.json")
    mp4_path = prod_dir / "final_short.mp4"

    results = {}
    if args.platform in ("youtube", "all"):
        results["youtube"] = publish_youtube_short(
            mp4_path=mp4_path,
            metadata=pkg.metadata,
            out_dir=prod_dir,
            privacy_status=args.privacy,
            confirm_publish=args.confirm_publish,
        )
    if args.platform in ("instagram", "all"):
        results["instagram"] = export_instagram_manual_bundle(
            mp4_path=mp4_path,
            metadata=pkg.metadata,
            out_dir=prod_dir,
        )

    console.print_json(data=results)
    return 0


def cmd_analyze_refs(args: argparse.Namespace) -> int:
    CONFIG.ensure_dirs()
    if args.override_channel:
        overrides = {}
        if args.character_style:
            overrides["character_style"] = args.character_style
        if args.archetype:
            overrides["archetype"] = args.archetype
        if args.lighting_mood:
            overrides["lighting_mood"] = args.lighting_mood
        bible = update_style_bible(args.override_channel, overrides)
        console.print(f"[bold green]Updated Style Bible:[/] {bible['channel_name']} ({bible['character_style']})")
        return 0

    summary = analyze_reference_channels(frames_per_clip=args.frames)
    table = Table(title="Mode B Reference Channel Analysis")
    table.add_column("Channel")
    table.add_column("Slug")
    table.add_column("Clips", justify="right")
    table.add_column("Frames", justify="right")
    table.add_column("Archetype")
    table.add_column("Character Style")
    for slug, info in summary.items():
        table.add_row(
            info["channel_name"],
            slug,
            str(info["clip_count"]),
            str(info["frame_count"]),
            info["archetype"],
            info["character_style"],
        )
    console.print(table)
    return 0


def cmd_cinematic(args: argparse.Namespace) -> int:
    CONFIG.ensure_dirs()
    store = HistoryStore()
    action = args.action

    if action == "list-styles":
        bibles = list_style_bibles()
        console.print_json(data=[{
            "channel_name": b.get("channel_name"),
            "channel_slug": b.get("channel_slug"),
            "archetype": b.get("archetype"),
            "character_style": b.get("character_style"),
            "lighting_mood": b.get("lighting_mood"),
        } for b in bibles])
        return 0

    if action == "plan":
        if not args.idea:
            raise SystemExit("--idea is required for 'cinematic plan'")
        project = plan_cinematic_project(
            idea=args.idea,
            reference_channel=args.channel,
            target_duration_s=args.duration,
            voice=args.voice,
            speed=args.speed,
        )
        store.record_production(
            concept_id=project.project_id,
            topic_slug=project.project_id,
            concept_title=project.title,
            category=f"Cinematic 3D ({project.reference_channel})",
            research_sources=project.research_sources,
            script=" ".join(s.narration for s in project.scenes),
            creation_date=project.creation_date,
            production_status=project.production_status,
            publishing_status="unpublished",
            output_dir=project.project_dir,
            production_mode="cinematic_3d",
            reference_channel=project.reference_channel,
        )
        console.print(f"[bold green]Cinematic 3D Project Planned:[/] {project.title} ({project.project_id})")
        console.print(f"  Folder: {project.project_dir}")
        console.print(f"  Style:  {project.reference_channel} | Scenes: {len(project.scenes)} | Target: {project.target_duration_s}s")
        return 0

    if action == "run":
        if not args.idea:
            raise SystemExit("--idea is required for 'cinematic run'")
        project = plan_cinematic_project(
            idea=args.idea,
            reference_channel=args.channel,
            target_duration_s=args.duration,
            voice=args.voice,
            speed=args.speed,
        )
        store.record_production(
            concept_id=project.project_id,
            topic_slug=project.project_id,
            concept_title=project.title,
            category=f"Cinematic 3D ({project.reference_channel})",
            research_sources=project.research_sources,
            script=" ".join(s.narration for s in project.scenes),
            creation_date=project.creation_date,
            production_status="planned",
            publishing_status="unpublished",
            output_dir=project.project_dir,
            production_mode="cinematic_3d",
            reference_channel=project.reference_channel,
        )
        console.print(f"[cyan]1/3[/] Preview 3D render ({project.project_id})...")
        render_cinematic_project(project.project_dir, preview=True)
        qc_prev = run_cinematic_qc(project.project_dir, preview=True)
        if not qc_prev["passed"]:
            store.update_status(project.project_id, production_status="preview_qc_failed", qc_status="failed")
            console.print_json(data=qc_prev)
            return 1
        approve_cinematic_project(project.project_dir, True)
        console.print("[cyan]2/3[/] Final 1080x1920 @ 30fps 3D render...")
        fin = render_cinematic_project(project.project_dir, preview=False)
        console.print("[cyan]3/3[/] Running automated final Quality Control...")
        qc_fin = run_cinematic_qc(project.project_dir, preview=False)
        store.update_status(
            project.project_id,
            production_status="qc_passed" if qc_fin["passed"] else "qc_failed",
            qc_status="passed" if qc_fin["passed"] else "failed",
        )
        console.print_json(data={"render": fin, "qc": qc_fin})
        return 0 if qc_fin["passed"] else 1

    if not args.project_dir:
        raise SystemExit(f"--project-dir is required for 'cinematic {action}'")
    pdir = Path(args.project_dir)

    if action == "preview":
        res = render_cinematic_project(pdir, preview=True)
        qc = run_cinematic_qc(pdir, preview=True)
        console.print_json(data={"render": res, "qc": qc})
        return 0 if qc["passed"] else 1

    if action == "approve":
        proj = approve_cinematic_project(pdir, approved=True)
        store.update_status(proj.project_id, production_status="approved")
        console.print(f"[bold green]Approved for final render:[/] {proj.project_id}")
        return 0

    if action == "render":
        res = render_cinematic_project(pdir, preview=False, allow_unapproved_final=args.force)
        qc = run_cinematic_qc(pdir, preview=False)
        console.print_json(data={"render": res, "qc": qc})
        return 0 if qc["passed"] else 1

    if action == "qc":
        qc = run_cinematic_qc(pdir, preview=args.preview)
        console.print_json(data=qc)
        return 0 if qc["passed"] else 1

    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ai-shorts-studio", description="Local faceless Shorts & Reels studio")
    sub = parser.add_subparsers(dest="command", required=True)

    p_res = sub.add_parser("research", help="Research & generate a validated 60-70w storyboard package")
    p_res.add_argument("--category", choices=CATEGORIES, default=None)
    p_res.add_argument("--topic", default=None, help="Optional topic hint")
    p_res.add_argument("--voice", default=None)
    p_res.add_argument(
        "--style",
        choices=["Tall Tale 3D", "Deep Dive 3D", "Night File 3D", "GeoGlobe Map 3D", "ZackD X-Ray 3D"],
        default=None,
    )
    p_res.add_argument("--live-research", action="store_true", help="Require live HTTP Wikipedia verification")
    p_res.set_defaults(func=cmd_research)

    p_prod = sub.add_parser("produce", help="Research, script, and render a new unique 25-30s MP4")
    p_prod.add_argument("--category", choices=CATEGORIES, default=None)
    p_prod.add_argument("--topic", default=None, help="Optional topic hint")
    p_prod.add_argument("--voice", default=None, help="Consistent American English narrator (e.g. am_michael)")
    p_prod.add_argument("--speed", type=float, default=None, help="Voice speed override (e.g. 1.05)")
    p_prod.add_argument(
        "--style",
        choices=["Tall Tale 3D", "Deep Dive 3D", "Night File 3D", "GeoGlobe Map 3D", "ZackD X-Ray 3D"],
        default=None,
    )
    p_prod.add_argument("--preview", action="store_true", help="Render fast 540x960 @ 15fps preview MP4")
    p_prod.add_argument("--music", default=None, help="Optional custom background music WAV/MP3 path")
    p_prod.add_argument("--live-research", action="store_true", help="Require live HTTP Wikipedia verification")
    p_prod.set_defaults(func=cmd_produce)

    p_ren = sub.add_parser("render-package", help="Validate concept_package.json and render MP4")
    p_ren.add_argument("package_json", help="Path to concept_package.json")
    p_ren.add_argument("--speed", type=float, default=None, help="Voice speed override")
    p_ren.add_argument(
        "--style",
        choices=["Tall Tale 3D", "Deep Dive 3D", "Night File 3D", "GeoGlobe Map 3D", "ZackD X-Ray 3D"],
        default=None,
    )
    p_ren.add_argument("--preview", action="store_true", help="Render fast 540x960 @ 15fps preview MP4")
    p_ren.add_argument("--music", default=None, help="Optional custom background music WAV/MP3 path")
    p_ren.set_defaults(func=cmd_render_package)

    p_daily = sub.add_parser("daily-produce", help="Run scheduled 09:00 IST production, verify, and enqueue")
    p_daily.add_argument("--category", choices=CATEGORIES, default=None)
    p_daily.add_argument("--topic", default=None)
    p_daily.add_argument(
        "--style",
        choices=["Tall Tale 3D", "Deep Dive 3D", "Night File 3D", "GeoGlobe Map 3D", "ZackD X-Ray 3D"],
        default=None,
    )
    p_daily.add_argument("--speed", type=float, default=None)
    p_daily.add_argument("--live-research", action="store_true")
    p_daily.set_defaults(func=cmd_daily_produce)

    p_pq = sub.add_parser("publish-queue", help="Process due 14:30 IST YouTube queue items (dry-run by default)")
    p_pq.add_argument("--dry-run", action="store_true", help="Force dry-run even if --confirm-publish is set")
    p_pq.add_argument("--confirm-publish", action="store_true", help="Upload due items via YouTube Data API v3")
    p_pq.add_argument("--privacy", default="public", choices=["private", "unlisted", "public"])
    p_pq.add_argument("--force-now", action="store_true", help="Use current IST time as cutoff")
    p_pq.set_defaults(func=cmd_publish_queue)

    p_auth = sub.add_parser("auth-youtube", help="Run one-time official Google OAuth2 authorization")
    p_auth.set_defaults(func=cmd_auth_youtube)

    p_dash = sub.add_parser("dashboard", help="Launch local central automation dashboard web UI")
    p_dash.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    p_dash.add_argument("--port", type=int, default=int(os.getenv("PORT", "8765")))
    p_dash.set_defaults(func=cmd_dashboard)

    p_auto = sub.add_parser("automation", help="Pause, resume, inspect status, queue, or logs")
    p_auto.add_argument("action", choices=["pause", "resume", "status", "queue", "logs"])
    p_auto.add_argument("--reason", default="")
    p_auto.set_defaults(func=cmd_automation)

    p_hist = sub.add_parser("history", help="Show recent production history")
    p_hist.add_argument("--limit", type=int, default=20)
    p_hist.set_defaults(func=cmd_history)

    p_pub = sub.add_parser("publish", help="Prepare IG manual bundle or YouTube publish (dry-run by default)")
    p_pub.add_argument("production_dir", help="Path to dated output/<YYYY-MM-DD>/<concept_id>")
    p_pub.add_argument("--platform", choices=["youtube", "instagram", "all"], default="all")
    p_pub.add_argument("--privacy", default="private", choices=["private", "unlisted", "public"])
    p_pub.add_argument("--confirm-publish", action="store_true", help="Actually upload to YouTube")
    p_pub.set_defaults(func=cmd_publish)

    p_ref = sub.add_parser("analyze-refs", help="Mode B: Scan reference channels and build Style Bibles")
    p_ref.add_argument("--frames", type=int, default=6, help="Representative frames per video clip")
    p_ref.add_argument("--override-channel", default=None, help="Channel slug for manual Style Bible update")
    p_ref.add_argument("--character-style", default=None, choices=["cinematic_stylized", "stickman_3d", "voxel_pixel", "glb_custom"])
    p_ref.add_argument("--archetype", default=None)
    p_ref.add_argument("--lighting-mood", default=None)
    p_ref.set_defaults(func=cmd_analyze_refs)

    p_cin = sub.add_parser("cinematic", help="Mode B: Cinematic 3D Animation pipeline")
    p_cin.add_argument("action", choices=["list-styles", "plan", "preview", "approve", "render", "qc", "run"])
    p_cin.add_argument("--idea", default=None, help="Video concept / idea for plan or run")
    p_cin.add_argument("--channel", default="Zelva", help="Reference channel or slug (e.g. Zelva, 'Ricks Clips', 'Zack D. Films')")
    p_cin.add_argument("--duration", type=float, default=14.0, help="Target duration in seconds (8-60s)")
    p_cin.add_argument("--voice", default=None, help="Kokoro voice ID override")
    p_cin.add_argument("--speed", type=float, default=None, help="Voice speed override")
    p_cin.add_argument("--project-dir", default=None, help="Path to Mode B project folder")
    p_cin.add_argument("--preview", action="store_true", help="Use preview MP4 when running qc")
    p_cin.add_argument("--force", action="store_true", help="Allow final render without prior manual approval")
    p_cin.set_defaults(func=cmd_cinematic)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
