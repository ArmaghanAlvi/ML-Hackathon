"""live_examples.py

Owner: Stream B · Roadmap: Stage 7c (error analysis) / 8b (key numbers)
Purpose: turns the outputs of `eval_live.py` into material for error analysis and slides. Scores nothing.

sheet
    Picture grids: one row per photo with its query crop, then the top 3 candidates of `--method` (and of `--compare`,
    after a gap). Borders show the human label: green = identical, amber = similar, grey = none. Under each candidate:
    the label and its Lens position (`#n` = `candidate_pos`, 0 = Lens's first result). At most 8 rows per image; more
    rows go to `_p2`, `_p3`, ...

    * `--failures`: photos where the method's Hit@1 is 0, plus photos with nothing relevant (undefined NDCG@3).
    * `--all`: every photo of the split. `--photos ID ...`: these photos, in this order (the talk examples).
    * Default output: `{run-dir}/figures/local/` for `--failures` and `--all` (gitignored: crops of the team's real
      photos, and the repo is public); `{run-dir}/figures/live_examples.png` for `--photos` (check it before committing).

errors
    Writes the error-analysis sheet for the test split, one row per failed photo. `failure_kind` is filled in:

    * `ceiling_none`: no identical or similar candidate in the pool.
    * `ceiling_no_identical`: only similar candidates, so Hit@1 was impossible.
    * `ranking`: an identical candidate was in the pool, but the top result wasn't identical.

    `category_human` and `note` are for people. Running it again keeps them; a row that drops out but has human text
    stays, with `stale` = true.

pack
    Writes `key_numbers.md`: one plain sentence per number, with its 95% interval and the file it comes from. A
    difference is "better" or "worse" only if its whole interval is above or below 0; otherwise there is "no clear
    difference". `--zip` adds the slide figures, and must point outside the repo.

The query crop is the one eval_live.py scores: `images.load_image` + `detect.crop_to_box` with the app's CROP_PADDING.
Pillow and matplotlib only (matplotlib for its font files, imported inside functions). No torch.

Run:
    python ml/src/live_examples.py errors
    python ml/src/live_examples.py sheet --failures --compare lens
    python ml/src/live_examples.py sheet --photos ID1 ID2
    python ml/src/live_examples.py pack --zip ~/Desktop/snapshop_evidence.zip
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.services import detect, images  # noqa: E402
from labeling.collect_candidates import image_file, parse_box  # noqa: E402
from labeling.prepare_queries import read_csv, write_csv  # noqa: E402
from ml.src.eval_live import LABELS, NAMES, Photo, load_photos, short  # noqa: E402
from ml.src.train_reviews import PR_CURVES  # noqa: E402

REAL_LABELING = ROOT / "labeling"
ARTIFACTS = ROOT / "ml" / "artifacts"

ROWS_PER_PAGE = 8
HUMAN_CATEGORIES = ("lighting", "clutter", "angle", "occlusion", "color_variant", "near_identical_model", "bad_crop",
                    "lens_never_found", "label_ambiguous", "other")
ERROR_FIELDS = ["photo_id", "object_id", "category", "condition", "is_demo_object", "failure_kind", "method_top1_label",
                "compare_top1_label", "method_ndcg3", "compare_ndcg3", "category_human", "note", "stale"]
HUMAN_FIELDS = ("category_human", "note")
ZERO_SHOT = "ours (zero-shot SigLIP 2; the trained head wasn't evaluated on real photos)"
SLIDE_FIGURES = ("reviews_pr_curves.png", "live_comparison.png", "confusion_matrix.png", "live_examples.png")

# Sheet colors. Each border also has its label written under it, so color is never the only cue.
BORDER = {"identical": "#1f9d55", "similar": "#e8a317", "none": "#a0a0a0"}
INK, MUTED, PLACEHOLDER, PAGE = "#191919", "#5c5c5c", "#efefef", "#ffffff"


class ExamplesError(Exception):
    """The command can't run."""


# --------------------------------------------------------------------------- shared inputs

def results_stem(split: str) -> str:
    return "live" if split == "test" else "live_calibration"


