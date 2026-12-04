import logging
import math
import subprocess
import sys
from array import array
from dataclasses import dataclass
from functools import lru_cache
from statistics import mean, median

from celery.exceptions import SoftTimeLimitExceeded

from .media import MediaError, media_input

logger = logging.getLogger(__name__)
FRAME_SIZE = 32 * 18


@dataclass(frozen=True)
class Highlight:
    start: int
    score: int


def extract(source, threads, *options):
    try:
        return subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-filter_threads", str(threads),
             *media_input(source, threads), *options, "pipe:1"],
            capture_output=True, check=True, timeout=120,
        ).stdout
    except subprocess.SubprocessError:
        raise MediaError("FFmpeg no pudo analizar las señales del video.") from None


def amplitudes(raw_audio, sample_rate, seconds):
    samples = array("h", raw_audio)
    if sys.byteorder == "big":
        samples.byteswap()
    levels = []
    for start in range(0, len(samples), sample_rate):
        chunk = samples[start:start + sample_rate]
        rms = math.sqrt(mean(sample * sample for sample in chunk)) / 32768
        levels.append(max(-90, 20 * math.log10(max(rms, 1e-8))))
    return (levels + [-90] * seconds)[:seconds]


def motion_levels(frames, seconds):
    movement = [[] for _ in range(seconds)]
    for frame in range(1, len(frames) // FRAME_SIZE):
        second = frame // 2
        if second >= seconds:
            break
        offset = frame * FRAME_SIZE
        previous = frames[offset - FRAME_SIZE:offset]
        current = frames[offset:offset + FRAME_SIZE]
        movement[second].append(mean(abs(a - b) for a, b in zip(previous, current)))
    return [max(values, default=0) for values in movement]


@lru_cache(maxsize=1)
def transcriber(model, threads):
    from faster_whisper import WhisperModel

    return WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=threads)


def speech_segments(raw_audio, model, threads):
    if not raw_audio or not model:
        return []
    try:
        import numpy as np

        pcm = np.frombuffer(raw_audio, dtype="<i2").astype(np.float32) / 32768
        segments, _ = transcriber(model, threads).transcribe(pcm, vad_filter=True, beam_size=1)
        return [(segment.start, segment.end, segment.text.strip()) for segment in segments if segment.text.strip()]
    except SoftTimeLimitExceeded:
        raise
    except Exception:
        logger.exception("Faster-Whisper unavailable. Ranking continues using audio and video.")
        return []


def signal_scores(audio, motion, speech):
    baseline_audio, baseline_motion = median(audio), median(motion)
    # A change must be both noticeable above the baseline and visible or audible
    # in absolute terms. This rejects steady noise, silence and static frames.
    audio_scores = [min(100, max(0, (value + 47) * 4) * .45 +
                        min(65, max(0, (value - max(-65, baseline_audio) - 3) * 6)))
                    if value > -48 else 0 for value in audio]
    motion_scores = [min(100, min(50, value * 2.0) +
                         min(55, max(0, value - baseline_motion - 1.5) * 7))
                     if value >= 2 else 0 for value in motion]
    speech_scores = [0] * len(audio)
    for start, end, phrase in speech:
        words = len(phrase.split())
        score = min(80, 48 + 8 * words / max(1, end - start)) if words >= 4 else 0
        for second in range(max(0, math.floor(start)), min(len(audio), math.ceil(end))):
            speech_scores[second] = max(speech_scores[second], score)
    combined = []
    for scores in zip(audio_scores, motion_scores, speech_scores):
        first, second, third = sorted(scores, reverse=True)
        combined.append(min(100, first + .18 * second + .08 * third))
    return combined


def choose_highlights(scores, speech, length, duration, limit, min_score):
    candidates = []
    cut_points = {second for start, end, _ in speech for second in range(math.floor(start) + 1, math.ceil(end))}
    for start in range(max(0, math.floor(length - duration)) + 1):
        window = scores[start:start + duration]
        strongest = sorted(window, reverse=True)[:4]
        if not strongest or strongest[-1] < 12:
            continue
        penalty = 8 * ((start in cut_points) + (start + duration in cut_points))
        score = round(.75 * mean(strongest) + .25 * mean(window) - penalty)
        if score >= min_score:
            candidates.append(Highlight(start, score))

    selected = []
    for candidate in sorted(candidates, key=lambda item: (-item.score, item.start)):
        if all(abs(candidate.start - existing.start) >= duration for existing in selected):
            selected.append(candidate)
        if len(selected) == limit:
            break
    return selected


def find_highlights(source, video, *, duration, limit, min_score, threads, whisper_model):
    if video.duration < duration:
        raise MediaError("El video es más corto que la duración elegida para los clips.")
    seconds = math.ceil(video.duration)
    frames = extract(source, threads, "-map", f"0:{video.index}", "-an", "-vf",
                     "fps=2,scale=32:18:flags=area,format=gray", "-threads", "1", "-f", "rawvideo")
    sample_rate = 16000 if whisper_model else 4000
    audio = b""
    if video.audio_index is not None:
        audio = extract(source, threads, "-map", f"0:{video.audio_index}", "-vn",
                        "-af", f"aresample={sample_rate}:async=1:first_pts=0",
                        "-ac", "1", "-c:a", "pcm_s16le", "-f", "s16le")
    speech = speech_segments(audio, whisper_model, threads)
    scores = signal_scores(amplitudes(audio, sample_rate, seconds), motion_levels(frames, seconds), speech)
    return choose_highlights(scores, speech, video.duration, duration, limit, min_score)
