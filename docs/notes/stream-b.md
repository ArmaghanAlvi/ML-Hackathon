# Stream B notes

## How it works (plain language)
- **One pass, no download:** `scan` reads each review file straight from the web line by line, unzipping on the fly, so even a 67M-row category never has to fit on disk or in memory.
- **Exact counts:** every good row updates exact counters (rows, date range, helpful-vote and star histograms, per-month counts of 0 / 1 / 2 / 3+ / 5+ / 10+ votes) in `_summary.json`.
- **Thin sample:** every 20th row's numbers (no text) go in `_thin.parquet`, for cheap plots and the length-baseline preview.
- **Reservoir sample:** up to 100k reviews from each group (≥2 votes, 0 votes). Item *i* replaces a random slot with probability cap/(i+1), so every review has the same chance of being kept, without knowing the file length. The groups are capped separately, so Stage 4a rebuilds the natural ratio from the monthly counts.
- **Survives interruptions:** outputs are rewritten safely every few million rows with `completed: false`; a crash leaves usable partial results.
- **Photo prep (`prepare_queries.py`):** turns each phone photo upright, shrinks it to 2048 px and rebuilds it from its pixels alone, so location and other metadata can't survive. Then it checks the saved file.
- **Split lock (`make_split.py`):** puts each object (with all its photos) in calibration or test once, with a fixed seed. After that it can only add new objects to test.
- **Lens candidates (`collect_candidates.py`):** sends the app's own crop of each photo to Google Lens once, saves the raw answer, and keeps the top 20 results with local copies of their images. It can stop and resume without paying for a search twice.
- **Blind labeling (`label_tool.py`):** shows one photo and one candidate, without the Lens position, price, rating or split. Photos are shuffled, and so are the candidates within each photo, so Google's ranking can't influence a label.
- **Nothing gets lost:** every click adds one line to the labeler's own file. Undo adds a line too, so the full history stays and people never edit the same file.
- **Who labels what (`assignments.py`):** everyone practices on the same 10 items, then labels their own photos. B and A (D was unavailable) also label 100 items of each other's, shown as "More items" so nobody tries harder on them.
- **Agreement (`agreement.py kappa`):** Cohen's kappa says how much B and A agree beyond chance. The weighted version counts identical vs. similar as a smaller miss than identical vs. none. It only uses labels from before any discussion.
- **Final labels (`agreement.py build`):** the owner's label, or the discussed one where B and A disagreed. It refuses to write `labels.csv` while anything is open.
- **Practice data (`synthetic.py`):** makes a fake workspace by running the real scripts with a fake Lens, so the whole flow can be tried without photos or searches.
- **Why length is hard to beat:** people vote for reviews that explain a lot, and those are long. Word count alone already finds helpful reviews about five times better than chance.
- **Stack set:** 10% of training products that DistilBERT never saw. Combining its score with length has to be learned there, because on reviews it trained on its scores look better than they really are.
- **What the intervals say:** we redraw the products 1,000 times and look at how much the difference between two models moves. If the whole range is above 0, the better model isn't just lucky.
- **Serving reviews (`ml/inference/reviews.py`):** length model by default, DistilBERT with `REVIEWS_BACKEND=distilbert`, and the old length stub if the config file is broken. `active_tier()` says which one is running.
- **Real-photo evaluation (`eval_live.py`):** every method ranks the same labeled Lens results for the same photos. Calibration photos set the cutoffs, and test photos are scored only after the model is frozen.
- **Guard rails:** the script stops if labels, boxes or images are missing, or if the cutoffs were tuned for another matcher. `--check` runs only these checks. A real test run always adds a line to the Log below, before it shows any result.
- **Failures and key numbers (`live_examples.py`):** draws each failed photo next to the top 3 results, with a colored border for the people's label, and writes the error sheet, where we write down why each photo failed. Re-running it keeps what we wrote. It also writes `key_numbers.md`, which says "better" or "worse" only when the whole 95% interval is above or below 0.
- **What the live results mean:** Lens's top 20 contained the identical product for every test photo, so the job left is ordering. Re-ranking with zero-shot SigLIP 2 keeps the top 3 about as good as Google's own order: no clear difference on NDCG@3 (+0.023, interval −0.031 to +0.083) or Hit@1 (−0.083, −0.250 to +0.083). With 24 photos of 12 objects, only a big difference could have shown up.
- **Where it fails:** all 8 misses are near misses. Ours put a look-alike (labeled similar) first and the identical product at #2 or #3 in 7 of 8, most often when part of the product was hidden.
- **The badge isn't a precise label:** at the shipped cutoffs (0.84 / 0.875), 59.0% of the candidates ours calls identical are identical, while 58.3% of all test candidates are (280 of 480). So the app uses the score to rank and to drop clear non-matches, and doesn't promise that "identical" is exact.

