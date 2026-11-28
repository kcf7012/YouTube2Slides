"""Portable filesystem paths shared by the backend and its services.

All paths are derived from this file's location, so the backend works no
matter which directory it is started from, on Windows or macOS/Linux.
"""
import re
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BACKEND_DIR.parent
STORAGE_DIR = PROJECT_DIR / "storage"

VIDEOS_DIR = STORAGE_DIR / "videos"
FRAMES_DIR = STORAGE_DIR / "frames"
SUBTITLES_DIR = STORAGE_DIR / "subtitles"
RESULTS_DIR = STORAGE_DIR / "results"
AUDIO_DIR = STORAGE_DIR / "audio"
TEMP_DIR = STORAGE_DIR / "temp"


def ensure_dirs() -> None:
    """Create every storage directory the app writes to."""
    for directory in (VIDEOS_DIR, FRAMES_DIR, SUBTITLES_DIR, RESULTS_DIR, AUDIO_DIR, TEMP_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def public_path(path: Path) -> str:
    """Path relative to the project root with forward slashes.

    Used for values stored in JSON and read by the frontend as URL paths,
    e.g. ``storage/frames/<video_id>_frame_0001_1.40s.jpg``.
    """
    return path.resolve().relative_to(PROJECT_DIR).as_posix()


def from_public(rel_path: str) -> Path:
    """Turn a public path (``storage/...``) back into an absolute path.

    Rejects empty input, absolute paths, ``..`` segments, drive-relative
    paths, anything outside ``storage/`` and anything that is not an existing
    file. Use ``public_path()`` for the reverse direction; do not build write
    targets with this function.
    """
    rel = (rel_path or "").replace("\\", "/")
    candidate = Path(rel)
    if not rel or candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"Invalid storage path: {rel_path!r}")
    if len(candidate.parts) < 2 or candidate.parts[0] != "storage":
        raise ValueError(f"Path must be inside storage: {rel_path!r}")

    resolved = (PROJECT_DIR / candidate).resolve()
    if not resolved.is_relative_to(STORAGE_DIR.resolve()):
        raise ValueError(f"Path outside storage: {rel_path!r}")
    if not resolved.is_file():
        raise ValueError(f"Not a file: {rel_path!r}")
    return resolved


# YouTube video IDs are exactly 11 chars of [A-Za-z0-9_-]
VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")


def is_valid_video_id(video_id: str) -> bool:
    return bool(VIDEO_ID_PATTERN.fullmatch(video_id or ""))
