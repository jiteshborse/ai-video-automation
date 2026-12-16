"""Local Kokoro-82M TTS synthesis and faster-whisper word-level forced alignment."""

from __future__ import annotations

import difflib
import gc
import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

from studio.config import CONFIG
from studio.models import VideoConcept

KOKORO_RELEASE_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")


def ensure_kokoro_models(model_dir: Path | None = None) -> tuple[str, str]:
    target_dir = model_dir or CONFIG.kokoro_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []
    for fname in KOKORO_FILES:
        dest = target_dir / fname
        if not dest.exists() or dest.stat().st_size < 1_000_000:
            part = dest.with_suffix(dest.suffix + ".part")
            print(f"[kokoro] Downloading {fname} (one-time local cache)...", flush=True)
            urllib.request.urlretrieve(KOKORO_RELEASE_BASE + fname, part)
            os.replace(part, dest)
        paths.append(str(dest))
    return paths[0], paths[1]


def _trim_silence(samples: np.ndarray, sr: int, threshold: float = 0.01, pad_s: float = 0.035) -> np.ndarray:
    idx = np.where(np.abs(samples) > threshold)[0]
    if len(idx) == 0:
        return samples
    start = max(0, int(idx[0] - pad_s * sr))
    end = min(len(samples), int(idx[-1] + pad_s * sr))
    return samples[start:end]


def _norm_word(word: str) -> str:
    return re.sub(r"[^a-z0-9']", "", word.lower())


def align_line_words(
    words: list[str],
    line_start: float,
    line_end: float,
    heard_words: list[tuple[str, float, float]],
) -> list[list[float]]:
    """Map script words to [start, end] timestamps using Whisper anchors + proportional fill."""
    n = len(words)
    if n == 0:
        return []
    lengths = [max(1, len(_norm_word(w))) for w in words]
    total_len = sum(lengths)
    cur = line_start
    prop: list[list[float]] = []
    for length in lengths:
        dur = max(0.0, line_end - line_start) * length / total_len
        prop.append([cur, cur + dur])
        cur += dur

    if not heard_words:
        return prop

    sm = difflib.SequenceMatcher(
        a=[_norm_word(w) for w in words],
        b=[_norm_word(h[0]) for h in heard_words],
        autojunk=False,
    )
    times: list[list[float] | None] = [None] * n
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            hw = heard_words[blk.b + k]
            times[blk.a + k] = [float(hw[1]), float(hw[2])]

    i = 0
    while i < n:
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < n and times[j] is None:
            j += 1
        seg_start = times[i - 1][1] if i > 0 and times[i - 1] is not None else line_start
        seg_end = times[j][0] if j < n and times[j] is not None else line_end
        seg_lens = lengths[i:j]
        seg_sum = sum(seg_lens)
        cur = seg_start
        for k, length in enumerate(seg_lens):
            dur = max(0.0, seg_end - seg_start) * length / seg_sum
            times[i + k] = [cur, cur + dur]
            cur += dur
        i = j

    # Ensure monotonic non-negative intervals
    out: list[list[float]] = []
    prev_end = line_start
    for pair in times:
        s, e = pair if pair is not None else (prev_end, prev_end + 0.05)
        s = max(prev_end, s)
        e = max(s + 0.04, e)
        out.append([round(s, 3), round(e, 3)])
        prev_end = e
    return out


def _synthesize_lines(kokoro, lines: list[str], voice_spec: str, speed: float) -> tuple[list[np.ndarray], int]:
    if ":" in voice_spec or "," in voice_spec:
        parts = [p.split(":") for p in voice_spec.split(",")]
        total_w = sum(float(w) for _, w in parts)
        voice_arg = sum(kokoro.get_voice_style(n.strip()) * (float(w) / total_w) for n, w in parts)
    else:
        voice_arg = voice_spec

    line_arrays: list[np.ndarray] = []
    sr = 24000
    for line in lines:
        x, sr = kokoro.create(line, voice=voice_arg, speed=speed, lang="en-us")
        trimmed = _trim_silence(np.asarray(x, dtype=np.float32), sr)
        line_arrays.append(trimmed)
    return line_arrays, sr


