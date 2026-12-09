# SnapShop

Snap a photo of a product, get the same item at the best price.

**Live demo:** https://snapshop-813541434237.us-east1.run.app (sample results only; see [Live demo (portfolio)](#live-demo-portfolio))

Built in about 2 weeks by a team of 4 for an ML bootcamp hackathon (demo day: Dec 8, 2026).

[![CI](https://github.com/ArmaghanAlvi/SnapShop/actions/workflows/ci.yml/badge.svg)](https://github.com/ArmaghanAlvi/SnapShop/actions/workflows/ci.yml)

<!-- TODO(human): add app screenshot at docs/img/snapshop_results.png -->

## Live demo (portfolio)

https://snapshop-813541434237.us-east1.run.app runs in **demo mode**: every search returns the same sample results (a TI-84 Plus CE calculator), and a banner says so. Live search is off because each one uses paid SerpApi calls.

**In live mode:** your photo goes to Google Lens via SerpApi for candidates, plus a Google Shopping search. Zero-shot SigLIP 2 scores each candidate image against your photo and labels it identical, similar or none at the calibration cutoffs (identical from 0.875, similar from 0.84). The matches are then ranked as Cheapest, Top rated and Best value.

**Live Cloud Run build (Dec 2026):**
- TI-84 test photo: 30 candidates; the top 6 were labeled identical (scores 0.94–0.97).
- Search time on 4 vCPU: about 13 s uncached, about 8 s cached (15–30 s at demo time, depending on store image servers).
- Startup warm-up cut the first search after a deploy from 62 s to 25 s. Going from 2 to 4 vCPU with `OMP_NUM_THREADS=4` cut SigLIP scoring from about 21 s to about 8–9 s.
- Held-out catalog: frozen SigLIP 2 Recall@5 83.5% vs. 51.9% for ResNet-50.
- 24 real test photos: NDCG@3 0.867 vs. 0.844 for Lens order, difference +0.023 [−0.031, +0.083], no clear difference ([evaluation](docs/evaluation.md)).

### Run it live yourself

**Locally:** put `SERPAPI_KEY` in `.env` (never commit it), install the model deps (`backend/requirements-models.txt`, or the pinned `backend/requirements-deploy.txt` plus CPU torch), then:

```bash
VITE_USE_MOCKS=false USE_MOCK_RESPONSE=false MATCHER_BACKEND=siglip make serve
```

All three variables are needed; `VITE_USE_MOCKS` is baked in at build time. `REVIEWS_BACKEND` is read from the real environment, not from `.env`.

**On Cloud Run (owner only):** switch to live mode, and back to demo mode:

```bash
gcloud run services update snapshop --region us-east1 --cpu 4 --memory 4Gi --update-env-vars USE_MOCK_RESPONSE=false,MATCHER_BACKEND=siglip,OMP_NUM_THREADS=4,SERPAPI_KEY=<key>
```

```bash
gcloud run services update snapshop --region us-east1 --cpu 1 --memory 1Gi --update-env-vars USE_MOCK_RESPONSE=true,MATCHER_BACKEND=histogram --remove-env-vars SERPAPI_KEY,OMP_NUM_THREADS
```

Redeploy code with `gcloud run deploy snapshop --source . --region us-east1` (service settings carry over).

## Why SnapShop

SnapShop is for budget-conscious shoppers, especially students, who see a product in person or online and want the same item at the best price. The market is oversaturated and overpriced. Visual search tools like Google Lens mix look-alikes with exact matches, and they don't rank results by price or by ratings you can trust. SnapShop takes Lens's candidates, scores each one against your photo with an image model, and ranks the matches by price, review-adjusted rating and value.

## Highlights

- **Photo, screenshot or image URL in, matched listings out.** Google Lens and Google Shopping (via SerpApi) supply candidates; zero-shot SigLIP 2 scores every candidate image against your photo.
- **Match labels:** each listing is labeled identical, similar or none at cutoffs tuned on calibration photos only. The app shows them as "Likely match" and "Similar product".
- **Three ranked lists:** Cheapest, Top rated (Bayesian average that accounts for review count) and Best value (price-vs-rating Pareto frontier plus a weight slider).
- **Filters:** price, store, rating, review count, condition and identical only. Plus a **text-only mode**, labeled "not visually verified".
- **Evaluated against baselines on 24 hand-labeled real photos**, with a plan fixed before any results. Re-ranking Lens's results with SigLIP 2: NDCG@3 0.867 vs. 0.844 for Lens order, difference +0.023 [−0.031, +0.083], so no clear difference.
- **Review-helpfulness model:** DistilBERT finds helpful reviews better than review length alone (test PR-AUC 0.314 vs. 0.291). Evaluated offline, not served.

## How it works

```mermaid
flowchart LR
    IN["Photo, screenshot or image URL"] --> BOX["Box: whole image by default"]
    BOX --> CROP["Crop with 5% padding"]
    CROP --> LENS["Google Lens top 20 via SerpApi"]
    LENS --> SHOP["Google Shopping on Lens top title"]
    LENS --> MERGE["Merge and dedupe candidates"]
    SHOP --> MERGE
    MERGE --> MATCH["SigLIP 2 scores each candidate image"]
    MATCH --> LABEL["Identical, similar or none at shipped cutoffs"]
    LABEL --> RANK["C7 ranking on USD prices and ratings"]
    RANK --> OUT["Top 3 lists and value frontier"]
    TXT["Text only"] --> TSHOP["Google Shopping"]
    TSHOP --> TRANK["C7 ranking, not visually verified"]
    TRANK --> OUT
```

The API accepts a user-adjusted box, but the live app runs no detector model (`DETECTOR=none`) and the current UI sends no box, so the matcher scores the whole photo. Shipped cutoffs: similar from 0.84, identical from 0.875 ([`ml/artifacts/thresholds.json`](ml/artifacts/thresholds.json)).

| Component | Model / method | Pretrained or trained by us | Used in the live app? | Where it's evaluated |
|---|---|---|---|---|
| Detector | YOLO26 option behind `DETECTOR=yolo`; default is one whole-image box | Pretrained | No: the image sets `DETECTOR=none` | Not evaluated (Stage 1b test still TBD) |
| Matcher | Zero-shot SigLIP 2 (`google/siglip2-base-patch16-224`), cosine mapped to [0, 1] | Pretrained; cutoffs tuned by us on calibration photos | **Yes** (`MATCHER_BACKEND=siglip`) | Offline catalog test + live real photos |
| Projection head | 768 → 128 head on frozen SigLIP 2, 7,000 hard-negative triplets | Trained by us | No: lower validation recall than frozen SigLIP 2 | Offline, validation only |
| ResNet-50 | ImageNet ResNet-50 embeddings, cosine | Pretrained | No: baseline | Offline + live real photos |
| Review helpfulness | Length LR (default) · TF-IDF + LR · DistilBERT (`distilbert-base-uncased`, fine-tuned) | Trained by us | No: reviews are off (`REVIEWS_ENABLED=false`) and DistilBERT weights aren't in the image | Offline, Amazon test split |
| Ranking | Bayesian adjusted rating + Pareto frontier + weighted best value (contract C7) | Rule-based | **Yes** (backend and frontend) | 12 shared test vectors |

The planned XGBoost re-ranker was not built.

## Results

We compare our matcher with simpler image models and with Google's own order, first on a held-out catalog of Amazon listing photos, then on real photos we took ourselves.

### Matcher, offline catalog (Stream A)

1,500 images of 750 products, split by product. Recall@K is the share of queries with another image of the same product in the top K.

| Model | Validation R@1 | Validation R@5 | Held-out test R@1 | Held-out test R@5 |
|---|---:|---:|---:|---:|
| ResNet-50 | 38.8% | 51.5% | 39.0% | 51.9% |
| Zero-shot SigLIP 2 (selected) | 73.2% | 82.9% | 73.8% | 83.5% |
| Trained projection head | 50.5% | 64.8% | not run | not run |

Frozen SigLIP 2 was selected on validation, so only the two frozen backbones were run on the held-out test. Sources: [`train_head.json`](ml/artifacts/metrics/train_head.json) (validation), [`docs/evaluation.md`](docs/evaluation.md) (test).

*Reproduce:* validation baselines from [`ml/notebooks/02_baselines.ipynb`](ml/notebooks/02_baselines.ipynb); held-out test with `python -m ml.src.eval_offline --split test` (runs once, refuses if results exist). The head's training script is still a stub.

### Matcher, live real photos (Stream B)

24 test photos of 12 objects from the four team categories, 480 candidates, labeled blind by two people. **Ours = zero-shot SigLIP 2**, the model the demo runs; the trained head was evaluated offline by Stream A only.

**Retrieval ceiling:** Lens's top 20 held an identical product for 100% of test photos [100%, 100%]. So this table measures ordering only.

| Method | NDCG@3 [95%] (primary) | Hit@1 [95%] |
|---|---|---|
| Lens order | 0.844 [0.754, 0.929] | 0.750 [0.542, 0.958] |
| ResNet-50 | 0.853 [0.760, 0.938] | 0.750 [0.542, 0.958] |
| **Ours (zero-shot SigLIP 2)** | 0.867 [0.799, 0.930] | 0.667 [0.458, 0.875] |

| Paired difference | NDCG@3 [95%] | Hit@1 [95%] | Result |
|---|---|---|---|
| Ours − Lens order | +0.023 [−0.031, +0.083] | −0.083 [−0.250, +0.083] | no clear difference |
| ResNet-50 − Lens order | +0.008 [−0.054, +0.083] | +0.000 [−0.208, +0.250] | no clear difference |

- **Labeler agreement** on 100 double-labeled candidates: Cohen's kappa 0.377 unweighted, 0.413 linear-weighted (same label 67% of the time).
- **Labels:** at the shipped cutoffs, 0.590 of candidates ours calls identical are identical, vs. a base rate of 0.583 (280 of 480). The app treats the badge as ranking plus filtering, not a precise label.

![NDCG@3 and Hit@1 on the 24 test photos, with 95% intervals](ml/artifacts/figures/live_comparison.png)

*NDCG@3 and Hit@1 on the 24 test photos; "Our matcher" is zero-shot SigLIP 2. Lines are 95% intervals.*

*Reproduce:* `.venv-models/bin/python ml/src/eval_live.py --split test --check` checks inputs without scoring; a new test run is allowed only for a newly frozen model (see [`docs/evaluation.md`](docs/evaluation.md#running-it)). Kappa: `python labeling/agreement.py kappa`. Summary: `python ml/src/live_examples.py pack`. Sources: [`live_table.md`](ml/artifacts/metrics/live_table.md), [`live.json`](ml/artifacts/metrics/live.json), [`agreement.json`](ml/artifacts/metrics/agreement.json).

### Review-helpfulness model (Stream B)

Predict whether an Amazon review is helpful (3+ votes) or not (0 votes) from its text. Test set: 16,000 reviews from 11,832 products, split by product; 6.2% helpful, so random order scores PR-AUC 0.062.

| Model | Test PR-AUC [95%] | Minus length [95%] | Result |
|---|---|---|---|
| Review length (logistic regression) | 0.291 [0.263, 0.320] | – | baseline |
| TF-IDF + logistic regression | 0.305 [0.274, 0.335] | +0.014 [+0.002, +0.026] | better |
| DistilBERT (chosen on validation) | 0.314 [0.284, 0.342] | +0.022 [+0.009, +0.036] | better |

![PR curves on the review test set](ml/artifacts/figures/reviews_pr_curves.png)

*Precision-recall curves on the 16,000 test reviews.*

*Reproduce:* `python ml/src/reviews_prepare.py prepare`, then `python ml/src/train_reviews.py baselines`, `distilbert`, `select` and `test --trust-k 1` (the test step runs once and refuses if [`reviews.json`](ml/artifacts/metrics/reviews.json) exists). DistilBERT needs `.venv-models`.

### How we kept it honest

- **Product-level splits:** catalog and reviews split by `parent_asin`; no product is in two splits.
- **Dedupe before splitting:** perceptual hashes (Hamming distance ≤ 4) found 74 duplicate groups (158 images), kept in one split each ([data card](docs/data_card.md)).
- **Train-only fitting:** the TF-IDF vectorizer and every trained model are fit on train data only.
- **Tuning off the test set:** model choice on validation; matcher cutoffs on 10 calibration photos only.
- **Test sets used once,** after freezing, and every test run is logged.
- **Real photos split by object** (all photos of an item together), locked before any Lens search; labeling was blind and shuffled (no Lens position, price or split shown).

Full results, error analysis and confidence intervals: [docs/evaluation.md](docs/evaluation.md).

## Limitations

- **Small N, wide intervals:** 24 test photos of 12 objects. Only a large difference from Lens order could have shown up.
- **The identical badge barely beats the base rate** (0.590 vs. 0.583), so the app presents it as ranking plus filtering.
- **Lens's top 20 is the ceiling:** we only re-rank what Lens returns. Shopping results and whole-image queries (what the live app sends) weren't evaluated; the test used hand-drawn boxes.
- **Amazon → Google transfer of the review model is unmeasured.**
- **Free-tier search quota** (250 searches/month, 50/hour) limits live use.

## Quickstart (run locally)

**Prerequisites:** Python 3.11+, Node 22.12+ (vitest 5 needs it), npm, git. A [SerpApi](https://serpapi.com) key only for live mode. Run everything from the repo root.

```bash
git clone https://github.com/ArmaghanAlvi/SnapShop.git && cd SnapShop
```

| Step | macOS / Linux (`make`) | Plain commands (Windows: use `.venv\Scripts\` instead of `.venv/bin/`) |
|---|---|---|
| Create venv + install | `make install` | `python -m venv .venv` → `.venv/bin/pip install --upgrade pip` → `.venv/bin/pip install -r backend/requirements.txt` → `cd frontend && npm ci` |
| Run backend (dev) | `make dev-backend` | `.venv/bin/uvicorn backend.app.main:app --reload --port 8000` |
| Run frontend (dev) | `make dev-frontend` | `cd frontend && npm run dev` (opens http://localhost:5173, proxies `/api` to :8000) |
| Run tests | `make test` | `.venv/bin/pytest` → `cd frontend && npm run typecheck && npm test` |
| Build frontend | `make build` | `cd frontend && npm run build` |
| Serve built app | `make serve` | `cd frontend && npm run build`, then `.venv/bin/uvicorn backend.app.main:app --port 8000` and open http://localhost:8000 |
| Safe zip snapshot | `make snapshot` | `python scripts/snapshot.py` (add `--dry-run` to preview, `--name <label>`, `--out <folder>`) |

Some ML tests need extra packages; CI installs them with `pip install pyarrow pandas scikit-learn joblib pillow-heif "streamlit>=1.68" streamlit-image-coordinates matplotlib`. ML / notebook dependencies: `pip install -r ml/requirements.txt`.

**Settings:** `cp .env.example .env` and `cp frontend/.env.example frontend/.env`, then edit.

| Mode | Settings | Needs |
|---|---|---|
| Mock (default) | `USE_MOCK_RESPONSE=true`, `VITE_USE_MOCKS=true` | Nothing; no searches |
| Live | `USE_MOCK_RESPONSE=false`, `MATCHER_BACKEND=siglip`, `SERPAPI_KEY=<your-key>`; `VITE_USE_MOCKS=false` in `frontend/.env` | `.venv/bin/pip install -r backend/requirements-models.txt` |
| Cached | `DEMO_CACHED=true` (with live settings) | Queries already cached in `backend/app/cache/`; misses return `503 cache_miss` |

A live image search costs about 2 SerpApi searches (1 Lens + 1 Shopping); a text search costs 1. Repeats are served from the cache for free. The UI never searches automatically, only when you press search. `make snapshot` zips your working tree into `snapshots/` without secrets, data, weights or real photos ([`scripts/snapshot.py`](scripts/snapshot.py)).

## Deployment

One container on Google Cloud Run (us-east1, 4 vCPU, 4 GiB). The multi-stage [`Dockerfile`](Dockerfile) builds the React frontend, installs CPU-only torch, and bakes the SigLIP 2 weights into the image at build time (one test forward pass, so a broken model fails the build). At runtime `HF_HUB_OFFLINE=1`, and FastAPI's `lifespan` warms up SigLIP 2 before the port opens. FastAPI serves the built frontend and `/api/search` from the same address. [`.gcloudignore`](.gcloudignore) keeps secrets, data, weights and real photos out of the upload. The SerpApi key is a deploy-time env var, never in the image or repo.

```bash
gcloud run deploy snapshop --source . --region us-east1 --cpu 4 --memory 4Gi \
  --allow-unauthenticated --set-env-vars SERPAPI_KEY=<your-key>
```

## API

`POST /api/search` takes JSON with at most one image (`image_base64` or `image_url`), optional `text` (a refinement, or the whole query for a text-only search) and an optional normalized `box`. It returns candidates with price, rating, adjusted rating, match label and score, plus the `top_cheapest`, `top_rated`, `best_value` and `frontier` id lists. `GET /health` reports status and mode. Full schema: [`docs/contracts.md`](docs/contracts.md) (C1) and [`backend/app/schemas.py`](backend/app/schemas.py).

```bash
curl -s http://localhost:8000/health
# {"status":"ok","mock":true,"demo_cached":false}
# Text-only search: returns the mock in mock mode; costs 1 SerpApi search in live mode
curl -s -X POST http://localhost:8000/api/search -H 'content-type: application/json' \
  -d '{"text": "stainless steel water bottle"}'
```

| Status | `code` | Meaning |
|---|---|---|
| 400 | `bad_image` | Image could not be read, or the URL is not allowed |
| 422 | (FastAPI default) | Invalid request body |
| 502 | `upstream_error` | SerpApi failed |
| 503 | `cache_miss` | `DEMO_CACHED=true` and the query was never cached |
| 503 | `quota_exhausted` | SerpApi is out of searches |
| 503 | `no_api_key` | `SERPAPI_KEY` is not set |

Error bodies are `{"detail": {"code": ..., "message": ...}}`.

## Repo map

| Folder | What's in it |
|---|---|
| `backend/` | FastAPI app: search route, pipeline, SerpApi client + cache, matcher wrapper, ranking, tests |
| `frontend/` | Vite + React + TypeScript + Tailwind PWA |
| `ml/` | Data and training scripts (`src/`), inference modules (`inference/`), notebooks, metrics and figures (`artifacts/`) |
| `labeling/` | Real-photo set: manifest, cached Lens results, guidelines, blind label tool, labels |
| `shared/` | Canonical mock response and ranking test vectors, read by backend and frontend |
| `docs/` | Contracts, decisions, data card, evaluation, rubric checklist, stream notes |
| `demo/` | Demo script, demo objects, Q&A prep |
| `scripts/` | Safe snapshot tool |
| `.github/` | CI: pytest, frontend typecheck, tests and build |
| `.claude/` | Local preview config for Claude Code |

Not in git (see [`.gitignore`](.gitignore)): raw data under `ml/data/`, model weights (`ml/artifacts/models/`, `*.pt`), real photos and Lens candidate images, and `.env`. Matcher weights are meant for a public HF Hub repo; its name is still TBD in [`docs/decisions.md`](docs/decisions.md). Contributor rules: [`CLAUDE.md`](CLAUDE.md), [`docs/contracts.md`](docs/contracts.md).

## Team

| Name | Stream | Owned |
|---|---|---|
| Sidharth (Sid) Nambiar | A: Vision ML | Matching dataset, matcher training, offline evaluation |
| Armaghan Alvi | B: Evaluation & Language ML | Real-photo labeling and live evaluation, review-helpfulness model, Cloud Run deployment |
| Eashaan Yadav | C: Backend | Backend and search integration |
| Shrihan Chourikar | D: Frontend & Demo | Frontend and demo experience |

## Acknowledgements & sources

- **Data:** [Amazon Reviews 2023](https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023) (McAuley Lab): Hou et al., "Bridging Language and Items for Retrieval and Recommendation", [arXiv:2403.03952](https://arxiv.org/abs/2403.03952), 2024.
- **Models:** [SigLIP 2](https://arxiv.org/abs/2502.14786) (`google/siglip2-base-patch16-224`), [ResNet-50](https://arxiv.org/abs/1512.03385) (torchvision ImageNet weights), [DistilBERT](https://arxiv.org/abs/1910.01108) (`distilbert-base-uncased`). Optional detector: Ultralytics YOLO26 (not used in the live app).
- **Search:** [SerpApi](https://serpapi.com) for Google Lens and Google Shopping.
- Built for an ML bootcamp hackathon.
