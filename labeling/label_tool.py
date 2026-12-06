"""label_tool.py

Owner: Stream B · Roadmap: Stage 6c (Stream B plan: 3, 6a, 6c)
Purpose: draw the query boxes, and label candidates blind: identical, similar, none or unsure.

Three modes (sidebar): Label, Boxes, Progress. Labels go to labeling/sessions/<name>.csv, one line per label, so closing
the tool loses nothing. The Lens position, price, rating and split are never shown. See labeling/guidelines.md.

Run from the repo root: streamlit run labeling/label_tool.py -- --labeling-dir labeling
"""
from __future__ import annotations

import argparse
import io
import sys
import time
from pathlib import Path

import streamlit as st
import streamlit_image_coordinates as image_coordinates
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.schemas import Box  # noqa: E402
from backend.app.services import detect  # noqa: E402
from labeling import assignments as asg  # noqa: E402
from labeling.collect_candidates import image_file, parse_box  # noqa: E402
from labeling.prepare_queries import read_csv, write_csv  # noqa: E402

MIN_BOX = 0.02
LABEL_BUTTONS = (("Identical", "identical", "1"), ("Similar", "similar", "2"), ("None", "none", "3"),
                 ("Unsure", "unsure", "0"))
PHASE_NAMES = {"warmup": "Warm-up", "main": "Main", "overlap": "More items"}  # neutral, so nobody tries harder on it
REMINDER = ("**Identical**: same model, any color, size or pack · **Similar**: same kind of product, different model · "
            "**None**: anything else")


# --------------------------------------------------------------------------- images and boxes

def _jpeg(img: Image.Image, max_side: int) -> bytes:
    img = img.copy()
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


@st.cache_data(max_entries=300, show_spinner=False)
def candidate_view(path: str, mtime: float) -> bytes:
    """Bytes, not a path: the file name contains the Lens position."""
    return _jpeg(Image.open(path).convert("RGB"), 600)


