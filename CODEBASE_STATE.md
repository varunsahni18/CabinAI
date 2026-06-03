# CabinAI — Codebase State Reference

> **Purpose:** This file is the ground-truth architecture reference for new sessions.
> It describes every component, its current implementation status, known bugs, and the
> data contracts between them.  Update it whenever a feature is completed or a bug is fixed.
>
> **Last updated:** 2026-06-03 (session 6 — Phase 2 deliverables, unified cockpit, Tab 4 merged into Tab 1)

---

## 1. Repository Layout

```
cabinai/
├── backend/                     Python 3.12 (.venv312) · Flask 3.0
│   ├── server.py                15 REST/SSE endpoints (entry point: .\run.ps1 or python backend/server.py)
│   ├── config.py                All env-var config (load_dotenv) — includes LOCAL_WHISPER_ENABLED, LOCAL_TTS_ENABLED
│   ├── agents/
│   │   ├── agent5_proactive.py  Fatigue forecast — AIC100 Qwen3-VL-32B (VLM image support)
│   │   ├── agent6_complex.py    Complex query + coaching — AIC100 gpt-oss-20b
│   │   ├── agent7_rag.py        Local RAG — BGE-small-en ONNX (onnxruntime + tokenizers) + ChromaDB persistent (cabin_rag.db)
│   │   ├── session_buffer.py    Temporal frame compressor (int8 keypoints, <32 KB)
│   │   ├── local_whisper.py     Distil-Whisper STT via HuggingFace transformers (CPU fallback)
│   │   └── local_tts.py         Kokoro-ONNX TTS → pyttsx3 fallback (models/kokoro-v1.0.onnx)
│   └── orchestrator/
│       ├── zeroclaw_bus.py      Pub/sub state bus (thread-safe singleton `bus`)
│       └── query_router.py      Rule-based Agent4/6 routing (<1 ms)
│
├── frontend/                    Vanilla JS · HTML5 · no build step
│   ├── index.html               3-tab SPA (Tab 1 = Unified Cockpit: Driver Cam + Drive Sim side-by-side)
│   ├── css/cabin_ai.css         Dark theme + cockpit/game styles (day/night cityscape)
│   └── js/
│       ├── agents/
│       │   ├── agent1_perception.js   FaceMesh + Hands + emotion detection + getLatestJpeg()
│       │   ├── agent2_gesture.js      Geometry classifier (landmark distances)
│       │   ├── agent3_speech.js       MediaRecorder → Flask → AIC100/local Whisper + audio feedback
│       │   └── agent4_llm.js          SSE streaming from /api/agent4/generate
│       ├── api/agent5_client.js       Agent5/6/7 REST wrappers + VLM frame support
│       ├── game/
│       │   └── driving_game.js        Gachibowli/ORR first-person driving game (DrivingGame class)
│       ├── orchestrator/
│       │   ├── zeroclaw_bus.js        JS mirror of backend bus (SSE subscriber)
│       │   └── query_router.js        JS mirror of routing rules
│       └── ui/
│           ├── alert_audio.js         Web Audio API beeps/chimes
│           ├── hud_renderer.js        Tab 1 metric bars + alerts + audio triggers
│           └── health_monitor.js      Tab 3 NPU health + agent status cards
│
├── models/                      All model files stored here
│   ├── kokoro-v1.0.onnx         Kokoro TTS ONNX (318 MB) — used by local_tts.py
│   ├── voices.bin               Kokoro voice embeddings (28 MB)
│   ├── bge_small_en/            BGE-small-en ONNX model files — used by agent7_rag.py
│   ├── melotts_en-voice_ai-*/   MeloTTS-EN QNN .bin files (Snapdragon X Elite)
│   │   ├── encoder.bin, flow.bin, decoder.bin, bert_wrapper.bin
│   │   ├── t5_encoder.bin, t5_decoder.bin
│   │   ├── bert_en_tokenizer.bin, bert_normalizer.bin
│   │   └── config.json, metadata.json
│   └── distil_whisper_x_elite/  (created after running scripts/export_models.py)
│
├── .venv312/                    Python 3.12 ARM64 venv — has qai-hub, qai-hub-models, pytest, pip_system_certs
│   └── Scripts/python.exe       Use for qai-hub export + production server
│
├── tests/                       pytest — 74 Python + 16 browser tests, all passing (.venv312)
├── scripts/
│   ├── export_models.py         Export Distil-Whisper via qai-hub (run with .venv312)
│   ├── setup_python312_venv.py  Automated venv setup (legacy — venv already created)
│   ├── simulate_fleet.py        5-vehicle fleet telemetry simulator
│   └── run_benchmarks.py
├── run.ps1                      PowerShell launcher — uses .venv312 automatically
├── cabin_rag.db                 ChromaDB persistent RAG database (created on first run)
└── .env                         API keys + model paths (NEVER commit) — QGENIE_ENABLED=true, QGENIE_API_KEY set
```

