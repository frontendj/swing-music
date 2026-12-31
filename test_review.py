"""Verify the persisted listening report through the CLI."""
import json
import os
import subprocess
import unittest
from io import BytesIO
from pathlib import Path

from mutagen.id3 import ID3, TALB, TCON, TIT2, TPE1, TBPM, TCOM, APIC

from test_library import LibrarySandbox


class ReviewCLI(LibrarySandbox, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.review = self.home / "_TO_REVIEW"
        self.review.mkdir()
        self.cli("configure", "--library", self.library)

    def track(self, rel, title="Song", album="1937 - Session", artist="Ella Fitzgerald"):
        path = self.review / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((b"\xff\xfb\x90\x00" + bytes(413)) * 39)
        tags = ID3()
        for frame, value in ((TALB, album), (TIT2, title), (TPE1, artist), (TCON, "pack_01.26")):
            tags.add(frame(encoding=3, text=value))
        tags.save(path)
        return path

    def run_review(self, rows=None):
        if rows is not None:
            self.index.write_text(json.dumps({"tracks": rows}))
        result = json.loads(self.cli("review", self.review).stdout)
        file = Path(result["report"])
        self.assertEqual(file.parent, self.repo.resolve() / "reports")
        return json.loads(file.read_text())

    def test_album_alert_and_independent_filename_and_tag_signals(self):
        first = self.track("Ella/Session/CD1/01 - Ella Fitzgerald - Song.mp3")
        self.track("Ella/Session/CD2/02 - Ella Fitzgerald - Another.mp3", "Another")
        old = self.library / "Ella Fitzgerald - Song.mp3"
        old.write_bytes(first.read_bytes())
        report = self.run_review([
            {"path": old.name, "album": "Session", "artist": "Ella Fitzgerald",
             "title": "Old spelling", "duration_seconds": 1.1},
            {"path": "old/renamed.mp3", "album": "SESSION", "artist": "Ella Fitzgerald",
             "title": "ANOTHER", "duration_seconds": 1.2}])
        self.assertTrue(report["checked"])
        self.assertEqual(report["matched_tracks"], 2)
        self.assertEqual(report["album_alerts"], ["Ella/Session"])
        self.assertEqual(report["albums"][0]["status"], "all_tracks_matched")
        a, b = report["tracks"]
        match = a["library_matches"][0]
        self.assertIn("filename", match["evidence"])
        self.assertIn("size", match["evidence"])
        self.assertEqual(match["size_source"], "file")
        self.assertIn("artist_title", b["library_matches"][0]["evidence"])
        self.assertIsNone(b["library_matches"][0]["size_bytes"])
        self.assertEqual(list(self.review.rglob("*.json")), [])

    def test_comparison_window_excludes_only_known_gaps_over_twenty_seconds(self):
        self.track("Session/01 - Ella Fitzgerald - Song.mp3")
        length = self.run_review([])["tracks"][0]["duration_seconds"]
        tags = {"artist":"Ella Fitzgerald","title":"Song","album":"Session"}
        report = self.run_review([
            dict(tags, path="exact.mp3", duration_seconds=length + 20),
            dict(tags, path="longer.mp3", duration_seconds=length + 20.001),
            dict(tags, path="unknown.mp3"),
            {"path":"Ella Fitzgerald - Song.mp3","duration_seconds":length + 21},
        ])
        matches = report["tracks"][0]["library_matches"]
        self.assertEqual([(m["path"],m["difference_seconds"]) for m in matches],
                         [("exact.mp3",20),("unknown.mp3",None)])
        self.assertEqual(report["close_tracks"],0)
        self.assertEqual(report["matched_tracks"],1)

    def test_size_with_close_duration_is_weak_and_not_a_whole_album(self):
        f = self.track("Session/one.mp3")
        size = f.stat().st_size
        report = self.run_review([
            {"path": "other.mp3", "size_bytes": size, "duration_seconds": 1.0},
            {"path": "different.mp3", "size_bytes": size, "duration_seconds": 87}])
        match, = report["tracks"][0]["library_matches"]
        self.assertEqual(match["path"], "other.mp3")
        self.assertEqual(match["evidence"], ["size", "duration"])
        self.assertEqual(report["album_alerts"], [])

    def test_same_title_on_two_tracks_cannot_prove_a_complete_album(self):
        self.track("Session/01.mp3")
        self.track("Session/02.mp3")
        report = self.run_review([{"path": "one.mp3", "album": "Session",
                                   "artist": "Ella Fitzgerald", "title": "Song"}])
        self.assertEqual(report["albums"][0]["status"], "partial")
        self.assertEqual(len(report["batch_matches"]), 1)

    def test_album_only_and_unmatched_tracks_remain_in_report(self):
        self.track("Session/01.mp3")
        self.track("Other/02.mp3", title="Different", album="Other")
        report = self.run_review([{"path": "old.mp3", "album": "Session", "title": "Older title",
                                   "artist": "Ella Fitzgerald"}])
        self.assertEqual(report["album_alerts"], ["Session"])
        self.assertEqual(report["matched_tracks"], 0)
        self.assertEqual(len(report["tracks"]), 2)
        self.assertEqual(report["albums"][1]["status"], "album_name_only")

    def test_no_catalogue_and_pending_tracks_do_not_look_like_a_clean_batch(self):
        self.track("Ready/song.mp3")
        self.track("Pending/other.mp3")
        (self.review / ".swing-work.json").write_text('{"pending":{"Pending/other.mp3":[]}}')
        report = self.run_review()
        self.assertFalse(report["checked"])
        self.assertIsNone(report["matched_tracks"])
        self.assertIn("warning", report)
        self.assertEqual([t["path"] for t in report["tracks"]], ["Ready/song.mp3"])

    def test_report_covers_earlier_cards_and_retains_nonmatches(self):
        self.track("Ella/Session/01 - Song.mp3")
        rows = [{"path": "Ella Fitzgerald/Session/Song.mp3", "title": "Song", "artist": "Ella Fitzgerald"}]
        first = self.run_review(rows)
        self.assertEqual(first["album_alerts"], ["Ella/Session"])
        self.track("Other/01.mp3", "Other", "Other")
        second = self.run_review()
        self.assertEqual(second["track_count"], 2)
        self.assertEqual(second["matched_tracks"], 1)
        self.assertEqual(len(list((self.repo / "reports").glob("*.json"))), 1)
        self.assertEqual(second["tracks"][1]["library_matches"], [])

    def test_catalog_error_is_advisory(self):
        self.track("Ready/one.mp3")
        self.index.write_text("unreadable")
        report = self.run_review()
        self.assertFalse(report["checked"])
        self.assertIn("warning", report)
        self.assertEqual(report["track_count"], 1)

    def test_full_album_match_still_permits_archive(self):
        self.track("Ella/Session/01 - Song.mp3")
        self.run_review([{"artist": "Ella Fitzgerald", "album": "Session",
                          "title": "Song", "path": "DJ/Song.mp3"}])
        archive = self.home / "Archive"
        archive.mkdir()
        self.cli("configure", "--archive", archive)
        card = json.loads(self.cli("archive", self.review).stdout)
        self.assertEqual(card["duplicates"]["albums"][0]["status"], "all_tracks_matched")
        self.assertIn("confirmation", card)
        self.assertEqual(card["summary"]["new"], 1)

    def test_standalone_html_includes_all_tracks_and_escapes_metadata(self):
        self.track("Session/01.mp3", title="Song </script><img src=x>")
        self.track("Session/02.mp3", title="Other & Things")
        self.index.write_text(json.dumps({"tracks": [
            {"path": "Ella/Old #1.mp3", "artist": "Ella Fitzgerald",
             "album": "Session", "title": "Song </script><img src=x>", "duration_seconds": 1},
            {"path": "Ella/Song.mp3", "artist": "Ella Fitzgerald",
             "album": "Concert", "title": "Song </script><img src=x>", "duration_seconds": 160}
        ]}))
        result = json.loads(self.cli("review", self.review).stdout)
        html = Path(result["html_report"])
        self.assertEqual(html, Path(result["report"]).with_suffix(".html"))
        body = html.read_text()
        self.assertIn("Song &lt;/script&gt;&lt;img src=x&gt;", body)
        self.assertNotIn("<img src=x>", body)
        self.assertIn("Other &amp; Things", body)
        self.assertIn("Old%20%231.mp3", body)
        self.assertNotIn("Ella/Song.mp3", body)
        self.assertNotIn("<script src", body)
        self.assertNotIn("fetch(", body)
        self.assertNotIn("https://", body)
        self.assertEqual(len(list(self.review.rglob("*.html"))), 0)

    def test_html_distinguishes_missing_catalogue_and_empty_review(self):
        self.track("Album/01.mp3")
        result = json.loads(self.cli("review", self.review).stdout)
        html = Path(result["html_report"])
        self.assertIn("Not checked", html.read_text())
        (self.review / "Album/01.mp3").unlink()
        self.cli("review", self.review)
        self.assertIn("No tagged tracks", html.read_text())

    def test_offline_player_limits_media_to_local_recordings(self):
        self.track("Session/01.mp3")
        self.index.write_text(json.dumps({"tracks": [
            {"path": path, "artist": "Ella Fitzgerald", "title": "Song"}
            for path in ["one.mp3", "two.mp3", "../outside.mp3", "/absolute.mp3", "other.html"]
        ]}))
        result = json.loads(self.cli("review", self.review).stdout)
        body = Path(result["html_report"]).read_text()
        self.assertIn("media-src file:;", body)
        self.assertEqual(body.count("<audio "), 1)
        self.assertIn('<audio preload="none"', body)
        self.assertNotIn('<audio controls', body)
        self.assertIn('id="seek" type="range"', body)
        self.assertEqual(body.count('<a href="file:'), 3)
        self.assertIn("Play in order", body)
        self.assertIn("Compare 10s", body)

    def test_recording_details_include_independent_bpm_tags(self):
        self.track("Session/01.mp3")
        song = self.track("Session/02.mp3", title="Second")
        tags = ID3(song)
        tags.add(TBPM(encoding=3, text="158"))
        tags.save(song)
        report = self.run_review([{"path": "library.mp3", "title": "Song",
                                   "artist": "Ella Fitzgerald", "bpm": "172"}])
        first, second = report["tracks"]
        self.assertIsNone(first["bpm"])
        self.assertEqual(first["library_matches"][0]["bpm"], "172")
        self.assertEqual(second["bpm"], "158")
        html = next((self.repo / "reports").glob("*.html")).read_text()
        for label in ("BPM —", "BPM 172", "BPM 158"):
            self.assertIn(label, html)

    def test_editor_identifies_only_review_audio_and_exposes_pack_for_undo(self):
        song = self.track("Session/01.mp3")
        tags = ID3(song)
        tags.add(TCOM(encoding=3, text="wow_26"))
        tags.save(song)
        old = song.read_bytes()
        report = self.run_review([{"path": "library.mp3", "title": "Song",
                                   "artist": "Ella Fitzgerald", "genre": "pack_12.25"}])
        track, = report["tracks"]
        self.assertEqual(track["genre"], "pack_01.26")
        self.assertEqual(track["composer"], "wow_26")
        self.assertEqual(track["decision"], "accepted")
        html = next((self.repo / "reports").glob("*.html")).read_text()
        self.assertEqual(html.count('data-audio-hash="'), 1)
        self.assertIn('data-pack="pack_01.26"', html)
        self.assertIn('data-folder="_TO_REVIEW"', html)
        self.assertIn("showDirectoryPicker", html)
        self.assertEqual(song.read_bytes(), old)
        self.cli("configure", "--archive", self.review)
        self.run_review()
        html = next((self.repo / "reports").glob("*.html")).read_text()
        self.assertNotIn('data-audio-hash="', html)

    @unittest.skipUnless(os.environ.get("SWING_BROWSER_TEST"), "Optional Node and Playwright test")
    def test_browser_writes_only_review_dj_frames(self):
        song = self.track("fixture.mp3")
        tags = ID3(song)
        tags.add(TCOM(encoding=3, text="pack_01.26"))
        tags.add(APIC(mime="image/jpeg", type=3, desc="art", data=bytes(range(256)) * 16))
        tags.save(song)
        before = song.read_bytes()
        self.run_review([{"path": f"copy{i}.mp3", "artist": "Ella Fitzgerald", "title": "Song",
                          "duration_seconds": 1.0 + i} for i in range(2)])
        report = next((self.repo / "reports").glob("*.html"))
        script = Path(__file__).with_name("scripts") / "test_review_editor.cjs"
        sequence = self.home / "sequence.html"
        for name in ("next.mp3", "skip.mp3", "third.mp3", "z-last.mp3"):
            (self.review / name).write_bytes(before)
        single = report.read_bytes()
        self.run_review([])
        sequence.write_bytes(report.read_bytes())
        report.write_bytes(single)
        saved = subprocess.check_output(["node", script, report, song, sequence])
        original = ID3(BytesIO(before))
        result = ID3(BytesIO(saved))
        self.assertEqual(saved[result.size:], before[original.size:])
        self.assertNotIn("TBPM", result)
        self.assertEqual(set(result), set(original))
        for key in original:
            self.assertEqual(result[key], original[key])

    def test_decisions_survive_tags_but_not_replaced_recordings(self):
        song = self.track("Music/song.mp3")
        original = self.run_review([])["tracks"][0]
        self.assertEqual(original["decision"], "undecided")
        decisions = self.review / "swing-decisions.json"
        decisions.write_text(json.dumps({"version": 1, "tracks": {original["path"]: {
            "audio_hash": original["audio_hash"], "decision": "accepted"}}}))
        tags = ID3(song)
        tags.add(TBPM(encoding=3, text="160"))
        tags.save(song)
        self.assertEqual(self.run_review([])["tracks"][0]["decision"], "accepted")
        html = next((self.repo / "reports").glob("*.html")).read_text()
        self.assertIn('data-decision="accepted"', html)
        song.write_bytes(song.read_bytes() + b"changed")
        self.assertEqual(self.run_review([])["tracks"][0]["decision"], "undecided")
        decisions.write_text("broken")
        self.assertIn("decision_warning", self.run_review([]))
        self.assertEqual(decisions.read_text(), "broken")
