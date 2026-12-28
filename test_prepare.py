import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from mutagen.id3 import ID3, TCOM
from mutagen.mp3 import MP3


@unittest.skipUnless(shutil.which("ffmpeg"), "needs FFmpeg")
class Prepare(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.src = base / "Incoming"
        self.src.mkdir()
        self.dest = base / "New tracks"
        self.plan = base / "plan.json"
        self.data = {"source": str(self.src), "destination": str(self.dest),
                     "action": "convert", "files": [{"input": "one.wav", "output": "one.mp3"}]}
        with wave.open(str(self.src / "one.wav"), "wb") as f:
            f.setparams((1, 2, 44100, 0, "NONE", ""))
            f.writeframes(bytes(44100 * 4))

    def command(self, *args, ok=True):
        self.plan.write_text(json.dumps(self.data))
        result = subprocess.run([sys.executable, "prepare.py", self.plan, *args],
                                capture_output=True, text=True)
        if not ok:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        result = json.loads(result.stdout)
        if result["applied"]:
            self.assertNotIn("confirmation", result)
        else:
            question, = result["confirmation"]["questions"]
            self.assertEqual(question["options"], ["Approve", "Change", "Skip", "Stop"])
            self.assertIn(result["source"], question["title"])
            self.assertIn(result["destination"], question["title"])
            self.assertNotIn(result["token"], question["title"])
            self.assertFalse(Path(self.data["destination"]).exists())
        return result

    def test_preview_only_then_approval_for_exact_plan(self):
        preview = self.command()
        self.assertEqual(preview["outputs"], 1)
        self.assertFalse(self.dest.exists())
        self.command("--approve", "wrong", ok=False)
        self.data["files"][0]["output"] = "other.mp3"
        self.command("--approve", preview["token"], ok=False)
        self.assertFalse(self.dest.exists())
        token = self.command()["token"]
        self.command("--approve", token)
        output = self.dest / "other.mp3"
        self.assertAlmostEqual(MP3(output).info.length, 2, delta=.1)
        self.assertTrue((self.src / "one.wav").exists())
        self.command("--approve", token, ok=False)

    def test_skip_guard_is_rechecked_after_preview(self):
        preview = self.command()
        tags = ID3()
        tags.add(TCOM(encoding=3, text="wow_26"))
        tags.save(self.src / "later.mp3")
        self.command("--approve", preview["token"], ok=False)
        self.assertFalse(self.dest.exists())

    def test_split_needs_reviewed_segments(self):
        self.data.update(action="split", files=[
            {"input": "one.wav", "output": f"{n}.mp3", "start": n, "end": n+1}
            for n in range(2)])
        token = self.command()["token"]
        self.assertFalse(self.dest.exists())
        self.command("--approve", token)
        for n in range(2):
            self.assertAlmostEqual(MP3(self.dest / f"{n}.mp3").info.length, 1, delta=.1)

    def test_extension_fix_copies_mp3_bytes_without_reencoding(self):
        wrong = self.src / "song.flac"
        wrong.write_bytes((b"\xff\xfb\x90\x00" + bytes(413)) * 80)
        self.data["files"][0]["input"] = wrong.name
        self.command(ok=False)
        self.data["action"] = "fix_extension"
        preview = self.command()
        title = preview["confirmation"]["questions"][0]["title"]
        self.assertIn("without re-encoding", title)
        self.assertIn(".mp3", title)
        self.command("--approve", preview["token"])
        self.assertEqual(wrong.read_bytes(), (self.dest / "one.mp3").read_bytes())

    def test_rejects_unsafe_destinations(self):
        self.data["files"][0]["output"] = "../other.mp3"
        self.command(ok=False)
        self.data["files"][0]["output"] = "song.mp3"
        self.data["files"].append({"input": "one.wav", "output": "Song.mp3"})
        self.command(ok=False)
        self.assertFalse(self.dest.exists())

    def test_changed_source_invalidates_the_preview(self):
        token = self.command()["token"]
        with (self.src / "one.wav").open("ab") as stream:
            stream.write(bytes(4))
        self.command("--approve", token, ok=False)
        self.assertFalse(self.dest.exists())

    def test_tag_approved_copies_only_and_skip_them_on_next_run(self):
        import datetime
        from mutagen.id3 import TBPM, COMM
        from processed import inventory

        self.command("--approve", self.command()["token"])
        song = self.dest / "one.mp3"
        tags = ID3(song)
        tags.add(TBPM(encoding=3, text="100"))
        tags.add(COMM(encoding=3, lang="eng", desc="", text="Old note"))
        tags.save(song)
        result = self.src.parent / "Filed"
        name = "Harry James/1945 - Session/01 - Harry James - Song.mp3"
        fields = {"artist": "Harry James", "title": "Song", "album": "1945 - Session",
                  "comment": "Harry James And His Orchestra", "year": "1945",
                  "track": "1/10", "disc": ""}
        self.data.update(source=str(self.dest), destination=str(result), action="tag",
                         files=[{"input": "one.mp3", "output": name, "tags": fields}])
        fields["composer"] = "wow_26"
        self.command(ok=False)
        del fields["composer"]
        card = self.command()
        pack = datetime.date.today().strftime("pack_%m.%y")
        self.assertEqual(card["pack"], pack)
        self.command("--approve", card["token"])
        tagged = ID3(result / name)
        self.assertEqual(str(tagged["TCON"]), pack)
        self.assertEqual(str(tagged["TCOM"]), pack)
        self.assertEqual(str(tagged["TPE1"]), "Harry James")
        self.assertEqual(str(tagged["TDRC"]), "1945")
        self.assertIn("Old note", str(tagged["COMM::eng"]))
        self.assertIn(fields["comment"], str(tagged["COMM::eng"]))
        self.assertNotIn("TBPM", tagged)
        self.assertEqual(str(ID3(song)["TBPM"]), "100")
        self.assertEqual(inventory(result)[0], [])

    def test_marked_flac_blocks_conversion(self):
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.src/"one.wav"),
                        "-metadata", "composer=wow_26", str(self.src/"track.flac")], check=True)
        self.command(ok=False)