---

## 2. Agent Inventory

| ID | Name | Tier | Model | Location | Status |
|---|---|---|---|---|---|
| A1 | Perception / DMS | Edge | MediaPipe FaceMesh 468-pt | Browser WASM | ✅ Working + emotion detection |
| A2 | Gesture Control | Edge | MediaPipe Hands 21-pt + geometry | Browser WASM | ✅ Working (gesture detection fixed) |
| A3 | Speech / STT | Edge→Cloud | Whisper-Large-V3-Turbo on AIC100 | Flask proxy | ✅ Working + audio feedback |
| A4 | Fast Edge LLM | Edge | QWEN 7B INT4 (Ollama) → QGenie claude-4-5-sonnet fallback | Flask SSE | ✅ Working (QGenie streaming fallback when Ollama offline) |
| A5 | Proactive Intel | Cloud | Qwen3-VL-32B on AIC100 | Flask + AIC100 | ✅ Working (VLM frames + QGenie fallback) |
| A6 | Complex Query + Coach | Cloud | gpt-oss-20b on AIC100 | Flask + AIC100 | ✅ Working (QGenie fallback) |
| A7 | Local RAG | Edge | BGE-small-en ONNX (onnxruntime + tokenizers) + ChromaDB | Flask Python | ✅ Working (no torch, persistent DB, Hyderabad corpus) |

---

## 3. Data Flow

```
Browser camera
  └─ Agent1Perception.init()
       ├─ FaceMesh → _onFaceResults() → bus.publish('PERCEPTION_UPDATE', metrics+emotion)
       └─ Hands   → _onHandResults() → Agent2Gesture.onHandResults()
                                             └─ _classify(lm) → bus.publish('GESTURE_ACTION')
                                                                      └─ DrivingGame controls

Browser mic
  └─ Agent3Speech.toggle() — plays audio beep on start/stop
       └─ MediaRecorder(WebM/opus)
            └─ POST /api/agent3/transcribe (Flask)
                 └─ AIC100 Whisper (or QGenie fallback or Web Speech fallback)
                      └─ transcript → bus.publish('STT_RESULT')
                           └─ routeQuery() → AGENT4 or AGENT6

AGENT4 path: POST /api/agent4/generate → SSE tokens → hud_renderer + speakResponse (MeloTTS/speechSynthesis)
  Primary: Ollama qwen2:7b local
  Fallback: QGenie claude-4-5-sonnet streaming (QGENIE_ENABLED=true, Ollama offline)

AGENT6 path: POST /api/agent6/query → JSON response → hud_renderer + speakResponse

Background (every 5 min):
  POST /api/agent5/sync (+ latest_frame_b64 JPEG) → AIC100 Qwen3-VL-32B
    → bus.publish('FATIGUE_FORECAST')
    → DrivingGame._highlightRestStop(recommended_rest)
    → playRestStopChime() + speakResponse(alert)

Tab 2 RAG:
  POST /api/agent7/query → BGE-small-en ONNX embed → ChromaDB cosine search
    → if confidence<0.55 → escalate to Agent6

SSE streams:
  GET /api/events → all bus events → zeroclaw_bus.js (frontend) → subscribers
  GET /api/fleet/events → fleet telemetry → fleet dashboard

Driving Game (Tab 1 unified cockpit — Gachibowli/ORR):
  DrivingGame.start() → requestAnimationFrame loop
    → arrow key controls (first-person perspective)
    → 17 real Hyderabad landmarks rendered
    → NPC traffic, parking/urban/emergency zones
    → day/night cityscape + driver cam side-by-side in cockpit
    → physics update (speed/RPM/fuel/temp/distance)
    → GAME_ALERT → bus.publish → playAlertBeep + speakResponse
    → dashboard canvas render (gauges) @ 30 FPS
```

