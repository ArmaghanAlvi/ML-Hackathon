"""make_split.py

Owner: Stream B · Roadmap: Stage 6a (Stream B plan: 2d)
Purpose: assign every object (and so all of its photos) to calibration or test, once, and lock the result.

The rules were fixed in docs/decisions.md before any results: split by object_id, seed 42, stratified by category, demo
objects always in test. The split is written to manifest.csv and to split_lock.json. After that:

* `--extend` adds photos taken later: a new object goes to test, a new photo of a locked object follows its object.
* `--force` splits again from scratch, but never once Lens candidates exist, even if the lock file was deleted.

Run: python labeling/make_split.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from labeling.prepare_queries import read_csv, write_csv  # noqa: E402

SEED = 42
MIN_CALIBRATION, MAX_CALIBRATION = 5, 7     # objects
CALIBRATION_PHOTOS = (8, 18)                # outside this range: warn
RULE = ("By object_id. Demo objects are always in test. Calibration = clamp(round(0.2 * objects), 5, 7) non-demo "
        "objects, allocated to categories in proportion to their non-demo objects (largest remainder), picked with "
        "random.Random(42) over the sorted object ids. Everything else is test.")


class SplitError(Exception):
    """The split can't be made or changed."""


def objects_in(manifest: list[dict]) -> dict[str, tuple[str, bool]]:
    """object_id -> (category, is_demo_object)."""
    objects: dict[str, tuple[str, bool]] = {}
    for row in manifest:
        info = (row["category"], row["is_demo_object"] == "true")
        if objects.setdefault(row["object_id"], info) != info:
            raise SplitError(f"{row['object_id']}: its photos disagree on category or is_demo_object")
    return objects


def allocate(counts: dict[str, int], slots: int) -> dict[str, int]:
    """Share `slots` between categories in proportion to `counts` (largest-remainder method)."""
    total = sum(counts.values())
    exact = {c: slots * n / total for c, n in counts.items()}
    out = {c: int(x) for c, x in exact.items()}
    by_remainder = sorted(counts, key=lambda c: (out[c] - exact[c], c))
    for c in by_remainder[:slots - sum(out.values())]:
        out[c] += 1
    return out


def choose_calibration(objects: dict[str, tuple[str, bool]]) -> list[str]:
    by_category: dict[str, list[str]] = {}
    for oid, (category, is_demo) in sorted(objects.items()):
        if not is_demo:
            by_category.setdefault(category, []).append(oid)
    available = sum(map(len, by_category.values()))
    if available < MIN_CALIBRATION:
        raise SplitError(f"only {available} non-demo objects, need at least {MIN_CALIBRATION}")
    slots = min(max(round(0.2 * len(objects)), MIN_CALIBRATION), MAX_CALIBRATION, available)
    share = allocate({c: len(ids) for c, ids in by_category.items()}, slots)
    rng = random.Random(SEED)
    return sorted(oid for c in sorted(by_category) for oid in rng.sample(by_category[c], share[c]))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def make_split(args: argparse.Namespace) -> None:
    labeling = Path(args.labeling_dir)
    manifest_path, lock_path = labeling / "queries" / "manifest.csv", labeling / "queries" / "split_lock.json"
    fields, manifest = read_csv(manifest_path)
    objects = objects_in(manifest)

    if args.extend:
        if not lock_path.is_file():
            raise SplitError("there is no split to extend: run without --extend first")
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        split = lock["object_to_split"]
        for row in manifest:
            if row["split"] and row["split"] != split.get(row["object_id"]):
                raise SplitError(f"{row['photo_id']}: manifest.csv says {row['split']!r} but the lock says "
                                 f"{split.get(row['object_id'])!r}")
        added = sorted(set(objects) - set(split))
        split.update({oid: "test" for oid in added})
        if added:
            lock.setdefault("extensions", []).append({"date": _now(), "objects_added": added})
    else:
        if lock_path.is_file() and not args.force:
            raise SplitError("the split is locked: use --extend to add new photos")
        if any((labeling / "lens_cache").glob("*.json")) or read_csv(labeling / "candidates.csv")[1]:
            raise SplitError("Lens candidates were already collected, so the split can't be redone")
        calibration = choose_calibration(objects)
        split = {oid: "calibration" if oid in calibration else "test" for oid in sorted(objects)}
        lock = {"seed": SEED, "created_at": _now(), "rule": RULE, "object_to_split": split,
                "calibration_objects": calibration}
    lock["n_objects"] = len(split)
    lock["manifest_object_ids_sha256"] = hashlib.sha256("\n".join(sorted(split)).encode()).hexdigest()

    for row in manifest:
        row["split"] = split[row["object_id"]]
    tmp = lock_path.with_name(lock_path.name + ".tmp")
    tmp.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, lock_path)
    write_csv(manifest_path, fields, manifest)

    print("calibration objects: " + ", ".join(lock["calibration_objects"]))
    photos = Counter((row["split"], row["category"]) for row in manifest)
    for name in ("calibration", "test"):
        per_category = {c: n for (s, c), n in sorted(photos.items()) if s == name}
        print(f"{name}: {sum(per_category.values())} photos {per_category}")
    n_calibration = sum(n for (s, _), n in photos.items() if s == "calibration")
    low, high = CALIBRATION_PHOTOS
    if not low <= n_calibration <= high:
        print(f"WARNING: {n_calibration} calibration photos; the plan was about 10-15", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Split the photos by object into calibration and test, and lock it.")
    parser.add_argument("--labeling-dir", default="labeling", help="(default: %(default)s)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--extend", action="store_true", help="Add new photos without moving any locked object")
    mode.add_argument("--force", action="store_true", help="Split again from scratch (only before candidates exist)")
    try:
        make_split(parser.parse_args(argv))
    except SplitError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
