"""Exercise the app through its public CLI and localhost routes, with disposable music."""
import http.client
import json
import os
import re
import subprocess
import shutil
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from mutagen.id3 import ID3, TCOM

from app_intake import boundaries
from test_library import LibrarySandbox


class AppTest(LibrarySandbox,unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = self.home.resolve() / "Batch-to-review"
        self.root.mkdir()
        self.artist = self.library / "Ella Fitzgerald"
        self.artist.mkdir()
        self.cli("configure","--library",self.library)
        self.paths = []
        for i, title in enumerate(("Song","Another","Third"),1):
            rel = f"Album/{i:02} - Ella Fitzgerald - {title}.mp3"
            path = self.root / rel
            path.parent.mkdir(exist_ok=True)
            self.song("fixture.mp3",title).rename(path)
            tags = ID3(path)
            tags.add(TCOM(encoding=3,text="pack_12.25"))
            tags.save(path)
            self.paths.append(rel)

    def start(self,root=None):
        proc = subprocess.Popen([self.repo/"swing","open",root or self.root,"--no-browser"],
                                cwd=self.home,stdout=subprocess.PIPE,text=True)
        def close():
            proc.terminate()
            proc.wait(timeout=5)
            proc.stdout.close()
        self.addCleanup(close)
        self.url = proc.stdout.readline().split()[-1]
        self.local = urlsplit(self.url)

    def request(self,route,data=None,status=200,headers=None):
        client = http.client.HTTPConnection(self.local.netloc,timeout=12)
        try:
            client.request("POST" if data is not None else "GET",self.local.path+route,
                           json.dumps(data) if data is not None else None,
                           headers if headers is not None else {"Content-Type":"application/json",
                                                               "Origin":"http://"+self.local.netloc})
            res = client.getresponse()
            body = res.read()
            self.assertEqual(res.status,status,body[:200])
            return json.loads(body) if res.getheader("Content-Type")=="application/json" else body
        finally:
            client.close()

    def tagged_source(self):
        album = self.inbox / "Ella Fitzgerald" / "Session"
        album.mkdir(parents=True)
        src = album / "01 - Ella Fitzgerald - Song.mp3"
        shutil.copyfile(self.root / self.paths[0], src)
        self.start(self.inbox)
        return src, self.inbox/"_TO_REVIEW", self.inbox/"_TO_ARCHIVE"

    def test_labelled_local_copies(self):
        src, work, archive = self.tagged_source()
        song = src.read_bytes()
        info = self.request("intake",{})
        self.assertEqual(info["groups"], [])
        self.assertEqual(info["copies"]["albums"], [{"path":"Ella Fitzgerald/Session","tracks":1,"year":""}])
        data = dict(kind="copies", years={"Ella Fitzgerald/Session":"1938"})
        plan = self.request("preview",data)
        self.assertEqual(plan["summary"], {"archive":1,"review":1})
        self.assertFalse(work.exists() or archive.exists())
        out = Path("Ella Fitzgerald/1938 - Session") / src.name
        self.assertEqual(plan["files"][0]["destination"],str(out))
        self.assertEqual(self.request("approve",{"approval":plan["approval"]})["copied"],2)
        self.assertEqual(len({f.stat().st_ino for f in [src,work/out,archive/out]}),3)
        self.assertEqual((work/out).read_bytes(),song)
        self.assertEqual((archive/out).read_bytes(),song)
        self.assertEqual(self.request("overview",{})["total"],1)
        self.assertEqual(self.request("intake",{})["copies"]["albums"],[])
        self.assertEqual(len(json.loads(self.cli("inspect",self.inbox).stdout)["skipped"]),1)
        (work/out).write_bytes(b"review edit")
        self.assertNotIn("approval",self.request("preview",data))
        self.assertEqual((archive/out).read_bytes(),song)
        self.assertEqual(src.read_bytes(),song)

    def test_existing_album_and_changed_inputs_require_another_preview(self):
        src,work,archive = self.tagged_source()
        plan = self.request("preview",dict(kind="copies"))
        src.with_name("cover.jpg").write_bytes(b"artwork")
        self.request("approve",{"approval":plan["approval"]},409)
        self.assertFalse(work.exists() or archive.exists())
        (archive/"Ella Fitzgerald"/"1938 - Session").mkdir(parents=True)
        self.request("preview",dict(kind="copies"),409)
        plan = self.request("preview",dict(kind="copies",years={"Ella Fitzgerald/Session":"1938"}))
        self.assertEqual(plan["summary"],{"archive":2,"review":2})
        self.request("approve",{"approval":plan["approval"]})
        (archive/"Ella Fitzgerald"/"1938 - Session"/"cover.jpg").write_bytes(b"altered")
        self.request("preview",dict(kind="copies"),409)

    def test_local_conflicts_block_both_destinations(self):
        src,work,archive = self.tagged_source()
        self.request("preview",dict(kind="copies",years={"Ella Fitzgerald/Session":"../bad"}),409)
        plan = self.request("preview",dict(kind="copies"))
        target = archive/src.relative_to(self.inbox)
        target.parent.mkdir(parents=True)
        target.write_bytes(b"different")
        self.request("approve",{"approval":plan["approval"]},409)
        self.assertEqual(target.read_bytes(),b"different")
        self.assertFalse(work.exists())
        target.write_bytes(src.read_bytes())
        self.assertEqual(self.request("preview",dict(kind="copies"))["summary"],{"review":1})

    @unittest.skipUnless(os.environ.get("SWING_BROWSER_TEST"), "Optional app browser test")
    def test_copy_browser(self):
        src,work,archive = self.tagged_source()
        subprocess.run(["node", Path(__file__).parent/"scripts/test_copies.cjs", self.url],check=True)
        self.assertEqual(len(list(work.rglob("*.mp3"))),1)
        self.assertEqual(len(list(archive.rglob("*.mp3"))),1)
        self.assertFalse(src.exists())
        self.assertTrue((self.inbox / "_ORIGINAL" / src.relative_to(self.inbox)).is_file())

    def test_original_moves_verify_both_copies_and_preserve_structure(self):
        src,work,archive = self.tagged_source()
        original = src.read_bytes()
        note = self.inbox / "Notes.txt"
        note.write_bytes(b"notes")
        self.request("preview",dict(kind="originals"),409)
        plan = self.request("preview",dict(kind="copies"))
        self.request("approve",{"approval":plan["approval"]})
        self.assertTrue(self.request("overview",{})["originals"]["available"])
        plan = self.request("preview",dict(kind="originals"))
        self.assertEqual(len(plan["files"]),2)
        target = self.inbox / "_ORIGINAL"
        self.assertFalse(target.exists())
        note.write_bytes(b"changed notes")
        self.request("approve",{"approval":plan["approval"]},409)
        self.assertTrue(src.is_file())
        plan = self.request("preview",dict(kind="originals"))
        self.assertEqual(self.request("approve",{"approval":plan["approval"]})["moved"],2)
        self.assertEqual((target/note.name).read_bytes(),b"changed notes")
        for folder in [target, work, archive]:
            self.assertEqual((folder/src.relative_to(self.inbox)).read_bytes(),original)
        self.assertFalse(src.exists())
        self.assertFalse(self.request("overview",{})["originals"]["available"])
        scan = self.request("intake",{})
        self.assertFalse(scan["skipped"] or scan["groups"] or scan["copies"]["albums"])
        self.assertNotIn("approval",self.request("preview",dict(kind="originals")))

    def test_original_moves_refuse_conflicts_unprepared_audio_and_changed_copies(self):
        src,work,archive = self.tagged_source()
        plan = self.request("preview",dict(kind="copies"))
        self.request("approve",{"approval":plan["approval"]})
        new = self.inbox/"unprepared.mp3"
        new.write_bytes(b"new audio")
        self.request("preview",dict(kind="originals"),409)
        new.unlink()
        collision = self.inbox/"_ORIGINAL"/"Ella Fitzgerald"
        collision.mkdir(parents=True)
        self.request("preview",dict(kind="originals"),409)
        collision.rmdir()
        plan = self.request("preview",dict(kind="originals"))
        (archive/src.relative_to(self.inbox)).write_bytes(b"changed")
        self.request("approve",{"approval":plan["approval"]},409)
        self.assertTrue(src.exists())

    def test_legacy_outputs_are_resumed_and_excluded_from_scan(self):
        work = self.inbox / "Incoming-to-review"
        backup = self.inbox / "Incoming-to-archive"
        work.mkdir()
        backup.mkdir()
        (work / ".swing-work.json").write_text(json.dumps({"original":"Incoming","pending":{}}))
        for folder in (work, backup):
            shutil.copyfile(self.root / self.paths[0], folder / "old.mp3")
        self.start(self.inbox)
        state = self.request("overview", {})
        self.assertEqual(state["root"],str(work.resolve()))
        self.assertEqual(state["local_archive"],str(backup.resolve()))
        self.assertEqual(state["total"],1)
        scan = self.request("intake",{})
        self.assertFalse(scan["skipped"] or scan["groups"] or scan["copies"]["albums"])

    def test_batches_have_independent_progress(self):
        folders = [self.home.resolve() / name for name in ("Basie Sessions", "Ellington & Co. ’39")]
        for i, folder in enumerate(folders):
            folder.mkdir()
            self.start(folder)
            state = self.request("overview", {})
            self.assertEqual(state["source"], str(folder))
            self.assertEqual(state["root"], str(folder / "_TO_REVIEW"))
            self.assertFalse(Path(state["root"]).exists())
            self.assertEqual(self.request("resume", {}), {})
            self.request("position", {"seconds": 12+i})
        review = folders[0] / "_TO_REVIEW"
        review.mkdir()
        self.start(review)
        self.assertEqual(self.request("resume", {}), {"seconds": 12})
        self.assertEqual(self.request("overview", {})["root"], str(review))

    def test_reopen_replaces_cached_matches_from_before_the_duration_limit(self):
        self.index.write_text(json.dumps({"tracks":[
            {"path":"another.mp3","artist":"Ella Fitzgerald","title":"Song","duration_seconds":60}
        ]}))
        self.start()
        self.request("overview",{})
        saved, = (self.repo / "reports").glob("session-*.json")
        cache = json.loads(saved.read_text())
        cache["signature"].pop("comparison_seconds", None)
        cache["report"]["tracks"][0]["library_matches"] = [{"path":"another.mp3"}]
        cache["report"]["matched_tracks"] = 1
        saved.write_text(json.dumps(cache))
        self.start()
        summary = self.request("overview",{})
        self.assertEqual(summary["matches"],0)
        self.assertTrue(all(song["matches"] == 0 for song in summary["songs"]))

    def test_review_and_move_with_one_use_approval(self):
        self.cli("open",self.root,"--install-only")
        self.start()
        self.assertIn(b"Swing Music",self.request(""))
        self.assertEqual(self.request("overview",{})["counts"]["undecided"],3)
        html = self.request("listen").decode()
        audio = re.search(r'href="(audio/\w+)"',html)[1]
        self.assertEqual(self.request(audio,status=206,headers={"Range":"bytes=0-2"}),b"ID3")
        self.request("audio/../config.json",status=404)
        self.request("edit",{},403,{"Origin":"https://example.com","Content-Type":"application/json"})
        self.request("edit",{},404,{"Host":"example.com"})
        self.request("preview",{"kind":"flatten"}).get("blocked") or self.fail()
        hashes = re.findall(r'data-audio-hash="(\w+)"',html)
        for i,path in enumerate(self.paths):
            data = dict(path=path,audio=hashes[i],before="undecided",previousBpm="")
            self.request("edit",dict(data,choice="accepted" if i else "wow"))
            self.request("edit",dict(data,choice="rejected"),409)
        self.request("edit",dict(data,before="accepted",bpm="161"))
        self.assertEqual(str(ID3(self.root/path)["TBPM"]),"161")
        self.request("edit",dict(data,before="accepted",previousBpm="161",bpm=""))
        self.assertNotIn("TBPM",ID3(self.root/path))
        bookmark = {"path":path,"seconds":12,"auto":True}
        self.request("position",bookmark)
        self.start()
        self.assertEqual(self.request("resume",{}),bookmark)
        self.assertTrue(self.request("overview",{})["complete"])
        plan = self.request("preview",{"kind":"flatten"})
        self.assertEqual(plan["cleanup"],[])
        self.assertTrue((self.root/path).exists())
        approval = {"approval":plan["approval"]}
        self.assertEqual(self.request("approve",approval)["moved"],3)
        self.request("approve",approval,409)
        self.assertTrue((self.root/"Open Swing.command").is_file())
        plan = self.request("preview",{"kind":"migrate"})
        self.assertEqual(self.request("approve",{"approval":plan["approval"]})["copied"],3)
        self.assertEqual(len(list(self.artist.glob("*.mp3"))),3)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs FFmpeg")
    def test_collected_batch_reopens_from_parent_or_staging_folder(self):
        self.root = self.root.rename(self.inbox / "_TO_REVIEW")
        self.cli("open",self.root,"--install-only")
        self.start()
        hashes = re.findall(r'data-audio-hash="(\w+)"',self.request("listen").decode())
        for path, audio in zip(self.paths, hashes):
            self.request("edit", dict(path=path, audio=audio, before="undecided", previousBpm="", choice="accepted"))
        plan = self.request("preview", {"kind":"flatten"})
        target = self.inbox / "_TO_LIBRARY"
        self.assertEqual(plan["destination"], str(target.resolve()))
        self.assertFalse(target.exists())
        self.assertEqual(self.request("approve", {"approval":plan["approval"]})["moved"], 3)
        self.assertFalse(self.root.exists())
        self.assertEqual(len(list(target.iterdir())), 3)
        self.assertTrue(os.access(self.inbox / "Open Swing.command", os.X_OK))
        self.assertTrue((self.inbox / "swing-decisions.json").is_file())
        self.assertTrue(self.request("overview", {})["collected"])
        for folder in (self.inbox, target):
            self.start(folder)
            state = self.request("overview", {})
            self.assertTrue(state["collected"] and state["complete"] and state["flat"])
            self.assertEqual(state["picks"], 3)
            self.assertEqual(len(self.request("preview", {"kind":"migrate"})["files"]), 3)
            self.assertFalse(list(self.artist.iterdir()))

    def test_intake_preserves_source_and_separates_questions(self):
        self.start(self.inbox)
        src=self.song("sample.mp3")
        tags=ID3(src)
        tags.delall("TCON")
        tags.save(src)
        target=self.inbox/"Album/01 - Ella Fitzgerald - Song.mp3"
        target.parent.mkdir()
        src.rename(target)
        (self.inbox/"Broken").mkdir()
        (self.inbox/"Broken/no.mp3").write_bytes(b"bad")
        self.index.write_text(json.dumps({"tracks":[{"path":"old.mp3","artist":"Ella Fitzgerald"}]}))
        original=target.read_bytes()
        rows=self.request("intake",{})["groups"]
        self.assertEqual([r["category"] for r in rows],["ready","investigate"])
        plan=self.request("preview",{"kind":"prepare","action":"tag","groups":["0"]})
        work = self.inbox / "_TO_REVIEW"
        self.assertEqual(Path(plan["destination"]),work.resolve())
        self.assertFalse(work.exists())
        self.request("approve",{"approval":plan["approval"]})
        self.assertEqual(target.read_bytes(),original)
        self.assertEqual(len(list(work.rglob("*.mp3"))),1)
        self.assertFalse(self.inbox.with_name("Incoming-to-review").exists())
        source_scan=json.loads(self.cli("inspect",self.inbox).stdout)
        self.assertEqual(len(source_scan["tracks"]),2)
        self.assertEqual(source_scan["skipped"],[])
        self.assertEqual(len(self.request("intake",{})["groups"]),1)
        self.assertEqual(self.request("overview",{})["total"],1)
        backup = self.request("preview",{"kind":"copies"})
        self.assertEqual(backup["summary"],{"archive":1})
        self.request("approve",{"approval":backup["approval"]})
        self.assertEqual(len(list((self.inbox/"_TO_ARCHIVE").rglob("*.mp3"))),1)

    def test_reviewed_long_segment_goes_to_tagging(self):
        from unittest.mock import patch
        from app_intake import Intake
        from prepare import version
        from processed import WORK_FILE
        work = self.inbox / "_TO_REVIEW"
        work.mkdir()
        song = work / "01 - Long cut.mp3"
        song.write_bytes(b"dummy")
        (work / WORK_FILE).write_text(json.dumps({"pending":{song.name:version(song)}}))
        track = dict(path=song.name, route="review", reason="long_recording", duration_seconds=1950,
                     title="Long cut",artist="Ella Fitzgerald",track="1")
        intake = Intake(None,work.resolve())
        intake.file = self.home / "session.json"
        with patch("app_intake.inspect_folder",return_value={"tracks":[track],"warnings":[]}), \
             patch("app_intake.default_catalog",return_value=None):
            group, = intake.scan(lambda *args: "")["groups"]
        self.assertNotIn("split",group["findings"])
        self.assertEqual(len(group["operations"]["tag"]),1)

    def test_valid_cue_and_ambiguous_gap(self):
        cue = self.inbox/"recording.cue"
        cue.write_text('FILE "test.flac" WAVE\nTRACK 01 AUDIO\nINDEX 01 00:00:00\nTRACK 02 AUDIO\nINDEX 01 03:00:15')
        meta=dict(path="test.flac",cue=cue.name,cue_tracks=2,duration_seconds=350)
        self.assertEqual(boundaries(self.inbox,meta),[(0,180.2),(180.2,350)])
        cue.write_text(cue.read_text()+"\nPREGAP 00:00:20")
        with self.assertRaises(ValueError):
            boundaries(self.inbox,meta)

    @unittest.skipUnless(os.environ.get("SWING_BROWSER_TEST"), "Optional app browser test")
    def test_open_selected_folder(self):
        source = self.root.with_name("Batch")
        album = source / "New arrivals"
        album.mkdir(parents=True)
        song = self.song("incoming.mp3")
        tags = ID3(song)
        tags.delall("TCON")
        tags.save(song)
        original = song.read_bytes()
        song.rename(album / "New song.mp3")
        # A managed review can also know the location of its original folder.
        from app_intake import Intake
        receipt = self.repo / "reports" / Intake(source, self.root).file.name
        receipt.parent.mkdir(exist_ok=True)
        receipt.write_text(json.dumps({"prepared": {"old.mp3": [1, 2, 3]}}))
        loose = self.song("loose.mp3")
        tags=ID3(loose)
        tags.delall("TCON")
        tags.save(loose)
        loose.rename(self.inbox / "unfiled.mp3")
        disc=self.inbox / "Tape"
        disc.mkdir()
        (disc / "both.mp3").write_bytes((b"\xff\xfb\x90\x00" + bytes(413)) * 160)
        (disc / "both.cue").write_text('FILE "both.mp3" WAVE\nTRACK 01 AUDIO\nINDEX 01 00:00:00\nTRACK 02 AUDIO\nINDEX 01 00:02:00')
        checks = []
        for path, stage in [(source,"intake"),(self.inbox.resolve(),"intake"),(self.root,"review")]:
            self.start(path)
            checks.append([self.url, str(path), stage])
        result = subprocess.run(["node", Path(__file__).parent/"scripts/test_open_folder.cjs",
                                 json.dumps(checks)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((album/"New song.mp3").read_bytes(), original)
        copies = list((source/"_TO_REVIEW").rglob("*.mp3"))
        self.assertEqual(len(copies), 1)
        self.assertNotEqual(copies[0].name, "New song.mp3")
        self.assertTrue(str(ID3(copies[0])["TCON"]).startswith("pack_"))
        self.assertFalse((self.inbox/"_TO_REVIEW").exists())

    @unittest.skipUnless(os.environ.get("SWING_BROWSER_TEST"),"Optional app browser test")
    def test_browser(self):
        self.root = self.root.rename(self.inbox / "_TO_REVIEW")
        self.cli("open",self.root,"--install-only")
        self.start()
        subprocess.run(["node", Path(__file__).parent/"scripts/test_app.cjs", self.url],check=True)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs FFmpeg")
    def test_cue_preview_split_manual_times_and_convert(self):
        import wave
        for album in ["Valid", "Singles", "Ambiguous"]:
            (self.inbox/album).mkdir()
            with wave.open(str(self.inbox/album/"source.wav"),"wb") as audio:
                audio.setparams((1,2,44100,0,"NONE",""))
                audio.writeframes(bytes(44100*4))
            if album != "Singles":
                (self.inbox/album/"source.cue").write_text(
                    'FILE "source.wav" WAVE\nTRACK 01 AUDIO\nINDEX 01 00:00:00\nTRACK 02 AUDIO\nINDEX 01 00:01:00\n'
                    + ('PREGAP 00:00:10' if album=="Ambiguous" else ''))
        self.start(self.inbox)
        for name,op in [("Valid","split"),("Singles","convert"),("Ambiguous","manual_split")]:
            rows=self.request("intake",{})["groups"]
            row=next(r for r in rows if r["release"]==name and r["root"]==str(self.inbox.resolve()))
            self.assertEqual(row["category"],"listen" if name=="Ambiguous" else "ready")
            plan=self.request("preview",dict(kind="prepare",action=op,groups=[row["id"]],
                                            path=name+"/source.wav",times="1.0"))
            self.assertEqual(plan["outputs"],1 if op=="convert" else 2)
            self.request("approve",{"approval":plan["approval"]})
        self.assertEqual(self.request("overview",{})["pending"],5)
        prepared = self.request("intake",{})
        self.assertEqual(prepared["prepared"],3)
        self.assertEqual(sum(len(g["operations"]["tag"]) for g in prepared["groups"]),5)
        self.assertFalse(any("split" in g["findings"] for g in prepared["groups"]))
        self.assertEqual(len(list(self.inbox.rglob("*.wav"))),3)

    def test_archive_preview_and_approval_are_separate(self):
        archive = self.home/"Archive"
        archive.mkdir()
        self.cli("configure","--archive",archive)
        self.start()
        plan=self.request("preview",{"kind":"archive"})
        self.assertEqual(plan["summary"]["new"],3)
        self.assertEqual(list(archive.iterdir()),[])
        self.request("approve",{"approval":plan["approval"]})
        self.assertEqual(self.request("overview",{})["history"]["archive"]["copied"],3)
        self.assertEqual(self.request("preview",{"kind":"archive"})["summary"]["identical"],3)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs FFmpeg")
    def test_mixed_album_and_investigation_response(self):
        import wave
        album=self.inbox / "Session"
        album.mkdir()
        with wave.open(str(album/"01.wav"),"wb") as audio:
            audio.setparams((1,2,44100,0,"NONE",""))
            audio.writeframes(bytes(44100*4))
        song=self.song("fixture.mp3")
        tags=ID3(song)
        tags.delall("TCON")
        tags.save(song)
        song.rename(album/"02.mp3")
        self.start(self.inbox)
        for op in ("convert","copy_mp3"):
            rows=self.request("intake",{})["groups"]
            row=next(r for r in rows if r["root"]==str(self.inbox.resolve()))
            self.assertEqual(row["category"],"ready")
            plan=self.request("preview",dict(kind="prepare",action=op,groups=[row["id"]]))
            self.request("approve",{"approval":plan["approval"]})
        root=(self.inbox / "_TO_REVIEW")
        self.start(root)
        row,=self.request("intake",{})["groups"]
        self.assertEqual(row["category"],"investigate")
        self.assertEqual(len(row["operations"]["tag"]),2)
        question,=(p for p in (self.repo/"reports").glob("question-*.json") if str(p) in row["prompt"])
        answer=question.with_name(question.name.replace("question-","answer-"))
        answer.write_text(json.dumps({"tags":{"Session/01.mp3":{"title":"Air Mail Special"}}}))
        row,=self.request("intake",{})["groups"]
        self.assertEqual(row["operations"]["tag"][0]["tags"]["title"],"Air Mail Special")
        self.assertEqual(len(list(root.rglob("*.mp3"))),2)


class FolderPickerTest(unittest.TestCase):
    def test_choose_and_cancel(self):
        from unittest.mock import patch
        import swing_app
        with (patch.object(swing_app.sys, "platform", "darwin"),
              patch.object(swing_app.subprocess, "run") as picker,
              patch.object(swing_app, "server_for") as server):
            picker.return_value.returncode = 0
            picker.return_value.stdout = "\n"
            swing_app.launch(None)
            server.assert_not_called()
            picker.return_value.stdout = "/Music/Count Basie & Friends/\n"
            self.assertEqual(swing_app.choose_folder(), Path("/Music/Count Basie & Friends"))
            picker.return_value.returncode = 1
            picker.return_value.stderr = "Folder picker failed"
            with self.assertRaisesRegex(ValueError, "Folder picker failed"):
                swing_app.choose_folder()