---

## 4. ZeroClaw Bus State Schema

```python
# backend/orchestrator/zeroclaw_bus.py — BusState
attention_score:       float  # 0-1 (1=fully alert)
drowsiness_score:      float  # 0-1 (>0.7 triggers safety pre-emption)
drowsiness_flag:       bool
ear:                   float  # eye aspect ratio (0.20 = eye closed)
perclos:               float  # % frames eye closed over 60s window
blink_freq:            float  # blinks per minute (normal 12-20)
fatigue_forecast:      float  # from Agent 5 (0-1, T+15 min)
forecast_confidence:   float
recommended_rest:      str    # e.g. "HITEC City, 2km"
route_complexity:      str    # "low|medium|high_curvature"
driver_fatigue_state:  float
fatigue_forecast_t15:  float
agent7_escalate:       bool   # set when Agent7 conf < CONFIDENCE_THRESHOLD
npu_status:            str    # "nominal|degrading|critical"
npu_temp_c:            float
npu_ber:               float
npu_latency_dev_ms:    float
network_state:         str    # "online|offline"
battery_level:         float
session_events:        list   # last 50 events
last_sync_ts:          float  # unix timestamp of last Agent5 sync
next_sync_in_s:        float  # countdown to next sync (decremented by SYNC_TICK)
proactive_alert_msg:   str
proactive_alert_urgency: str  # "advisory|warning|critical"
# Driving simulator state (sim ↔ app linkage — added session 4)
game_speed:        float   # km/h
game_rpm:          float
game_location:     str     # current segment name (e.g. "ORR Highway")
game_segment_type: str     # parking|urban|highway|tunnel|emergency|gas|rest
game_engine_temp:  float   # 0-1 (>0.85 → critical TEMP alert)
game_fuel:         float   # 0-1 (<0.15 → low-fuel warning)
game_oil_pressure: float   # 0-1 (<0.4 → critical OIL alert)
game_battery:      float   # 0-1 (<0.5 → BATT warning)
game_distance_km:  float
game_paused:       bool
```

JS-only events:
```
GAME_ALERT  { type, msg, severity }  — from DrivingGame when fault/drowsiness/speeding/tunnel
GAME_STATE  { game_speed, game_rpm, game_location, game_engine_temp, ... }
            — published every 500 ms; forwarded to backend → bus state → Agent 4 prompt
GESTURE_DETECTED  { gesture, action }
GESTURE_ACTION    { gesture, action, label }
```

---

## 5. API Endpoints

| Method | Path | Agent | Auth |
|---|---|---|---|
| GET | `/api/health` | — | none |
| GET | `/api/state` | — | none |
| POST | `/api/state/update` | A1 frontend | none |
| POST | `/api/buffer/frame` | A1 frontend | none |
| POST | `/api/agent3/transcribe` | A3 | QAIC_API_KEY |
| POST | `/api/agent4/generate` | A4 | none (local/QGenie) |
| POST | `/api/agent5/sync` | A5 | QAIC_API_KEY |
| POST | `/api/agent6/query` | A6 | QAIC_API_KEY |
| POST | `/api/agent6/coaching` | A6 | QAIC_API_KEY |
| POST | `/api/agent7/query` | A7 | none |
| GET | `/api/events` | bus | none |
| POST | `/api/tts/speak` | MeloTTS | QAIC_API_KEY |
| POST | `/api/fleet/update` | fleet | none |
| GET | `/api/fleet/state` | fleet | none |
| GET | `/api/fleet/events` | fleet SSE | none |

---

## 6. Configuration Variables (backend/config.py)

| Variable | Default | Purpose |
|---|---|---|
| `HYDRA_BASE_URL` | `https://dev.apigwx-op.qualcomm.com/aips/sparq/api/v1` | AIC100 gateway |
| `APIGEE_TOKEN` | (shared) | Qualcomm SparQ tenant token |
| `QAIC_API_KEY` | `""` | Personal AIC100 key — empty = mock mode |
| `MODEL_AGENT5` | `qwen3_vl_32b_instruct` | |
| `MODEL_AGENT6` | `gpt-oss-20b` | |
| `MODEL_STT` | `openai/whisper-large-v3-turbo` | |
| `AGENT4_BACKEND` | `ollama` | `ollama`/`mock`/`genie` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | |
| `OLLAMA_MODEL` | `qwen2:7b` | |
| `QGENIE_ENABLED` | `false` | Enable QGenie SDK fallback for A3/A4/A5/A6 |
| `QGENIE_API_KEY` | `""` | QGenie key — set in .env |
| `QGENIE_ENDPOINT` | `https://qgenie-chat.qualcomm.com/v1` | |
| `QGENIE_MODEL` | `anthropic::claude-4-5-sonnet` | |
| `FLASK_PORT` | `5000` | |

---

## 7. Known Bugs

### A2 — Gesture not detected reliably
**Fix applied (2026-06-02):**
- Lowered `minDetectionConfidence` to 0.5 and `minTrackingConfidence` to 0.5.
- Thumb threshold loosened from ±0.1 to ±0.05.
- Gate moved: now fires GESTURE_DETECTED always; GESTURE_ACTION only when attention ≥ 0.4.

### A3 — Mic not capturing / not transcribing / no voice response
**Fixes applied (2026-06-02):**
1. Removed `sampleRate` constraint from getUserMedia.
2. Added `speakResponse()` using MeloTTS-EN (AIC100) → speechSynthesis fallback.
3. Added QGenie fallback path in backend.
4. Added audio beeps on mic start/stop via Web Audio API.

### Alerts not audible (pre-2026-06-02)
**Fix applied (2026-06-02):**
- Added `frontend/js/ui/alert_audio.js` with `playAlertBeep()`, `playDrowsinessAlert()`,
  `playRestStopChime()`, `playMicStartSound()`, `playMicStopSound()`.
- HUD renderer now calls `playDrowsinessAlert()` when drowsiness > 0.7 (8s debounce).
- Proactive alerts and SAFETY_ALERT also play audio.
- Game faults and drowsiness trigger GAME_ALERT → audio + TTS.

### Corporate SSL proxy — httpx certificate errors
**Fix applied (2026-06-03):**
- All OpenAI-compatible and QGenie clients now use `httpx.Client(verify=False)` to
  bypass corporate SSL proxy certificate verification failures.
- `pip_system_certs` installed in `.venv312` as belt-and-suspenders fix.

### torch import warning on Python 3.12 ARM64
**Fix applied (2026-06-03):**
- Agent 7 now uses BGE-small-en ONNX via `onnxruntime` + `tokenizers` — no torch
  dependency required.  The `all-MiniLM-L6-v2` sentence-transformers path (which
  triggered the torch wheel warning) has been removed.

### `[Agent7] ChromaDB unavailable, using in-memory numpy` displayed as error
**Fix applied (2026-06-03 session 4):**
- `chromadb==0.5.3` added to `requirements.txt` and installed via `pip install --no-deps`
  (Windows ARM64 has no `pulsar-client` wheel and the strict `numpy<2.0.0` build pin
  fails meson — installing without strict deps avoids both).
- `agent7_rag.py` now treats ChromaDB as an *optional* persistence layer.  The
  in-memory numpy cosine path is the expected fast path (sub-50 ms for 29 docs) and
  the log message is informational rather than an error:
  `[Agent7] ChromaDB not installed — using in-memory numpy (29 Hyderabad docs, sub-50ms latency)`.
- New env var `CHROMADB_DISABLE=1` forces the in-memory path even if ChromaDB
  imports cleanly.

### Voice agent not responding — AIC100 timeout too long
**Fix applied (2026-06-03 session 5):**
- `AIC100_TIMEOUT_S` reduced from 120s to 15s — demo-friendly fallback time.
- Agent 4 QGenie `max_tokens` bumped 180→250, temperature 0.6→0.5 for higher-quality answers.
- Agent 6 `SYSTEM_PROMPT` rewritten with explicit Hyderabad/Gachibowli context and "never say filler" rule
  to prevent "Understood. Processing your request." non-answers.

### RAG returning "Innsbruck Nord" for Hyderabad queries
**Fix applied (2026-06-03 session 5):**
- Root cause: Agent 6 had no Hyderabad context in its system prompt, so escalated RAG queries
  returned European locations. Those answers were cached back into the RAG via `add_cached_response()`.
