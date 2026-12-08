# SnapShop: one container, FastAPI serves the built frontend + the live pipeline (zero-shot SigLIP 2).
# Built by Cloud Build via `gcloud run deploy --source .` (see stream_b_breakdown_4_deploy.md).

# ---- Stage 1: build the frontend (VITE_USE_MOCKS is baked in at build time) ----
FROM node:22-slim AS web
WORKDIR /build
COPY shared/ shared/
COPY frontend/package.json frontend/package-lock.json frontend/
RUN cd frontend && npm ci
COPY frontend/ frontend/
ENV VITE_USE_MOCKS=false
RUN cd frontend && npm run build

# ---- Stage 2: Python backend + SigLIP weights baked into the image ----
FROM python:3.14-slim
WORKDIR /app
ARG TORCH_VERSION=2.15.0
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.hf \
    OMP_NUM_THREADS=2

# Dependencies first (better layer reuse)
COPY backend/requirements.txt backend/requirements-deploy.txt backend/
RUN pip install -r backend/requirements.txt
# CPU-only torch from the PyTorch index (the PyPI Linux wheel pulls GBs of CUDA libraries).
# torchvision is left unpinned so pip picks the build that matches the pinned torch.
RUN pip install --index-url https://download.pytorch.org/whl/cpu "torch==${TORCH_VERSION}" torchvision
RUN pip install -r backend/requirements-deploy.txt

# App code + built frontend
COPY . .
COPY --from=web /build/frontend/dist frontend/dist

# Download SigLIP 2 into the image AND run one forward pass, so a broken model setup fails the BUILD, not the demo.
RUN python -c "from PIL import Image; from ml.src.embed import embed_images; \
e = embed_images([Image.new('RGB', (224, 224), 'white'), Image.new('RGB', (224, 224), 'black')], 'siglip2'); \
print('siglip ok', tuple(e.shape))"

# Runtime settings (SERPAPI_KEY is NOT here; it's set with --set-env-vars at deploy time)
ENV HF_HUB_OFFLINE=1 \
    USE_MOCK_RESPONSE=false \
    MATCHER_BACKEND=siglip \
    DETECTOR=none \
    DEMO_CACHED=false

EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
