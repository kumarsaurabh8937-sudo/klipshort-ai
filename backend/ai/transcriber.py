"""Whisper-based audio transcriber — supports Hinglish / Hindi / English output."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Literal, Callable

import whisper

logger = logging.getLogger(__name__)
WHISPER_MODEL = os.getenv("WHISPER_MODEL")

_model = None
def get_model(on_progress: Callable[[str], None] | None = None):
    global _model
    if _model is None:
        import torch
        from ai.model_cache import cached_model
        # Preserve explicit selections; the CPU default avoids a 769M-parameter model.
        name = WHISPER_MODEL or ('medium' if torch.cuda.is_available() else 'base')
        cache = Path(__file__).resolve().parents[1] / 'assets/models/whisper'
        if name in whisper._MODELS:
            cached_model(whisper._MODELS[name], cache, on_progress)
            if on_progress:
                on_progress('Loading verified speech model into memory…')
            _model = whisper.load_model(name, download_root=str(cache))
        else:
            _model = whisper.load_model(name)
    return _model


def transcribe(
    audio_path: str | Path,
    language: Literal["hinglish", "hindi", "english"] = "hinglish",
    on_progress: Callable[[str], None] | None = None,
) -> dict:
    """
    Transcribe audio and return word-level timestamps.

    Returns:
        dict with keys: text, segments, words, language
    """
    audio_path = str(audio_path)
    model      = get_model(on_progress)
    if on_progress:
        on_progress('Speech model ready. Transcribing audio on this device…')
    options = {"fp16": str(model.device) != 'cpu'}

    if language == "hinglish":
        # Guide Whisper to romanise Hindi — produces Hinglish naturally
        result = model.transcribe(
            audio_path,
            word_timestamps=True,
            **options,
            initial_prompt=(
                "The following is a conversation in Hinglish — Hindi words written in "
                "English (Roman) alphabet mixed with English words. Transliterate all "
                "Hindi words into Roman script. Do not use Devanagari."
            ),
        )
    elif language == "hindi":
        result = model.transcribe(audio_path, language="hi", word_timestamps=True, **options)
    else:  # English speech: transcription preserves word-level timing.
        result = model.transcribe(audio_path, language="en", task="transcribe", word_timestamps=True, **options)

    # Flatten word-level timestamps across all segments
    words = []
    for seg in result.get("segments", []):
        for w in seg.get("words", []):
            words.append({
                "word":  w["word"].strip(),
                "start": w["start"],
                "end":   w["end"],
                "prob":  w.get("probability", 1.0),
            })

    logger.info(f"Transcribed {len(words)} words | lang={language}")
    return {
        "text":     result.get("text", "").strip(),
        "segments": result.get("segments", []),
        "words":    words,
        "language": language,
    }
