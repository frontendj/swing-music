"""Use the public commands in a disposable checkout and archive."""
import json
import shutil
import unittest
from pathlib import Path

from test_library import LibrarySandbox


class ArchiveCLI(LibrarySandbox, unittest.TestCase):
    def prepare(self):
        self.archive = self.home / "Archive"
        self.archive.mkdir()
        self.cli("configure", "--library", self.library)
        self.cli("configure", "--archive", self.archive)
        self.assertEqual(json.loads(self.config.read_text()), {
            "archive": str(self.archive.resolve()), "library": str(self.library.resolve())})
        self.review = self.home / "Music-to-review"
        self.rel = "Ella Fitzgerald/Session/01 - Ella Fitzgerald - Song.mp3"
        self.track = self.review / self.rel
        self.track.parent.mkdir(parents=True)
        shutil.copyfile(self.song("Song.mp3"), self.track)
        self.cli("update")

    def check(self, *args):
        return json.loads(self.cli("archive", self.review, *args).stdout)

    def test_preview_checks_final_tags_and_protects_existing_files(self):
        self.prepare()
        (self.track.parent / "cover.jpg").write_bytes(b"cover")
        (self.review / ".swing-work.json").write_text('{"pending":{}}')
        card = self.check()
        self.assertEqual(card["duplicates"]["matched_tracks"], 1)
        self.assertEqual(card["duplicates"]["close_tracks"], 1)
        self.assertEqual(card["duplicates"]["matches"][0]["path"], self.rel)
        self.assertEqual(card["duplicates"]["matches"][0]["library_matches"][0]["path"], "Song.mp3")
        self.assertEqual(card["summary"]["new"], 2)
        self.assertEqual(list(self.archive.iterdir()), [])
        self.assertIn("confirmation", card)
        applied = self.check("--approve", card["token"])
        self.assertEqual(applied["copied"], 2)
        self.assertEqual((self.archive / self.rel).read_bytes(), self.track.read_bytes())
        self.assertFalse((self.archive / ".swing-work.json").exists())
        again = self.check()
        self.assertEqual(again["summary"]["identical"], 2)
        self.assertNotIn("token", again)
        self.cli("archive", self.review, "--approve", card["token"], ok=False)

    def test_conflict_after_preview_blocks_every_copy(self):
        self.prepare()
        (self.track.parent / "cover.jpg").write_bytes(b"cover")
        card = self.check()
        existing = self.archive / self.rel
        existing.parent.mkdir(parents=True)
        existing.write_bytes(b"other take")
        self.cli("archive", self.review, "--approve", card["token"], ok=False)
        report = self.check()
        self.assertEqual(report["summary"]["conflict"], 1)
        self.assertNotIn("confirmation", report)
        self.assertEqual(existing.read_bytes(), b"other take")
        self.assertFalse((existing.parent / "cover.jpg").exists())

    def test_changed_input_or_archive_path_invalidates_approval(self):
        self.prepare()
        card = self.check()
        self.track.write_bytes(self.track.read_bytes() + b"change")
        self.cli("archive", self.review, "--approve", card["token"], ok=False)
        self.assertEqual(list(self.archive.iterdir()), [])
        card = self.check()
        other = self.home / "Other"
        other.mkdir()
        self.cli("configure", "--archive", other)
        self.cli("archive", self.review, "--approve", card["token"], ok=False)
        self.assertEqual(list(other.iterdir()), [])

    def test_same_album_different_year_is_reported(self):
        self.prepare()
        (self.archive / "Ella Fitzgerald/1945 - Session").mkdir(parents=True)
        card = self.check()
        self.assertIn("Ella Fitzgerald/1945 - Session", card["existing_releases"])
        self.assertNotIn("token", card)

    def test_archive_refuses_symlinks_and_incomplete_batches(self):
        self.prepare()
        (self.archive / "Ella Fitzgerald").symlink_to(self.inbox, target_is_directory=True)
        self.cli("archive", self.review, ok=False)
        (self.archive / "Ella Fitzgerald").unlink()
        (self.review / ".swing-work.json").write_text('{"pending":{"one.mp3":[]}}')
        self.cli("archive", self.review, ok=False)
        self.assertFalse(list(self.inbox.iterdir()))

    def test_catalogue_absent_is_not_zero_matches(self):
        self.prepare()
        self.index.unlink()
        check = self.check()
        self.assertFalse(check["duplicates"]["checked"])
        self.assertIsNone(check["duplicates"]["matched_tracks"])

    def test_renamed_archive_copy_is_detected(self):
        self.prepare()
        shutil.copyfile(self.track, self.archive / "alternate.mp3")
        card = self.check()
        self.assertEqual(card["summary"]["identical"], 1)
        self.assertNotIn("token", card)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs FFmpeg")
    def test_tag_action_checks_saved_artist_and_title_after_rename(self):
        import subprocess
        from mutagen.id3 import ID3
        self.prepare()
        original = self.inbox / "untagged.mp3"
        shutil.copyfile(self.library / "Song.mp3", original)
        ID3(original).delete()
        plan = self.home / "plan.json"
        plan.write_text(json.dumps({"action": "tag", "source": str(self.inbox),
            "files": [{"input": original.name, "output": self.rel, "tags": {
                "artist": "Ella Fitzgerald", "title": "Song", "track": "1",
                "album": "Session", "disc": "", "year": "", "comment": ""}}]}))
        command = [self.repo / ".venv/bin/python", self.repo / "prepare.py", plan]
        token = json.loads(subprocess.check_output(command))["token"]
        applied = json.loads(subprocess.check_output([*command, "--approve", token]))
        self.assertEqual(applied["duplicates"]["matched_tracks"], 1)
        self.assertEqual(applied["duplicates"]["matches"][0]["path"], self.rel)
        self.assertEqual(applied["duplicates"]["matches"][0]["artist"], "Ella Fitzgerald")
        report = Path(applied["duplicates"]["report"])
        self.assertTrue(Path(applied["duplicates"]["html_report"]).is_file())
        saved = json.loads(report.read_text())
        self.assertEqual(saved["tracks"][0]["path"], self.rel)
        self.assertTrue(saved["checked"])

    def test_partial_archive_skips_unchanged_file_and_only_adds_missing_artwork(self):
        self.prepare()
        dest = self.archive / self.rel
        dest.parent.mkdir(parents=True)
        shutil.copyfile(self.track, dest)
        inode = dest.stat().st_ino
        (self.track.parent / "cover.jpg").write_bytes(b"cover")
        preview = self.check()
        self.assertEqual(preview["summary"], {"identical": 1, "new": 1})
        self.assertEqual(self.check("--approve", preview["token"])["copied"], 1)
        self.assertEqual(dest.stat().st_ino, inode)
        self.assertEqual((dest.parent / "cover.jpg").read_bytes(), b"cover")
