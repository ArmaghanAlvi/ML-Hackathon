"""Stream B: offline tests for `labeling/agreement.py` (TICKET-B14)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from labeling import agreement
from labeling import assignments as asg
from labeling.prepare_queries import read_csv, write_csv

pytest.importorskip("sklearn")

C6 = "photo_id,candidate_pos,candidate_link,candidate_image,label,labeler\n"


@pytest.fixture
def labeling(tmp_path) -> Path:
    """Four photos with 5 labelable candidates each (and one without an image). B and D own two photos each."""
    lab = tmp_path / "labeling"
    (lab / "queries").mkdir(parents=True)
    lines = ["photo_id,candidate_pos,title,link,source,local_image_path"]
    for p in range(4):
        lines += [f"p{p},{pos},Title {pos},https://x/{p}/{pos},s,{'' if pos == 5 else f'img/p{p}/{pos}.jpg'}"
                  for pos in range(6)]
    (lab / "candidates.csv").write_text("\n".join(lines) + "\n")
    (lab / "labels.csv").write_text(C6)
    (lab / "queries" / "manifest.csv").write_text(
        "photo_id,split\np0,calibration\np1,test\np2,test\np3,test\n")
    assert asg.main(["--labeling-dir", str(lab), "--labelers", "B,D", "--overlap-pair", "B,D", "--overlap-n", "8",
                     "--warmup-n", "2"]) == 0
    return lab


def label_all(labeling: Path, overrides: dict | None = None) -> list[asg.Item]:
    """Everyone labels everything `similar`, except overrides {(name, phase, item): label}. Returns the overlap items."""
    a, candidates = asg.load_assignments(labeling), asg.load_candidates(labeling)
    for name in a["labelers"]:
        for phase in asg.PHASES:
            for item in asg.phase_items(a, candidates, name, phase):
                label = "none" if phase == "warmup" else "similar"  # practice labels must never be used
                asg.append_label(labeling, name, item, phase, (overrides or {}).get((name, phase, item), label))
    return [tuple(i) for i in a["overlap_items"]]


def second_person(labeling: Path, item: asg.Item) -> str:
    """The pair member who labels the item in the overlap phase (the other one owns it)."""
    return next(n for n in "BD" if item[0] not in asg.load_assignments(labeling)["photos"][n])


def disagree(labeling: Path, n: int = 2) -> list[asg.Item]:
    """Label everything; the first `n` overlap items get `identical` from the second person."""
    items = [tuple(i) for i in asg.load_assignments(labeling)["overlap_items"]][:n]
    label_all(labeling, {(second_person(labeling, i), "overlap", i): "identical" for i in items})
    return items


def run(labeling: Path, command: str, *flags: str) -> int:
    extra = ["--metrics-out", str(labeling / "agreement.json")] if command == "kappa" else []
    return agreement.main([command, "--labeling-dir", str(labeling), *extra, *flags])


def fill_consensus(labeling: Path, value: str) -> None:
    fields, rows = read_csv(labeling / "disagreements.csv")
    write_csv(labeling / "disagreements.csv", fields, [{**r, "consensus": value} for r in rows])


def labels(labeling: Path) -> dict[asg.Item, tuple[str, str]]:
    return {(r["photo_id"], int(r["candidate_pos"])): (r["label"], r["labeler"])
            for r in read_csv(labeling / "labels.csv")[1]}


def test_kappa_scores_match_sklearn_and_reward_near_misses():
    from sklearn.metrics import cohen_kappa_score

    first = ["identical", "identical", "similar", "similar", "none", "none", "none", "similar"]
    second = ["identical", "similar", "similar", "none", "none", "none", "similar", "similar"]  # only near misses
    scores = agreement.kappa_scores(first, second)
    order = ["none", "similar", "identical"]
    assert scores["kappa"] == pytest.approx(cohen_kappa_score(first, second))
    assert scores["kappa_linear"] == pytest.approx(cohen_kappa_score(first, second, labels=order, weights="linear"))
    assert scores["kappa_linear"] > scores["kappa"]
    assert scores["raw_agreement"] == 5 / 8
    assert scores["confusion"] == [[2, 1, 0], [1, 2, 0], [0, 1, 1]]


def test_kappa_is_null_when_undefined():
    assert agreement.kappa_scores(["none"] * 3, ["none"] * 3)["kappa"] is None


def test_kappa_writes_the_disagreement_sheet(labeling):
    items = disagree(labeling)
    assert run(labeling, "kappa") == 0
    fields, rows = read_csv(labeling / "disagreements.csv")
    assert fields == ["photo_id", "candidate_pos", "title", "label_B", "label_D", "consensus"]
    assert [(r["photo_id"], int(r["candidate_pos"])) for r in rows] == items
    for row, item in zip(rows, items):
        assert row[f"label_{second_person(labeling, item)}"] == "identical"
        assert {row["label_B"], row["label_D"]} == {"identical", "similar"} and row["consensus"] == ""
    report = json.loads((labeling / "agreement.json").read_text())
    assert report["n_items"] == 8 and report["raw_agreement"] == 6 / 8


def test_kappa_needs_every_overlap_label(labeling, capsys):
    item = tuple(asg.load_assignments(labeling)["overlap_items"][0])
    label_all(labeling, {(second_person(labeling, item), "overlap", item): "unsure"})
    assert run(labeling, "kappa") == 2
    assert "1 of 8 overlap items" in capsys.readouterr().err
    assert run(labeling, "kappa", "--allow-partial") == 0
    report = json.loads((labeling / "agreement.json").read_text())
    assert (report["n_items"], report["n_skipped"]) == (7, 1)


def test_second_kappa_run_keeps_the_consensus(labeling):
    disagree(labeling)
    run(labeling, "kappa")
    fill_consensus(labeling, "similar")
    before = (labeling / "disagreements.csv").read_bytes()
    assert run(labeling, "kappa") == 0
    assert (labeling / "disagreements.csv").read_bytes() == before


def test_kappa_refuses_labels_changed_after_the_discussion(labeling, capsys):
    item = disagree(labeling, 1)[0]
    run(labeling, "kappa")
    before = (labeling / "agreement.json").read_bytes()
    fill_consensus(labeling, "similar")
    asg.append_label(labeling, second_person(labeling, item), item, "overlap", "similar")
    assert run(labeling, "kappa") == 2
    assert "changed after their consensus" in capsys.readouterr().err
    assert (labeling / "agreement.json").read_bytes() == before


def test_build_follows_the_resolution_rules(labeling):
    disputed = disagree(labeling)
    overlap = {tuple(i) for i in asg.load_assignments(labeling)["overlap_items"]}
    run(labeling, "kappa")
    fill_consensus(labeling, " Identical ")
    assert run(labeling, "build") == 0

    photos = asg.load_assignments(labeling)["photos"]
    got = labels(labeling)
    assert len(got) == 20  # 4 photos x 5 candidates with an image
    for item, (label, labeler) in got.items():
        owner = next(name for name, owned in photos.items() if item[0] in owned)
        expected = (("identical", "consensus") if item in disputed
                    else ("similar", "B+D") if item in overlap else ("similar", owner))
        assert (label, labeler) == expected
    text = (labeling / "labels.csv").read_text()
    assert text.startswith(C6) and list(got) == sorted(got)
    assert "https://x/0/0,img/p0/0.jpg" in text
    summary = json.loads((labeling / "labels_summary.json").read_text())
    assert summary["labels"] == {"similar": 18, "identical": 2}
    assert sum(summary["labels_per_split"]["calibration"].values()) == 5
    assert summary["n_consensus"] == 2 and summary["n_skipped_without_image"] == 4


@pytest.mark.parametrize("consensus", ["", "unsure", "maybe"])
def test_build_refuses_without_a_valid_consensus(labeling, capsys, consensus):
    disputed = disagree(labeling)
    run(labeling, "kappa")
    fill_consensus(labeling, consensus)
    assert run(labeling, "build") == 2
    assert "2 disputed without a valid consensus" in capsys.readouterr().err
    assert (labeling / "labels.csv").read_text() == C6
    assert run(labeling, "build", "--allow-partial") == 0
    assert len(labels(labeling)) == 18 and not set(disputed) & set(labels(labeling))


def test_build_refuses_lingering_unsure_items(labeling, capsys):
    a, candidates = asg.load_assignments(labeling), asg.load_candidates(labeling)
    overlap = {tuple(i) for i in a["overlap_items"]}
    item = next(i for i in asg.phase_items(a, candidates, "B", "main") if i not in overlap)
    label_all(labeling, {("B", "main", item): "unsure"})
    assert run(labeling, "build") == 2
    assert "1 unlabeled or unsure" in capsys.readouterr().err
    assert run(labeling, "build", "--allow-partial") == 0
    assert item not in labels(labeling) and len(labels(labeling)) == 19


def test_warmup_labels_are_never_used(labeling):
    a = asg.load_assignments(labeling)
    for name in "BD":
        for item in a["warmup_items"]:
            asg.append_label(labeling, name, tuple(item), "warmup", "none")
    assert run(labeling, "build", "--allow-partial") == 0
    assert labels(labeling) == {}
