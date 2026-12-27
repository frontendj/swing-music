import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from mutagen.id3 import ID3, TALB, TIT2, TPE1, TRCK, TCON, TCOM


class InspectCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "Música to review"
        self.root.mkdir()

    def run_cli(self, *args, ok=True):
        result = subprocess.run(
            [sys.executable, "-m", "swing", "inspect", self.root, *args],
            text=True, capture_output=True,
        )
        if not ok:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def mp3(self, name, title="One", track="1/1", pack=None, seconds=1):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # Silent MPEG-1 Layer III frames at 128 kbps and 44.1 kHz.
        path.write_bytes((b"\xff\xfb\x90\x00" + bytes(413)) * (39 * seconds))
        tags = ID3()
        for field, value in [(TPE1, "Band"), (TIT2, title), (TALB, "Show"),
                             (TRCK, track), (TCON, pack), (TCOM, pack)]:
            if value:
                tags.add(field(encoding=3, text=value))
        tags.save(path)
        return path

    def test_reports_mixed_inputs_without_writing_to_music_folder(self):
        song = self.mp3("Album/01.MP3", title=None)
        before = song.read_bytes()
        with wave.open(str(self.root / "two.wav"), "wb") as wav:
            wav.setparams((1, 2, 8000, 0, "NONE", ""))
            wav.writeframes(bytes(16000))
        (self.root / "bad.mp3").write_bytes(b"bad")
        (self.root / "cover.jpg").touch()
        report = self.run_cli()
        self.assertEqual(report["formats"], {"mp3": 2, "wav": 1})
        tracks = {t["path"]: t for t in report["tracks"]}
        self.assertEqual(tracks["Album/01.MP3"]["missing"], ["title"])
        self.assertEqual(tracks["two.wav"]["route"], "convert")
        self.assertEqual(tracks["bad.mp3"]["route"], "review")
        self.assertIn("error", tracks["bad.mp3"])
        self.assertEqual(report["sidecars"], ["cover.jpg"])
        self.assertEqual(song.read_bytes(), before)
        self.assertEqual(len(list(self.root.rglob("*"))), 5)

    def test_split_cues_refer_to_one_image_and_multi_file_cues_are_left_alone(self):
        self.mp3("Live/Show.mp3")
        self.mp3("Live/Bonus.mp3")
        self.mp3("Disc/a.mp3")
        self.mp3("Disc/b.mp3")
        (self.root / "Live/show.cue").write_text(
            'FILE "Show.mp3" MP3\n TRACK 01 AUDIO\n TRACK 02 AUDIO\n')
        (self.root / "Disc/disc.cue").write_text(
            'FILE "a.mp3" MP3\n TRACK 01 AUDIO\nFILE "b.mp3" MP3\n TRACK 02 AUDIO\n')
        routes = {t["path"]: t["route"] for t in self.run_cli()["tracks"]}
        self.assertEqual(routes, {"Live/Show.mp3": "split", "Live/Bonus.mp3": "update",
                                  "Disc/a.mp3": "update", "Disc/b.mp3": "update"})

    def test_separates_archived_copies_from_tags_and_name_only_matches(self):
        one = self.mp3("Album/one.mp3", pack="pack_12.25")
        self.mp3("Album/two.mp3", pack="pack_12.25")
        archive = self.base / "archive"
        (archive / "Album").mkdir(parents=True)
        (archive / "Album/one.mp3").write_bytes(one.read_bytes())
        (archive / "Album/two.mp3").write_bytes(one.read_bytes()[:-1] + b"x")
        report = self.run_cli("--archive", archive)
        a, b = report["tracks"]
        self.assertEqual(a["pack"], "pack_12.25")
        self.assertEqual(a["archive"], "identical")
        self.assertEqual(b["archive"], "different")
        self.assertEqual(report["summary"]["archive"], {"identical": 1, "different": 1})
        self.run_cli("--archive", self.root, ok=False)

    def test_candidates_preserve_other_performances_and_catalogue_paths(self):
        self.mp3("first.mp3")
        self.mp3("second.mp3", seconds=8)
        self.mp3("alternate.mp3", title="One (take 2)")
        catalogue = self.base / "library.json"
        catalogue.write_text(json.dumps({"tracks": [
            {"artist": "BAND", "title": " One ", "path": "band/a.mp3", "duration_seconds": 1.25},
            {"artist": "Other", "title": "One", "path": "b.mp3", "duration_seconds": 1.0}
        ]}))
        report = self.run_cli("--catalog", catalogue)
        alternate, first, second = report["tracks"]
        self.assertEqual(first["library_matches"][0]["path"], "band/a.mp3")
        self.assertTrue(first["library_matches"][0]["close_duration"])
        self.assertFalse(second["library_matches"][0]["close_duration"])
        self.assertNotIn("library_matches", alternate)
        self.assertEqual(report["batch_matches"], [["first.mp3", "second.mp3"]])
        self.assertEqual(report["summary"]["close_library_matches"], 1)
        catalogue.write_text("{}")
        self.run_cli("--catalog", catalogue, ok=False)

    def test_groups_discs_and_flags_numbering_gaps_without_guessing_years(self):
        self.mp3("Artist/Show/CD1/A.mp3", track="1/3")
        self.mp3("Artist/Show/CD1/B.mp3", track="3/3")
        self.mp3("Artist/Show/CD2/C.mp3", track="1/1")
        self.mp3("Different/song.mp3", track=None)
        self.mp3("Various Artists/Mix/a.mp3")
        report = self.run_cli()
        self.assertEqual(report["releases"][0]["path"], "Artist/Show")
        self.assertEqual(report["releases"][0]["tracks"], 3)
        self.assertEqual(report["releases"][0]["numbering"][0]["missing"], [2])
        self.assertEqual(report["releases"][1]["kind"], "loose")
        self.assertEqual(report["releases"][2]["kind"], "compilation")
        self.assertEqual(report["summary"]["without_year"], 5)
        self.assertEqual(report["summary"]["missing"], {})

    def test_long_recordings_need_review_without_automatic_split(self):
        self.mp3("Show/disc.mp3", seconds=1800)
        track = self.run_cli()["tracks"][0]
        self.assertEqual(track["route"], "review")
        self.assertEqual(track["reason"], "long_recording")

    def test_json_output_cannot_replace_music_or_existing_files(self):
        song = self.mp3("track.mp3")
        out = self.base / "results/inspect.json"
        self.run_cli("--out", out)
        self.assertEqual(json.loads(out.read_text())["summary"]["files"], 1)
        self.run_cli("--out", out, ok=False)
        self.run_cli("--out", song, ok=False)
        self.run_cli("--out", self.root / "inspect.json", ok=False)
        self.assertFalse((self.root / "inspect.json").exists())

    def test_distinguishes_already_archived_tracks_from_work_still_to_do(self):
        song = self.mp3("Band/Show/01.mp3", pack="pack_12.25")
        self.mp3("Band/Show/02.mp3", track="2/2")
        archive = self.base / "Archive"
        copy = archive / "Band/Show/01.mp3"
        copy.parent.mkdir(parents=True)
        copy.write_bytes(song.read_bytes())
        report = self.run_cli("--archive", archive)
        self.assertEqual(report["summary"]["routes"], {"archived": 1, "update": 1})
        self.assertEqual(report["summary"]["releases"], {"album": 1})
        self.assertEqual(report["summary"]["batch_match_groups"], 1)
        self.assertEqual(report["releases"][0]["routes"], {"archived": 1, "update": 1})

    def test_embedded_mp3_chapters_suggest_a_split(self):
        from mutagen.id3 import CHAP
        song = self.mp3("concert.mp3")
        tags = ID3(song)
        for i in range(2):
            tags.add(CHAP(element_id=str(i), start_time=i * 500, end_time=(i+1) * 500))
        tags.save(song)
        track = self.run_cli()["tracks"][0]
        self.assertEqual(track["route"], "split")
        self.assertEqual(track["chapters"], 2)

    def test_inspecting_the_loose_tracks_folder_directly(self):
        self.root = self.root / "Different"
        self.mp3("song.mp3", track=None)
        report = self.run_cli()
        self.assertEqual(report["releases"][0]["kind"], "loose")
        self.assertEqual(report["summary"]["missing"], {})

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
    def test_full_decode_detects_corrupt_frames_after_valid_tags(self):
        self.mp3("good.mp3")
        broken = self.mp3("damaged.mp3", seconds=4)
        with broken.open("r+b") as stream:
            stream.seek(-417 * 30, 2)
            stream.write((b"\xff\xfb\x90\x00" + b"\xff" * 413) * 10)
        report = self.run_cli("--decode")
        damaged, good = report["tracks"]
        self.assertEqual(good["decode"], "ok")
        self.assertEqual(damaged["route"], "review")
        self.assertEqual(damaged["decode"], "failed")
        self.assertEqual(report["summary"]["decode"], {"ok": 1, "failed": 1})
