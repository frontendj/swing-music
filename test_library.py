"""Exercise library setup and updates in a disposable checkout."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from mutagen.id3 import ID3, TCON, TIT2, TPE1


class LibrarySandbox:
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.repo = self.home / "test checkout"
        self.repo.mkdir()
        for source in Path(__file__).resolve().parent.iterdir():
            if source.suffix == ".py" or source.name in {"artist_rules.json", "swing", "review.html", "review_editor.js", "app.html"}:
                shutil.copy(source, self.repo)
        (self.repo / ".venv").symlink_to(sys.prefix, target_is_directory=True)
        self.library = self.home / "All music"
        self.library.mkdir()
        self.inbox = self.home / "Incoming"
        self.inbox.mkdir()
        self.config = self.repo / "config.json"
        self.index = self.repo / "catalog.json"

    def cli(self, *args, ok=True):
        p = subprocess.run([self.repo / "swing", *args], cwd=self.home, capture_output=True, text=True)
        if ok:
            self.assertEqual(p.returncode, 0, p.stderr)
        else:
            self.assertNotEqual(p.returncode, 0)
            self.assertNotIn("Traceback", p.stderr)
        return p

    def song(self, name, title="Song"):
        path = self.library / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((b"\xff\xfb\x90\x00" + bytes(413)) * 39)
        tags = ID3()
        tags.add(TPE1(encoding=3, text="Ella Fitzgerald"))
        tags.add(TIT2(encoding=3, text=title))
        tags.add(TCON(encoding=3, text="pack_12.25"))
        tags.save(path)
        return path


class LibraryCLI(LibrarySandbox, unittest.TestCase):
    def test_manual_only_and_repo_catalog_takes_precedence_over_music_directory(self):
        self.cli("update", ok=False)
        self.cli("configure", "--library", self.library.name)
        self.assertEqual(Path(json.loads(self.config.read_text())["library"]), self.library.resolve())
        self.assertFalse(self.index.exists())
        old = self.library / "catalog.json"
        old.write_text('{"tracks":[{"path":"x.mp3","artist":"Louis Armstrong"}]}')
        self.song("Ella/One.mp3")
        (self.inbox / "Ella Fitzgerald & Louis Armstrong - One.mp3").write_bytes(
            (b"\xff\xfb\x90\x00" + bytes(413)) * 39)
        missing = self.cli("inspect", self.inbox)
        self.assertIn("./swing update", missing.stderr)
        self.assertFalse(json.loads(missing.stdout)["artist_catalog_checked"])
        self.assertFalse(self.index.exists())
        self.cli("update")
        snapshot = self.index.read_bytes()
        self.song("Ella/Two.mp3")
        self.assertEqual(old.read_text(), '{"tracks":[{"path":"x.mp3","artist":"Louis Armstrong"}]}')
        offline = self.home / "offline"
        self.library.rename(offline)
        report = json.loads(self.cli("inspect", self.inbox).stdout)
        self.cli("update", ok=False)
        offline.rename(self.library)
        self.assertEqual(report["artist_review"][0]["main_artist_counts"]["Ella Fitzgerald"], 1)
        self.assertEqual(self.index.read_bytes(), snapshot)
        override = json.loads(self.cli("inspect", self.inbox, "--catalog", old).stdout)
        self.assertEqual(override["artist_review"][0]["proposed_artist"], "Louis Armstrong")
        self.assertFalse(json.loads(self.cli("inspect", self.inbox, "--no-catalog").stdout)["artist_catalog_checked"])

    def test_existing_catalog_survives_setup_and_is_ignored_after_switch(self):
        original = '{"tracks":[{"path":"track.mp3","artist":"Ella Fitzgerald"}]}'
        self.index.write_text(original)
        self.cli("configure", "--library", self.library)
        self.assertEqual(self.index.read_text(), original)
        (self.inbox / "Ella Fitzgerald - One.mp3").write_bytes((b"\xff\xfb\x90\x00" + bytes(413)) * 39)
        self.assertTrue(json.loads(self.cli("inspect", self.inbox).stdout)["artist_catalog_checked"])
        self.cli("configure", "--library", self.inbox)
        self.assertFalse(json.loads(self.cli("inspect", self.inbox).stdout)["artist_catalog_checked"])
        self.cli("update")
        self.assertTrue(json.loads(self.cli("inspect", self.inbox).stdout)["artist_catalog_checked"])
        self.assertFalse((self.inbox / "catalog.json").exists())

    def test_refresh_reuses_metadata_and_follows_changes_additions_and_removals(self):
        self.cli("configure", "--library", self.library)
        self.song("Ella/One.mp3")
        self.song("Ella/Two.mp3")
        self.song("Other.mp3").rename(self.library / "Old.mp3")
        self.cli("update")
        self.song("Ella/Two.mp3", "Different title")
        (self.library / "Old.mp3").unlink()
        with wave.open(str(self.library / "Other.wav"), "wb") as wav:
            wav.setparams((1, 2, 44100, 0, "NONE", ""))
            wav.writeframes(bytes(88200))
        self.cli("update")
        result = json.loads(self.index.read_text())
        self.assertEqual(result["reused"], 1)
        self.assertEqual(result["track_count"], 3)
        songs = {r["path"]: r for r in result["tracks"]}
        self.assertEqual(set(songs), {"Ella/One.mp3", "Ella/Two.mp3", "Other.wav"})
        self.assertEqual(songs["Ella/Two.mp3"]["title"], "Different title")
        self.assertEqual(songs["Ella/One.mp3"]["genre"], "pack_12.25")
        self.cli("update", "--full")
        self.assertEqual(json.loads(self.index.read_text())["reused"], 0)

    def test_invalid_location_and_failures_preserve_existing_files(self):
        self.cli("configure", "--library", self.library)
        before = self.config.read_bytes()
        self.cli("configure", "--library", "missing", ok=False)
        self.assertEqual(self.config.read_bytes(), before)
        self.index.write_text('{"unrelated":true}')
        self.cli("update", ok=False)
        self.assertEqual(self.index.read_text(), '{"unrelated":true}')
        self.index.unlink()
        self.song("One.mp3")
        self.cli("update")
        before = self.index.read_bytes()
        (self.library / "One.mp3").write_bytes(b"broken")
        self.cli("update", ok=False)
        self.assertEqual(self.index.read_bytes(), before)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs FFmpeg")
    def test_manual_update_includes_m4a_with_artist_and_title(self):
        self.cli("configure", "--library", self.library)
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc", "-t", "0.5",
                        "-metadata", "artist=Harry James", "-metadata", "title=Song",
                        str(self.library / "Song.m4a")], check=True)
        self.cli("update")
        track, = json.loads(self.index.read_text())["tracks"]
        self.assertEqual((track["artist"], track["title"]), ("Harry James", "Song"))
        self.assertEqual(list(self.library.iterdir()), [self.library / "Song.m4a"])