def _assemble_audio(
    line_arrays: list[np.ndarray],
    lines: list[str],
    sr: int,
    base_gap: float,
    tail_pad: float = 0.25,
) -> tuple[np.ndarray, list[tuple[float, float]]]:
    chunks: list[np.ndarray] = []
    spans: list[tuple[float, float]] = []
    t = 0.0
    for i, (arr, line) in enumerate(zip(line_arrays, lines)):
        dur = len(arr) / sr
        spans.append((t, t + dur))
        chunks.append(arr)
        t += dur
        if i < len(line_arrays) - 1:
            gap = base_gap + (0.06 if line.rstrip().endswith((".", "!", "?")) else 0.0)
            chunks.append(np.zeros(int(gap * sr), dtype=np.float32))
            t += gap
    if tail_pad > 0:
        chunks.append(np.zeros(int(tail_pad * sr), dtype=np.float32))
    audio = np.concatenate(chunks)
    peak = max(1e-6, float(np.abs(audio).max()))
    audio = (audio / peak) * 0.89
    return audio, spans


def generate_voiceover(
    concept: VideoConcept,
    out_dir: Path,
    voice: str | None = None,
    speed: float | None = None,
    min_duration_s: float | None = None,
    max_duration_s: float | None = None,
) -> dict:
    """Synthesize WAV narration with Kokoro, free it, then align words with Whisper.

    Models are strictly loaded sequentially and released via gc.collect() to stay
    well within an 8 GB RAM budget.
    """
    from kokoro_onnx import Kokoro

    out_dir.mkdir(parents=True, exist_ok=True)
    onnx_path, voices_path = ensure_kokoro_models()

    min_dur = float(CONFIG.min_duration_s if min_duration_s is None else min_duration_s)
    max_dur = float(CONFIG.max_duration_s if max_duration_s is None else max_duration_s)
    target_mid = (min_dur + max_dur) * 0.5
    lines = (
        list(concept.script_lines)
        if hasattr(concept, "script_lines")
        else [s.narration for s in concept.scenes]
    )

    # Phase 1: Load ONLY Kokoro ONNX, synthesize, and release immediately
    kokoro = Kokoro(onnx_path, voices_path)
    chosen_voice = voice or getattr(concept, "voice", None) or CONFIG.default_voice
    active_speed = float(speed if speed is not None else getattr(concept, "speed", 1.12))
    base_gap = 0.24
    line_arrays, sr = _synthesize_lines(kokoro, lines, chosen_voice, active_speed)
    audio, spans = _assemble_audio(line_arrays, lines, sr, base_gap=base_gap)
    total_dur = len(audio) / sr

    # Auto-tune pace if outside configured duration window
    if total_dur > max_dur:
        ratio = total_dur / max(1.0, max_dur - 1.0)
        active_speed = min(1.38, max(active_speed + 0.06, round(active_speed * ratio, 2)))
        line_arrays, sr = _synthesize_lines(kokoro, lines, chosen_voice, active_speed)
        audio, spans = _assemble_audio(line_arrays, lines, sr, base_gap=0.18, tail_pad=0.18)
        total_dur = len(audio) / sr
        if total_dur > max_dur:
            audio, spans = _assemble_audio(line_arrays, lines, sr, base_gap=0.06, tail_pad=0.05)
            total_dur = len(audio) / sr
        if total_dur > max_dur:
            active_speed = min(1.48, round(active_speed * (total_dur / max(1.0, max_dur - 1.0)), 2))
            line_arrays, sr = _synthesize_lines(kokoro, lines, chosen_voice, active_speed)
            audio, spans = _assemble_audio(line_arrays, lines, sr, base_gap=0.08, tail_pad=0.05)
            total_dur = len(audio) / sr

    if total_dur < min_dur:
        if total_dur < (min_dur - 2.0):
            slower = max(0.88, min(active_speed - 0.05, round(active_speed * (total_dur / target_mid), 2)))
            if slower < active_speed:
                active_speed = slower
                line_arrays, sr = _synthesize_lines(kokoro, lines, chosen_voice, active_speed)
                audio, spans = _assemble_audio(line_arrays, lines, sr, base_gap=base_gap, tail_pad=0.35)
                total_dur = len(audio) / sr
        if total_dur < min_dur:
            speech_dur = sum(len(arr) / sr for arr in line_arrays)
            punct_extra = sum(
                0.06 if ln.rstrip().endswith((".", "!", "?")) else 0.0
                for ln in lines[:-1]
            )
            n_gaps = max(1, len(lines) - 1)
            needed = max(0.0, (min_dur + 0.5) - speech_dur - punct_extra)
            adj_gap = min(0.55, max(0.18, (needed - 0.35) / n_gaps))
            adj_tail = max(0.35, needed - adj_gap * n_gaps)
            audio, spans = _assemble_audio(
                line_arrays, lines, sr, base_gap=adj_gap, tail_pad=adj_tail
            )
            total_dur = len(audio) / sr

    # Free Kokoro completely before loading Whisper
    del line_arrays
    del kokoro
    gc.collect()

    # Save clean narration-only high-quality PCM_16 WAV separately with -1.5 dBFS headroom
    peak = max(1e-6, float(np.abs(audio).max()))
    audio = (audio / peak) * 0.84
    vo_wav = out_dir / "vo.wav"
    sf.write(str(vo_wav), audio, sr, subtype="PCM_16")

    vo_mp3 = out_dir / "vo.mp3"
    subprocess.run(
        [CONFIG.ffmpeg_bin, "-y", "-loglevel", "error", "-i", str(vo_wav), "-b:a", "192k", str(vo_mp3)],
        check=True,
    )

    # Phase 2: Load ONLY Whisper (int8 CPU) on 16 kHz resampled array, then release immediately
    from faster_whisper import WhisperModel

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    heard: list[tuple[str, float, float]] = []
    whisper_transcript = ""
    alignment_mode = "whisper"
    try:
        CONFIG.whisper_dir.mkdir(parents=True, exist_ok=True)
        try:
            wm = WhisperModel(
                CONFIG.whisper_model,
                device="cpu",
                compute_type=CONFIG.whisper_compute_type,
                cpu_threads=4,
                download_root=str(CONFIG.whisper_dir),
                local_files_only=True,
            )
        except Exception:
            wm = WhisperModel(
                CONFIG.whisper_model,
                device="cpu",
                compute_type=CONFIG.whisper_compute_type,
                cpu_threads=4,
                download_root=str(CONFIG.whisper_dir),
                local_files_only=False,
            )
        n16 = int(len(audio) * 16000 / sr)
        a16 = np.interp(np.linspace(0, len(audio) - 1, n16), np.arange(len(audio)), audio).astype(np.float32)
        segments, _ = wm.transcribe(a16, word_timestamps=True, language="en")
        seg_list = list(segments)
        whisper_transcript = " ".join(s.text.strip() for s in seg_list if s.text.strip())
        heard = [(w.word.strip(), float(w.start), float(w.end)) for seg in seg_list for w in (seg.words or [])]
        del seg_list
        del a16
        del wm
        gc.collect()
    except Exception as exc:
        alignment_mode = f"proportional_fallback ({exc.__class__.__name__})"

    timing_lines: list[dict] = []
    for idx, (line_text, (s, e)) in enumerate(zip(lines, spans)):
        inline = [h for h in heard if (s - 0.06) <= ((h[1] + h[2]) / 2.0) <= (e + 0.06)]
        words = line_text.split()
        tw = align_line_words(words, s, e, inline)
        timing_lines.append(
            {
                "beat_index": idx,
                "text": line_text,
                "start": round(s, 3),
                "end": round(e, 3),
                "words": [[w, pair[0], pair[1]] for w, pair in zip(words, tw)],
            }
        )
        if idx < len(concept.scenes):
            concept.scenes[idx].start_s = round(s, 3)
            concept.scenes[idx].end_s = round(e if idx < len(concept.scenes) - 1 else total_dur, 3)

    # Make scene boundaries continuous with no black frames between beats
    for idx in range(len(concept.scenes) - 1):
        concept.scenes[idx].end_s = concept.scenes[idx + 1].start_s
    if concept.scenes:
        concept.scenes[0].start_s = 0.0
        concept.scenes[-1].end_s = round(total_dur, 3)
    for sc in concept.scenes:
        if hasattr(sc, "duration"):
            sc.duration = round(max(0.5, sc.end_s - sc.start_s), 3)

    payload = {
        "duration_s": round(total_dur, 3),
        "sample_rate": sr,
        "voice": chosen_voice,
        "speed_used": active_speed,
        "sequential_model_loading": True,
        "alignment_mode": alignment_mode,
        "whisper_transcript": whisper_transcript,
        "whisper_words_detected": len(heard),
        "lines": timing_lines,
    }
    (out_dir / "vo_timing.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload
