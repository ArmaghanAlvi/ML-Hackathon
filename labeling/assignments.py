"""assignments.py

Owner: Stream B · Roadmap: Stage 6c (Stream B plan: 6a)
Purpose: split the candidates between the labelers, and keep track of who labeled what.

An item is one candidate with a downloaded image (candidates without one are excluded from the evaluation, so they
aren't labeled). Every photo belongs to one labeler (`main` phase). Everyone first labels the same practice items
(`warmup`), and the overlap pair also labels some of each other's items (`overlap`) to measure agreement.

This module also holds the label queue and the session files, so agreement.py can use them without Streamlit.

Run: python labeling/assignments.py --labelers B,A,C,D --overlap-pair B,D
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import random
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from labeling.prepare_queries import read_csv  # noqa: E402

PHASES = ("warmup", "main", "overlap")
FINAL_LABELS = ("none", "similar", "identical")  # ordered, worst to best match
SESSION_FIELDS = ["photo_id", "candidate_pos", "label", "labeler", "phase", "labeled_at", "seconds_on_item"]

Item = tuple[str, int]        # (photo_id, candidate_pos)
Key = tuple[str, int, str]    # ... + phase


class AssignmentError(Exception):
    """The work can't be assigned."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_candidates(labeling: Path) -> dict[Item, dict]:
    """Every candidate that has an image."""
    rows = read_csv(labeling / "candidates.csv")[1]
    return {(r["photo_id"], int(r["candidate_pos"])): r for r in rows if r["local_image_path"]}


def load_assignments(labeling: Path) -> dict | None:
    path = labeling / "assignments.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


# --------------------------------------------------------------------------- session files

def read_session(labeling: Path, labeler: str) -> list[dict]:
    path = labeling / "sessions" / f"{labeler}.csv"
    return read_csv(path)[1] if path.is_file() else []


def latest_rows(rows: list[dict]) -> dict[Key, dict]:
    """The latest row per item and phase, ordered from the longest ago to the most recent."""
    latest: dict[Key, dict] = {}
    for row in rows:
        key = (row["photo_id"], int(row["candidate_pos"]), row["phase"])
        latest.pop(key, None)
        latest[key] = row
    return latest


def append_label(labeling: Path, labeler: str, item: Item, phase: str, label: str, seconds: float = 0) -> None:
    """Add one line to the labeler's own file. `label=""` clears an earlier label."""
    path = labeling / "sessions" / f"{labeler}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    line = io.StringIO()
    writer = csv.writer(line, lineterminator="\n")
    if not path.is_file():
        writer.writerow(SESSION_FIELDS)
    writer.writerow([*item, label, labeler, phase, now(), round(seconds, 1)])
    with open(path, "a", newline="", encoding="utf-8") as f:
        f.write(line.getvalue())
        f.flush()
        os.fsync(f.fileno())


def undo_last(labeling: Path, labeler: str) -> bool:
    """Clear the most recent label that is still set. The item goes back in the queue."""
    for (photo_id, pos, phase), row in reversed(latest_rows(read_session(labeling, labeler)).items()):
        if row["label"]:
            append_label(labeling, labeler, (photo_id, pos), phase, "")
            return True
    return False


# --------------------------------------------------------------------------- queue

def phase_items(a: dict, candidates: dict[Item, dict], labeler: str, phase: str) -> list[Item]:
    """The labeler's items in one phase: photos shuffled, then candidates shuffled within each photo.

    Sorting by a hash keeps the order stable across restarts, even if a missing image is downloaded later.
    """
    if phase == "main":
        mine = set(a["photos"][labeler])
        items = [item for item in candidates if item[0] in mine]
    elif phase == "warmup":
        items = [tuple(item) for item in a["warmup_items"]]
    else:
        in_pair = labeler in a["overlap_pair"]
        items = [tuple(i) for i in a["overlap_items"] if in_pair and i[0] not in a["photos"][labeler]]

    def rank(*parts) -> str:
        return hashlib.sha256(":".join(map(str, (a["seed"], labeler, phase, *parts))).encode()).hexdigest()

    return sorted(items, key=lambda item: (rank(item[0]), rank(*item)))


def next_item(a: dict, candidates: dict[Item, dict], labeler: str, rows: list[dict]) -> tuple[str, Item] | None:
    """(phase, item) to show now. None = everything is labeled.

    Undone items come back first (the last one undone on top), and unsure items last (oldest first).
    """
    latest = latest_rows(rows)
    queue = [(*item, phase) for phase in PHASES for item in phase_items(a, candidates, labeler, phase)]
    assigned = set(queue)
    undone = [k for k, row in reversed(latest.items()) if not row["label"] and k in assigned]
    unsure = [k for k, row in latest.items() if row["label"] == "unsure" and k in assigned]
    key = next(iter([*undone, *(k for k in queue if k not in latest), *unsure]), None)
    return None if key is None else (key[2], key[:2])


def median_seconds(rows: list[dict]) -> float | None:
    seconds = [float(r["seconds_on_item"]) for r in rows if r["label"]]
    return round(statistics.median(seconds), 1) if seconds else None


def progress(a: dict, candidates: dict[Item, dict], labeler: str, rows: list[dict]) -> list[dict]:
    """Counts per phase."""
    latest = latest_rows(rows)
    out = []
    for phase in PHASES:
        items = phase_items(a, candidates, labeler, phase)
        labels = [latest.get((*item, phase), {}).get("label") for item in items]
        out.append({
            "phase": phase, "assigned": len(items), "labeled": sum(bool(x) and x != "unsure" for x in labels),
            "unsure": labels.count("unsure"), "remaining": sum(not x for x in labels),
            "median_seconds": median_seconds([r for r in rows if r["phase"] == phase]),
        })
    return out


