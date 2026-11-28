# Processor setup (Windows / Linux)

Only process YouTube content you own or have permission to reuse, and follow platform terms.

1. Install Python 3.11+, FFmpeg/ffprobe, and yt-dlp (requirements include yt-dlp). Ensure FFmpeg binaries are on PATH.
2. In this repository run:

```bash
cd processor
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8000
```

3. Open the public Cloudflare dashboard and enter your reachable processor URL in **Processor settings**. `http://127.0.0.1:8000` may be blocked from an HTTPS page by browser private-network / mixed-content restrictions. For remote use expose the local processor through an authenticated HTTPS tunnel, set `ALLOWED_ORIGIN` to your Worker domain and secure your processor from public access. Don't expose the unprotected processor directly to the internet.
4. For local end-to-end testing, run the UI locally with `npx wrangler dev` (HTTP localhost) or configure a private HTTPS endpoint for the processor.

First transcription downloads a model. CPU-only rendering an hour-long video may take a long time. Captions require FFmpeg with libass support. Generated clips are center-cropped, not face tracked. Ranking uses transcript keywords and density, not an ML virality predictor. Job state is in memory and resets after process restarts. Limit concurrent requests; intended for one trusted user, not public production.

Environment variables: `WHISPER_MODEL=base`, `WHISPER_DEVICE=cpu`, `CLIP_DATA_DIR=./clip_data`, `ALLOWED_ORIGIN=https://your-worker.workers.dev`.
