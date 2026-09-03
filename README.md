# SafeCut Backend

> **SafeCut** is an agentic video adaptation platform that creates audience-appropriate versions of videos while preserving narrative intent.

---

## Tech Stack

- **Python 3.10+** (FastAPI, Pydantic v2, `pydantic-settings`)
- **Parallel Search API (`parallel-web`)** (Live web research for regional content rating policies, certification guidelines, and broadcast standards)
- **Google GenAI & Gemini on Google Cloud Vertex AI** (Multimodal video understanding, narrative arc extraction, policy synthesis, and agentic workflows)
- **Google Cloud Speech-to-Text** (Accurate speech recognition with word-level timestamps)
- **Google Cloud Firestore** (Operational source of truth for video states, transcripts, scenes, detections, market policies, and execution jobs)
- **FFmpeg & yt-dlp** (Visual shot detection, frame extraction, 16kHz mono audio normalization, and media processing)
- **Cloud Run Compatible** (Stateless, async APIs with container probes)

---

## Architecture & Agent Pipeline

SafeCut uses a multi-agent pipeline combining live web policy research, multimodal video understanding, and adaptation planning:

```
YouTube Video / Media Source
     │
     ▼
[VideoIntakeAgent]
     │
     ├─► Captions / Google Cloud Speech-to-Text (Word-level timestamps)
     │
     ▼
Google Cloud Firestore (Transcripts & Video Metadata)
     │
     ├────────────────────────────────────────┐
     ▼                                        ▼
[MarketPolicyResearchAgent]             [SafecutVideoUnderstandingAgent]
     │                                        │
     ├─► Parallel Search API (Live Web)       ├─► Multimodal Gemini Analysis
     │   (CBFC, MPA, BBFC, IMDA, etc.)        │   (Visual frames + audio + transcript)
     │                                        │
     ├─► Gemini Policy Synthesis              │
     │                                        │
     ▼                                        ▼
Market Policy Rules ────────────────────► Scene & Content Detections
(Severity, Actions, Citations)                │
                                              ▼
                                    [AdaptationPlannerAgent]
                                              │
                                              ├─► Visual & Audio Adaptation Plan
                                              │   (Bleep, Blur, Cut, Voice Replace, Veo)
                                              │
                                              ▼
                                    [Rendering & Execution Engine]
                                              │
                                              ▼
                                    Adapted Video Output
```

---

## Parallel Search for Market Policy Research

SafeCut integrates the **Parallel Search API** (`parallel-web`) to dynamically retrieve and synthesize regional content adaptation policies:

- **Live Regulatory Intelligence**: Queries real-time regulatory body rules and classification guidelines across global jurisdictions (such as India CBFC, US MPA/CARA, UK BBFC, Singapore IMDA, Australia ACB, Germany FSK, France CNC, and Japan Eirin).
- **Authoritative Domain Ranking**: Prioritizes verified government and regulatory sources (`.gov`, `.gov.in`, `.gov.uk`, `cbfcindia.gov.in`, `bbfc.co.uk`, `classification.gov.au`, etc.) for high-confidence compliance guidance.
- **Multimodal Policy Synthesis**: Gemini processes retrieved search excerpts and generates structured `MarketPolicyRule` definitions categorized by content type (sexual content, violence, profanity, drugs, cultural sensitivity) with recommended actions (`ALLOW`, `REVIEW`, `ADAPT`, `REDUCE`, `REMOVE`).
- **Traceable Citations**: Retains source URLs, domain metadata, and excerpt citations linked directly to every policy rule for auditability.
- **Cached Research Lifecycle**: Stores synthesized market policies in Firestore with configurable TTL (`POLICY_RESEARCH_TTL_HOURS`) to minimize redundant queries.

---

## Getting Started

### 1. Prerequisites

- Python 3.10+
- FFmpeg installed and available in PATH (`brew install ffmpeg` on macOS)
- Google Cloud Vertex AI authentication configured via ADC:
  ```bash
  gcloud auth application-default login
  ```
- Parallel Search API Key for market policy research

### 2. Environment Setup

