"""Stream B: offline tests for `reviews_prepare.py prepare` (TICKET-B11). Tiny synthetic scan outputs in tmp_path."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

pytest.importorskip("pyarrow")
pd = pytest.importorskip("pandas")

from ml.src import reviews_prepare as rp  # noqa: E402

CATS = ("CatA", "CatB")
P_CAT = {"CatA": 0.2, "CatB": 0.3}
N_PER_CAT = 800
N_EVAL = 20


def ms(year: int, month: int, day: int = 15, hour: int = 12) -> int:
    return int(datetime(year, month, day, hour, tzinfo=timezone.utc).timestamp() * 1000)


def row(cat: str, i, **over) -> dict:
    """One review that survives every filter: even rows have 3+ votes, odd rows 0. Four reviews per product."""
    votes = 0 if i % 2 else 3 + i % 5
    text = f"review number {i} of {cat}"
    return {
        "row_idx": i, "parent_asin": f"{cat}-P{i // 4}", "asin": f"{cat}-{i}", "timestamp_ms": ms(2019, 5),
        "helpful_vote": votes, "rating": 4.0, "verified_purchase": True, "word_count": len(text.split()),
        "title": "t", "text": text, "category": cat, "stratum": "pos2" if votes else "zero", **over,
    }


def month(v0: int, v3plus: int) -> dict:
    return {"n": v0 + v3plus + 10, "v0": v0, "v1": 6, "v2": 4, "v3plus": v3plus, "v5plus": 0, "v10plus": 0}


def write_scan(scan: Path, extra: dict[str, list[dict]] | None = None, n: int = N_PER_CAT, **summary) -> Path:
    scan.mkdir(exist_ok=True)
    for cat in CATS:
        rows = [row(cat, i) for i in range(n)] + (extra or {}).get(cat, [])
        pd.DataFrame(rows).to_parquet(scan / f"{cat}_texts.parquet", index=False)
        pos = round(1000 * P_CAT[cat])
        months = {"2014-12": month(1, 999), "2015-01": month(500 - pos // 2, pos // 2),   # outside, inside (edge)
                  "2021-12": month(500 - pos // 2, pos // 2), "2022-01": month(1, 999)}   # inside (edge), outside
        (scan / f"{cat}_summary.json").write_text(json.dumps({"completed": True, "months": months, **summary}))
    return scan


def run(tmp_path: Path, *extra: str, out: str = "out"):
    """Returns (exit code, report or None, {split: frame})."""
    out_dir, metrics = tmp_path / out, tmp_path / f"{out}.json"
    code = rp.main(["prepare", "--scan-dir", str(tmp_path / "scan"), "--out-dir", str(out_dir),
                    "--metrics-out", str(metrics), "--categories", *CATS, "--train-per-category", "100",
                    "--eval-per-category", str(N_EVAL), *extra])
    if code:
        assert not out_dir.exists() and not metrics.exists()  # a failed run writes nothing
        return code, None, {}
    return code, json.loads(metrics.read_text()), {s: pd.read_parquet(out_dir / f"{s}.parquet") for s in rp.SPLITS}


TAKE_ALL = ("--train-per-category", "100000", "--eval-per-category", "100000")


@pytest.fixture(autouse=True)
def small_guard(monkeypatch):
    monkeypatch.setattr(rp, "MIN_EVAL_POSITIVES", 1)


def kept_texts(frames) -> set[str]:
    return {t for df in frames.values() for t in df["text"]}


def test_window_and_labels(tmp_path):
    extra = [
        row("CatA", 2000, text="too early", timestamp_ms=ms(2014, 12, 31, 23)),
        row("CatA", 2002, text="first month", timestamp_ms=ms(2015, 1, 1, 0)),
        row("CatA", 2004, text="last month", timestamp_ms=ms(2021, 12, 31, 23)),
        row("CatA", 2006, text="too late", timestamp_ms=ms(2022, 1, 1, 0)),
        row("CatA", 2008, text="one vote", helpful_vote=1),
        row("CatA", 2010, text="two votes", helpful_vote=2),
        row("CatA", 2012, text="three votes", helpful_vote=3),
        row("CatA", 2014, text="zero votes", helpful_vote=0),
    ]
    write_scan(tmp_path / "scan", {"CatA": extra})
    code, report, frames = run(tmp_path, *TAKE_ALL)
    assert code == 0
    texts = kept_texts(frames)
    assert {"first month", "last month", "three votes", "zero votes"} <= texts
    assert not texts & {"too early", "too late", "one vote", "two votes"}
    assert report["drops"]["CatA"]["outside_window"] == 2
    assert report["drops"]["CatA"]["ambiguous_votes"] == 2
    assert report["p_cat"] == pytest.approx(P_CAT)  # months outside the window are ignored
    for df in frames.values():
        assert list(df.columns) == rp.OUT_COLUMNS
        assert ((df["helpful_vote"] >= 3) | (df["helpful_vote"] == 0)).all()
        assert (df["label"] == (df["helpful_vote"] >= 3)).all()


def test_duplicates_and_missing_values_are_dropped(tmp_path):
    extra = {
        "CatA": [
            row("CatA", 2000, text="Same  Text\nhere"),                    # across categories
            row("CatA", 2002, text="conflicting", helpful_vote=5),         # different labels
            row("CatA", 2003, text="Conflicting ", helpful_vote=0),
            row("CatA", 2004, text="no product", parent_asin=None),
            row("CatA", 2006, text="blank product", parent_asin=""),
            row("CatA", 2008, text=" \n "),
            row("CatA", 2010, text=None),
            row("CatA", 2012, text="unique once filtered"),                # its copy is out of the window
            row("CatA", 2014, text="unique once filtered", timestamp_ms=ms(2022, 3)),
        ],
        "CatB": [row("CatB", 2001, text="same text here")],
    }
    write_scan(tmp_path / "scan", extra)
    _, report, frames = run(tmp_path, *TAKE_ALL)
    normalized = {rp.normalize_text(t) for t in kept_texts(frames)}
    assert not normalized & {"same text here", "conflicting", "no product", "blank product", ""}
    assert "unique once filtered" in normalized
    drops = report["drops"]
    assert drops["CatA"]["missing_parent_asin"] == 2 and drops["CatA"]["empty_text"] == 2
    assert drops["CatA"]["duplicate_text"] == 3 and drops["CatB"]["duplicate_text"] == 1
    assert (drops["CatA"]["duplicate_text_positives"], drops["CatA"]["duplicate_text_negatives"]) == (2, 1)
    assert drops["CatA"]["rows_kept"] == N_PER_CAT + 1


def test_clean_text():
    assert rp.clean_text("Nice.<br /><br />A 5&#34; phone &amp; case") == 'Nice.  A 5" phone & case'
    assert rp.clean_text("[[VIDEOID:7bd199de]] Works") == "Works"
    assert rp.clean_text("Like [[ASIN:B00JH7690M Glass [2-pack] for S5]] better") == "Like Glass [2-pack] for S5 better"
    assert rp.clean_text("I <3 it, 2 < 3 [[really]]") == "I <3 it, 2 < 3 [[really]]"


def test_markup_is_removed_before_the_filters(tmp_path):
    extra = [
        row("CatA", 2000, text="clean<br />me", word_count=99),
        row("CatA", 2002, text="[[VIDEOID:abc]]"),                         # nothing left: empty
        row("CatA", 2004, text="copy<br />cat"), row("CatA", 2006, text="copy cat"),  # duplicates once cleaned
    ]
    write_scan(tmp_path / "scan", {"CatA": extra})
    _, report, frames = run(tmp_path, *TAKE_ALL)
    data = pd.concat(frames.values())
    assert data.loc[data["text"] == "clean me", "word_count"].tolist() == [2]
    assert report["drops"]["CatA"]["empty_text"] == 1 and report["drops"]["CatA"]["duplicate_text"] == 2


def test_no_product_or_text_in_two_splits(tmp_path):
    write_scan(tmp_path / "scan")
    _, report, frames = run(tmp_path, *TAKE_ALL)
    products = [set(df["parent_asin"]) for df in frames.values()]
    assert all(products)
    assert sum(map(len, products)) == len(set.union(*products))
    assert report["parent_asin_overlap"] == 0 and report["text_overlap"] == 0


def test_natural_prevalence_in_val_and_test_and_enriched_train(tmp_path):
    write_scan(tmp_path / "scan")
    _, report, frames = run(tmp_path)
    assert report["shortfalls"] == []
    for cat in CATS:
        for split in ("val", "test"):
            labels = frames[split].loc[frames[split]["category"] == cat, "label"]
            assert (len(labels), labels.sum()) == (N_EVAL, round(N_EVAL * P_CAT[cat]))
        labels = frames["train"].loc[frames["train"]["category"] == cat, "label"]
        assert (len(labels), labels.sum()) == (100, 25)
    assert report["splits"]["val"]["pooled"] == {"rows": 40, "positives": 10, "prevalence": 0.25}


def test_two_runs_give_the_same_rows(tmp_path):
    write_scan(tmp_path / "scan")
    _, _, first = run(tmp_path, out="one")
    _, _, second = run(tmp_path, out="two")
    for split in rp.SPLITS:
        a, b = (sorted(df.itertuples(index=False, name=None)) for df in (first[split], second[split]))
        assert a == b


def test_shortfall_is_recorded(tmp_path):
    write_scan(tmp_path / "scan")
    code, report, frames = run(tmp_path, "--train-per-category", "5000")
    assert code == 0
    short = {(s["split"], s["category"], s["label"]): s for s in report["shortfalls"]}
    assert set(short) == {("train", c, label) for c in CATS for label in (0, 1)}
    got = short["train", "CatA", 1]
    assert got["wanted"] == 1250 and got["got"] == report["splits"]["train"]["CatA"]["positives"] < 1250
    assert len(frames["train"]) == sum(s["got"] for s in report["shortfalls"])


def test_too_few_eval_positives_stops(tmp_path, monkeypatch, capsys):
    write_scan(tmp_path / "scan")
    monkeypatch.setattr(rp, "MIN_EVAL_POSITIVES", 5)  # CatA gets 4 positives in val
    code, _, _ = run(tmp_path)
    assert code == 2
    assert "CatA: only 4 positives in val" in capsys.readouterr().err


def test_missing_category_file(tmp_path, capsys):
    (write_scan(tmp_path / "scan") / "CatB_texts.parquet").unlink()
    code, _, _ = run(tmp_path)
    assert code == 2
    err = capsys.readouterr().err
    assert "missing scan file(s)" in err and "CatB_texts.parquet" in err and "CatA" not in err


@pytest.mark.parametrize("summary, message", [
    ({"completed": False}, "not complete"),
    ({"months": {"2019-05": {"n": 1, "v0": 1}}}, "unexpected `months` layout"),
])
def test_unexpected_summary_stops(tmp_path, capsys, summary, message):
    write_scan(tmp_path / "scan", **summary)
    assert run(tmp_path)[0] == 2
    assert message in capsys.readouterr().err


def test_unexpected_columns_stop(tmp_path, capsys):
    path = write_scan(tmp_path / "scan") / "CatA_texts.parquet"
    pd.read_parquet(path).drop(columns="asin").to_parquet(path, index=False)
    assert run(tmp_path)[0] == 2
    assert "unexpected columns" in capsys.readouterr().err


def test_other_vote_thresholds_are_refused(tmp_path, capsys):
    write_scan(tmp_path / "scan")
    assert run(tmp_path, "--min-helpful", "5")[0] == 2
    assert "--min-helpful 5 is not supported" in capsys.readouterr().err
