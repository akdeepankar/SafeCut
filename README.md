# SafeCut Backend

> **SafeCut** is an agentic video adaptation platform that creates audience-appropriate versions of videos while preserving narrative intent.

---

## Tech Stack

- **Python 3.10+** (FastAPI, Pydantic v2, `pydantic-settings`)
- **Google ADK & Gemini on Google Cloud Vertex AI** (Multimodal scene understanding & agentic workflows via Application Default Credentials)
- **Google Cloud Speech-to-Text** (Accurate speech recognition with word-level timestamps)
- **Google Cloud Firestore** (Operational source of truth for video states, transcripts, and scenes)
- **ClickHouse Cloud** (Analytical and searchable movie-memory layer for agentic narrative context)
- **FFmpeg & yt-dlp** (Visual shot detection, frame extraction, 16kHz mono audio normalization, and processing)
- **Cloud Run Compatible** (Stateless, async APIs with container probes)

---

## Architecture & Agent Pipeline

SafeCut maintains clear separation between operational persistence and analytical agent memory:

```
YouTube Video
     │
     ▼
[VideoIntakeAgent]
     │
     ├─► Captions / Google Cloud Speech-to-Text
     │
     ▼
Google Cloud Firestore (Operational Source of Truth)
     │
     ▼
[SceneUnderstandingAgent]
     │
     ├─► Multimodal Gemini Scene Analysis & Boundary Merging
     │
     ▼
Google Cloud Firestore (Structured Scenes)
     │
     ▼
[MovieIndexingService]
     │
     ▼
ClickHouse Cloud (Analytical / Searchable Movie-Memory)
     │
     ▼
[MovieContextService] ──► Google ADK Agent Tools
```

---

## Getting Started

### 1. Prerequisites

- Python 3.10+
- FFmpeg installed and available in PATH (`brew install ffmpeg` on macOS)
- Google Cloud Vertex AI authentication configured via ADC:
  ```bash
  gcloud auth application-default login
  ```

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

Ensure your ClickHouse Cloud credentials in `.env`:
```env
CLICKHOUSE_HOST=tlr5njnac8.asia-northeast1.gcp.clickhouse.cloud
CLICKHOUSE_PORT=8443
CLICKHOUSE_USER=default
CLICKHOUSE_PASSWORD=your_password_here
CLICKHOUSE_DATABASE=default
CLICKHOUSE_SECURE=True
```

### 3. Run Locally

```bash
uvicorn app.main:app --reload
```

- **Interactive API Documentation (Swagger):** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`

---

## API Endpoints

### 1. Import Video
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

### 2. Transcribe Video (Execute `VideoIntakeAgent`)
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

### 3. Get Full Normalized Transcript
- **Endpoint:** `GET /api/videos/{video_id}/transcript`

### 4. Analyze Scenes (Execute `SceneUnderstandingAgent`)
- **Endpoint:** `POST /api/videos/{video_id}/analyze-scenes?force=false`
- **Response (`200 OK`):**
  ```json
  {
    "video_id": "vid_8c7b5c34149d",
    "status": "scenes_analyzed",
    "scene_count": 4
  }
  ```

### 5. Get Structured Scenes
- **Endpoint:** `GET /api/videos/{video_id}/scenes`

### 6. Index into ClickHouse Movie Memory
- **Endpoint:** `POST /api/videos/{video_id}/index?force=true`
- **Response (`200 OK`):**
  ```json
  {
    "video_id": "vid_8c7b5c34149d",
    "status": "indexed",
    "transcript_segments_indexed": 42,
    "scenes_indexed": 4
  }
  ```

### 7. Movie Context & Analytical Search APIs
- **Surrounding Scene Context:** `GET /api/videos/{video_id}/context/scenes/{scene_id}?context_size=2`
- **Full-Text Scene Search:** `GET /api/videos/{video_id}/context/search?q=dream&limit=20`
- **Character Scene History:** `GET /api/videos/{video_id}/characters/{character_name}/scenes?limit=20`
- **Timeline Range Query:** `GET /api/videos/{video_id}/context/range?start_ms=0&end_ms=15000`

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
      "clickhouse": "connected",
      "vertex_ai": "configured"
    },
    "timestamp": "2026-08-26T04:30:00Z"
  }
  ```

---

## Running Tests

Execute the full unit and integration test suite:

```bash
pytest -v
```
