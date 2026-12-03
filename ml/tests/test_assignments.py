"""Stream B: offline tests for `labeling/assignments.py` (TICKET-B14)."""
from __future__ import annotations

import json
from collections import Counter
from itertools import groupby
from pathlib import Path

import pytest

from labeling import assignments as asg

ARGS = ("--labelers", "B,A,C,D", "--overlap-pair", "B,D", "--overlap-n", "30", "--warmup-n", "10")


def write_candidates(labeling: Path, n_photos: int, per_photo: int = 10) -> None:
    """The last candidate of every photo has no image."""
    lines = ["photo_id,candidate_pos,title,link,source,local_image_path"]
    for p in range(n_photos):
        for pos in range(per_photo):
            path = "" if pos == per_photo - 1 else f"labeling/lens_cache/images/p{p:02d}/{pos}.jpg"
            lines.append(f"p{p:02d},{pos},t,l,s,{path}")
    (labeling / "candidates.csv").write_text("\n".join(lines) + "\n")


@pytest.fixture
def labeling(tmp_path) -> Path:
    write_candidates(tmp_path, 20)
    return tmp_path


def run(labeling: Path, *flags: str) -> int:
    return asg.main(["--labeling-dir", str(labeling), *flags])


def load(labeling: Path) -> tuple[dict, dict]:
    return asg.load_assignments(labeling), asg.load_candidates(labeling)


def label_everything(labeling: Path, name: str, label: str = "none") -> list:
    """Label the queue to the end. Returns [(phase, item)] in the order shown."""
    a, candidates = load(labeling)
    shown = []
    while (current := asg.next_item(a, candidates, name, asg.read_session(labeling, name))) is not None:
        shown.append(current)
        asg.append_label(labeling, name, current[1], current[0], label, 2)
    return shown


def test_every_item_with_an_image_is_in_main_once(labeling):
    assert run(labeling, *ARGS) == 0
    a, candidates = load(labeling)
    main = Counter(item for name in a["labelers"] for item in asg.phase_items(a, candidates, name, "main"))
    assert set(main.values()) == {1}
    assert set(main) == {(f"p{p:02d}", pos) for p in range(20) for pos in range(9)}  # position 9 has no image
    assert [counts["main"] for counts in a["n_items_per_labeler"].values()] == [45] * 4


def test_same_seed_gives_the_same_assignments(labeling):
    run(labeling, *ARGS)
    first = load(labeling)[0]
    run(labeling, *ARGS, "--force")
    second = load(labeling)[0]
    assert {**first, "created_at": ""} == {**second, "created_at": ""}


def test_warmup_is_shared_and_stays_in_main(labeling):
    run(labeling, *ARGS)
    a, candidates = load(labeling)
    warmup = {tuple(i) for i in a["warmup_items"]}
    assert len(warmup) == 10
    for name in a["labelers"]:
        assert set(asg.phase_items(a, candidates, name, "warmup")) == warmup
    assert warmup <= {i for name in a["labelers"] for i in asg.phase_items(a, candidates, name, "main")}


def test_overlap_comes_from_the_pair_and_covers_many_photos(labeling):
    run(labeling, *ARGS)
    a, candidates = load(labeling)
    overlap = {tuple(i) for i in a["overlap_items"]}
    assert len(overlap) == 30 and not overlap & {tuple(i) for i in a["warmup_items"]}
    pair_photos = set(a["photos"]["B"]) | set(a["photos"]["D"])
    assert {photo for photo, _ in overlap} == pair_photos  # 10 photos, 3 items each
    b, d = (set(asg.phase_items(a, candidates, name, "overlap")) for name in "BD")
    assert b | d == overlap and not b & d
    assert {photo for photo, _ in b} == set(a["photos"]["D"])  # B labels D's items, and the other way round
    assert asg.phase_items(a, candidates, "A", "overlap") == []