### Setting up `.venv-models`
The evaluation needs torch, which stays out of `.venv`. From the repo root:
```bash
python3 -m venv .venv-models
```
```bash
.venv-models/bin/pip install torch torchvision "transformers>=5" scikit-learn pandas pyarrow joblib matplotlib pydantic-settings pytest
```
The first run downloads SigLIP 2 (1.5 GB) and ResNet-50 (0.1 GB). If that fails with `CERTIFICATE_VERIFY_FAILED` on a Mac, run this in the same terminal and try again:
```bash
export SSL_CERT_FILE=/etc/ssl/cert.pem
```

## Key decisions
- Real-photo split by `object_id`; demo objects always in test; primary metric NDCG@3; paired bootstrap over objects (pre-registered in `docs/decisions.md`).
- Labels judge product identity, not buyability; a different color/size/pack of the same model is **identical** (matches the matcher's `parent_asin` positives).
- Review label: helpful = ≥3 votes, not helpful = 0, reviews dated 2015-01 … 2021-12; prevalence 6.5%.
- Length heuristic `length_score` is the stub, the Stage 4 baseline and the last fallback (one function).
- Review model: `distilbert` ships, chosen on validation by a rule written down beforehand. It's opt-in; the default is `length_lr`.
- `trust_rating` k = 1 (was 3): with 5 reviews, the reviews count about half.
- **To do (team):** add `REVIEWS_BACKEND` to `CLAUDE.md` §5, next to `MATCHER_BACKEND` and `DETECTOR`, as a switch that allows importing torch. It's read from the real environment, so putting it in `.env` does nothing unless the backend passes it on.

## What I'd say if a judge asks…
- *Why is a different color "identical"?* The matcher is trained on same-parent_asin pairs, where color/size variants share a listing, so labels match what it learned. Picking the exact variant is the job of text refinement ("yellow version") and the product cards.
- *Why drop reviews after 2021?* Votes accumulate over months; a 2023 review with 0 votes may never have been seen. The vote-vs-date plot (`ml/artifacts/figures/review_votes_by_quarter.png`) shows the drop starting in 2022Q4.
- *Why PR-AUC, not accuracy?* Only 6.5% of reviews are helpful, so "always not helpful" scores 93.5% accuracy. PR-AUC's random floor is about 0.06, and length alone reaches 0.29 on test.
- *Did you tune on test?* No. The rule for choosing was written down before DistilBERT had any result, the choice was made on validation, and test was scored once afterwards. The log below has the timestamps, and the script refuses to run a second time.
- *Why not just use length?* By default we do: it's instant and nearly as good. DistilBERT is measurably better (+0.022 PR-AUC on test, interval +0.009 to +0.036), so it's there when the machine can run it.
- *DistilBERT + length scored higher. Why not ship it?* On validation the difference could be luck, and our rule says ties go to the simpler model. Switching after seeing test would be tuning on test.
- *Does Amazon helpfulness transfer to Google reviews?* We don't know yet. What makes a review useful should be similar, but we haven't measured it, so the score only shifts a rating that starts from the product's overall stars.
- *How do you know your labels are right?* Two people (B and A) labeled the same 100 candidates blind, before any discussion. Kappa is 0.377 (0.413 linear-weighted), fair agreement. 27 of the 33 disagreements were identical vs. similar, never identical vs. none. A called more items identical than B (67% vs. 53%), so we repeated the main comparison on each person's photos, as decided before the test run: no clear difference vs. Lens order in either half.
- *Why does Lens order do so well?* Google has far more data than we do, and for our everyday products it found the identical item in its top 20 every time (retrieval ceiling 100%). Lens's #1 was identical on 75% of test photos (Hit@1 0.750). Our job is to re-rank and label Lens's results, not to beat Google at search.
- *Is the trained model in this table?* No. "Ours" in the live table is zero-shot SigLIP 2, the frozen model the demo runs; Stream A decided on 12/6, before any Lens search, to keep it for the demo. The trained projection head is evaluated offline by Stream A, on Amazon listing images, not on our real photos.
- *Show a failure case.* `farberware_measuring_cups_02` in `ml/artifacts/figures/live_examples.png`: a towel covers the cups, and ours puts a different multicolored set first, with the identical set at #2. Lens had it right. In the same figure, `silicone_spatula_01` is the opposite case: Lens's #1 is a different spatula, and ours' top 3 are all identical.




## Log
Dated entries: decisions, data findings, and **every test-set run** (date, model version, reason).

- 2026-11-26: Started Breakdown 1 (Stages 0+1).
- 2026-11-26: Kickoff. X2–X9 treated as approved (written via TICKET-B02, PR not recorded); which were only proposed: not recorded. Categories: TBD at kickoff (later: Cell Phones & Accessories, Home & Kitchen, Office Products, Sports & Outdoors). Demo objects: TBD at kickoff (later: 6, set before the split lock on 2026-12-06). A on Identical = same parent_asin: not recorded (the guidelines adopted it on 2026-11-27). A on the similar cutoff: not recorded. Told A about datasets 4.x: not recorded. (Placeholders filled in on 2026-12-07 from what is known; unknowns are marked "not recorded".)
- 2026-11-26: Evaluation plan choices (before any results): primary real-photo metric NDCG@3 (identical=2, similar=1), Hit@1 and P@3 secondary; demo objects always in test; classification baseline = zero-shot SigLIP with calibration-tuned cutoffs. Checked NDCG example: 0.6013 ✓.
- 2026-11-27: Guidelines v1 written. Reviewed all judgment calls; kept the defaults. Considered color variant = similar and rejected it: matcher positives are same parent_asin (variants mixed in the data), so it would count correct matches as errors and conflict with the size/multipack rules. Sign-off requested from A.
- 2026-11-27: Stage 1a done. All five categories scanned with completed=True (Office 12.8M, Home & Kitchen 67.4M, Sports 19.6M, Cell Phones 20.8M, Electronics 43.9M rows; ~36–60k rows/s). Decision: window 2015-01 … 2021-12, threshold ≥3, prevalence 6.5% overall; length AP 0.33 (stub 0.28). Details in notebook 06 "Decision". Scan bugs fixed: EOF crash (B03b), negative votes counted separately.
- 2026-12-02 22:10 EST (before any DistilBERT result): Review-model ship rule pre-registered (TICKET-B12).
  Candidates, all scored on pooled val PR-AUC: length_lr (logistic regression on log1p(word_count), fit on train),
  tfidf_lr (B11), distilbert (best checkpoint), distilbert_len (logistic regression on [distilbert logit,
  log1p(word_count)], fit on the stack set: 10% of train products held out from fine-tuning).
  Rule: the highest val PR-AUC wins, but a text model (tfidf_lr, distilbert, distilbert_len) ships only if the
  paired bootstrap (val products, 1,000 resamples, seed 0) 95% interval of [its PR-AUC − length_lr PR-AUC]
  excludes 0. Otherwise length_lr ships (calibrated probabilities, same ranking as raw length).
  Ties (difference interval includes 0 between two text models) go to the simpler model.
  Test is opened once, in B15, after this choice is made.
- 2026-12-03 17:01 EST: Ship decision on val (TICKET-B15): distilbert ships. Its PR-AUC beats length_lr by 0.0185 (95% interval +0.0060 to +0.0334). distilbert_len scored slightly higher but tied with it (−0.0050 to +0.0099), so the simpler model wins. tfidf_lr didn't beat length (−0.0135 to +0.0111). Test not yet opened.
- 2026-12-03 17:19 EST: Review test set opened once (TICKET-B15). Models frozen at d306a93 (file hashes in reviews_selection.json); shipped distilbert, as decided on val. Test PR-AUC: distilbert 0.314 [0.284, 0.342], distilbert_len 0.319 [0.289, 0.348], tfidf_lr 0.305 [0.274, 0.335], length_lr 0.291 [0.263, 0.320]; random 0.062. Nothing was changed afterwards.
- 2026-12-03 18:16 EST: Dry run of `eval_live.py` on synthetic data (TICKET-B16). **It is not a test run:** no real photos exist yet. It only checks that the code works and says nothing about real accuracy. Until Stream A's matcher is trained, `matcher` gives the same scores as zero-shot SigLIP 2, and the script warns about it.
- 2026-12-06 03:20 EST: Live evaluation setup, decided before any Lens candidate was collected: "ours" = zero-shot SigLIP 2 (Stream A confirmed 12/6 they're keeping frozen SigLIP 2 for the demo; the trained head is offline-only, so no second test run is expected); methods = lens, resnet50, siglip_zeroshot, matcher (matcher and siglip_zeroshot are the same model); demo app backend = siglip (C switching after PR #16). Cutoffs are tuned on calibration photos only; nobody runs anything on test photos except the single logged eval_live test run.
- 2026-12-06 18:15 EST: Second labeler = A (Sid), because D was unavailable. Assignments were redone for B,A (--force) before any label existed. A fits cutoffs on calibration objects only and runs nothing on test photos.
- 2026-12-06 20:45 EST: Labels built and merged (PR #21): 680 (calibration 200, test 480). Kappa 0.377 (linear-weighted 0.413) on 100 overlap items, measured before discussion; 27 of 33 disagreements were similar-vs-identical. Consensus rule: not recorded. Single-labeled identical rate: B 53% vs A 67% (calibration 57% vs 61%, test 52% vs 70%); consensus leaned to similar. No relabeling. Decided before the test run: Step 6 also reports the main metric separately on B-labeled and A-labeled test photos (12 each) as a sensitivity check.
- 2026-12-06 21:21 EST: Live test run 1. Methods: lens, resnet50, siglip_zeroshot, matcher. Matcher backend siglip, weights none; thresholds.json 540b394f; code a949da8. Reason: first real-photo test run; ours = zero-shot SigLIP 2 (frozen backbone, as the demo runs); cutoffs tuned on calibration photos
- 2026-12-06 21:30 EST: Ordering note for live test run 1: the calibration outputs (calibration_thresholds.json created 21:12, code a949da8) and ml/src/live_by_labeler.py were meant to be committed before the test run but weren't (the script hadn't been saved into the repo). The test run used the calibration cutoffs recorded in live.json (0.840/0.875). The per-labeler script was written at 20:42, before the test run, and is committed unchanged (sha256 51c3936a…, verified 21:28); its definition matches the 20:45 pre-registration. It only regroups live_per_photo.csv and changes no score, cutoff or label. No test re-run.
- 2026-12-07 16:20 EST: Error analysis on live test run 1 (no re-run, nothing changed because of it): 8 failures (Hit@1 = 0 for ours), all ranking misses (retrieval ceiling 100%) and all near misses (ours' #1 always similar; identical in ours' top 3 in 7 of 8). Causes: occlusion 3, clutter 1, lighting 1, angle 1, near_identical_model 1, color_variant 1. Lens had identical at #1 on 4 of the 8. Both water-bottle photos (a demo object) were missed by ours and Lens. Talk examples: success silicone_spatula_01, failure farberware_measuring_cups_02.
- 2026-12-07 17:00 EST: Error-analysis correction (found while checking B19): water_bottle_metal_01 recategorized color_variant → label_ambiguous, because the guidelines count a different color of the same model as identical, so its ours-#1 candidate may be mislabeled similar. No label, score or result changed; evaluation.md updated to match.