@st.cache_data(max_entries=100, show_spinner=False)
def photo_views(path: str, mtime: float, box_text: str, padding: float) -> tuple[bytes, bytes]:
    """(photo with its box drawn, padded crop that Lens searches)."""
    img, box = Image.open(path).convert("RGB"), parse_box(box_text)
    crop = _jpeg(detect.crop_to_box(img, box, padding), 500)
    if box is not None:
        w, h = img.size
        ImageDraw.Draw(img).rectangle(
            (box.x * w, box.y * h, (box.x + box.w) * w, (box.y + box.h) * h), outline="#ff2d55", width=max(3, w // 200))
    return _jpeg(img, 800), crop


def show_photo(photo: Path, box_text: str) -> tuple[bytes, bytes]:
    from backend.app.config import get_settings

    return photo_views(str(photo), photo.stat().st_mtime, box_text, get_settings().CROP_PADDING)


def drag_to_box(drag: dict) -> str:
    """A drag on the displayed image -> `x;y;w;h`, normalized by the size it was displayed at."""
    def span(a: float, b: float, size: float) -> tuple[float, float]:
        low, high = (min(max(v / size, 0.0), 1.0) for v in sorted((a, b)))
        high = min(max(high, low + MIN_BOX), 1.0)
        low = min(low, 1.0 - MIN_BOX)
        return round(low, 4), round(high - low, 4)

    x, w = span(drag["x1"], drag["x2"], drag["width"])
    y, h = span(drag["y1"], drag["y2"], drag["height"])
    return f"{x:.4f};{y:.4f};{w:.4f};{h:.4f}"


def is_locked(labeling: Path, photo_id: str) -> bool:
    """True once Lens has searched this photo's crop."""
    return ((labeling / "lens_cache" / f"{photo_id}.json").is_file()
            or any(r["photo_id"] == photo_id for r in read_csv(labeling / "candidates.csv")[1]))


def save_box(labeling: Path, photo_id: str, box_text: str) -> None:
    if is_locked(labeling, photo_id):  # collected since the page was loaded
        return
    path = labeling / "queries" / "manifest.csv"
    fields, manifest = read_csv(path)
    for row in manifest:
        if row["photo_id"] == photo_id:
            row["query_box"] = box_text
    write_csv(path, fields, manifest)


# --------------------------------------------------------------------------- Boxes mode

def boxes_mode(labeling: Path) -> None:
    manifest = read_csv(labeling / "queries" / "manifest.csv")[1]
    if not manifest:
        st.info("No photos yet: run prepare_queries.py first.")
        return
    state = st.session_state
    state.setdefault("photo_index", 0)
    without_box = [i for i, r in enumerate(manifest) if not r["query_box"]]

    def go(index: int) -> None:
        state.photo_index = index % len(manifest)

    index = min(state.photo_index, len(manifest) - 1)
    row = manifest[index]
    previous, following, jump = st.columns(3)
    previous.button("Previous photo", on_click=go, args=(index - 1,), shortcut="Left", width="stretch")
    following.button("Next photo", on_click=go, args=(index + 1,), shortcut="Right", width="stretch")
    jump.button(f"First photo without a box ({len(without_box)} left)", on_click=go,
                args=(without_box[0] if without_box else 0,), disabled=not without_box, width="stretch")
    st.subheader(f"{row['photo_id']} ({index + 1} of {len(manifest)})")
    st.write(row["description"])

    photo = labeling / "queries" / row["filename"]
    if not photo.is_file():
        st.error("This photo isn't on this machine: unzip the shared images at the repo root.")
        return
    width, height = Image.open(photo).size
    left, right = st.columns([2, 1] if width > height else [1, 1])  # portrait photos must fit on the screen
    if is_locked(labeling, row["photo_id"]):
        view, crop = show_photo(photo, row["query_box"])
        left.image(view)
        left.info("Lens already searched this crop; changing the box would make the labels and the evaluation mismatch.")
    else:
        key = f"drag-{row['photo_id']}"
        drag = state.get(key)
        box_text = drag_to_box(drag) if drag else row["query_box"] or "0.0000;0.0000;1.0000;1.0000"
        view, crop = show_photo(photo, box_text)
        with left:
            st.caption("Drag a rectangle around the object, then save.")
            image_coordinates.streamlit_image_coordinates(
                Image.open(io.BytesIO(view)), width="stretch", key=key, click_and_drag=True, cursor="crosshair",
                image_format="JPEG")
            # No shortcut: after a drag the keyboard belongs to the image component, so a key would do nothing.
            saved = box_text == row["query_box"]
            st.button("Box saved" if saved else "Save box", key="save-box", type="primary", disabled=saved,
                      on_click=save_box, args=(labeling, row["photo_id"], box_text))
    right.caption("What Lens will search (with padding)")
    right.image(crop)


# --------------------------------------------------------------------------- Label mode

def save_label(labeling: Path, name: str, phase: str, item: asg.Item, label: str) -> None:
    asg.append_label(labeling, name, item, phase, label, time.monotonic() - st.session_state.shown_at)


def label_mode(labeling: Path) -> None:
    a = asg.load_assignments(labeling)
    if a is None:
        st.info("No assignments yet: run assignments.py first.")
        return
    state = st.session_state
    if state.get("name") not in a["labelers"]:
        st.subheader("Who is labeling?")
        for name in a["labelers"]:
            st.button(name, key=f"who-{name}", on_click=lambda name=name: state.update(name=name))
        return
    name = state.name
    st.sidebar.write(f"Labeling as **{name}**")
    st.sidebar.button("Switch person", on_click=lambda: state.update(name=None))

    candidates = asg.load_candidates(labeling)
    rows = asg.read_session(labeling, name)
    current = asg.next_item(a, candidates, name, rows)
    counts = asg.progress(a, candidates, name, rows)
    if current is None:
        st.success("Done. Thank you!")
        st.write(f"{sum(c['labeled'] for c in counts)} items labeled, median {asg.median_seconds(rows)} s per item.")
        st.button("Undo", on_click=asg.undo_last, args=(labeling, name), shortcut="Backspace")
        return

    phase, item = current
    count = next(c for c in counts if c["phase"] == phase)
    done = count["assigned"] - count["remaining"]
    if any(c["remaining"] for c in counts):
        st.progress(done / count["assigned"], text=f"{PHASE_NAMES[phase]}: {done} of {count['assigned']}")
    else:
        st.progress(1.0, text=f"Review: {sum(c['unsure'] for c in counts)} unsure items left")
    st.markdown(REMINDER)

    row = next(r for r in read_csv(labeling / "queries" / "manifest.csv")[1] if r["photo_id"] == item[0])
    photo, candidate = labeling / "queries" / row["filename"], image_file(
        labeling, {"photo_id": item[0], "candidate_pos": item[1]})
    if not photo.is_file() or not candidate.is_file():
        st.error("The images aren't on this machine: unzip the shared images at the repo root.")
        return
    if state.get("shown_item") != (name, len(rows)):  # a new item, not just a rerun of the same one
        state.shown_item, state.shown_at = (name, len(rows)), time.monotonic()

    # The key changes with every saved line, so a key pressed twice quickly can't label the next item unseen.
    *columns, last = st.columns(5)
    for column, (text, label, shortcut) in zip(columns, LABEL_BUTTONS):
        column.button(text, key=f"{label}-{len(rows)}", shortcut=shortcut, width="stretch", on_click=save_label,
                      args=(labeling, name, phase, item, label))
    last.button("Undo", shortcut="Backspace", on_click=asg.undo_last, args=(labeling, name), disabled=not rows,
                width="stretch")

    left, right = st.columns(2)
    view, crop = show_photo(photo, row["query_box"])
    left.subheader(row["description"])
    left.image(view)
    left.image(crop, caption="The object, close up", width=260)
    info = candidates[item]
    right.subheader(info["title"] or "(no title)")
    right.image(candidate_view(str(candidate), candidate.stat().st_mtime))
    right.caption(info["source"])
    with st.expander("Full guidelines"):
        st.markdown((ROOT / "labeling" / "guidelines.md").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- Progress mode

def progress_mode(labeling: Path) -> None:
    a = asg.load_assignments(labeling)
    if a is None:
        st.info("No assignments yet: run assignments.py first.")
        return
    candidates = asg.load_candidates(labeling)
    table = []
    for name in a["labelers"]:
        for c in asg.progress(a, candidates, name, asg.read_session(labeling, name)):
            left = c["remaining"] * c["median_seconds"] / 60 if c["median_seconds"] is not None else None
            table.append({"labeler": name, **c, "phase": PHASE_NAMES[c["phase"]],
                          "minutes_left": None if left is None else round(left, 1)})
    st.dataframe(table, hide_index=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--labeling-dir", default="labeling")
    labeling = Path(parser.parse_known_args()[0].labeling_dir)
    st.set_page_config(page_title="Product match labeler", layout="wide")
    mode = st.sidebar.radio("Mode", ["Label", "Boxes", "Progress"])
    {"Label": label_mode, "Boxes": boxes_mode, "Progress": progress_mode}[mode](labeling)


if __name__ == "__main__":
    main()