def test_queue_order(labeling):
    run(labeling, *ARGS)
    shown = label_everything(labeling, "B")
    assert [phase for phase, _ in groupby(shown, key=lambda x: x[0])] == ["warmup", "main", "overlap"]
    for phase in asg.PHASES:
        items = [item for p, item in shown if p == phase]
        photos = [photo for photo, _ in groupby(items, key=lambda i: i[0])]
        assert len(photos) == len(set(photos))  # one photo at a time
        assert photos != sorted(photos)
    main = [item for p, item in shown if p == "main"]
    assert any([pos for photo, pos in main if photo == p] != list(range(9)) for p, _ in main)  # not in Lens order
    a, candidates = load(labeling)
    assert asg.phase_items(a, candidates, "B", "warmup") != asg.phase_items(a, candidates, "D", "warmup")


def test_order_survives_a_restart_and_a_late_image(labeling):
    run(labeling, *ARGS)
    a, candidates = load(labeling)
    before = asg.phase_items(a, candidates, "B", "main")
    late = (a["photos"]["B"][0], 9)
    after = asg.phase_items(a, {**candidates, late: {}}, "B", "main")
    assert [i for i in after if i != late] == before


def test_unsure_items_come_back_oldest_first_and_undo_steps_back(labeling):
    write_candidates(labeling, 2, per_photo=4)
    run(labeling, "--labelers", "B,D", "--overlap-pair", "B,D", "--overlap-n", "0", "--warmup-n", "0")
    a, candidates = load(labeling)

    def current():
        return asg.next_item(a, candidates, "B", asg.read_session(labeling, "B"))

    first, second, third = asg.phase_items(a, candidates, "B", "main")
    for item, label in ((first, "unsure"), (second, "unsure"), (third, "none")):
        assert current() == ("main", item)
        asg.append_label(labeling, "B", item, "main", label)
    assert current() == ("main", first)
    asg.append_label(labeling, "B", first, "main", "unsure")  # still unsure: to the back of the queue
    assert current() == ("main", second)
    asg.append_label(labeling, "B", second, "main", "similar")
    asg.append_label(labeling, "B", first, "main", "identical")
    assert current() is None

    for item in (first, second, third):
        assert asg.undo_last(labeling, "B")
        assert current() == ("main", item)  # the undone item is on screen right away, also during the review
    assert not asg.undo_last(labeling, "B")  # nothing left


def test_too_few_overlap_items(labeling, capsys):
    assert run(labeling, "--labelers", "B,A,C,D", "--overlap-pair", "B,D", "--overlap-n", "500") == 2
    assert "lower --overlap-n" in capsys.readouterr().err


@pytest.mark.parametrize("labelers, pair", [("B,B+D", "B,B+D"), ("B,consensus", "B,consensus"), ("B,D", "B,X"),
                                            ("B,b", "B,b"), ("../x,B", "../x,B")])
def test_bad_names_are_refused(labeling, labelers, pair):
    assert run(labeling, "--labelers", labelers, "--overlap-pair", pair, "--overlap-n", "5") == 2
    assert not (labeling / "assignments.json").exists()


def test_never_replaced_once_labeling_started(labeling, capsys):
    run(labeling, *ARGS)
    assert run(labeling, *ARGS) == 2
    assert "pass --force" in capsys.readouterr().err
    assert run(labeling, *ARGS, "--force") == 0
    asg.append_label(labeling, "B", ("p00", 0), "main", "none")
    assert run(labeling, *ARGS, "--force") == 2
    assert "labeling has started" in capsys.readouterr().err


def test_add_photos_leaves_the_rest_alone(labeling):
    run(labeling, *ARGS)
    before = load(labeling)[0]
    asg.append_label(labeling, "B", ("p00", 0), "main", "none")
    write_candidates(labeling, 22)
    assert run(labeling, "--add-photos") == 0
    after = load(labeling)[0]
    for name in before["labelers"]:
        assert after["photos"][name][:5] == before["photos"][name]
    assert {p for photos in after["photos"].values() for p in photos} == {f"p{i:02d}" for i in range(22)}
    assert max(map(len, after["photos"].values())) == 6
    assert json.dumps(after["overlap_items"]) == json.dumps(before["overlap_items"])
