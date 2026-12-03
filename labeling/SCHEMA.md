# Labeling file schemas (Stream B)

Owner: Stream B. `labels.csv` follows contract **C6** in `docs/contracts.md`; the other files here are B-owned and not contracts, but A and C read them, so changes are announced in chat first.

**Order of work:** fill `shot_list.csv` → put photos in `queries/raw/` → `prepare_queries.py` → draw boxes (label tool) → `make_split.py` → `collect_candidates.py` → `assignments.py` → label (label tool) → `agreement.py kappa` → settle disagreements → `agreement.py build`.

**In git:** every CSV and JSON file below. **Not in git:** all images, because the repo is public. `collect_candidates.py --zip photos.zip` packs `queries/images/` and `lens_cache/images/`; unzip it at the repo root.

## `labeling/queries/shot_list.csv` (photo plan, Stage 1c)
`object_id, description, category, is_demo_object, conditions, owner, status`
- `object_id`: slug for the physical item (e.g. `mug_ember_01`), shared by every photo of it.
- `description`: brand + exact model when known (labelers use it).
- `conditions`: `;`-separated planned shots, from `clean, cluttered, low_light, angle, occluded, in_hand`.
- `category`: `Home_and_Kitchen`, `Cell_Phones_and_Accessories`, `Sports_and_Outdoors` or `Office_Products`.
- Every photographed object must be listed here. `object_id` may only contain `a-z`, `0-9` and `_`.

## `labeling/queries/raw/<object_id>/<condition>_<anything>.<jpg|jpeg|png|heic|heif>` (gitignored)
Original phone photos, still with their metadata. `<condition>` is one of the values above, e.g. `raw/mug_ember_01/low_light_IMG_2041.heic`.

## `labeling/queries/images/<photo_id>.jpg` (gitignored)
Prepared photos: upright, long side at most 2048 px, no metadata. `photo_id` = `<object_id>_<nn>`; IDs never change.

## `labeling/queries/photo_meta.csv` (one row per prepared photo)
`photo_id, condition, source_sha256, width, height`
- `source_sha256`: hash of the raw file, so re-runs skip photos already prepared. Original file names are never stored.
- To drop a photo, delete its raw file, its prepared image, and its rows here and in `manifest.csv`.

## `labeling/queries/manifest.csv` (one row per prepared photo, Stage 2)
`photo_id, object_id, filename, description, category, split, query_box, is_demo_object`
- `split`: `calibration` or `test`. Assigned by `object_id` (every photo of an item in the same split), seeded, stratified by category; demo objects always `test`. Locked before candidates are collected.
- `filename`: `images/<photo_id>.jpg`, relative to `labeling/queries/`.
- `query_box`: normalized `x;y;w;h` with top-left origin, the same convention as C1's `Box`. Empty = the whole image. Don't change it after the photo's candidates are collected: Lens searched the old crop.
- `is_demo_object`: `true` / `false`.

## `labeling/queries/split_lock.json`
`seed, created_at, rule, object_to_split, calibration_objects, n_objects, manifest_object_ids_sha256`, plus `extensions` (date, objects added) after `make_split.py --extend`. A locked object never changes split. The split can't be redone once any candidates exist.

## `labeling/candidates.csv` (one row per Lens candidate, Stage 5)
`photo_id, candidate_pos, title, link, source, price, rating, review_count, image_url, thumbnail_url, local_image_path, image_kind`
- `candidate_pos`: 0-based Lens order. **Join key with `labels.csv`: (`photo_id`, `candidate_pos`).**
- `local_image_path`: `labeling/lens_cache/images/<photo_id>/<candidate_pos>.jpg` (gitignored; shared as a zip). Empty if the download failed; such candidates are excluded from evaluation for every method.
- `image_kind`: `image` (full size) or `thumbnail` (fallback).

## `labeling/labels.csv` (contract C6)
`photo_id, candidate_pos, candidate_link, candidate_image, label, labeler`
- `label`: `identical | similar | none`. Definitions in `labeling/guidelines.md`.
- `labeler`: one name (`B`), both names if two people agreed (`B+D`), or `consensus` if they disagreed and settled it.
- Written by `agreement.py build`, never by hand. Candidates without an image have no row.

## `labeling/assignments.json` (who labels what)
`seed, created_at, labelers, overlap_pair, photos, warmup_items, overlap_items, n_items_per_labeler`
- `photos`: the photos each labeler owns. They label every candidate of those photos that has an image.
- `warmup_items`, `overlap_items`: lists of `[photo_id, candidate_pos]`. Everyone labels the warm-up items for practice. Each overlap item belongs to one person in the pair and is also labeled by the other.
- Can't be redone once labeling has started. `assignments.py --add-photos` adds new photos and changes nothing else.

## `labeling/sessions/<labeler>.csv` (raw labels, one line per click)
`photo_id, candidate_pos, label, labeler, phase, labeled_at, seconds_on_item`
- `label`: `identical | similar | none | unsure`, or empty after an undo. Lines are only ever added: the last line for an item and phase counts.
- `phase`: `warmup | main | overlap`. Warm-up labels never reach `labels.csv`.

## `labeling/disagreements.csv` (written by `agreement.py kappa`)
`photo_id, candidate_pos, title, label_<first>, label_<second>, consensus`
- Fill in `consensus` after discussing the item: `identical`, `similar` or `none`. Running `kappa` again keeps it.
- Don't change your own label after the discussion: that would inflate the agreement score, so `kappa` refuses to run.

## `labeling/labels_summary.json` (written by `agreement.py build`)
`created_at, n_labels, labels, labels_per_split, items_per_labeler, n_consensus, n_skipped_without_image, n_unresolved`

## `synthetic_truth.csv` (synthetic workspaces only)
`photo_id, candidate_pos, true_label`: the right answers for a practice workspace made by `synthetic.py`. Never used for results.
- With `--for-eval`, `synthetic.py` also fills the workspace's `labels.csv` with these answers (labeler `synthetic`), to test `eval_live.py`.

## `labeling/lens_cache/<photo_id>.json`
Raw SerpApi Lens response (contract C4 format). Committed.

## `labeling/lens_cache/collection_log.csv` (one row per collection attempt)
`photo_id, collected_at, box, padding, lens_cache_key, cache_hit, n_visual_matches, n_rows, n_images_ok, n_images_failed`
- `cache_hit`: `true` if no new search was needed. `n_rows` = 0 means the search failed or found nothing.
- Image counts are from that attempt. After `--images-only`, `candidates.csv` is the current state.
