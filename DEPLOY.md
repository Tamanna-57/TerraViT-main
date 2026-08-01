# Deploying TerraViT to Render

Two services: a Dockerised FastAPI + PyTorch backend, and the Next.js frontend.

## Before you start: instance sizing

`SatViT_V2.pt` is ~348 MiB (~91M float32 parameters). Peak memory during load is
roughly **1 GB**, plus ~300 MB for the PyTorch runtime.

| Render plan | RAM | Works? |
|---|---|---|
| Free | 512 MB | No — OOM-killed |
| Starter | 512 MB | No — OOM-killed |
| **Standard ($25/mo)** | **2 GB** | **Yes** |

There is no free tier on Render that fits this model. The blueprint pins the
backend to `standard` for this reason.

The frontend is a normal Next.js app and runs fine on `starter` ($7/mo), or on
Vercel's free tier if you would rather split it (see the end of this doc).

---

## Step 1 — Host the model weights

`*.pt` is gitignored, so the checkpoint is not in the repo and must be fetched
at runtime. Put it in a Hugging Face **model** repo — model file hosting is
completely independent of Spaces compute, so this works even with the Space
paused on quota.

```bash
# From wherever SatViT_V2.pt lives locally
pip install huggingface_hub
hf auth login          # use a fresh token; older CLIs: huggingface-cli login

hf repo create terravit-weights --repo-type model
hf upload Tamanna-57/terravit-weights SatViT_V2.pt SatViT_V2.pt --repo-type model
```

Keep the repo **public** and you can skip `HF_TOKEN` entirely. If you make it
private, set `HF_TOKEN` in Render to a read-scoped token.

Alternative: host the file anywhere that serves a direct HTTPS download (S3, R2,
Backblaze) and set `WEIGHTS_URL` instead of `HF_WEIGHTS_REPO`.

## Step 2 — Push the code

```bash
git push -u origin claude/hugging-face-mcp-server-tr7hkr
```

Merge to `main` if you want Render's `autoDeploy` tracking your default branch.

## Step 3 — Create the services

In the Render dashboard: **New → Blueprint**, select this repository. Render
reads `render.yaml` and proposes both services. It will prompt for the env vars
marked `sync: false`:

| Variable | Service | Value |
|---|---|---|
| `HF_WEIGHTS_REPO` | backend | `Tamanna-57/terravit-weights` |
| `HF_TOKEN` | backend | only if the model repo is private |
| `ALLOWED_ORIGINS` | backend | leave blank for now — Step 4 |
| `NEXT_PUBLIC_API_BASE_URL` | frontend | leave blank for now — Step 4 |

Apply. The backend image build takes ~5–10 minutes (PyTorch is large).

## Step 4 — Wire the two services together

You have a chicken-and-egg problem: each service needs the other's URL, and
neither URL exists until after the first deploy. So do it in this order.

1. After the first deploy, copy both URLs from the dashboard — they look like
   `https://terravit-backend.onrender.com` and
   `https://terravit-frontend.onrender.com`.
2. On **terravit-backend**, set:
   `ALLOWED_ORIGINS=https://terravit-frontend.onrender.com`
   (comma-separate to add more, e.g. a Vercel preview domain. No trailing slash.)
3. On **terravit-frontend**, set:
   `NEXT_PUBLIC_API_BASE_URL=https://terravit-backend.onrender.com`
4. **Redeploy the frontend.** This is not optional and it is the step people
   miss: `NEXT_PUBLIC_*` variables are inlined into the client bundle at build
   time, so changing the value without rebuilding does nothing.

## Step 5 — Verify

```bash
curl https://terravit-backend.onrender.com/health
# {"status":"ok","model_loaded":true,"device":"cpu"}

curl -X POST https://terravit-backend.onrender.com/risk/score \
  -H 'Content-Type: application/json' \
  -d '{"lat":28.6139,"lon":77.2090}'

curl -X POST https://terravit-backend.onrender.com/predict/image \
  -F 'file=@some_satellite_image.png'
```

`model_loaded` may be `false` for the first ~60s after a deploy while the
background warmup downloads and loads the checkpoint. `/predict/image` will
still work — it loads the model on demand if warmup has not finished.

---

## What changed for Render, and why

- **Lazy model loading** (`main.py`). Uvicorn runs lifespan startup *before* it
  binds the listening socket, so the old `@app.on_event("startup")` synchronous
  `terravit_model.load()` would have held the port closed for 30–60s while the
  checkpoint downloaded and loaded — past Render's port-detection window,
  failing the deploy. Loading is now lazy, with an opt-in background warmup
  (`WARMUP_ON_START`) that never blocks the socket.
- **Weights fetched at runtime** (`weights.py`). The checkpoint is gitignored
  and too large for a normal git push. Downloaded on first use from a HF model
  repo or a direct URL, written via a temp file so an interrupted download
  cannot leave a truncated checkpoint.
- **Persistent disk** (`render.yaml`). Render's filesystem is ephemeral; the
  2 GB disk at `/var/weights` means the checkpoint downloads once instead of on
  every cold start.
- **Peak-memory reduction** (`terravit_model.py`). The `state_dict` is deleted
  and garbage-collected immediately after `load_state_dict`, so RSS peaks near
  one copy of the weights rather than two.
- **Single uvicorn worker** (`Dockerfile`). Each worker loads its own copy of
  the model; two workers would roughly double RSS and OOM a 2 GB instance. Scale
  with Render instances, not workers.
- **Configurable CORS** (`main.py`). Origins now come from `ALLOWED_ORIGINS`.
  The previous `allow_origins=["*"]` combined with `allow_credentials=True` is
  rejected by browsers per the CORS spec — a wildcard origin and credentialed
  requests are mutually exclusive — so credentials are only enabled when the
  origins are explicit.
- **Frontend API base URL** (`frontend/lib/api.ts`). Was hardcoded to
  `http://localhost:8000` in `ChangeDetectSection.tsx` and `Climate.tsx`; now
  read from `NEXT_PUBLIC_API_BASE_URL`.

## Cheaper alternatives

If $25/mo for the backend is the sticking point:

- **Frontend on Vercel (free), backend on Render Standard.** Drops you to
  $25/mo. Set `NEXT_PUBLIC_API_BASE_URL` in Vercel's project settings and add
  the Vercel domain to `ALLOWED_ORIGINS`. Delete the `terravit-frontend`
  service from `render.yaml`.
- **Fly.io.** A 2 GB `shared-cpu-1x` machine is roughly $10–12/mo, and
  `fly scale count 0` / autostop means you only pay while it is serving. The
  Dockerfile works unmodified.
- **Quantise or prune the checkpoint.** Converting to float16 halves the
  checkpoint to ~174 MiB and could bring peak RSS under 512 MB, putting Starter
  in reach. This changes numerical output, so validate predictions before
  relying on it.
- **Fix the Hugging Face quota.** Spaces CPU Basic is free and 16 GB. Your Space
  is blocked by an account entitlement of `limit=0`, not by anything in this
  code — see the support path discussed separately. That remains the cheapest
  option if HF resolves it.