```bash
# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

Create your local `.env` configuration:

```bash
cp .env.example .env
```

Configure key environment variables in `.env`:
```env
# Google Cloud & Vertex AI Gemini
GOOGLE_CLOUD_PROJECT=your-project-id
GOOGLE_CLOUD_LOCATION=global
GEMINI_MODEL=gemini-3.5-flash

# Parallel Search API
PARALLEL_API_KEY=your_parallel_api_key_here
POLICY_RESEARCH_TTL_HOURS=24

# Firestore Database
FIRESTORE_DATABASE=(default)
```

### 3. Run Locally

```bash
uvicorn app.main:app --reload
```

- **Interactive API Documentation (Swagger):** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`

---

## API Endpoints

### 1. Market Policy Research (Parallel Search)
- **Endpoint:** `POST /api/policies/research`
- **Request Body:**
  ```json
  {
    "country": "India",
    "release_type": "theatrical",
    "audience": "family"
  }
  ```
- **Response (`200 OK`):**
  ```json
  {
    "policy_id": "pol_7a8b9c1d2e3f",
    "country": "India",
    "release_type": "theatrical",
    "audience": "family",
    "summary": "Content policy aligned with CBFC guidelines for family audiences.",
    "rules": [
      {
        "category": "PROFANITY",
        "guidance": "Strong expletives and vulgar language must be muted or replaced.",
        "severity": "high",
        "recommended_action": "REPLACE",
        "confidence": 0.95,
        "source_ids": ["src_cbfc_01"]
      }
    ],
    "sources": [
      {
        "source_id": "src_cbfc_01",
        "title": "CBFC Certification Guidelines",
        "url": "https://www.cbfcindia.gov.in/main/guidelines.php",
        "domain": "cbfcindia.gov.in",
        "is_authoritative": true,
        "relevance_score": 0.98
      }
    ],
    "status": "ready"
  }
  ```

- **Get Policy by ID:** `GET /api/policies/{policy_id}`

### 2. Import Video
- **Endpoint:** `POST /api/videos/import`
- **Request Body:**
  ```json
  {
    "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
  }
  ```
- **Response (`201 Created`):**
  ```json
  {
    "video_id": "vid_8c7b5c34149d",
    "source": "youtube",
    "source_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "title": "Rick Astley - Never Gonna Give You Up (Official Video)",
    "duration_ms": 213000,
    "thumbnail_url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
    "status": "imported"
  }
  ```

### 3. Transcribe Video (`VideoIntakeAgent`)
- **Endpoint:** `POST /api/videos/{video_id}/transcribe?force=false`
- **Response (`200 OK`):**
  ```json
  {
    "video_id": "vid_8c7b5c34149d",
    "status": "transcribed",
    "language": "en",
    "method": "captions",
    "segment_count": 42
  }
  ```

### 4. Get Full Normalized Transcript
- **Endpoint:** `GET /api/videos/{video_id}/transcript`

### 5. Multimodal Video Understanding (`SafecutVideoUnderstandingAgent`)
- **Endpoint:** `POST /api/videos/{video_id}/analyze-scenes?force=false`
- **Response (`200 OK`):**
  ```json
  {
    "video_id": "vid_8c7b5c34149d",
    "status": "scenes_analyzed",
    "scene_count": 4
  }
  ```

### 6. Structured Scenes & Detections
- **Endpoint:** `GET /api/videos/{video_id}/scenes`

### 7. Adaptation Planning & Execution (`AdaptationPlannerAgent`)
- **Plan Adaptation:** `POST /api/videos/{video_id}/adapt`
- **Render Video:** `POST /api/renders`
- **Visual Specifications:** `POST /api/visual-specs`

### 8. Health Check
- **Endpoint:** `GET /health` or `GET /api/health`
- **Response (`200 OK`):**
  ```json
  {
    "status": "ok",
    "app": "SafeCut",
    "version": "0.1.0",
    "environment": "development",
    "services": {
      "firestore": "connected",
      "vertex_ai": "configured"
    },
    "timestamp": "2026-09-03T12:00:00Z"
  }
  ```

---

## Running Tests

Execute the test suite:

```bash
pytest -v
```
