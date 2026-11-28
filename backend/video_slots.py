"""Per-process guard: one processing job per video at a time.

Note: this is process-local. It does not coordinate across multiple
uvicorn workers or processes; run a single worker (or add a file lock)
if you need that guarantee.
"""
import threading

_lock = threading.Lock()
_active_video_ids = set()


def acquire_video_slot(video_id: str) -> bool:
    with _lock:
        if video_id in _active_video_ids:
            return False
        _active_video_ids.add(video_id)
        return True


def release_video_slot(video_id: str) -> None:
    with _lock:
        _active_video_ids.discard(video_id)


def _reset_for_tests() -> None:
    """Test-only helper: clear all held slots. Do not use in production."""
    with _lock:
        _active_video_ids.clear()
