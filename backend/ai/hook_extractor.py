"""Transcript-based ranking with intro exclusion and non-overlapping selection."""
from __future__ import annotations
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import math
import unicodedata

HIGH_ENERGY_WORDS = {
    "never", "always", "secret", "shocking", "truth", "exposed", "amazing",
    "unbelievable", "crazy", "incredible", "best", "worst", "hack", "viral",
    "sach", "important", "must", "wait", "stop", "listen", "mistake", "risk",
    "why", "how", "kya", "kaise", "kyun", "profit", "loss", "galti",
    "सच", "क्यों", "कैसे", "गलती", "रहस्य", "जरूरी",
}

@dataclass
class HookSegment:
    start: float
    end: float
    duration: float
    score: float
    text: str


def _near(boundaries: list[float], value: float) -> bool:
    index = bisect_left(boundaries, value)
    return any(abs(value - point) < .08 for point in boundaries[max(0, index-1):index+1])


def clean_word(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFC", text).casefold()
                   if c.isalnum() or unicodedata.category(c).startswith("M"))


def _score_segment(words: list[dict], duration: float) -> float:
    text = " ".join(w["word"].strip() for w in words)
    tokens = [clean_word(w["word"]) for w in words]
    energy = sum(t in HIGH_ENERGY_WORDS for t in tokens)
    confidence = sum(float(w.get("prob", w.get("probability", 1))) for w in words) / max(1, len(words))
    density = len(words) / max(duration, 1)
    question = "?" in text or (tokens and tokens[0] in {"why", "how", "what", "kya", "kaise", "kyun", "क्यों", "कैसे"})
    intro = any(phrase in text.casefold() for phrase in ("welcome", "my name is", "in this video", "aaj ki video", "introduction"))
    insight = any(phrase in text.casefold() for phrase in ("because", "the reason", "remember", "for example", "isliye", "mat karo"))
    score = 20 + min(25, energy / max(duration / 15, 1) * 5) + min(15, density * 5)
    score += 10 * confidence + 12 * bool(question) + 10 * insight
    score += 5 if text.rstrip().endswith((".", "!", "?", "।")) else 0
    score -= 25 * intro
    return round(max(0, min(100, score)), 2)


def extract_hooks(words: list[dict], total_duration: float | None = None, target: int = 3,
                  min_dur: float = 15, max_dur: float = 60, window_step: float = 1) -> list[HookSegment]:
    clean = sorted([w for w in words if str(w.get("word", "")).strip()
                    and math.isfinite(float(w.get("start", 0)))
                    and math.isfinite(float(w.get("end", 0)))
                    and float(w.get("end", 0)) > float(w.get("start", 0))], key=lambda w: w["start"])
    if not clean:
        raise ValueError("No usable speech was found. Upload a video with clear spoken audio.")
    total = float(total_duration if total_duration is not None else max(w["end"] for w in clean))
    if total <= 0 or not math.isfinite(total):
        raise ValueError("Invalid source duration")
    lower = total * .1 if total > 90 else 0
    if total - lower < min_dur:
        # A source shorter than 15s can only yield one complete, shorter clip.
        selected = [w for w in clean if w["start"] < total]
        return [HookSegment(0, total, total, _score_segment(selected, total),
                            " ".join(w["word"].strip() for w in selected))]
    starts = [float(w["start"]) for w in clean]
    sentence_starts = {starts[0]}
    sentence_ends = set()
    for i, word in enumerate(clean):
        if str(word["word"]).rstrip().endswith((".", "!", "?", "।")):
            sentence_ends.add(float(word["end"]))
            if i + 1 < len(clean):
                sentence_starts.add(starts[i + 1])
        if i and word["start"] - clean[i - 1]["end"] > .8:
            sentence_starts.add(starts[i])
            sentence_ends.add(float(clean[i - 1]["end"]))
    sentence_ends.add(float(clean[-1]["end"]))
    ordered_ends = sorted(sentence_ends)
    ordered_starts = sorted(sentence_starts)
    candidate_starts = {round(lower + i * window_step, 3)
                        for i in range(int((total - lower - min_dur) / window_step) + 1)}
    candidate_starts.update(t for t in starts if lower <= t <= total - min_dur)
    candidates = []
    for start in sorted(candidate_starts):
        # Include complete sentence endings, rather than only arbitrary windows.
        natural_ends = ordered_ends[bisect_left(ordered_ends, start + min_dur):bisect_right(ordered_ends, start + max_dur)]
        durations = {min_dur, 30., 45., max_dur, *(end-start for end in natural_ends)}
        for duration in sorted(durations):
            end = start + duration
            if duration > max_dur or end > total + .001:
                continue
            segment = clean[bisect_left(starts, start):bisect_left(starts, end)]
            if not segment or segment[-1]["end"] - segment[0]["start"] < min(5, duration / 2):
                continue
            score = _score_segment(segment, duration)
            begins_sentence = _near(ordered_starts, start)
            ends_sentence = _near(ordered_ends, end)
            score += 12 if begins_sentence else -12
            score += 8 if ends_sentence else -6
            if segment[-1]["end"] > end + .03:
                score -= 8
            if total > 90 and start < 30:
                score = max(0, score - 20)
            score = round(max(0, min(100, score)), 2)
            candidates.append(HookSegment(start, end, duration, score,
                              " ".join(w["word"].strip() for w in segment)))
    if not candidates:
        raise ValueError("Not enough continuous speech to select a clip.")
    candidates.sort(key=lambda s: (s.end, s.start))
    ends = [c.end for c in candidates]
    # Weighted interval scheduling: first maximize valid count (up to target),
    # then combined hook quality. A greedy 60s winner must not hide three 15s clips.
    dp = [[(0., ()) for _ in range(len(candidates) + 1)] for _ in range(target + 1)]
    for count in range(1, target + 1):
        for i, clip in enumerate(candidates, 1):
            previous = bisect_right(ends, clip.start + 1e-6, 0, i - 1)
            base_score, base_indices = dp[count - 1][previous]
            take = (base_score + clip.score, (*base_indices, i - 1))
            skip = dp[count][i - 1]
            dp[count][i] = max((take, skip), key=lambda v: (len(v[1]), v[0]))
    return sorted((candidates[i] for i in dp[target][-1][1]), key=lambda c: -c.score)


def extract_hook(words: list[dict], min_dur: float = 15, max_dur: float = 60,
                 window_step: float = 1) -> HookSegment:
    return extract_hooks(words, target=1, min_dur=min_dur, max_dur=max_dur, window_step=window_step)[0]