def read_results(run_dir: Path, split: str) -> tuple[dict, dict[tuple[str, str], dict]]:
    """(live.json, {(photo_id, method): per-photo row}). Stops if eval_live.py hasn't run for this split."""
    metrics = run_dir / "metrics"
    per_photo, report = metrics / f"{results_stem(split)}_per_photo.csv", metrics / f"{results_stem(split)}.json"
    if not per_photo.is_file() or not report.is_file():
        raise ExamplesError(f"no {split} results in {short(metrics)}: run eval_live.py first")
    rows = {(r["photo_id"], r["method"]): r for r in read_csv(per_photo)[1]}
    return json.loads(report.read_text(encoding="utf-8")), rows


def check_methods(report: dict, *methods: str | None) -> None:
    ran = report["config"]["methods"]
    unknown = [m for m in methods if m and m not in ran]
    if unknown:
        raise ExamplesError(f"no results for {', '.join(unknown)}: this run has {', '.join(ran)}")


def ours(report: dict) -> str:
    """How to name the `matcher` method of this run."""
    matcher = report["config"]["matcher"]
    same_as_zero_shot = any("gives the same scores as `siglip_zeroshot`" in w for w in report.get("warnings", []))
    if matcher["backend"] == "siglip" and (not matcher.get("weights_dir") or same_as_zero_shot):
        return ZERO_SHOT
    if matcher["backend"] == "siglip":
        return "ours (trained matcher)"
    return f"ours ({matcher['backend']} backend)"


def method_name(report: dict, method: str) -> str:
    return ours(report) if method == "matcher" else NAMES.get(method, method)


def upper(text: str) -> str:
    """First letter capitalized, for a name that starts a line."""
    return text[:1].upper() + text[1:]


def is_failure(row: dict) -> bool:
    """Hit@1 is 0, or undefined because nothing in the pool is relevant."""
    return row["ndcg3"] == "" or float(row["hit1"]) == 0


def failure_kind(photo: Photo, row: dict) -> str:
    if row["ndcg3"] == "":
        return "ceiling_none"
    return "ranking" if (photo.gains == 2).any() else "ceiling_no_identical"


def by_category(photos: list[Photo]) -> list[Photo]:
    return sorted(photos, key=lambda p: (p.row["category"], p.row["photo_id"]))


# --------------------------------------------------------------------------- sheet

def fonts() -> dict[str, ImageFont.FreeTypeFont]:
    from matplotlib import font_manager

    regular = font_manager.findfont(font_manager.FontProperties(family="DejaVu Sans"))
    bold = font_manager.findfont(font_manager.FontProperties(family="DejaVu Sans", weight="bold"))
    return {"title": ImageFont.truetype(bold, 30), "head": ImageFont.truetype(bold, 24),
            "text": ImageFont.truetype(regular, 21), "small": ImageFont.truetype(regular, 19)}