# --------------------------------------------------------------------------- assigning

def assign_photos(photos: list[str], candidates: dict[Item, dict], order: list[str], owned: dict[str, list[str]]) -> None:
    """Give each photo to the labeler with the fewest items so far (ties: first in `order`). Updates `owned`."""
    sizes: dict[str, int] = {}
    for photo_id, _ in candidates:
        sizes[photo_id] = sizes.get(photo_id, 0) + 1
    load = {name: sum(sizes.get(p, 0) for p in owned[name]) for name in order}
    for photo_id in sorted(photos, key=lambda p: -sizes[p]):  # stable: equal sizes keep their order
        name = min(order, key=load.__getitem__)
        owned[name].append(photo_id)
        load[name] += sizes[photo_id]


def choose_overlap(eligible: list[Item], n: int, rng: random.Random) -> list[Item]:
    """`n` random items, taking one per photo in turn so they cover as many photos as possible."""
    if len(eligible) < n:
        raise AssignmentError(f"only {len(eligible)} items can be in the overlap, {n} wanted: lower --overlap-n")
    by_photo: dict[str, list[Item]] = {}
    for item in rng.sample(eligible, len(eligible)):
        by_photo.setdefault(item[0], []).append(item)
    chosen: list[Item] = []
    while len(chosen) < n:
        chosen += [items.pop() for items in by_photo.values() if items][:n - len(chosen)]
    return chosen


def count_items(a: dict, candidates: dict[Item, dict]) -> dict:
    return {name: {phase: len(phase_items(a, candidates, name, phase)) for phase in PHASES} for name in a["labelers"]}


def make_assignments(candidates: dict[Item, dict], labelers: list[str], pair: list[str], overlap_n: int, warmup_n: int,
                     seed: int) -> dict:
    for name in labelers:
        if not re.fullmatch(r"[A-Za-z0-9]+", name) or name.lower() == "consensus":
            raise AssignmentError(f"bad labeler name {name!r}: use letters and digits ('consensus' is reserved)")
    if len({name.lower() for name in labelers}) != len(labelers):
        raise AssignmentError("labeler names must be different, ignoring case")
    if len(set(pair)) != 2 or not set(pair) <= set(labelers):
        raise AssignmentError("--overlap-pair needs two different names from --labelers")
    if len(candidates) < max(warmup_n, 1):
        raise AssignmentError(f"only {len(candidates)} candidates have an image")

    rng = random.Random(seed)
    photos = sorted({photo_id for photo_id, _ in candidates})
    rng.shuffle(photos)
    owned: dict[str, list[str]] = {name: [] for name in labelers}
    assign_photos(photos, candidates, rng.sample(labelers, len(labelers)), owned)
    warmup = rng.sample(sorted(candidates), warmup_n)
    pair_photos = {p for name in pair for p in owned[name]}
    eligible = sorted(item for item in candidates if item[0] in pair_photos and item not in warmup)
    a = {
        "seed": seed, "created_at": now(), "labelers": labelers, "overlap_pair": pair, "photos": owned,
        "warmup_items": sorted(warmup), "overlap_items": sorted(choose_overlap(eligible, overlap_n, rng)),
    }
    a["n_items_per_labeler"] = count_items(a, candidates)
    return a


def run(args: argparse.Namespace) -> None:
    labeling = Path(args.labeling_dir)
    candidates = load_candidates(labeling)
    path = labeling / "assignments.json"
    a = load_assignments(labeling)
    if args.add_photos:
        if a is None:
            raise AssignmentError("there are no assignments to add to: run without --add-photos first")
        known = {p for photos in a["photos"].values() for p in photos}
        new = sorted({photo_id for photo_id, _ in candidates} - known)
        assign_photos(new, candidates, a["labelers"], a["photos"])
        a["n_items_per_labeler"] = count_items(a, candidates)
        print(f"added {len(new)} photos")
    else:
        if not args.labelers or not args.overlap_pair:
            raise AssignmentError("--labelers and --overlap-pair are required")
        if any(read_csv(p)[1] for p in (labeling / "sessions").glob("*.csv")):
            raise AssignmentError("labeling has started, so the assignments can't be replaced (use --add-photos)")
        if a is not None and not args.force:
            raise AssignmentError(f"{path} exists: pass --force to replace it")
        a = make_assignments(candidates, args.labelers.split(","), args.overlap_pair.split(","), args.overlap_n,
                             args.warmup_n, args.seed)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(a, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    for name, counts in a["n_items_per_labeler"].items():
        print(f"{name}: {counts['main']} main, {counts['warmup']} warm-up, {counts['overlap']} overlap")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Split the candidates between the labelers.")
    parser.add_argument("--labeling-dir", default="labeling", help="(default: %(default)s)")
    parser.add_argument("--labelers", help="Names, e.g. B,A,C,D")
    parser.add_argument("--overlap-pair", help="The two people who double-label, e.g. B,D")
    parser.add_argument("--overlap-n", type=int, default=100, help="Double-labeled items (default: %(default)s)")
    parser.add_argument("--warmup-n", type=int, default=10, help="Practice items for everyone (default: %(default)s)")
    parser.add_argument("--seed", type=int, default=0, help="(default: %(default)s)")
    parser.add_argument("--force", action="store_true", help="Replace existing assignments (only before labeling starts)")
    parser.add_argument("--add-photos", action="store_true", help="Assign new photos; existing assignments don't change")
    try:
        run(parser.parse_args(argv))
    except AssignmentError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
