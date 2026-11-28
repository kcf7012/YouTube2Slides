"""Portable filesystem paths shared by the backend and its services.

All paths are derived from this file's location, so the backend works no
matter which directory it is started from, on Windows or macOS/Linux.
"""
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

    Rejects absolute paths, ``..`` segments and anything outside storage.
    """
    rel = (rel_path or "").replace("\\", "/")
    candidate = Path(rel)
    if not rel or candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"Invalid storage path: {rel_path!r}")

    resolved = (PROJECT_DIR / candidate).resolve()
    if not resolved.is_relative_to(STORAGE_DIR.resolve()):
        raise ValueError(f"Path outside storage: {rel_path!r}")
    return resolved