def fit(image: Image.Image | None, width: int, height: int, font) -> Image.Image:
    """The image scaled to fit the box on a light background, or a "no image" placeholder."""
    tile = Image.new("RGB", (width, height), PLACEHOLDER)
    if image is None:
        draw = ImageDraw.Draw(tile)
        draw.text((width / 2, height / 2), "no image", fill=MUTED, font=font, anchor="mm")
        return tile
    image = image.convert("RGB")
    image.thumbnail((width, height))
    tile.paste(image, ((width - image.width) // 2, (height - image.height) // 2))
    return tile


def wrap(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> list[str]:
    """Splits text into lines that fit the width."""
    lines = [""]
    for word in text.split():
        candidate = f"{lines[-1]} {word}".strip()
        if lines[-1] and draw.textlength(candidate, font=font) > width:
            lines.append(word)
        else:
            lines[-1] = candidate
    return lines


def open_image(path: Path, crop_box: str | None = None) -> Image.Image | None:
    """Same loading (and crop, for the query) as eval_live.py. None if the file is missing or unreadable."""
    try:
        image = images.load_image(path.read_bytes())
    except Exception:  # noqa: BLE001 - a broken file becomes a placeholder tile, not a crash
        return None
    return detect.crop_to_box(image, parse_box(crop_box)) if crop_box is not None else image


def pick_photos(args: argparse.Namespace, photos: list[Photo], rows: dict) -> list[Photo]:
    if args.photos:
        known = {p.row["photo_id"]: p for p in photos}
        unknown = [i for i in args.photos if i not in known]
        if unknown:
            raise ExamplesError(f"not {args.split} photos: {', '.join(unknown)}")
        return [known[i] for i in dict.fromkeys(args.photos)]
    if args.all:
        return by_category(photos)
    return by_category([p for p in photos if is_failure(rows[p.row["photo_id"], args.method])])


def default_sheet_path(args: argparse.Namespace) -> Path:
    figures = Path(args.run_dir) / "figures"
    if args.photos:
        return figures / "live_examples.png"
    prefix = "live" if args.split == "test" else "live_calibration"
    return figures / "local" / f"{prefix}_{'failures' if args.failures else 'all'}_{args.method}.png"


def page_paths(path: Path, n_pages: int) -> list[Path]:
    return [path if i == 0 else path.with_name(f"{path.stem}_p{i + 1}{path.suffix}") for i in range(n_pages)]


def draw_pages(args, report: dict, chosen: list[Photo], rows: dict) -> tuple[list[Image.Image], int]:
    """The sheet images, and how many tiles had no image."""
    labeling, font = Path(args.labeling_dir), fonts()
    groups = [args.method] + ([args.compare] if args.compare else [])
    margin, query_w, gap, group_gap, tile_gap = 32, 320, 48, 80, 16
    width = 2400 if args.compare else 1600
    tile = (width - 2 * margin - query_w - gap - group_gap * (len(groups) - 1) - 2 * tile_gap * len(groups)) // (3 * len(groups))
    group_w = 3 * tile + 2 * tile_gap
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    heads = [wrap(measure, f"{upper(method_name(report, g))}: top 3", font["head"], group_w) for g in groups]
    head_h, row_h, text_h = 120 + 30 * max(map(len, heads)), tile + 96, 28
    pages, missing = [], 0
    n_pages = -(-len(chosen) // ROWS_PER_PAGE)
    for page in range(n_pages):
        batch = chosen[page * ROWS_PER_PAGE:(page + 1) * ROWS_PER_PAGE]
        sheet = Image.new("RGB", (width, head_h + row_h * len(batch) + margin), PAGE)
        draw = ImageDraw.Draw(sheet)
        what = "failures" if args.failures else "examples" if args.photos else "all photos"
        title = (f"{'SYNTHETIC DATA. ' if report['synthetic'] else ''}{args.split.capitalize()} {what}: "
                 f"{len(chosen)} photo{'s' * (len(chosen) != 1)}")
        if n_pages > 1:
            title += f", page {page + 1} of {n_pages}"
        draw.text((margin, 24), title, fill=INK, font=font["title"])
        draw.text((margin, 66), "Border = people's label: green identical, amber similar, grey none. "
                  "#n = Lens position (0 = first).", fill=MUTED, font=font["small"])
        starts = []
        x = margin + query_w + gap
        for g in groups:
            starts.append(x)
            x += group_w + group_gap
        draw.text((margin, 108), "Query crop", fill=INK, font=font["head"])
        for x0, head in zip(starts, heads):
            for k, line in enumerate(head):
                draw.text((x0, 108 + 30 * k), line, fill=INK, font=font["head"])
        if args.compare:
            divider = starts[1] - group_gap // 2
            draw.line([(divider, head_h - 8), (divider, sheet.height - margin)], fill="#d0d0d0", width=3)

        for i, photo in enumerate(batch):
            y = head_h + i * row_h
            pid = photo.row["photo_id"]
            query = open_image(labeling / "queries" / photo.row["filename"], photo.row["query_box"])
            missing += query is None
            sheet.paste(fit(query, query_w, tile, font["text"]), (margin, y))
            details = (pid, photo.condition.replace("_", " "), photo.row["category"].replace("_", " "))
            for k, text in enumerate(details):
                draw.text((margin, y + tile + 6 + k * text_h), text, fill=INK if k == 0 else MUTED,
                          font=font["text"] if k == 0 else font["small"])
            pool = {c["candidate_pos"]: c for c in photo.candidates}
            for x0, g in zip(starts, groups):
                positions = [p for p in rows[pid, g]["top3_positions"].split(";") if p]
                for rank, pos in enumerate(positions):
                    x = x0 + rank * (tile + tile_gap)
                    candidate = pool[pos]
                    label = LABELS[candidate["gain"]]
                    image = open_image(image_file(labeling, candidate))
                    missing += image is None
                    sheet.paste(fit(image, tile - 20, tile - 20, font["text"]), (x + 10, y + 10))
                    draw.rectangle([x + 4, y + 4, x + tile - 5, y + tile - 5], outline=BORDER[label], width=10)
                    draw.text((x, y + tile + 6), f"{rank + 1}. {label}  #{pos}", fill=INK, font=font["text"])
                if not positions:
                    draw.text((x0, y + tile // 2), "no candidates", fill=MUTED, font=font["text"])
        pages.append(sheet)
    return pages, missing


def sheet(args: argparse.Namespace) -> None:
    report, rows = read_results(Path(args.run_dir), args.split)
    check_methods(report, args.method, args.compare)
    photos = load_photos(Path(args.labeling_dir), args.split)
    chosen = pick_photos(args, photos, rows)
    if not chosen:
        print(f"no {args.split} failures for {args.method}: nothing to draw")
        return
    pages, missing = draw_pages(args, report, chosen, rows)
    out = Path(args.out) if args.out else default_sheet_path(args)
    out.parent.mkdir(parents=True, exist_ok=True)
    paths = page_paths(out, len(pages))
    for page, path in zip(pages, paths):
        page.save(path, optimize=True)
    stale = re.compile(rf"{re.escape(out.stem)}_p(\d+){re.escape(out.suffix)}$")
    for old in out.parent.iterdir():  # pages left over from a longer earlier sheet
        match = stale.match(old.name)
        if match and int(match.group(1)) > len(pages):
            old.unlink()
    if missing:
        print(f"WARNING: {missing} image{'s' * (missing != 1)} missing, drawn as \"no image\"")
    for path in paths:
        print(f"wrote {short(path)}")


# --------------------------------------------------------------------------- errors

def merge_human_columns(new: list[dict], old: list[dict]) -> tuple[list[dict], list[str]]:
    """Keeps what people wrote. Returns (rows, photo_ids kept only because of their human text)."""
    earlier = {r["photo_id"]: r for r in old}
    current = {r["photo_id"] for r in new}
    for row in new:
        for field in HUMAN_FIELDS:
            row[field] = earlier.get(row["photo_id"], {}).get(field, "")
        row["stale"] = ""
    kept = [{**{f: r.get(f, "") for f in ERROR_FIELDS}, "stale": "true"} for r in old
            if r["photo_id"] not in current and any(r.get(f, "").strip() for f in HUMAN_FIELDS)]
    return new + kept, [r["photo_id"] for r in kept]


def errors(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir)
    report, rows = read_results(run_dir, "test")
    check_methods(report, args.method, args.compare)
    new = []
    for photo in by_category(load_photos(Path(args.labeling_dir), "test")):
        pid = photo.row["photo_id"]
        row = rows[pid, args.method]
        if not is_failure(row):
            continue
        other = rows[pid, args.compare] if args.compare else None
        new.append({
            "photo_id": pid, "object_id": photo.row["object_id"], "category": photo.row["category"],
            "condition": photo.condition, "is_demo_object": photo.row["is_demo_object"],
            "failure_kind": failure_kind(photo, row), "method_top1_label": row["top3_labels"].split(";")[0],
            "compare_top1_label": other["top3_labels"].split(";")[0] if other else "",
            "method_ndcg3": row["ndcg3"], "compare_ndcg3": other["ndcg3"] if other else "",
        })
    out = Path(args.out) if args.out else run_dir / "metrics" / "error_analysis.csv"
    old = read_csv(out)[1] if out.is_file() else []
    merged, kept = merge_human_columns(new, old)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_csv(out, ERROR_FIELDS, merged)

    counts = {kind: sum(r["failure_kind"] == kind for r in new) for kind in ("ceiling_none", "ceiling_no_identical", "ranking")}
    print(f"wrote {short(out)}: {len(new)} failed test photos for {args.method} "
          f"({', '.join(f'{n} {kind}' for kind, n in counts.items())})")
    if kept:
        print(f"WARNING: kept {len(kept)} row(s) that no longer fail, because they have human text (stale=true): "
              f"{', '.join(kept)}")
    unknown = sorted({r["category_human"] for r in merged if r["category_human"] and r["category_human"] not in HUMAN_CATEGORIES})
    if unknown:
        print(f"WARNING: unknown category_human values: {', '.join(unknown)}")
    print(f"category_human values: {', '.join(HUMAN_CATEGORIES)}")


# --------------------------------------------------------------------------- pack

def f3(value: float) -> str:
    return f"{value:.3f}"


def signed(value: float) -> str:
    return f"{value:+.3f}".replace("-", "−")


def ci(pair: list[float], fmt=f3) -> str:
    return "[" + ", ".join(fmt(v) for v in pair) + "]"


def pct(value: float) -> str:
    return f"{value:.0%}"


def verdict(a: str, b: str, interval: list[float]) -> str:
    """Words for the difference a − b, from its 95% interval only."""
    low, high = interval
    if low > 0:
        return f"{a} is better than {b}"
    if high < 0:
        return f"{a} is worse than {b}"
    return f"no clear difference between {a} and {b}"


def difference_line(metric: str, a: str, b: str, difference: float, interval: list[float], source: str) -> str:
    return f"- {metric}: {verdict(a, b, interval)}, difference {signed(difference)} {ci(interval, signed)} (`{source}`)."


def not_yet(what: str, path: Path) -> str:
    return f"- {what}: not available yet (`{short(path)}`)."


def load_json(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def day(stamp: str) -> str:
    return stamp[:10]


def review_section(run_dir: Path) -> list[str]:
    path, selection_path = run_dir / "metrics" / "reviews.json", run_dir / "metrics" / "reviews_selection.json"
    lines = ["## 1. Review model", ""]
    d = load_json(path)
    if d is None:
        return lines + [not_yet("Review model test results", path), ""]
    src, shipped = short(path), d["shipped_model"]

    def name(model: str) -> str:
        label = PR_CURVES[model][0] if model in PR_CURVES else model
        return label + " (shipped)" * (model == shipped)

    lines += [
        f"- The review test set was scored once ({d['test_runs']} test run), on {day(d['created_at'])} (`{src}`).",
        f"- Test set: {d['n_test']:,} reviews from {d['n_products']:,} products; {d['test_prevalence']:.1%} are helpful, "
        f"so random order would score PR-AUC {f3(d['test_prevalence'])} (`{src}`).",
    ]
    for model, m in sorted(d["test"].items(), key=lambda kv: -kv[1]["pr_auc"]):
        lines.append(f"- {name(model)}: test PR-AUC {f3(m['pr_auc'])} {ci(m['pr_auc_ci'])} (`{src}`).")
    for model, m in d["test"].items():
        if "pr_auc_minus_length_lr" in m:
            lines.append(difference_line("Test PR-AUC", name(model), name("length_lr"), m["pr_auc_minus_length_lr"],
                                         m["pr_auc_minus_length_lr_ci"], src))
    selection = load_json(selection_path)
    if selection is None:
        lines.append(not_yet("How the model was chosen on validation", selection_path))
    else:
        models = selection["models"]
        for pair, interval in selection["between_text_models"].items():
            a, b = pair.split(" - ")
            if shipped in (a, b) and a in models and b in models:
                lines.append(difference_line("Validation PR-AUC", name(a), name(b), models[a]["pr_auc"] - models[b]["pr_auc"],
                                             interval, short(selection_path)))
        lines.append(f"- {name(shipped)} was chosen on validation by a rule written down beforehand; test was opened only "
                     f"after that (`{short(selection_path)}`).")
    return lines + [""]


def photo_section(run_dir: Path, labeling: Path) -> list[str]:
    lines = ["## 2. Real-photo set and labels", ""]
    manifest = labeling / "queries" / "manifest.csv"
    photos = read_csv(manifest)[1] if manifest.is_file() else []
    if photos:
        objects = {r["object_id"] for r in photos}
        demo = {r["object_id"] for r in photos if r["is_demo_object"] == "true"}
        per_split = {s: sum(r["split"] == s for r in photos) for s in ("calibration", "test")}
        lines.append(f"- {len(photos)} photos of {len(objects)} objects ({len(demo)} demo objects): "
                     f"{per_split['calibration']} calibration and {per_split['test']} test photos (`{short(manifest)}`).")
    else:
        lines.append(not_yet("Photos", manifest))
    summary_path = labeling / "labels_summary.json"
    summary = load_json(summary_path)
    if summary:
        counts = summary["labels"]
        lines.append(f"- {summary['n_labels']} labels: {counts.get('identical', 0)} identical, {counts.get('similar', 0)} "
                     f"similar, {counts.get('none', 0)} none; {summary['n_consensus']} settled by discussion "
                     f"(`{short(summary_path)}`).")
    else:
        lines.append(not_yet("Labels", summary_path))
    agreement_path = run_dir / "metrics" / "agreement.json"
    agreement = load_json(agreement_path)
    if agreement:
        k = ["undefined" if agreement[key] is None else f3(agreement[key]) for key in ("kappa", "kappa_linear")]
        lines.append(f"- Labeler agreement on {agreement['n_items']} overlap items: Cohen's kappa {k[0]} unweighted and "
                     f"{k[1]} linear-weighted; the same label {pct(agreement['raw_agreement'])} of the time "
                     f"(`{short(agreement_path)}`).")
    else:
        lines.append(not_yet("Labeler agreement (kappa)", agreement_path))
    return lines + [""]


def live_section(run_dir: Path, report: dict | None, path: Path) -> list[str]:
    lines = ["## 3. Live ranking (real photos)", ""]
    if report is None:
        return lines + [not_yet("Live ranking", path), ""]
    src, c = short(path), report["counts"]
    if report["synthetic"]:
        lines.append(f"- SYNTHETIC DATA, run on {day(report['created_at'])}: these numbers only check the code (`{src}`).")
    else:
        lines.append(f"- Live test run {report['run_number']}, on {day(report['created_at'])}, code "
                     f"{report['git_head'][:7]} (`{src}`).")
    lines.append(f"- {c['photos']} test photos of {c['objects']} objects, {c['candidates']} labeled candidates; "
                 f"{report['n_photos_nothing_relevant']} photos have no identical or similar candidate, so "
                 f"{report['n_ranked_photos']} are ranked (`{src}`).")
    ceiling = report["retrieval_ceiling"]
    lines.append(f"- Retrieval ceiling: {pct(ceiling['identical']['share'])} of test photos have an identical candidate "
                 f"{ci(ceiling['identical']['ci'], pct)}, and {pct(ceiling['identical_or_similar']['share'])} have an "
                 f"identical or similar one {ci(ceiling['identical_or_similar']['ci'], pct)} (`{src}`).")
    lines.append(f"- No method can reach a Hit@1 above {f3(report['best_possible_hit1'])}: that's the share of ranked "
                 f"photos with an identical candidate (`{src}`).")
    for method, m in report["methods"].items():
        lines.append(f"- {upper(method_name(report, method))}: NDCG@3 {f3(m['ndcg3']['mean'])} {ci(m['ndcg3']['ci'])}, "
                     f"Hit@1 {f3(m['hit1']['mean'])} {ci(m['hit1']['ci'])} (`{src}`).")
    for row in sorted(report["comparisons"], key=lambda r: not r["primary"]):
        a, b = method_name(report, row["method"]), method_name(report, row["baseline"])
        kind = "" if row["primary"] else " (secondary)"
        for metric, label in (("ndcg3", "NDCG@3"), ("hit1", "Hit@1")):
            d = row[metric]
            lines.append(difference_line(label + kind, a, b, d["difference"], d["ci"], src))
    return lines + [""]


def labeling_section(run_dir: Path, report: dict | None, path: Path) -> list[str]:
    lines = ["## 4. Labeling view (identical / similar / none)", ""]
    if report is None or not report.get("classification"):
        return lines + [not_yet("Labels from scores", path), ""]
    src = short(path)
    for name, m in report["classification"].items():
        method, cutoffs = name.split(", ", 1)
        lines.append(f"- {upper(method_name(report, method))}, {cutoffs} (similar from {f3(m['similar'])}, identical from "
                     f"{f3(m['identical'])}): macro-F1 {f3(m['macro_f1'])}; identical precision "
                     f"{f3(m['identical_precision'])}, recall {f3(m['identical_recall'])} on test (`{src}`).")
    calibration_path = run_dir / "metrics" / "calibration_thresholds.json"
    calibration = load_json(calibration_path)
    if calibration:
        c = calibration["counts"]
        lines.append(f"- Calibration cutoffs were tuned on {c['photos']} calibration photos ({c['candidates']} candidates) "
                     f"on {day(calibration['created_at'])}, never on test photos (`{short(calibration_path)}`).")
    else:
        lines.append(not_yet("Calibration cutoffs", calibration_path))
    return lines + [""]


def key_numbers(run_dir: Path, labeling: Path) -> str:
    live_path = run_dir / "metrics" / "live.json"
    report = load_json(live_path)
    lines = ["# Key numbers", "",
             f"Written by `ml/src/live_examples.py pack` on {datetime.now().astimezone():%Y-%m-%d}. Brackets are 95% "
             "intervals. \"Better\" or \"worse\" means the whole interval of the difference is above or below 0. Don't edit "
             "by hand: run it again.", ""]
    lines += review_section(run_dir)
    lines += photo_section(run_dir, labeling)
    lines += live_section(run_dir, report, live_path)
    lines += labeling_section(run_dir, report, live_path)
    return "\n".join(lines).rstrip() + "\n"


def pack(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir)
    zip_path = Path(args.zip).expanduser().resolve() if args.zip else None
    if zip_path and zip_path.is_relative_to(ROOT.resolve()):
        raise ExamplesError(f"--zip {args.zip} is inside the repo, which is public: use e.g. "
                            "~/Desktop/snapshop_evidence.zip")
    out = Path(args.out) if args.out else run_dir / "metrics" / "key_numbers.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(key_numbers(run_dir, Path(args.labeling_dir)), encoding="utf-8")
    print(f"wrote {short(out)}")
    if zip_path:
        figures = [run_dir / "figures" / name for name in SLIDE_FIGURES]  # never figures/local/
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(out, out.name)
            for path in figures:
                if path.is_file():
                    z.write(path, path.name)
            names = z.namelist()
        print(f"wrote {zip_path}: {', '.join(names)}")


# --------------------------------------------------------------------------- CLI

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Failure sheets, the error-analysis sheet and key numbers from eval_live.py.")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--labeling-dir", default=str(REAL_LABELING), help="(default: %(default)s)")
        p.add_argument("--run-dir", default=str(ARTIFACTS), help="eval_live.py's --out-dir (default: %(default)s)")
        p.add_argument("--out", help="Output file (default: see the module docstring)")

    s = sub.add_parser("sheet", help="Picture grids of photos and their top 3 candidates")
    s.add_argument("--split", choices=["test", "calibration"], default="test", help="(default: %(default)s)")
    s.add_argument("--method", default="matcher", help="(default: %(default)s)")
    s.add_argument("--compare", help="A second method, drawn after a gap (e.g. lens)")
    which = s.add_mutually_exclusive_group(required=True)
    which.add_argument("--failures", action="store_true", help="Hit@1 = 0, or nothing relevant in the pool")
    which.add_argument("--photos", nargs="+", metavar="ID", help="These photos, in this order")
    which.add_argument("--all", action="store_true", help="Every photo of the split")
    common(s)
    s.set_defaults(func=sheet)

    e = sub.add_parser("errors", help="The error-analysis sheet for the test split (keeps human columns)")
    e.add_argument("--method", default="matcher", help="(default: %(default)s)")
    e.add_argument("--compare", default="lens", help="(default: %(default)s; '' for none)")
    common(e)
    e.set_defaults(func=errors)

    k = sub.add_parser("pack", help="key_numbers.md, and optionally a zip of the slide figures")
    k.add_argument("--zip", help="Zip with key_numbers.md and the slide figures. Must be outside the repo")
    common(k)
    k.set_defaults(func=pack)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        args.func(args)
    except ExamplesError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
