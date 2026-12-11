"""Original synthesized ambient music, normalized voice and speech-driven ducking."""
from __future__ import annotations
from pathlib import Path
from services.media_service import run_ffmpeg, assert_av_sync

MUSIC_DIR = Path(__file__).resolve().parents[1] / "assets/music"


def ensure_ambient(directory: Path = MUSIC_DIR) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / "default_ambient.mp3"
    if output.is_file() and output.stat().st_size > 0:
        return output
    # An original, synthesized A-minor ambient chord: no sampled recordings.
    run_ffmpeg(["-f", "lavfi", "-i",
                "aevalsrc=0.06*(sin(2*PI*220*t)+0.6*sin(2*PI*261.6256*t)+0.4*sin(2*PI*329.6276*t))"
                "*(0.7+0.3*sin(2*PI*0.08*t)):s=44100:d=30",
                "-af", "lowpass=f=1800,afade=t=in:d=2,afade=t=out:st=28:d=2",
                "-ac", "2", "-c:a", "libmp3lame", "-b:a", "128k", str(output)])
    return output


def music_filter(duck_level: float = .35) -> str:
    if not 0 < duck_level <= 1:
        raise ValueError("Music level must be between 0 and 1")
    return (
        "[0:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100,"
        "aformat=channel_layouts=stereo,asplit=2[voice][control];"
        f"[1:a]loudnorm=I=-22:TP=-3:LRA=7,aresample=44100,aformat=channel_layouts=stereo,volume={duck_level}[music];"
        "[music][control]sidechaincompress=threshold=0.025:ratio=8:attack=20:release=450:makeup=1[ducked];"
        "[voice][ducked]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
        "alimiter=limit=0.8913:level=false:latency=true[aout]"
    )


def balance_music(input_path: str | Path, output_path: str | Path,
                   music_file: str | Path | None = None, duck_level: float = .35) -> Path:
    if music_file is None:
        choices = sorted(MUSIC_DIR.glob("*.mp3")) + sorted(MUSIC_DIR.glob("*.wav"))
        music_file = choices[0] if choices else ensure_ambient()
    if not Path(music_file).is_file():
        raise FileNotFoundError("Background music file is missing")
    # Bound the loop explicitly: loudnorm lookahead must not buffer an infinite stream.
    info = assert_av_sync(input_path)
    run_ffmpeg(["-i", str(input_path), "-stream_loop", "-1", "-i", str(music_file),
                "-filter_complex", music_filter(duck_level), "-map", "0:v:0", "-map", "[aout]",
                "-t", str(info["duration"]), "-c:v", "copy", "-c:a", "aac", "-ar", "44100",
                "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(output_path)])
    assert_av_sync(output_path, expected_duration=info["duration"])
    return Path(output_path)
