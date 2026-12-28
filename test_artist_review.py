"""Exercise artist decisions through the scanner and credit skill."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mutagen.id3 import ID3, TALB, TIT2, TPE1, TPE2


class ArtistReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Different"
        self.root.mkdir()
        self.catalog = self.root.parent / "catalog.json"
        self.records = []

    def known(self, artist, count=1, **extras):
        for _ in range(count):
            self.records.append(dict(path=f"{len(self.records)}.mp3", artist=artist, **extras))

    def song(self, artist, album="", album_artist="", title="Song"):
        path = self.root / f"{len(list(self.root.iterdir())) + 1:02}.mp3"
        path.write_bytes((b"\xff\xfb\x90\x00" + bytes(413)) * 39)
        tags = ID3()
        for field, value in [(TPE1, artist), (TIT2, title), (TALB, album), (TPE2, album_artist)]:
            if value:
                tags.add(field(encoding=3, text=value))
        tags.save(path)

    def review(self, *, helper=False, unchecked=False):
        self.catalog.write_text(json.dumps({"tracks": self.records}))
        script = [".agents/skills/swing-credits/scripts/credits.py"] if helper else ["swing.py", "inspect"]
        args = ["--no-catalog"] if unchecked else ["--catalog", self.catalog]
        out = subprocess.run([sys.executable, *script, self.root, *args], text=True, capture_output=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        if helper:
            return [json.loads(line) for line in out.stdout.splitlines()]
        return json.loads(out.stdout)["artist_review"]

    def test_single_musician_and_band_use_existing_spelling(self):
        self.known("Duke Ellington", 2)
        self.known("Mills Blue Rhythm Band")
        self.song("DUKE  ELLINGTON")
        self.song("mills blue rhythm band")
        duke, band = self.review()
        self.assertEqual(duke["proposed_artist"], "Duke Ellington")
        self.assertEqual(duke["main_artist_counts"], {"Duke Ellington": 2})
        self.assertEqual(band["proposed_artist"], "Mills Blue Rhythm Band")

    def test_only_standalone_artist_counts_and_original_credit_is_preserved(self):
        self.known("Harry James", 2, comment="Kitty Kallen", original_artist="Kitty Kallen")
        self.known("Kitty Kallen & Harry James", 3)
        self.song("Kitty Kallen & Harry James")
        row, = self.review(helper=True)
        self.assertEqual(row["main_artist_counts"], {"Kitty Kallen": 0, "Harry James": 2})
        self.assertEqual(row["proposed_artist"], "Harry James")
        self.assertEqual(row["proposed_comment"], "Kitty Kallen & Harry James")

    def test_same_duet_separates_album_context_before_counts(self):
        self.known("Ella Fitzgerald")
        self.known("Louis Armstrong", 3)
        credit = "Louis Armstrong + Ella Fitzgerald"
        self.song(credit, album="The Best of Ella Fitzgerald")
        self.song(credit, album="Sessions", album_artist="Ella Fitzgerald")
        self.song(credit, album="Sessions")
        title, album_artist, fallback = self.review()
        self.assertEqual(title["proposed_artist"], "Ella Fitzgerald")
        self.assertEqual(album_artist["proposed_artist"], "Ella Fitzgerald")
        self.assertEqual(fallback["proposed_artist"], "Louis Armstrong")
        self.assertEqual(fallback["reason"], "more_records")
        self.assertEqual(fallback["proposed_comment"], credit)

    def test_neither_known_tie_and_unchecked_are_distinct(self):
        self.song("Ella Fitzgerald with Louis Armstrong")
        new, = self.review()
        self.assertEqual(new["proposed_artist"], "Ella Fitzgerald with Louis Armstrong")
        self.known("Ella Fitzgerald")
        self.known("Louis Armstrong")
        tied, = self.review()
        self.assertIsNone(tied["proposed_artist"])
        self.assertEqual(tied["reason"], "tie")
        unchecked, = self.review(unchecked=True)
        self.assertEqual(unchecked["reason"], "no_catalog")
        self.assertIsNone(unchecked["main_artist_counts"])

    def test_reviewed_rose_room_choice_beats_counts_and_does_not_spread(self):
        self.known("Dicky Wells")
        self.known("Dickie Wells", 15)
        self.known("Bill Coleman", 19)
        self.known("Dicky Wells & Bill Coleman", 2)
        credit = "Dicky Wells & Bill Coleman"
        self.song(credit, album="In Paris", title="Rose Room")
        self.song(credit, album="In Paris", title="Other")
        rose, other = self.review()
        self.assertEqual(rose["main_artist_counts"], {"Dicky Wells": 16, "Bill Coleman": 19})
        self.assertEqual(rose["proposed_artist"], "Dicky Wells")
        self.assertEqual(rose["proposed_comment"], credit)
        self.assertEqual(rose["reason"], "reviewed")
        self.assertEqual(other["reason"], "more_records")

    def test_conflicting_album_clues_need_review(self):
        self.known("Ella Fitzgerald", 2)
        self.known("Louis Armstrong", 3)
        self.song("Louis Armstrong & Ella Fitzgerald", album="Ella Fitzgerald", album_artist="Louis Armstrong")
        row, = self.review()
        self.assertIsNone(row["proposed_artist"])
        self.assertEqual(row["reason"], "conflicting_context")

    def test_established_band_name_stays_whole_when_it_contains_a_leader(self):
        self.known("Count Basie", 3)
        self.known("Count Basie & His Orchestra")
        self.song("Count Basie & His Orchestra")
        group, = self.review()
        self.assertEqual(group["proposed_artist"], "Count Basie & His Orchestra")
        self.assertEqual(group["main_artist_counts"], {"Count Basie & His Orchestra": 1})

    def test_possible_name_variants_are_evidence_only(self):
        self.known("Bert Ambrose", 13)
        self.known("Pete Brown", 2)
        self.song("Ambrose")
        self.song("Pete Brown Sextet")
        short, band = self.review()
        self.assertEqual(short["related_artists"], {"Bert Ambrose": 13})
        self.assertEqual(short["main_artist_counts"], {"Ambrose": 0})
        self.assertEqual(band["related_artists"], {"Pete Brown": 2})
        self.assertIsNone(band["proposed_artist"])

    def test_root_album_folder_can_supply_context_for_untagged_duet(self):
        self.root = self.root / "The Best of Ella Fitzgerald"
        self.root.mkdir()
        (self.root / "01 - Louis Armstrong & Ella Fitzgerald - Song.mp3").write_bytes(
            (b"\xff\xfb\x90\x00" + bytes(413)) * 39)
        self.known("Ella Fitzgerald")
        self.known("Louis Armstrong", 2)
        group, = self.review()
        self.assertEqual(group["proposed_artist"], "Ella Fitzgerald")
        self.assertEqual(group["reason"], "album_focus")

    def test_catalog_folder_matters_only_for_same_album_and_credit(self):
        self.known("Dicky Wells")
        self.known("Bill Coleman", 3)
        credit = "Dicky Wells & Bill Coleman"
        self.records.append({"artist": credit, "path": "Dickie Wells/Rose Room.mp3", "album": "In Paris"})
        self.song(credit, album="In Paris", title="Another track")
        self.song(credit, album="Other sessions", title="Another track")
        same, other = self.review()
        self.assertEqual(same["proposed_artist"], "Dicky Wells")
        self.assertEqual(same["context"]["catalog_folder"], "Dickie Wells")
        self.assertEqual(other["proposed_artist"], "Bill Coleman")
