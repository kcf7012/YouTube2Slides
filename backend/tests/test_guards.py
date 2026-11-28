"""Regression tests for path, cleanup and concurrency guards."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from unittest import mock

import paths
import video_slots
from paths import from_public, is_valid_video_id, public_path
from services.frame_extractor import FrameExtractor

VIDEO_ID = "testVideo01"


class VideoIdTests(unittest.TestCase):
    def test_accepts_real_ids(self):
        for video_id in ("C2zXbxPzqu4", "D-8liIDc4gU", "dQw4w9WgXcQ"):
            self.assertTrue(is_valid_video_id(video_id), video_id)

    def test_rejects_traversal_and_odd_input(self):
        bad = [
            "", ".", "..", "..\\..\\backend", "../x", "C2zXbxPzqu4\n",
            "C2zXbxPzqu4 ", "C2zXbxPzqu4/", "ｄｋＨｍＥＯｅｗｃＦＥ",
            "C2zXbxPzqu", "C2zXbxPzqu44", "abc\x00", "\u200b",
        ]
        for video_id in bad:
            self.assertFalse(is_valid_video_id(video_id), repr(video_id))


class FromPublicTests(unittest.TestCase):
    def setUp(self):
        self.tmp_root = Path(tempfile.mkdtemp(prefix="frompublic-"))
        self.storage = self.tmp_root / "storage"
        self.tmp_dir = self.storage / "temp" / "case"
        self.tmp_dir.mkdir(parents=True)
        self.file = self.tmp_dir / "frame_0001_1.00s.jpg"
        self.file.write_bytes(b"x")
        self.patches = [
            mock.patch.object(paths, "PROJECT_DIR", self.tmp_root),
            mock.patch.object(paths, "STORAGE_DIR", self.storage),
        ]
        for patcher in self.patches:
            patcher.start()

    def tearDown(self):
        for patcher in self.patches:
            patcher.stop()
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def test_round_trip(self):
        rel = public_path(self.file)
        self.assertEqual(rel, "storage/temp/case/frame_0001_1.00s.jpg")
        self.assertEqual(from_public(rel), self.file.resolve())

    def test_rejects_bad_paths(self):
        bad = [
            "", "../storage/paths.py", "C:/Windows/win.ini",
            "storage/../backend/app.py", "storage", "outside/x.jpg",
            "C:storage/x",
        ]
        for rel in bad:
            with self.assertRaises(ValueError, msg=repr(rel)):
                from_public(rel)

    def test_rejects_missing_file(self):
        with self.assertRaises(ValueError):
            from_public("storage/temp/case/missing.jpg")


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="frames-test-"))
        self.extractor = FrameExtractor(output_dir=str(self.tmp_dir))
        self.video_dir = self.tmp_dir / VIDEO_ID
        self.video_dir.mkdir()
        (self.video_dir / "frame_0001_1.00s.jpg").write_bytes(b"x")
        (self.video_dir / "frame_0002_2.00s.jpg").write_bytes(b"x")

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_cleanup_removes_nested_frames(self):
        self.assertEqual(self.extractor.cleanup_frames(VIDEO_ID), 2)
        self.assertFalse(self.video_dir.exists())

    def test_cleanup_rejects_traversal(self):
        for video_id in (".", "..", "..\\..\\backend", "", "../x"):
            self.assertEqual(self.extractor.cleanup_frames(video_id), 0, repr(video_id))
        self.assertTrue(self.video_dir.is_dir())

    def test_cleanup_rejects_link_to_base(self):
        link = self.tmp_dir / "testVideo02"
        try:
            if os.name == "nt":
                # Junction works without admin rights and is a common Windows case
                subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link), str(self.tmp_dir)],
                    check=True, capture_output=True,
                )
            else:
                os.symlink(self.tmp_dir, link, target_is_directory=True)
        except (OSError, NotImplementedError, subprocess.CalledProcessError):
            self.skipTest("links not available on this platform")

        try:
            self.assertEqual(self.extractor.cleanup_frames("testVideo02"), 0)
            self.assertTrue((self.video_dir / "frame_0001_1.00s.jpg").exists())
        finally:
            if os.name == "nt":
                os.rmdir(link)
            else:
                link.unlink(missing_ok=True)

    def test_cleanup_consistent_on_case_insensitive_fs(self):
        probe = self.tmp_dir / "CaseProbeA"
        probe.mkdir()
        insensitive = (self.tmp_dir / "caseprobea").exists()
        probe.rmdir()

        count = self.extractor.cleanup_frames("TESTVIDEO01")
        if insensitive:
            self.assertEqual(count, 2)
            self.assertFalse(self.video_dir.exists())
        else:
            self.assertEqual(count, 0)
            self.assertTrue(self.video_dir.exists())

    def test_cleanup_rejects_link_to_other_video(self):
        link = self.tmp_dir / "testVideo03"
        try:
            if os.name == "nt":
                subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link), str(self.video_dir)],
                    check=True, capture_output=True,
                )
            else:
                os.symlink(self.video_dir, link, target_is_directory=True)
        except (OSError, NotImplementedError, subprocess.CalledProcessError):
            self.skipTest("links not available on this platform")

        try:
            self.assertEqual(self.extractor.cleanup_frames("testVideo03"), 0)
            self.assertTrue((self.video_dir / "frame_0001_1.00s.jpg").exists())
        finally:
            if os.name == "nt":
                os.rmdir(link)
            else:
                link.unlink(missing_ok=True)

    def test_empty_timestamps_keep_old_frames(self):
        frames = self.extractor.extract_frames_batch(
            video_path="does-not-matter.mp4", timestamps=[], video_id=VIDEO_ID
        )
        self.assertEqual(frames, [])
        self.assertTrue((self.video_dir / "frame_0001_1.00s.jpg").exists())


class VideoSlotTests(unittest.TestCase):
    def setUp(self):
        video_slots._reset_for_tests()

    def tearDown(self):
        video_slots._reset_for_tests()

    def test_second_acquire_fails_until_release(self):
        self.assertTrue(video_slots.acquire_video_slot(VIDEO_ID))
        self.assertFalse(video_slots.acquire_video_slot(VIDEO_ID))
        video_slots.release_video_slot(VIDEO_ID)
        self.assertTrue(video_slots.acquire_video_slot(VIDEO_ID))

    def test_release_unknown_id_is_noop(self):
        video_slots.release_video_slot("neverAcquired")
        self.assertTrue(video_slots.acquire_video_slot(VIDEO_ID))


if __name__ == "__main__":
    unittest.main()
