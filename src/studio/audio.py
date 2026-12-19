"""Procedural SFX (pops, dings, whooshes, impacts), music beds, and ducked anti-clipping mixer."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, filtfilt

from studio.config import CONFIG
from studio.models import SceneDirective

SR = 44100
EMPHASIS_WORDS = {
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
    "hundred", "thousand", "million", "billion", "percent", "zero", "never",
    "only", "fastest", "shortest", "accidentally", "escaped", "bankruptcy",
}


def _butter_lowpass(data: np.ndarray, cutoff_hz: float, sr: int = SR, order: int = 3) -> np.ndarray:
    b, a = butter(order, cutoff_hz / (0.5 * sr), btype="low")
    return filtfilt(b, a, data).astype(np.float32)


def _butter_bandpass(data: np.ndarray, low_hz: float, high_hz: float, sr: int = SR, order: int = 2) -> np.ndarray:
    b, a = butter(order, [low_hz / (0.5 * sr), high_hz / (0.5 * sr)], btype="band")
    return filtfilt(b, a, data).astype(np.float32)


def _save_wav(path: Path, samples: np.ndarray, peak_db: float = 0.82) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = max(1e-6, float(np.abs(samples).max()))
    norm = (samples / peak) * peak_db
    sf.write(str(path), norm.astype(np.float32), SR, subtype="PCM_16")
    return path


def ensure_sfx_library(sfx_dir: Path | None = None) -> dict[str, Path]:
    """Generate clean procedural SFX files (whoosh, pop, ding, riser, impact, chime)."""
    target = sfx_dir or CONFIG.sfx_dir
    target.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)
    files: dict[str, Path] = {}

    # 1. Whoosh
    p_whoosh = target / "whoosh.wav"
    if not p_whoosh.exists():
        t = np.linspace(0, 0.36, int(SR * 0.36), endpoint=False)
        noise = rng.standard_normal(len(t)).astype(np.float32)
        env = np.sin(np.pi * t / 0.36) ** 1.6
        filt = _butter_bandpass(noise, 350, 2600)
        sweep = 0.25 * np.sin(2 * np.pi * (180 + 420 * (t / 0.36)) * t)
        _save_wav(p_whoosh, (filt * 1.4 + sweep) * env, 0.72)
    files["whoosh"] = p_whoosh

    # 2. Pop
    p_pop = target / "pop.wav"
    if not p_pop.exists():
        t = np.linspace(0, 0.085, int(SR * 0.085), endpoint=False)
        freq = 360 + 780 * np.exp(-t * 40)
        phase = 2 * np.pi * np.cumsum(freq) / SR
        env = np.exp(-t * 48)
        _save_wav(p_pop, np.sin(phase) * env, 0.78)
    files["pop"] = p_pop

    # 3. Ding (crisp bright UI bell)
    p_ding = target / "ding.wav"
    if not p_ding.exists():
        t = np.linspace(0, 0.48, int(SR * 0.48), endpoint=False)
        sig = (
            0.65 * np.sin(2 * np.pi * 1318.5 * t)
            + 0.30 * np.sin(2 * np.pi * 2637.0 * t)
            + 0.15 * np.sin(2 * np.pi * 3951.0 * t)
        )
        env = (1 - np.exp(-t * 260)) * np.exp(-t * 7.5)
        _save_wav(p_ding, sig * env, 0.75)
    files["ding"] = p_ding

    # 4. Riser
    p_riser = target / "riser.wav"
    if not p_riser.exists():
        t = np.linspace(0, 0.95, int(SR * 0.95), endpoint=False)
        freq = 140 + 680 * (t / 0.95) ** 2.1
        phase = 2 * np.pi * np.cumsum(freq) / SR
        noise = _butter_bandpass(rng.standard_normal(len(t)).astype(np.float32), 600, 4200)
        env = (t / 0.95) ** 1.8 * np.exp(-np.maximum(0, t - 0.85) * 28)
        _save_wav(p_riser, (0.65 * np.sin(phase) + 0.35 * noise) * env, 0.72)
    files["riser"] = p_riser

    # 5. Impact
    p_impact = target / "impact.wav"
    if not p_impact.exists():
        t = np.linspace(0, 0.48, int(SR * 0.48), endpoint=False)
        freq = 135 * np.exp(-t * 14) + 42
        phase = 2 * np.pi * np.cumsum(freq) / SR
        sub = np.sin(phase) * np.exp(-t * 7.5)
        crack = _butter_lowpass(rng.standard_normal(len(t)).astype(np.float32), 1800) * np.exp(-t * 36)
        _save_wav(p_impact, sub + 0.45 * crack, 0.84)
    files["impact"] = p_impact

    # 6. Chime
    p_chime = target / "chime.wav"
    if not p_chime.exists():
        t = np.linspace(0, 0.9, int(SR * 0.9), endpoint=False)
        freqs = [523.25, 659.25, 783.99, 1046.5]
        sig = sum(np.sin(2 * np.pi * f * t) * (0.7 ** i) for i, f in enumerate(freqs))
        env = (1 - np.exp(-t * 140)) * np.exp(-t * 4.2)
        _save_wav(p_chime, sig * env, 0.72)
    files["chime"] = p_chime

    return files


def ensure_music_tracks(music_dir: Path | None = None, duration_s: float = 34.0) -> dict[str, Path]:
    """Generate voice-friendly ambient background beds if custom tracks are absent."""
    target = music_dir or CONFIG.music_dir
    target.mkdir(parents=True, exist_ok=True)
    n = int(SR * duration_s)
    t = np.linspace(0, duration_s, n, endpoint=False)

    specs = {
        "ambient_cosmos": {
            "chords": [(130.81, 196.00, 246.94), (110.00, 164.81, 220.00), (146.83, 220.00, 261.63), (98.00, 146.83, 196.00)],
            "pulse_hz": 1.0,
            "cutoff": 850.0,
        },
        "kinetic_pulse": {
            "chords": [(146.83, 220.00, 261.63), (130.81, 196.00, 246.94), (116.54, 174.61, 220.00), (130.81, 196.00, 261.63)],
            "pulse_hz": 2.0,
            "cutoff": 1150.0,
        },
        "tension_drop": {
            "chords": [(110.00, 164.81, 196.00), (103.83, 155.56, 196.00), (98.00, 146.83, 196.00), (87.31, 130.81, 174.61)],
            "pulse_hz": 1.5,
            "cutoff": 900.0,
        },
    }

    tracks: dict[str, Path] = {}
    for mood, cfg in specs.items():
        custom_mp3 = target / f"{mood}.mp3"
        if custom_mp3.exists():
            tracks[mood] = custom_mp3
            continue
        p_wav = target / f"{mood}.wav"
        if not p_wav.exists():
            pad = np.zeros(n, dtype=np.float32)
            bar_s = duration_s / 8.0
            chords = cfg["chords"]
            for b in range(8):
                s_idx = int(b * bar_s * SR)
                e_idx = min(n, int((b + 1) * bar_s * SR))
                tb = t[s_idx:e_idx] - (b * bar_s)
                chord = chords[b % len(chords)]
                val = 0.45 * np.sin(2 * np.pi * (chord[0] * 0.5) * tb)
                for f in chord:
                    val += 0.22 * np.sin(2 * np.pi * f * tb)
                    val += 0.12 * np.sin(2 * np.pi * (f * 1.003) * tb)
                dur_b = len(tb) / SR
                env = np.minimum(1.0, tb / 0.18) * np.minimum(1.0, np.maximum(0.0, dur_b - tb) / 0.25)
                pad[s_idx:e_idx] = (val * env).astype(np.float32)
            pulse = 0.72 + 0.28 * np.sin(2 * np.pi * cfg["pulse_hz"] * t)
            pad = _butter_lowpass(pad * pulse, cfg["cutoff"])
            _save_wav(p_wav, pad, 0.55)
        tracks[mood] = p_wav
    return tracks


def plan_sfx_cues(
    scenes: list[SceneDirective],
    timing_payload: dict | None = None,
) -> list[dict]:
    """Build synchronized SFX cue list aligned with scene transitions and narration words."""
    cues: list[dict] = []
    used_times: list[float] = []

    def _can_place(t_s: float, min_spacing: float = 0.8) -> bool:
        return all(abs(t_s - prev) >= min_spacing for prev in used_times)

    # 1. Scene transition cues
    for scene in scenes:
        cue = scene.sfx_cue
        if cue == "none":
            continue
        t_s = max(0.0, float(scene.start_s))
        cues.append({"cue": cue, "t": round(t_s, 3), "source": "scene_transition"})
        used_times.append(t_s)

    # 2. Narration emphasis cues (pops/dings on key spoken numbers or turning words)
    if timing_payload:
        for line in timing_payload.get("lines", []):
            for word, ws, _ in line.get("words", []):
                parts = [p for p in re.split(r"[^a-z0-9]+", word.lower()) if p]
                is_num = any(p.isdigit() or p in EMPHASIS_WORDS for p in parts)
                if is_num and _can_place(float(ws), min_spacing=1.1):
                    cue_name = "ding" if any(p.isdigit() for p in parts) else "pop"
                    label = "-".join(parts)
                    cues.append({"cue": cue_name, "t": round(float(ws), 3), "source": f"narration:{label}"})
                    used_times.append(float(ws))
                    break

    return sorted(cues, key=lambda c: c["t"])


def measure_audio_levels(audio_path: Path) -> dict[str, float]:
    """Run FFmpeg volumedetect to inspect max_volume and mean_volume (dBFS)."""
    res = subprocess.run(
        [
            CONFIG.ffmpeg_bin,
            "-hide_banner",
            "-i",
            str(audio_path),
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    max_v = 0.0
    mean_v = -90.0
    for line in res.stderr.splitlines():
        if "max_volume:" in line:
            max_v = float(line.split("max_volume:")[1].split("dB")[0].strip())
        elif "mean_volume:" in line:
            mean_v = float(line.split("mean_volume:")[1].split("dB")[0].strip())
    return {"max_volume_db": max_v, "mean_volume_db": mean_v}


def mix_audio_track(
    vo_wav: Path,
    scenes: list[SceneDirective],
    music_mood: str,
    duration_s: float,
    out_audio_path: Path,
    timing_payload: dict | None = None,
    music_path: Path | None = None,
) -> Path:
    """Mix voiceover, sidechain-ducked background music, and synced SFX without clipping."""
    sfx_map = ensure_sfx_library()
    music_map = ensure_music_tracks(duration_s=max(34.0, duration_s + 2.0))
    music_file = music_path if (music_path and music_path.exists()) else music_map.get(
        music_mood, next(iter(music_map.values()))
    )

    cues = plan_sfx_cues(scenes, timing_payload=timing_payload)
    inputs = ["-i", str(vo_wav), "-stream_loop", "-1", "-i", str(music_file)]
    fade_out_st = max(0.0, duration_s - 1.5)

    # Split VO so sidechaincompress ducks music dynamically whenever narrator speaks
    fc_parts = [
        "[0:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,volume=1.0,asplit=2[vo_main][vo_sc];",
        f"[1:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=0:{duration_s:.3f},volume=0.24,"
        f"afade=t=in:st=0:d=0.6,afade=t=out:st={fade_out_st:.3f}:d=1.5[bg_raw];",
        "[bg_raw][vo_sc]sidechaincompress=threshold=0.018:ratio=7:attack=30:release=340:makeup=1[bg_ducked];",
    ]
    mix_labels = ["[vo_main]", "[bg_ducked]"]
    inp_idx = 2

    for item in cues:
        cue = item["cue"]
        if cue not in sfx_map:
            continue
        sfx_path = sfx_map[cue]
        delay_ms = max(0, int(item["t"] * 1000))
        if item["source"].startswith("narration:"):
            vol = 0.16
        elif cue in ("impact", "riser"):
            vol = 0.26
        else:
            vol = 0.20
        inputs += ["-i", str(sfx_path)]
        lbl = f"[sx{inp_idx}]"
        fc_parts.append(
            f"[{inp_idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"adelay={delay_ms}|{delay_ms},volume={vol}{lbl};"
        )
        mix_labels.append(lbl)
        inp_idx += 1

    # Gentle bus compression + brickwall limiter at 0.89 (-1.0 dBFS) prevents any clipping
    fc_parts.append(
        "".join(mix_labels)
        + f"amix=inputs={len(mix_labels)}:normalize=0:duration=first,"
        "acompressor=threshold=-12dB:ratio=2.2:attack=10:release=120,"
        "alimiter=limit=0.89:attack=5:release=50[aout]"
    )
    filter_complex = "".join(fc_parts)

    out_audio_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        CONFIG.ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        "[aout]",
        "-t",
        f"{duration_s:.3f}",
    ]
    if out_audio_path.suffix.lower() == ".wav":
        cmd += ["-c:a", "pcm_s16le"]
    else:
        cmd += ["-c:a", "aac", "-b:a", "192k"]
    cmd.append(str(out_audio_path))

    subprocess.run(cmd, check=True)
    return out_audio_path
