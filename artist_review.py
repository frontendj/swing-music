"""Offer reviewable main-artist choices without modifying track evidence."""

import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from name_hints import GENERIC, candidate
from processed import release_dir


def key(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


RULES = json.loads(Path(__file__).with_name("artist_rules.json").read_text(encoding="utf-8"))
ALIASES = {key(name): preferred for name, preferred in RULES["aliases"].items()}
ALIASES.update({key(name): name for name in ALIASES.values()})
REVIEWED = {(key(row["title"]), frozenset(map(key, row["performers"]))): row["artist"]
            for row in RULES["reviewed_recordings"]}
SEPARATOR = re.compile(r"\s*(?:[&+;/,]|\b(?:with|and|featuring|feat|ft)\b\.?)\s*", re.I)
ENSEMBLE = re.compile(r"^(?:his|her|their|the) (?:orchestra|band|trio|quartet|quintet|sextet)\b", re.I)


def mentions(text, name):
    return re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text) is not None


def canonical(name):
    return ALIASES.get(key(name), name.strip())


class ArtistIndex:
    def __init__(self, library):
        self.checked = library is not None
        self.counts = Counter()
        self.spellings = defaultdict(Counter)
        self.history = defaultdict(Counter)
        self.related_cache = {}
        self.album_folders = defaultdict(set)
        for row in library or []:
            if not row.get("artist"):
                continue
            artist = canonical(row["artist"])
            self.counts[key(artist)] += 1
            self.spellings[key(artist)][artist] += 1
            if row.get("album") and SEPARATOR.search(artist):
                folder = Path(row["path"]).parts
                if len(folder) > 1:
                    self.album_folders[key(artist), key(row["album"])].add(folder[0])
            for credit in {key(row[f]) for f in ("original_artist", "comment") if row.get(f)}:
                self.history[credit][row["artist"]] += 1

    def name(self, raw):
        name = canonical(raw)
        spellings = self.spellings.get(key(name))
        return spellings.most_common(1)[0][0] if spellings else name

    def related(self, name):
        """Surface possible shorter or longer names without pooling their counts."""
        term = key(name)
        if term not in self.related_cache:
            matches = Counter()
            for other, count in self.counts.items():
                if SEPARATOR.search(other):
                    continue
                if ((term in other and mentions(other, term)) or
                        (other in term and mentions(term, other))):
                    matches[self.name(other)] = count
            self.related_cache[term] = dict(matches.most_common(5))
        return self.related_cache[term]

    def propose(self, evidence, context, title):
        # A filename or folder can preserve a longer credit than the Artist tag.
        credit = next((evidence[k] for k in ("tag", "filename", "folder_credit", "folder")
                       if k in evidence and key(evidence[k]) not in GENERIC), "")
        for field in ("filename", "folder_credit"):
            longer = evidence.get(field, "")
            if len(longer) > len(credit) and key(credit) in map(key, SEPARATOR.split(longer)):
                credit = longer
        parts = [p.strip() for p in SEPARATOR.split(credit) if p.strip()]
        full = self.name(credit)
        if len(parts) == 2 and ENSEMBLE.match(parts[1]):
            # Look up the full band before treating the first name as its leader.
            parts = [full] if self.counts[key(full)] else parts[:1]
        names = list(dict.fromkeys(self.name(p) for p in parts))
        counts = {name: self.counts[key(name)] for name in names}
        known = [name for name in names if counts[name]]
        if len(known) > 1 and context.get("album"):
            folders = self.album_folders.get((key(credit), key(context["album"])), set())
            matching = sorted(folder for folder in folders if self.name(folder) in known)
            if len(matching) == 1:
                context["catalog_folder"] = matching[0]
        related = {}
        if not self.counts[key(full)]:
            for name in names:
                if not counts[name]:
                    related.update(self.related(name))
        reviewed = REVIEWED.get((key(title), frozenset(map(key, names))))

        def choose(artist, reason):
            return {"credit": credit, "main_artist_counts": counts if self.checked else None,
                    "proposed_artist": artist, "reason": reason, "related_artists": related,
                    "proposed_comment": credit if artist and key(artist) != key(credit) else ""}

        if not credit:
            return choose(None, "missing_credit")
        if reviewed:
            return choose(reviewed, "reviewed")
        if not self.checked:
            return choose(None, "no_catalog")
        if not known:
            # Preserve an established ensemble even if its name contains a conjunction.
            if self.counts[key(full)]:
                counts = {full: self.counts[key(full)]}
                return choose(full, "established_name")
            if related:
                return choose(None, "check_name")
            return choose(full, "new_credit")
        if len(known) == 1:
            return choose(known[0], "established_name")

        focus = set()
        for value in context.values():
            text = key(value)
            hits = {name for name in known if any(
                mentions(text, spelling)
                for spelling in {key(name)} | {a for a, n in ALIASES.items() if key(n) == key(name)}
            )}
            if len(hits) == 1:
                focus.update(hits)
        if len(focus) == 1:
            return choose(focus.pop(), "album_focus")
        if focus:
            return choose(None, "conflicting_context")
        highest = max(counts.values())
        leaders = [name for name in known if counts[name] == highest]
        if len(leaders) > 1:
            return choose(None, "tie")
        return choose(leaders[0], "more_records")


def artist_review(tracks, library, root_name):
    index = ArtistIndex(library)
    groups = {}
    for item in tracks:
        evidence = item.pop("artist_evidence", None)
        if evidence is None:
            continue
        context = {k: v for k, v in {
            "album": candidate(item, "album"), "album_artist": candidate(item, "album_artist"),
            "release_folder": release_dir(item["path"]).name or root_name,
            "artist_folder": evidence.get("folder"),
        }.items() if v}
        result = index.propose(evidence, context, candidate(item, "title"))
        group = (Path(item["path"]).parent, tuple(evidence.items()), tuple(context.items()),
                 result["proposed_artist"], result["reason"])
        if group not in groups:
            groups[group] = {
                "evidence": evidence, "paths": [], "context": context, **result,
                "library_artists": index.history.get(key(result["credit"]), {}),
            }
        groups[group]["paths"].append(item["path"])
    return list(groups.values())
