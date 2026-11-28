# ClipForge — AI Viral Clip Studio

Phase 1 + Phase 2 prototype, deployed as a Cloudflare Worker.

**Dashboard:** https://aiviralclipstool.harshrathore1640.workers.dev

## Features

- Paste a YouTube URL for a video you own or are authorized to reuse
- Generate up to twelve 30- or 60-second highlight candidates
- Rank clips via transcript-based heuristic scoring (not proven virality prediction)
- Speech-to-text with Faster Whisper and burned-in subtitles
- Center crop to vertical 1080x1920 MP4 and download each clip
- No paid AI APIs required for the local CPU processor

## Architecture

- `src/worker.js` — Cloudflare-hosted web dashboard
- `processor/main.py` — local Python FastAPI video processing backend (FFmpeg, yt-dlp, faster-whisper)
- `wrangler.toml` — Cloudflare Worker deployment settings

### Important: deployment versus processing

The hosted dashboard works without the processor, **but video generation does not**. A Cloudflare Free Worker does not have the CPU/memory environment needed for this hour-long video transcription and rendering pipeline. Run the processor locally or on your own compute and connect it through a **secured HTTPS tunnel**, configuring `ALLOWED_ORIGIN` to the deployed dashboard. See [processor setup](processor/README.md). The local API is deliberately not configured as a publicly accessible service and has no built-in authentication; restrict access at tunnel/proxy before using remotely.

## Deploy frontend

```sh
npm install
npm run deploy
```

## Limitations / next work

- End-to-end processing and automatic browser-to-localhost connection remain unverified. Browser private-network and HTTPS rules can block direct local HTTP processor calls.
- The current ranking method uses transcript keywords and sentence density, not advanced multimodal viral scoring.
- Captions depend on actual speech and Whisper accuracy. Background music-only video may produce poor output.
- Cropping centers video, without gameplay/face tracking.
- Processor jobs run in-memory, without persistence, auth, progress isolation or concurrent job limits. For trusted personal beta testing only; do not expose it publicly without authentication, quotas and resource constraints.
- YouTube access/download may fail depending on video restrictions and platform terms.

## Responsible use

Only import, edit, and republish videos for which you have permission; follow YouTube and other platforms' terms and applicable rights.
