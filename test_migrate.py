"""Exercise library migration on isolated review and library copies."""
import json
import unittest
from pathlib import Path

from mutagen.id3 import ID3, TCOM, TBPM, TPE1

from duplicates import review_audio_hash
from test_library import LibrarySandbox


class MigrateCLI(LibrarySandbox, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.cli("configure", "--library", self.library)
        self.root = self.home.resolve() / "_TO_REVIEW"
        self.root.mkdir()
        self.artist = self.library / "Ella Fitzgerald"
        self.artist.mkdir()
        self.decisions = {"version": 1, "tracks": {}}

    def track(self, rel, decision="accepted", artist="Ella Fitzgerald", title="Song", extra=b""):
        song = self.root / rel
        song.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.song("fixture.mp3", title)
        tmp.rename(song)
        tags = ID3(song)
        tags.add(TPE1(encoding=3, text=artist))
        tags.add(TCOM(encoding=3, text="wow_26" if decision == "wow" else "pack_12.25"))
        tags.add(TBPM(encoding=3, text="167"))
        tags.save(song)
        with song.open("ab") as stream:
            stream.write(extra)
        if decision in {"accepted", "rejected"}:
            checksum = review_audio_hash(self.root, {"path": rel, "genre": "pack_12.25"})
            self.decisions["tracks"][rel] = {"audio_hash": checksum, "decision": decision}
            (self.root / "swing-decisions.json").write_text(json.dumps(self.decisions))
        return song

    def preview(self, *args):
        return json.loads(self.cli("migrate", self.root, *args).stdout)

    def flatten(self, *args):
        return json.loads(self.cli("flatten", self.root, *args).stdout)

    def collect(self):
        card = self.flatten()
        self.assertIn("confirmation", card)
        result = self.flatten("--approve", card["token"])
        self.root = Path(result["destination"])
        return result

    def test_copy_only_picks_remove_numbers_preserve_tags_and_retry(self):
        self.root = self.root.rename(self.root.with_name("Batch-to-review"))
        a = self.track("A/01 - Ella Fitzgerald - Song.mp3")
        b = self.track("B/02 - Ella Fitzgerald - Song.mp3", "wow", extra=b"second")
        rejected = self.track("C/03 - Ella Fitzgerald - No.mp3", "rejected", title="No")
        before = [a.read_bytes(), b.read_bytes()]
        self.assertNotIn("token", self.preview())
        self.assertEqual(self.collect()["moved"], 2)
        self.assertFalse(a.exists() or b.exists())
        self.assertTrue(rejected.exists())
        a, b = (self.root / name for name in ["Ella Fitzgerald - Song.mp3", "Ella Fitzgerald - Song [2].mp3"])
        self.assertEqual([a.read_bytes(), b.read_bytes()], before)
        self.assertEqual(self.flatten()["summary"]["ready"], 2)
        card = self.preview()
        self.assertIn("confirmation", card)
        self.assertEqual(card["summary"]["new"], 2)
        self.assertEqual(card["summary"]["rejected"], 1)
        self.assertFalse(list(self.artist.iterdir()))
        self.assertEqual(self.preview("--approve", card["token"])["copied"], 2)
        self.assertEqual((self.artist / "Ella Fitzgerald - Song.mp3").read_bytes(), a.read_bytes())
        self.assertEqual((self.artist / "Ella Fitzgerald - Song [2].mp3").read_bytes(), b.read_bytes())
        again = self.preview()
        self.assertEqual(again["summary"]["identical"], 2)
        self.assertNotIn("token", again)

    def test_longer_versions_still_reserve_names_without_being_suggested(self):
        name = "Ella Fitzgerald - Song.mp3"
        self.track(name)
        self.assertNotIn("token", self.preview())
        self.collect()
        (self.artist / name).write_bytes(b"longer performance")
        self.index.write_text(json.dumps({"tracks":[{"path":"Ella Fitzgerald/" + name,
            "artist":"Ella Fitzgerald","title":"Song","duration_seconds":120}]}))
        row, = self.preview()["files"]
        self.assertEqual(row["similar"], [])
        self.assertEqual(row["destination"], "Ella Fitzgerald/Ella Fitzgerald - Song [2].mp3")

    def test_live_folder_suffixes_batch_collisions_and_approval_changes(self):
        for n in range(1, 6):
            suffix = f" [{n}]" if n > 1 else ""
            (self.artist / f"ella fitzgerald - song{suffix}.MP3").write_bytes(b"old")
        self.track("A/03 - Ella Fitzgerald - Song [3].mp3")
        self.track("B/04 - Ella Fitzgerald - Song.mp3", extra=b"another")
        self.collect()
        card = self.preview()
        self.assertEqual(sorted(f["destination"] for f in card["files"]),
                         [f"Ella Fitzgerald/Ella Fitzgerald - Song [{i}].mp3" for i in (6, 7)])
        late = self.artist / "Ella Fitzgerald - Song [7].mp3"
        late.write_bytes(b"unrelated")
        self.cli("migrate", self.root, "--approve", card["token"], ok=False)
        self.assertEqual(late.read_bytes(), b"unrelated")
        self.assertEqual(len(list(self.artist.iterdir())), 6)

    def test_artist_history_and_ambiguous_style_routes(self):
        artist = "Les Brown"
        special = self.library / "Les Brown & Doris Day"
        special.mkdir()
        for style in ("Different Lindy", "Different Swing"):
            (self.library / style).mkdir()
        self.track("Les/01 - Les Brown - Song.mp3", artist=artist)
        self.track("New/01 - New Artist - Song.mp3", artist="New Artist")
        self.index.write_text(json.dumps({"tracks": [
            {"artist": artist, "path": f"{folder}/{n}.mp3"}
            for n, folder in enumerate([special.name, special.name, "Different Lindy"])]}))
        self.collect()
        card = self.preview()
        self.assertEqual(card["files"][0]["destination"], special.name + "/Les Brown - Song.mp3")
        self.assertEqual(card["summary"]["needs_folder"], 1)
        self.assertIn("Different Lindy", card["available_styles"])
        self.assertNotIn("token", card)
        route = ["--route", "New Artist=Different Swing"]
        plan = self.preview(*route)
        self.assertIn("Different Swing/New Artist - Song.mp3", [f["destination"] for f in plan["files"]])
        self.assertEqual(self.preview(*route, "--approve", plan["token"])["copied"], 2)
        self.cli("migrate", self.root, "--route", "New Artist=../escape", ok=False)

    def test_reject_changed_sources_and_links(self):
        source = self.track("A/01 - Ella Fitzgerald - Song.mp3")
        token = self.flatten()["token"]
        source.write_bytes(source.read_bytes() + b"changed")
        self.cli("flatten", self.root, "--approve", token, ok=False)
        self.assertFalse(list(self.artist.iterdir()))
        self.assertNotIn("token", self.preview())
        (self.root / "alias.mp3").symlink_to(source)
        self.cli("migrate", self.root, ok=False)

    def test_mixed_styles_explicit_file_route_and_escaped_report(self):
        artist = "Small & Large"
        a = self.track("One/01 - Small & Large - One.mp3", artist=artist, title="One")
        b = self.track("Two/02 - Small & Large - Two.mp3", artist=artist, title="Two")
        for style in ("Different Lindy", "Different Balboa"):
            (self.library / style).mkdir()
        self.index.write_text(json.dumps({"tracks": [
            {"artist": artist, "path": "Different Lindy/old.mp3"}]}))
        self.collect()
        a = self.root / "Small & Large - One.mp3"
        b = self.root / "Small & Large - Two.mp3"
        self.assertEqual(self.preview()["summary"]["needs_folder"], 2)
        args = ["--route", f"{artist}=Different Lindy", "--route",
                f"{b.relative_to(self.root)}=Different Balboa"]
        plan = self.preview(*args)
        self.assertEqual([row["folder"] for row in plan["files"]], ["Different Lindy", "Different Balboa"])
        html = Path(plan["html_report"]).read_text()
        self.assertIn("Small &amp; Large", html)
        self.assertNotIn(plan["token"], html + Path(plan["report"]).read_text())
        self.assertEqual(self.preview(*args, "--approve", plan["token"])["copied"], 2)
        self.assertTrue(a.exists())
        self.assertTrue(b.exists())

    def test_review_must_be_finished_and_does_not_include_removed_tracks(self):
        self.track("Old/deleted.mp3").unlink()
        kept = self.track("One/01. Ella Fitzgerald - Song.mp3")
        pending = self.track("One/02. Ella Fitzgerald - Two.mp3", None, title="Two")
        self.assertNotIn("token", self.preview())
        self.assertNotIn("token", self.flatten())
        self.assertTrue(kept.exists())
        pending.unlink()
        self.assertEqual(self.collect()["moved"], 1)
        self.assertTrue((self.root / "Ella Fitzgerald - Song.mp3").exists())

    def test_collect_requires_separate_reject_deletion_and_clear_destination(self):
        accepted = self.track("Ella Fitzgerald - Song.mp3")
        rejected = self.track("One/No.mp3", "rejected", title="No")
        self.assertNotIn("token", self.flatten())
        self.assertTrue(rejected.exists())
        rejected.unlink()
        token = self.flatten()["token"]
        for name in ("swing-decisions.json", "Open Swing.command", ".swing-work.json", "_TO_LIBRARY"):
            existing = self.root.parent / name
            existing.write_text("untouched")
            self.cli("flatten", self.root, "--approve", token, ok=False)
            self.assertEqual(existing.read_text(), "untouched")
            self.assertTrue(accepted.exists())
            existing.unlink()
        expected = accepted.read_bytes()
        self.assertEqual(self.collect()["moved"], 1)
        self.assertEqual(self.root.name, "_TO_LIBRARY")
        self.assertFalse(accepted.parent.exists())
        self.assertEqual((self.root / accepted.name).read_bytes(), expected)
        self.assertEqual(self.preview()["summary"]["new"], 1)

    def test_root_collisions_and_late_files_preserve_all_originals(self):
        first = self.track("Ella Fitzgerald - Song.mp3",extra=b"first")
        second = self.track("A/01 - Ella Fitzgerald - Song.mp3",extra=b"second")
        token = self.flatten()["token"]
        other = self.root / "Ella Fitzgerald - Song [2].mp3"
        other.write_bytes(first.read_bytes())
        self.cli("flatten", self.root, "--approve", token, ok=False)
        self.assertTrue(second.exists())
        self.assertEqual(first.read_bytes(), other.read_bytes())
        self.assertNotIn("token", self.flatten())
        other.unlink()
        self.collect()
        self.assertNotEqual((self.root / first.name).read_bytes(), (self.root / other.name).read_bytes())
        self.assertFalse(second.exists())

    def test_changed_decisions_and_pending_batch_never_copy(self):
        self.track("Album/01 - Ella Fitzgerald - Song.mp3")
        token = self.flatten()["token"]
        next(iter(self.decisions["tracks"].values()))["decision"] = "rejected"
        (self.root / "swing-decisions.json").write_text(json.dumps(self.decisions))
        self.cli("flatten", self.root, "--approve", token, ok=False)
        self.assertFalse(list(self.artist.iterdir()))
        (self.root / ".swing-work.json").write_text('{"pending":{"a.mp3":[]}}')
        self.cli("flatten", self.root, ok=False)

    def test_identical_batch_and_catalogue_hits_preserve_distinct_takes(self):
        a = self.track("A/01 - Ella Fitzgerald - Song.mp3")
        self.track("B/02 - Ella Fitzgerald - Song.mp3")
        self.track("C/03 - Ella Fitzgerald - Song.mp3", extra=b"third")
        self.collect()
        a = self.root / "Ella Fitzgerald - Song.mp3"
        plan = self.preview()
        self.assertEqual(plan["summary"]["new"], 2)
        self.assertEqual(plan["summary"]["identical"], 1)
        old = self.library / "Different Lindy"
        old.mkdir()
        (old / "Alternate name.mp3").write_bytes(a.read_bytes())
        self.cli("update")
        plan = self.preview()
        self.assertEqual(plan["summary"]["new"], 1)
        self.assertEqual(plan["summary"]["identical"], 2)

    def test_flatten_previews_cleanup_and_requires_current_approval(self):
        song = self.track("Album/01 - Ella Fitzgerald - Song.mp3")
        cover = song.parent / "Cover & Art.jpg"
        cover.write_bytes(b"image")
        cue = self.root / "album.cue"
        cue.write_text("track")
        plan = self.flatten()
        self.assertEqual({f["path"] for f in plan["cleanup"]}, {"Album/Cover & Art.jpg", "album.cue"})
        self.assertIn("Cover &amp; Art.jpg", Path(plan["html_report"]).read_text())
        self.assertIn("delete 2", plan["confirmation"]["questions"][0]["title"].lower())
        self.assertTrue(cover.exists() and cue.exists())
        cover.write_bytes(b"replacement")
        self.cli("flatten", self.root, "--approve", plan["token"], ok=False)
        self.assertTrue(song.exists() and cover.exists() and cue.exists())
        receipt = self.collect()
        self.assertEqual(receipt["deleted"], 2)
        self.assertFalse(cover.exists() or cue.exists())
        self.assertEqual(self.preview()["summary"]["new"], 1)

    def test_cleanup_never_follows_a_link_or_deletes_a_rejected_mp3(self):
        self.root = self.root.rename(self.root.with_name("Batch-to-review"))
        self.track("Album/01 - Ella Fitzgerald - Song.mp3")
        reject = self.track("Album/02 - Ella Fitzgerald - No.MP3", "rejected", title="No")
        outside = self.inbox / "art.png"
        outside.write_bytes(b"image")
        link = self.root / "art.png"
        link.symlink_to(outside)
        self.cli("flatten", self.root, ok=False)
        link.unlink()
        (self.root / "art.png").write_bytes(b"copy")
        self.collect()
        self.assertTrue(outside.exists() and reject.exists())
        self.assertFalse((self.root / "art.png").exists())