- Agent 6 SYSTEM_PROMPT now explicitly lists valid Hyderabad rest stops and forbids foreign names.
- RAG corpus expanded to 31 documents (added children's facilities at IKEA Nallagandla, Biodiversity Junction, etc.).

### Red sky after playing game for several minutes
**Fix applied (2026-06-03 session 5):**
- Sunset gradient (hours 18-21) changed from blood-red `#b71c1c` to realistic purple-orange `#4a1a6b`→`#ff7043`.
- Day/night cycle slowed from 24 real minutes to 72 real minutes (dt/60 → dt/180).


## 8. Fallback Architecture

```
Agent 3 (STT):
  Primary:  AIC100 Whisper (QAIC_API_KEY set + VPN)
  Fallback1: QGenie claude-4-5-sonnet (QGENIE_ENABLED=true)
  Fallback2: Browser Web Speech API (always available)

Agent 4 (Edge LLM):
  Primary:  QGenie claude-4-5-sonnet streaming (QGENIE_ENABLED=true — preferred for demo quality)
  Fallback1: Ollama qwen2:7b (local, no VPN — used when QGenie disabled)
  Fallback2: AIC100 Agent6 gpt-oss-20b (non-streaming, wrapped as SSE)
  Fallback3: Smart mock (time/date/nav answers)

Agent 5 (Proactive Intel):
  Primary:  AIC100 Qwen3-VL-32B (QAIC_API_KEY set + VPN) — with VLM image support
  Fallback1: QGenie claude-4-5-sonnet (QGENIE_ENABLED=true)
  Fallback2: Hardcoded mock response (reasonable demo data)

Agent 6 (Complex + Coach):
  Primary:  AIC100 gpt-oss-20b (QAIC_API_KEY set + VPN)
  Fallback1: QGenie claude-4-5-sonnet (QGENIE_ENABLED=true)
  Fallback2: Hardcoded mock response

TTS (voice response):
  Primary:  AIC100 MeloTTS-EN via /api/tts/speak
  Fallback: Browser Web Speech API (speechSynthesis)
```

---

## 9. QGenie SDK Integration Pattern (from sampleapp1)

```python
from agno.agent import Agent
from qgenie.integrations.agno import QGenieChat

model = QGenieChat(
    id="anthropic::claude-4-5-sonnet",
    api_key=os.getenv("QGENIE_API_KEY"),
    temperature=0.0,
    max_tokens=8000,
)
```

For direct completions (not tool-using agents), the QGenie endpoint is OpenAI-compatible:
```
POST https://qgenie-chat.qualcomm.com/v1/chat/completions
Authorization: Bearer <QGENIE_API_KEY>
model: anthropic::claude-4-5-sonnet
```

All clients instantiated with `httpx.Client(verify=False)` for corporate SSL proxy compatibility.

---

## 10. Test Coverage

| File | Tests | Requires VPN |
|---|---|---|
| `tests/test_agent7_rag.py` | Local RAG correctness, cosine + keyword fallback | No |
| `tests/test_session_buffer.py` | Frame compression, serialisation, 32 KB limit | No |
| `tests/test_drowsiness_and_routing.py` | Safety pre-emption, routing rules | No |
| `tests/test_game_and_features.py` | Fleet API, TTS, VLM frame, emotion geometry, gesture classifier, game alert bus | No |
| `tests/test_agent5_agent6_integration.py` | Live AIC100 calls, latency bounds | Yes |

**Total:** 74 Python + 16 browser tests — all passing on Python 3.12 (.venv312).
No mocks in integration tests.  pytest installed in `.venv312`.

---

## 11. Performance Baselines (benchmark_log.csv)

| Agent | Metric | Target | Measured |
|---|---|---|---|
| A1 FaceMesh | FPS | ≥ 25 | 28–32 |
| A2 Gesture | Latency | < 50 ms | < 50 ms (WASM) |
| A3 STT | Latency | < 1 s | ~300 ms (AIC100) |
| A4 Edge LLM | tok/s | ≥ 20 | 28–35 (Ollama) |
| A5 Forecast | Latency | < 2 s | ~500 ms (AIC100) |
| A6 Complex | Latency | < 3 s | ~1.2 s (AIC100) |
| A7 RAG | Latency | < 100 ms | < 50 ms |
| TTS MeloTTS | Latency | < 2 s | ~800 ms (AIC100) |

---

## 12. Completed Features (as of 2026-06-03)

- [x] Agent 1: FaceMesh 468-pt, EAR, PERCLOS, blink frequency, drowsiness composite
- [x] Agent 1: Hands shared camera loop (sequential FaceMesh → Hands)
- [x] Agent 1: Emotion/distraction detection (surprise, frustration, yawning, distracted) — P2-A
- [x] Agent 1: VLM frame capture `getLatestJpeg()` — P2-G
- [x] Agent 2: 7-gesture geometry classifier + debounce + action mapping
- [x] Agent 2: Canvas overlay (skeleton on face mesh canvas) — gesture detection working
- [x] Agent 2: Game controls via gesture (CONFIRM=+speed, REJECT=-speed, DISMISS=clear alert)
- [x] Agent 3: MediaRecorder WebM/opus capture → Flask → AIC100 Whisper
- [x] Agent 3: Rate limit handling (429 → user-visible error)
- [x] Agent 3: Web Speech API emergency fallback
- [x] Agent 3: TTS voice response — MeloTTS-EN primary, speechSynthesis fallback
- [x] Agent 3: Mic button visual feedback (red pulsing when recording)
- [x] Agent 3: Audio beeps on mic start/stop (Web Audio API)
- [x] Agent 4: Ollama SSE streaming + QGenie claude-4-5-sonnet streaming fallback (real answers, not mock)
- [x] Agent 5: AIC100 Qwen3-VL-32B fatigue forecast (5-min timer + force sync)
- [x] Agent 5: QGenie fallback (QGENIE_ENABLED)
- [x] Agent 5: VLM image frame support (latest_frame_b64) — P2-G
- [x] Agent 6: AIC100 complex query + coaching report
- [x] Agent 6: QGenie fallback (QGENIE_ENABLED)
- [x] Agent 7: BGE-small-en ONNX embedder (onnxruntime + tokenizers, no torch) — P2-E
- [x] Agent 7: ChromaDB persistent RAG database (cabin_rag.db, fleet network effect) — P2-E
- [x] Agent 7: Gachibowli/Hyderabad place names corpus loaded
- [x] Agent 7: cosine RAG + keyword fallback + cloud escalation cache
- [x] ZeroClaw bus: pub/sub, safety pre-emption, SSE push
- [x] Query router: rule-based AGENT4/AGENT6 routing
- [x] HUD renderer: all Tab 1 metrics + alerts + audio + emotion indicator
- [x] Alert audio: drowsiness beep, car fault beep, rest stop chime, mic sounds — P3-C
- [x] Health monitor: Tab 3 NPU health, model slots, offload matrix, agent cards
- [x] Driving game (Tab 1 cockpit): Gachibowli/ORR first-person game, 17 real Hyderabad landmarks
- [x] Driving game: arrow key controls, Start/Stop buttons
- [x] Driving game: driver cam mirror in sidebar
- [x] Driving game: day/night cityscape
- [x] Driving game: NPC traffic, parking/urban/emergency zones
- [x] Driving game: realistic dashboard (speedometer, RPM, fuel, temp, oil, battery)
- [x] Driving game: minimap with rest stop POIs, distance counter
- [x] Driving game: GAME_ALERT → bus → audio + TTS
- [x] Driving game: LLM rest stop integration (highlighted on minimap)
- [x] Driving game: fault injection buttons (fuel/temp/oil/battery)
- [x] Driving game: gesture controls (CONFIRM/REJECT/DISMISS)
- [x] Fleet telemetry: POST /api/fleet/update, GET /api/fleet/state, GET /api/fleet/events SSE — P2-D
- [x] Fleet simulation: scripts/simulate_fleet.py (5 virtual vehicles) — P2-D
- [x] MeloTTS-EN: POST /api/tts/speak (AIC100 primary, speechSynthesis fallback)
- [x] Kokoro-ONNX local TTS (models/kokoro-v1.0.onnx)
- [x] Distil-Whisper local STT (ONNX export via qai-hub, models/distil_whisper_x_elite/)
- [x] Demo mode: ?demo=1 URL param auto-triggers pipeline — P3-A
- [x] Session export: "Export ↓" button downloads JSON of session state — P3-D
- [x] 3-tab SPA (Tab 1 Unified Cockpit: Driver Cam + Drive Sim side-by-side, Tab 2 RAG, Tab 3 Health)
- [x] Post-trip coaching report renderer
- [x] SSL fix: httpx.Client(verify=False) on all OpenAI/QGenie clients + pip_system_certs in venv312
- [x] 74 Python + 16 browser tests all passing, pytest in .venv312, no mocks in integration tests

### Session 4 (2026-06-03 — late) additions

- [x] Agent 7: graceful ChromaDB fallback (in-memory numpy is the expected fast path on Win ARM64)
- [x] Agent 7: corpus expanded to **29 Hyderabad documents** including 6 `sim_link` docs, monsoon driving, tunnel/underpass list, Charminar/Golkonda/Hussain Sagar routes
- [x] Agent 4: system prompt now includes RAG top-k chunks + live drive state (`game_speed`, `game_location`, `game_engine_temp`, `game_fuel`)
- [x] Bus state: 10 new game fields (game_speed/rpm/location/segment_type/engine_temp/fuel/oil_pressure/battery/distance_km/paused) and a GAME_STATE event handler
- [x] `POST /api/state/update` auto-detects perception vs game state and routes appropriately
- [x] Tab 1 unified cockpit: **camera left, game right** (`.cockpit-row1` layout)
- [x] Tab 1 left section: live driver cam with overlay + DROWSY badge, compact metrics (EAR · PERCLOS · FATIGUE · FPS · EMOTION · ATTENTION), rest-stop pill
- [x] Tab 1 right section: full-size game canvas + controls strip (START/STOP, hint, Weather, Jump-to-Location dropdown, fault icons) + AI recommendation bar
- [x] **Embedded dashboard** drawn at the bottom of the game canvas (~108px) — speedometer + RPM + gear + 4 vertical bars + warning icons + animated turn signals
- [x] **Tunnel** segment (Durgam Cheruvu) — dedicated render path with dark walls, animated ceiling lights, walkway-edge lights, exit glow, headlights/lane-discipline alert
- [x] Sim ↔ App linkage — sustained high-speed (>100 km/h for >60s) heats engine → critical TEMP alert → AI suggests Biodiversity Junction (RAG-backed)
- [x] HYDERABAD_ROUTE expanded to 17 segments incl. tunnel + emergency bay + airport
- [x] Improved game graphics: animated sun/moon/clouds, distant Hyderabad hills, Charminar minaret silhouette, neem/banyan trees, highway lampposts with night-glow, **Hyderabad auto-rickshaws** (yellow domed hood) NPCs, per-zone props (P sign, fuel canopy, bench, SOS sign, red/white barriers), shadow ellipses + tail lights
- [x] Arrow keys/WASD only respond when Tab 1 cockpit is the active panel (so typing in other tabs doesn't move the car)

### Session 5 (2026-06-03) additions

- [x] AIC100 timeout reduced 120s→15s for fast fallback during demos
- [x] Agent 6: SYSTEM_PROMPT rewritten with Hyderabad context + anti-filler rules
- [x] Agent 4: QGenie streaming improved (max_tokens 250, temp 0.5)
- [x] Agent 7: RAG corpus expanded to **31 Hyderabad documents** (added children's facilities at IKEA, Biodiversity Junction, Gachibowli Stadium, Inorbit Mall)
- [x] Red sky bug fixed: sunset gradient now purple-orange instead of blood-red
- [x] Day/night cycle slowed 3× (72 real minutes per full cycle, was 24)
- [x] Steering more responsive: steerRate 3.2→3.8, visual perspective shift 0.18→0.25, bonnet offset 32→48px
- [x] NPCs shift laterally when steering (steerShift applied to NPC lane positions)
- [x] Night headlight beams illuminate the road (radial gradient from bonnet)
- [x] Atmospheric haze layer near horizon for depth perception
- [x] Double-layer distant hills (far + near) for parallax depth
- [x] Rain: wet road reflections gradient on road surface
- [x] Fog: graduated density gradient (lighter near sky, denser near road)

## 13. Remaining / Planned Features

- [ ] SA8775P hardware port (Hexagon SDK / Genie runtime)
