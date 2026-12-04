"""Bounded, resumable downloads of official Whisper weights with SHA256 checks."""

from __future__ import annotations

import hashlib
from pathlib import Path
import time
from typing import Callable

import httpx


def _checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def cached_model(url: str, directory: Path, progress: Callable[[str], None] | None = None) -> Path:
    """Only promote a complete, verified file. Leave interrupted transfers resumable."""
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / url.rsplit('/', 1)[-1]
    expected = url.split('/')[-2]
    if target.is_file() and _checksum(target) == expected:
        return target
    partial = target.with_suffix('.pt.part')
    last_error = None
    for attempt in range(3):
        offset = partial.stat().st_size if partial.exists() else 0
        headers = {'Range': f'bytes={offset}-'} if offset else {}
        try:
            if progress:
                progress('Preparing speech model — downloading weights (first run only)…')
            with httpx.Client(timeout=httpx.Timeout(20, connect=10), follow_redirects=True) as client:
                with client.stream('GET', url, headers=headers) as response:
                    response.raise_for_status()
                    if response.status_code == 206:
                        content_range = response.headers.get('Content-Range', '')
                        if not content_range.startswith(f'bytes {offset}-'):
                            raise RuntimeError('Model server returned the wrong download range')
                        total = int(content_range.rsplit('/', 1)[-1])
                    else:
                        offset = 0
                        total = int(response.headers.get('Content-Length', '0'))
                    received = offset
                    last_report = 0.0
                    with partial.open('ab' if offset else 'wb') as output:
                        for chunk in response.iter_bytes(256 * 1024):
                            output.write(chunk)
                            received += len(chunk)
                            now = time.monotonic()
                            if progress and now - last_report >= 3:
                                progress(f'Downloading speech model: {received / 1048576:.1f}'
                                         + (f' / {total / 1048576:.1f} MB' if total else ' MB'))
                                last_report = now
                    if total and received != total:
                        raise RuntimeError('Speech model download was incomplete')
            if _checksum(partial) != expected:
                # This is an invalid project-cache file, never a user source video.
                partial.unlink()
                raise RuntimeError('Speech model checksum did not match')
            partial.replace(target)
            return target
        except (httpx.HTTPError, OSError, RuntimeError) as exc:
            last_error = exc
            if progress:
                progress(f'Speech model download interrupted. Reconnecting ({attempt + 1}/3)…')
    raise RuntimeError('Speech model download could not finish. Check the internet connection and retry.') from last_error
