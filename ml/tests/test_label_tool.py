"""Stream B: headless tests for `labeling/label_tool.py` (TICKET-B14), on a synthetic workspace.

The drag component needs a browser, so its return value is set in session state instead.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

pytest.importorskip("streamlit", reason="streamlit is not installed")
pytest.importorskip("streamlit_image_coordinates", reason="streamlit-image-coordinates is not installed")
from PIL import Image  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from backend.app.services import detect  # noqa: E402
from labeling import assignments as asg  # noqa: E402
from labeling import label_tool, synthetic  # noqa: E402
from labeling.collect_candidates import parse_box  # noqa: E402
from labeling.prepare_queries import read_csv  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def template(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("label_tool")
    assert synthetic.main(["--out", str(out), "--objects", "7", "--photos-per-object", "1", "--candidates", "4"]) == 0
    assert asg.main(["--labeling-dir", str(out / "labeling"), "--labelers", "B,D", "--overlap-pair", "B,D",
                     "--overlap-n", "4", "--warmup-n", "2"]) == 0
    return out / "labeling"


@pytest.fixture
def labeling(template, tmp_path, monkeypatch) -> Path:
    shutil.copytree(template, tmp_path / "labeling")
    monkeypatch.setattr(sys, "argv", ["label_tool.py", "--labeling-dir", str(tmp_path / "labeling")])
    return tmp_path / "labeling"


def start(name: str | None = "B", mode: str = "Label") -> AppTest:
    at = AppTest.from_file(str(ROOT / "labeling" / "label_tool.py"), default_timeout=20).run()
    if mode != "Label":
        at.sidebar.radio[0].set_value(mode).run()
    elif name:
        at.button(key=f"who-{name}").click().run()
    assert not at.exception
    return at


def click(at: AppTest, text: str) -> AppTest:
    next(b for b in at.button if b.label.startswith(text)).click().run()
    assert not at.exception
    return at


def queue(labeling: Path, name: str = "B"):
    a, candidates = asg.load_assignments(labeling), asg.load_candidates(labeling)
    return asg.next_item(a, candidates, name, asg.read_session(labeling, name))


def visible_text(at: AppTest) -> str:
    """Everything on the page except the guidelines, which are the same for every item."""
    guidelines = (ROOT / "labeling" / "guidelines.md").read_text()
    parts = [getattr(e, "value", "") for kind in (at.markdown, at.caption, at.subheader, at.info, at.success) for e in kind]
    parts += [b.label for b in at.button] + [p.proto.text for p in at.get("progress")]
    return "\n".join(str(p) for p in parts if p not in guidelines)


def test_label_is_saved_and_a_restart_resumes(labeling):
    phase, item = queue(labeling)
    at = click(start(), "Identical")
    (row,) = asg.read_session(labeling, "B")
    assert (row["photo_id"], int(row["candidate_pos"]), row["label"], row["phase"]) == (*item, "identical", phase)
    assert row["labeler"] == "B" and float(row["seconds_on_item"]) >= 0
    second = queue(labeling)
    title = asg.load_candidates(labeling)[second[1]]["title"]
    assert title in [s.value for s in at.subheader]
    assert title in [s.value for s in start().subheader]
    assert asg.read_session(labeling, "D") == []


def test_undo_brings_the_item_back(labeling):
    first = queue(labeling)
    click(click(start(), "Similar"), "Undo")
    assert queue(labeling) == first
    assert [r["label"] for r in asg.read_session(labeling, "B")] == ["similar", ""]


def test_unsure_items_return_before_done(labeling):
    a, candidates = asg.load_assignments(labeling), asg.load_candidates(labeling)
    total = sum(len(asg.phase_items(a, candidates, "B", p)) for p in asg.PHASES)
    first = queue(labeling)
    at = click(start(), "Unsure")
    for _ in range(total - 1):
        click(at, "None")
    assert queue(labeling) == first
    assert not at.success and "Review: 1 unsure" in visible_text(at)
    click(at, "Identical")
    assert at.success[0].value.startswith("Done")
    assert f"{total} items labeled" in visible_text(at)


def test_the_page_is_blind(labeling):
    at = start()
    for _ in range(8):
        _, item = queue(labeling)
        info = asg.load_candidates(labeling)[item]
        text = visible_text(at)
        assert info["title"] in text and info["source"] in text
        assert item[0] not in text  # the photo id, and so every file name with the Lens position
        for hidden in (info["price"], info["rating"], f"/{item[1]}.jpg", "candidate_pos", "calibration", "overlap"):
            assert hidden not in text
        click(at, "None")


def test_shortcuts_are_set(labeling):
    shortcuts = {b.label: b.proto.shortcut for b in start().button}
    assert {k: shortcuts[k] for k in ("Identical", "Similar", "None", "Unsure", "Undo")} == {
        "Identical": "1", "Similar": "2", "None": "3", "Unsure": "0", "Undo": "backspace"}


def test_missing_images_are_explained(labeling):
    shutil.rmtree(labeling / "lens_cache" / "images")
    at = start()
    assert "unzip the shared images" in at.error[0].value
    assert not [b for b in at.button if b.label == "Identical"]


def unlock(labeling: Path) -> str:
    """Make the first photo look uncollected. Returns its id."""
    photo_id = read_csv(labeling / "queries" / "manifest.csv")[1][0]["photo_id"]
    (labeling / "lens_cache" / f"{photo_id}.json").unlink()
    lines = (labeling / "candidates.csv").read_text().splitlines(keepends=True)
    (labeling / "candidates.csv").write_text("".join(x for x in lines if not x.startswith(photo_id)))
    return photo_id


def test_saving_a_box(labeling, monkeypatch):
    photo_id = unlock(labeling)
    drag = {"x1": 400, "y1": 300, "x2": 100, "y2": 60, "width": 800, "height": 600}  # dragged up and to the left
    monkeypatch.setattr(label_tool.image_coordinates, "streamlit_image_coordinates", lambda *a, **k: drag)
    at = start(mode="Boxes")
    at.session_state[f"drag-{photo_id}"] = drag
    click(at.run(), "Save box")
    assert next(b for b in at.button if b.label == "Box saved").disabled
    row = read_csv(labeling / "queries" / "manifest.csv")[1][0]
    assert row["query_box"] == "0.1250;0.1000;0.3750;0.4000"
    assert parse_box(row["query_box"]).w == 0.375


def test_a_collected_photo_has_a_locked_box(labeling):
    at = start(mode="Boxes")
    assert "Lens already searched this crop" in at.info[0].value
    assert not [b for b in at.button if b.key == "save-box"]
    photo_id = read_csv(labeling / "queries" / "manifest.csv")[1][0]["photo_id"]
    before = (labeling / "queries" / "manifest.csv").read_bytes()
    label_tool.save_box(labeling, photo_id, "0.1;0.1;0.1;0.1")  # collected while the page was open
    assert (labeling / "queries" / "manifest.csv").read_bytes() == before


def test_box_is_normalized_by_the_displayed_size():
    boxes = {label_tool.drag_to_box({"x1": 0.1 * w, "y1": 0.2 * h, "x2": 0.6 * w, "y2": 0.9 * h, "width": w, "height": h})
             for w, h in ((400, 300), (800, 600), (1333, 1000))}
    assert boxes == {"0.1000;0.2000;0.5000;0.7000"}


@pytest.mark.parametrize("drag, expected", [
    ((-50, -20, 900, 700), "0.0000;0.0000;1.0000;1.0000"),   # released outside the image
    ((400, 300, 400, 300), "0.5000;0.5000;0.0200;0.0200"),   # a click: the minimum size
    ((800, 600, 800, 600), "0.9800;0.9800;0.0200;0.0200"),   # ... in the corner
])
def test_box_is_clamped(drag, expected):
    x1, y1, x2, y2 = drag
    assert label_tool.drag_to_box({"x1": x1, "y1": y1, "x2": x2, "y2": y2, "width": 800, "height": 600}) == expected


def test_crop_preview_is_what_lens_gets(labeling):
    row = read_csv(labeling / "queries" / "manifest.csv")[1][0]
    photo = labeling / "queries" / row["filename"]
    img, box = Image.open(photo).convert("RGB"), parse_box(row["query_box"])
    _, crop = label_tool.show_photo(photo, row["query_box"])
    assert crop == label_tool._jpeg(detect.crop_to_box(img, box), 500)


def test_progress_mode(labeling):
    click(start(), "None")
    table = start(mode="Progress").dataframe[0].value
    warmup = table[(table["labeler"] == "B") & (table["phase"] == "Warm-up")].iloc[0]
    assert (warmup["assigned"], warmup["labeled"], warmup["remaining"]) == (2, 1, 1)
