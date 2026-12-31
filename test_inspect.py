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
        one = self.mp3("Album/one.mp3")
        self.mp3("Album/two.mp3")
        archive = self.base / "archive"
        (archive / "Album").mkdir(parents=True)
        (archive / "Album/one.mp3").write_bytes(one.read_bytes())
        (archive / "Album/two.mp3").write_bytes(one.read_bytes()[:-1] + b"x")
        report = self.run_cli("--archive", archive)
        a, b = report["tracks"]
        self.assertEqual(a["archive"], "identical")
        self.assertEqual(b["archive"], "different")
        self.assertEqual(report["summary"]["archive"], {"identical": 1, "different": 1})
        self.run_cli("--archive", self.root, ok=False)

    def test_candidates_preserve_other_performances_and_catalogue_paths(self):
        self.mp3("first.mp3")
        self.mp3("second.mp3", seconds=8)
        self.mp3("alternate.mp3", title="One (take 2)")
        self.mp3("third.mp3", seconds=45)
        catalogue = self.base / "library.json"
        catalogue.write_text(json.dumps({"tracks": [
            {"artist": "BAND", "title": " One ", "path": "band/a.mp3", "duration_seconds": 1.25},
            {"artist": "Other", "title": "One", "path": "b.mp3", "duration_seconds": 1.0}
        ]}))
        report = self.run_cli("--catalog", catalogue)
        alternate, first, second, third = report["tracks"]
        self.assertNotIn("library_matches", third)
        self.assertEqual(first["library_matches"][0]["path"], "band/a.mp3")
        self.assertTrue(first["library_matches"][0]["close_duration"])
        self.assertFalse(second["library_matches"][0]["close_duration"])
        self.assertNotIn("library_matches", alternate)
        self.assertEqual(report["batch_matches"], [["first.mp3", "second.mp3", "third.mp3"]])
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

    def test_marker_skips_release_before_analysis_and_keeps_new_siblings(self):
        self.mp3("Band/Old/CD1/01.mp3")
        (self.root / "Band/Old/CD1/broken.mp3").touch()
        (self.root / "Band/Old/CD1/bad.cue").touch()
        self.mp3("Band/Old/CD2/02.mp3", pack="pack_12.25")
        self.mp3("Band/New/01.mp3")
        archive = self.base / "Archive"
        archive.mkdir()
        report = self.run_cli("--archive", archive)
        self.assertEqual([t["path"] for t in report["tracks"]], ["Band/New/01.mp3"])
        self.assertEqual(report["summary"]["skipped_files"], 3)
        self.assertEqual(report["skipped"][0]["path"], "Band/Old")
        self.assertEqual(report["summary"]["archive"], {"absent": 1})
        self.assertEqual(report["warnings"], [])
        self.assertEqual(report["sidecars"], [])
        self.assertEqual(report["batch_matches"], [])

    def test_either_dj_field_can_mark_a_folder_even_without_an_archive(self):
        for index, (field, label) in enumerate([(TCOM, "WOW_26"), (TCON, "pack_old"),
                                                (TCOM, "pack_01.25"), (TCON, "wow_23")]):
            song = self.mp3(f"Set{index}/song.mp3")
            tags = ID3(song)
            tags.add(field(encoding=3, text=label))
            tags.save(song)
        report = self.run_cli()
        self.assertEqual(report["summary"]["skipped_files"], 4)
        self.assertEqual(report["summary"]["files"], 0)
        self.assertEqual(report["tracks"], [])
        self.assertEqual(report["artist_review"], [])

    def test_flat_marked_folder_skips_every_track_and_decode(self):
        self.mp3("new.mp3")
        self.mp3("old.mp3", pack="wow_25")
        report = self.run_cli(*(["--decode"] if shutil.which("ffmpeg") else []))
        self.assertEqual(report["skipped"], [{"path": ".", "marker": "wow_25", "files": 2}])
        self.assertEqual(report["summary"]["decode"], {})
        self.assertEqual(report["releases"], [])

    def test_credits_refuses_old_reports_without_skip_check(self):
        script = Path(__file__).resolve().parent / ".agents/skills/swing-credits/scripts/credits.py"
        old = self.base / "old.json"
        old.write_text(json.dumps({"tracks": [], "artist_review": []}))
        result = subprocess.run([sys.executable, script, old], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Inspect the folder again", result.stderr)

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

    def untagged(self, name):
        path = self.mp3(name)
        ID3(path).delete(path)
        return path

    def test_untagged_files_keep_tag_gaps_and_get_filename_suggestions(self):
        path = self.untagged("Different/07 - Ella Fitzgerald - Sugarfoot Stomp - Live.mp3")
        before = path.read_bytes()
        report = self.run_cli()
        item = report["tracks"][0]
        self.assertEqual(item["missing"], ["artist", "title"])
        self.assertNotIn("artist", item)
        self.assertEqual(item["suggestions"], {
            "artist": {"value": "Ella Fitzgerald", "source": "filename"},
            "title": {"value": "Sugarfoot Stomp - Live", "source": "filename"},
            "track": {"value": "7", "source": "filename"},
        })
        self.assertEqual(report["summary"]["suggested"], {"artist": 1, "title": 1, "track": 1})
        self.assertEqual(path.read_bytes(), before)

    def test_folder_context_keeps_reissue_dates_out_of_inferred_tags(self):
        self.untagged("Count Basie/2017 - The Classics/CD2/03. Jumpin' at the Woodside.mp3")
        self.untagged("Various Artists/2010 - Swing/01 - One.mp3")
        self.untagged("1952 - Jerry Gray - Dansons/05 Tune.mp3")
        flat, nested, comp = self.run_cli()["tracks"]
        self.assertEqual(nested["suggestions"], {
            "artist": {"value": "Count Basie", "source": "folder"},
            "album": {"value": "The Classics", "source": "folder"},
            "disc": {"value": "2", "source": "folder"},
            "track": {"value": "3", "source": "filename"},
            "title": {"value": "Jumpin' at the Woodside", "source": "filename"},
        })
        self.assertNotIn("artist", comp["suggestions"])
        self.assertEqual(flat["suggestions"]["artist"]["value"], "Jerry Gray")
        self.assertEqual(flat["suggestions"]["album"]["value"], "Dansons")
        self.assertNotIn("year", flat["suggestions"])

    def test_filename_disagreements_never_override_tags(self):
        self.mp3("Different/Other Artist - 04 - Other Title.mp3", track="04/12")
        self.mp3("Different/01 - Band - Why_.mp3", title="Why?")
        report = self.run_cli()
        same, conflict = report["tracks"]
        self.assertNotIn("name_conflicts", same)
        self.assertEqual(conflict["artist"], "Band")
        self.assertEqual(conflict["title"], "One")
        self.assertNotIn("suggestions", conflict)
        self.assertEqual(conflict["name_conflicts"], {"artist": "Other Artist", "title": "Other Title"})
        self.assertEqual(report["summary"]["name_conflicts"], 1)

    def test_numeric_names_and_placeholders_do_not_become_artists_or_titles(self):
        for filename in ("01.mp3", "Track 02.mp3", "03 - Unknown Artist - Track 03.mp3"):
            self.untagged("Different/" + filename)
        tracks = self.run_cli()["tracks"]
        self.assertEqual([t.get("suggestions", {}) for t in tracks], [
            {"track": {"value": n, "source": "filename"}} for n in ("1", "3", "2")
        ])

    def test_provisional_values_support_track_gaps_and_library_comparison(self):
        self.untagged("Band/Show/01 - One.mp3")
        self.untagged("Band/Show/03 - Three.mp3")
        catalogue = self.base / "library.json"
        catalogue.write_text(json.dumps({"tracks": [
            {"path": "band/one.mp3", "artist": "Band", "title": "One"}
        ]}))
        report = self.run_cli("--catalog", catalogue)
        first = report["tracks"][0]
        self.assertEqual(first["library_matches"][0]["path"], "band/one.mp3")
        self.assertEqual(first["library_matches"][0]["suggested_fields"], ["artist", "title"])
        self.assertEqual(report["releases"][0]["numbering"][0]["missing"], [2])
        self.assertEqual(report["summary"]["missing"]["track"], 2)

    def test_full_credit_in_album_folder_keeps_artist_locator_and_album_subtitle(self):
        self.untagged("Joe Loss/2011 - Joe Loss & His Orchestra - The Best - Vol. 2/01 - Candy.mp3")
        hints = self.run_cli()["tracks"][0]["suggestions"]
        self.assertEqual(hints["artist"]["value"], "Joe Loss")
        self.assertEqual(hints["album"]["value"], "The Best - Vol. 2")
        self.assertEqual(hints["comment"]["value"], "Joe Loss & His Orchestra")

    def test_review_groups_credits_and_shows_library_precedent_without_picking_a_leader(self):
        for i in (1, 2):
            path = self.mp3(f"Different/0{i} - Harry James - Tune {i}.mp3", title=f"Tune {i}")
            tags = ID3(path)
            tags.add(TPE1(encoding=3, text="Harry James and His Orchestra"))
            tags.save(path)
        self.untagged("Different/Mills Blue Rhythm Band - Algiers Stomp.mp3")
        self.untagged("Different/Dicky Wells & Bill Coleman - Rose Room.mp3")
        library = self.base / "library.json"
        library.write_text(json.dumps({"tracks": [
            {"path": "a.mp3", "artist": "Harry James", "comment": "Harry James And His Orchestra"},
            {"path": "b.mp3", "artist": "Harry James", "original_artist": "Harry James and His Orchestra"}
        ]}))
        report = self.run_cli("--catalog", library)
        review = report["artist_review"]
        self.assertEqual(len(review), 3)
        self.assertEqual(review[0]["evidence"], {
            "tag": "Harry James and His Orchestra", "filename": "Harry James"})
        self.assertEqual(review[0]["library_artists"], {"Harry James": 2})
        self.assertEqual(len(review[0]["paths"]), 2)
        self.assertEqual(review[1]["evidence"]["filename"], "Dicky Wells & Bill Coleman")
        self.assertEqual(review[2]["evidence"]["filename"], "Mills Blue Rhythm Band")
        self.assertEqual(report["tracks"][0]["artist"], "Harry James and His Orchestra")
        self.assertNotIn("artist", report["tracks"][2])

    def test_mp3_under_wrong_extension_is_reviewable_with_filename_evidence(self):
        path = self.untagged("Artist/Show/01. Artist - One.flac")
        before = path.read_bytes()
        report = self.run_cli()
        item = report["tracks"][0]
        self.assertEqual(report["summary"]["read_errors"], 0)
        self.assertEqual(item["route"], "review")
        self.assertEqual(item["reason"], "extension_mismatch")
        self.assertEqual(item["detected_format"], "mp3")
        self.assertEqual(report["summary"]["extension_mismatches"], 1)
        self.assertEqual(item["suggestions"]["title"]["value"], "One")
        self.assertEqual(report["artist_review"][0]["evidence"]["filename"], "Artist")
        self.assertEqual(path.read_bytes(), before)

    def test_credits_accepts_relative_music_folder_and_existing_report(self):
        self.untagged("Artist/Show/03. Artist - Three.flac")
        self.untagged("Artist/Show/04. Artist - Four.flac")
        report = self.base / "report.json"
        self.run_cli("--out", report)
        script = Path(__file__).resolve().parent / ".agents/skills/swing-credits/scripts/credits.py"

        def credit_group(source):
            result = subprocess.run([sys.executable, script, source, "SHOW"],
                                    cwd=self.base, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        from_folder = credit_group(self.root.name)
        self.assertEqual(from_folder, credit_group(report))
        self.assertEqual(from_folder["track_numbers"], ["3", "4"])
        self.assertEqual(from_folder["evidence"]["filename"], "Artist")
        self.assertFalse((self.root / "catalog.json").exists())
