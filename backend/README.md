# SkinSense AI Backend

FastAPI backend for accounts, private image storage, one-class acne detection,
saved analysis history, conservative rule-based skincare guidance, ingredient
compatibility information, and progress views. Recommendations are general
information, not diagnosis or treatment. Detection counts are model outputs,
not medical severity scores or evidence of improvement or worsening.

The Colab/training code in `Data/`, the ACNE04 dataset, and model checkpoints are
not modified by backend setup or tests. ACNE04 is academic-use-only.

## Technology and layout

- Python 3.11 (the current isolated environment is Python 3.11.9)
- FastAPI, Pydantic Settings, Motor/PyMongo, Pillow, and Ultralytics/PyTorch
- MongoDB collections: `users`, `images`, `analyses`, `recommendations`, and
  `notifications`
- `app/api/routes/`: HTTP endpoints; `app/services/`: business logic;
  `app/repositories/`: MongoDB access; `app/schemas/`: request/response models;
  `app/core/`: configuration, authentication, logging, errors, and middleware;
  `app/db/`: MongoDB lifecycle and indexes; `app/data/`: recommendation and
  ingredient knowledge base; `tests/`: automated tests.

Backend runtime dependencies are in `backend/requirements.txt`; model-training
dependencies remain separate in `Data/requirements-training.txt`.

## Isolated setup (PowerShell)

Run these commands from the project root (`D:\SkinSense AI`). Python 3.11 is
the version verified for this backend:

```powershell
py -3.11 -m venv .venv-backend
.\.venv-backend\Scripts\python.exe -m pip install --upgrade pip
.\.venv-backend\Scripts\python.exe -m pip install -r backend\requirements.txt
Copy-Item backend\.env.example backend\.env
```

Set `JWT_SECRET_KEY` in the local `backend\.env` before starting the API. Generate
high-entropy key material with:

```powershell
.\.venv-backend\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Copy the generated value into `JWT_SECRET_KEY`. The application rejects keys
shorter than 32 UTF-8 bytes. Never use a generated example/test key in
production. `.env`, environment folders, and uploaded files are excluded from
Git; keep MongoDB credentials and signing secrets out of source control.

Configure `MONGODB_URI` and `MONGODB_DB_NAME` in `backend\.env` for a dedicated
MongoDB instance/database. Do not point tests or manual verification at a
production database. The API process can start when MongoDB is unavailable, but
database-backed endpoints will not be usable; `/health` will report degraded
status. If MongoDB connects but required index creation fails, startup aborts
and closes the database client instead of serving without required constraints.

## Start and API documentation

From the project root:

```powershell
.\.venv-backend\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

For development, add `--reload`. Use a process manager and TLS-terminating
reverse proxy for deployment; do not expose the development server directly to
the public internet.

- Health: `http://127.0.0.1:8000/health`
- Swagger UI: `http://127.0.0.1:8000/docs`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

### Endpoint inventory

Unless noted as public, endpoints below require
`Authorization: Bearer <access_token>`.

| Group | Method and path | Access | Purpose |
|---|---|---|---|
| Health | `GET /health` | Public | API and MongoDB status |
| Authentication | `POST /auth/register` | Public | Register an account |
| Authentication | `POST /auth/login` | Public | Obtain a bearer token |
| Authentication | `GET /auth/me` | Bearer | Read the basic authenticated identity |
| Users | `GET /users/me` | Bearer | Read the current profile |
| Users | `PUT /users/me` | Bearer | Update profile and restrictions |
| Images | `POST /images/upload` | Bearer | Upload a validated image (`multipart/form-data`, field `file`) |
| Images | `POST /images/{image_id}/preprocess` | Bearer | Preprocess an owned image |
| Images | `GET /images` | Bearer | List the current user's image metadata |
| Images | `GET /images/{image_id}` | Bearer | Retrieve an owned image |
| Images | `DELETE /images/{image_id}` | Bearer | Delete an owned image |
| Analysis | `POST /api/analysis/predict` | Bearer | Upload and analyze an image; save the result |
| Analysis | `GET /api/analysis/history` | Bearer | Paginated analysis history |
| Analysis | `GET /api/analysis/{analysis_id}` | Bearer | Read an owned analysis |
| Analysis | `DELETE /api/analysis/{analysis_id}` | Bearer | Delete an owned analysis |
| Recommendations | `POST /api/recommendations/{analysis_id}` | Bearer | Generate and save deterministic guidance |
| Recommendations | `GET /api/recommendations/{analysis_id}` | Bearer | Retrieve saved guidance |
| Ingredients | `GET /api/ingredients` | Public | List the catalog |
| Ingredients | `GET /api/ingredients/search?q=niacinamide` | Public | Search the catalog |
| Ingredients | `GET /api/ingredients/{ingredient_id}` | Public | Read ingredient details |
| Ingredients | `POST /api/ingredients/check` | Bearer | Check selected ingredients against the catalog and profile |
| Progress | `GET /api/progress/history` | Bearer | Paginated history with saved recommendation references |
| Progress | `GET /api/progress/compare/{analysis_id_1}/{analysis_id_2}` | Bearer | Compare two owned analyses |
| Progress | `GET /api/progress/summary` | Bearer | Summarize saved measurements |
| Progress | `GET /api/progress/chart-data` | Bearer | Paginated chronological chart points |
| Notifications | `GET /api/notifications` | Bearer | Paginated newest-first notifications |
| Notifications | `GET /api/notifications/unread-count` | Bearer | Get the caller's unread count |
| Notifications | `PATCH /api/notifications/{notification_id}/read` | Bearer | Mark an owned notification read |
| Notifications | `PATCH /api/notifications/read-all` | Bearer | Mark all caller notifications read |
| Notifications | `DELETE /api/notifications/{notification_id}` | Bearer | Delete an owned notification |

History endpoints accept `page` (1-based) and `limit`; analysis and progress
history default to 20 items, progress chart data defaults to 100, and limits
cannot exceed 100. Progress records are derived from saved analyses and are
never fabricated or regenerated on reads.

### In-app notifications

Notifications are created after an analysis is saved or recommendations are
successfully generated. Repeated recommendation generation for the same
analysis does not create duplicates. Notification persistence is best effort:
if MongoDB is unavailable, the analysis or recommendation response still
succeeds and the notification failure is logged without exposing database
details. Notifications are in-app records only; this backend does not send
email, SMS, or push messages.

All notification endpoints require the authenticated user's bearer token.
`GET /api/notifications` accepts `page` (default `1`) and `limit` (default
`20`, maximum `100`) and returns records newest first. Each item includes a
unique notification ID, type (`analysis_completed` or
`recommendations_generated`), title, message, optional related analysis ID,
read status, and UTC creation time. Ownership is always derived from the
token; notification endpoints do not accept a user ID.
MongoDB enforces unique notification IDs and per-user event keys, and indexes
the user/creation-time and user/read-status queries.

```text
GET /api/notifications?page=1&limit=20
GET /api/notifications/unread-count
PATCH /api/notifications/0123456789abcdef0123456789abcdef/read
PATCH /api/notifications/read-all
DELETE /api/notifications/0123456789abcdef0123456789abcdef
```

List response excerpt:

```json
{
  "success": true,
  "page": 1,
  "limit": 20,
  "total": 1,
  "total_pages": 1,
  "items": [{
    "notification_id": "0123456789abcdef0123456789abcdef",
    "notification_type": "analysis_completed",
    "title": "Skin analysis complete",
    "message": "Your acne analysis is ready to review.",
    "related_analysis_id": "example-analysis-id",
    "is_read": false,
    "created_at": "2026-12-07T14:30:00Z"
  }]
}
```

### Authentication and request examples

Register and log in with JSON:

```http
POST /auth/register
Content-Type: application/json

{"name":"Example User","email":"user@example.com","password":"a-longer-password"}
```

```http
POST /auth/login
Content-Type: application/json

{"email":"user@example.com","password":"a-longer-password"}
```

The login response contains `access_token` and `token_type: "bearer"`. Send
that token in the `Authorization` header for protected endpoints. Profile
updates use `PUT /users/me`, for example:

```json
{"skin_type":"sensitive","allergies":["fragrance"],"ingredient_restrictions":["retinoids"]}
```

Upload an image or request a prediction with multipart field `file`:

```powershell
curl.exe -H "Authorization: Bearer $token" -F "file=@skin.jpg;type=image/jpeg" http://127.0.0.1:8000/api/analysis/predict
```

Image uploads accept actual JPEG, PNG, or WebP content, enforce the configured
size limit (5 MB by default), and generate storage filenames. The prediction
response includes an analysis ID, `condition: "acne"`, detection count, bounding
boxes, confidence values, model metadata, and a UTC timestamp. Example shape
only (not a prediction or a claim of model accuracy):

```json
{
  "success": true,
  "analysis_id": "<saved-analysis-id>",
  "condition": "acne",
  "detection_count": 0,
  "detections": [],
  "model": {
    "name": "YOLO11n",
    "checkpoint": "best.pt",
    "device": "cpu",
    "confidence_threshold": 0.25
  },
  "timestamp": "<UTC timestamp>"
}
```

The analysis result is stored in MongoDB. `GET /api/analysis/history?page=1&limit=20`
lists only the caller's records. Recommendation generation takes the saved
analysis ID in the path and no request body. Ingredient compatibility accepts
two to ten distinct IDs, names, or aliases:

```http
POST /api/ingredients/check
Authorization: Bearer <access_token>
Content-Type: application/json

{"ingredients":["glycolic_acid","retinol"]}
```

See the Ingredient compatibility and Skin progress tracking sections for
response details and limitations.

### Errors and health

Errors use a consistent `{"error":"...","message":"..."}` envelope;
request-validation errors may also include a `details` array containing
locations and messages, but not raw submitted values. HTTP errors preserve
their status and authentication headers. Unexpected server errors return a
generic message. Common statuses include 400/401/403/404/409/413/415/422/502/503.

`GET /health` is a liveness/dependency check and always answers HTTP 200 when
the API process handles the request. Its `status` is `ok` when MongoDB answers a
ping and `degraded` otherwise; `api` reports that the process is responding.
The model is loaded lazily and is not loaded by health checks; model-load errors
are surfaced by the prediction endpoint.

### Environment variables

| Variable | Purpose |
|---|---|
| `APP_NAME` | Service name (default `Skin Analysis API`) |
| `ENVIRONMENT` | Environment label (default `development`) |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` |
| `MONGODB_URI` | MongoDB URI (default local MongoDB) |
| `MONGODB_DB_NAME` | Database name (default `skin_analysis`) |
| `MONGODB_SERVER_SELECTION_TIMEOUT_MS` | Mongo selection timeout |
| `CORS_ORIGINS` | Comma-separated allowed browser origins |
| `JWT_SECRET_KEY` | Required signing secret, at least 32 UTF-8 bytes |
| `JWT_ALGORITHM` | Token algorithm (default `HS256`) |
| `JWT_EXPIRATION_SECONDS` | Token lifetime (default 3600; minimum 60) |
| `MAX_IMAGE_UPLOAD_SIZE_MB` | Upload limit (default 5 MB) |
| `MAX_IMAGE_DIMENSION_PX` | Preprocessing target bound (default 1024 px) |
| `IMAGE_STORAGE_PATH` | Private image directory |
| `MODEL_CHECKPOINT_PATH` | YOLO checkpoint path |
| `MODEL_DEVICE` | Inference device (default `cpu`) |
| `MODEL_IMAGE_SIZE` | YOLO inference image size (default 640) |
| `MODEL_CONFIDENCE` | Detection threshold (default 0.25) |
| `MODEL_MAX_DETECTIONS` | Maximum detections per image (default 300) |

Allowed browser origins default to `http://localhost:3000` and
`http://localhost:5173`. Configure `CORS_ORIGINS` for the deployed frontend.

## Performance, reliability, and deployment

- Upload validation and the standalone image-preprocessing endpoint run Pillow
  decoding/resizing in worker threads so image operations do not block the
  event loop. Analysis no longer runs the metadata-only preprocessing pass
  before inference; upload validation already verifies the image, and the model
  previously read the original file regardless of that pass's output.
- YOLO loads lazily once per process and is reused. Calls to the shared model
  are serialized within that process because the Ultralytics predictor is
  mutable and is not safe to invoke concurrently through one shared instance.
  Inference still runs off the event loop on CPU by default. This favors
  predictable memory and thread safety over parallel inference. Each additional
  Uvicorn worker loads its own model and increases memory use; benchmark worker
  count against the deployment host before scaling.
- Existing user-specific indexes support normalized email lookups, image
  listing, chronological analysis history, analysis-ID lookups, and
  recommendation retrieval. Progress history fetches recommendations in one
  user-scoped batch query. Progress summary now uses one count/page query for
  the newest records and a separate indexed first-record lookup, avoiding a
  second count query. No additional index was justified. Offset pagination uses
  MongoDB `skip`, so very deep pages may be slower.
- Image storage is local to the configured path. Multi-instance deployments
  need a shared durable storage design before serving users across instances.
- Logs are JSON lines written to stdout, with timestamp, level, logger, event,
  route template, status, and request duration where applicable. Request logs
  omit query strings, headers, tokens, and resource IDs; Uvicorn's raw-path
  access logger is disabled in favor of the route-template middleware. Error
  logs include an exception type but omit exception text and traceback to avoid
  logging credentials or user-provided data.

Use `ENVIRONMENT=development` and `--reload` only for local work. For production,
set an explicit allowed-origin list, use a high-entropy JWT secret, configure
MongoDB authentication and TLS through `MONGODB_URI`, keep `.env` outside source
control, and run behind a TLS-terminating reverse proxy without `--reload`.
FastAPI's debug mode is not enabled. `/docs` and `/openapi.json` remain enabled;
restrict access to them at the deployment layer if required by policy.

## AI model and limitations

The default checkpoint is
`ACNE04/model_outputs/yolo11n_acne_cpu/weights/best.pt`, overridable with
`MODEL_CHECKPOINT_PATH`. Model loading is lazy and cached; CPU is the default.
The API requires the checkpoint to be a one-class model named `acne`. It reports
bounding boxes and confidence scores for model detections only. It does not
detect other skin conditions, determine skin type, diagnose acne, or establish
medical accuracy. The repository contains a checkpoint and actual inference
tests, but training evidence is incomplete: the training script configures 30
epochs while the available `results.csv` records 12. This is not evidence that
the model completed training or is clinically validated.

## Database and indexes

MongoDB is accessed through Motor. Startup attempts a connection, creates
user/image/analysis/recommendation indexes after a successful ping, and closes
the client on shutdown. Indexes enforce normalized-email, image-filename,
analysis-ID, and user/analysis recommendation uniqueness; user-scoped
chronological indexes support image and analysis history.

## Tests

From the project root:

```powershell
.\.venv-backend\Scripts\python.exe -m pytest backend\tests -q
.\.venv-backend\Scripts\python.exe -m pytest backend\tests --collect-only -q
```

MongoDB-dependent behavior is mostly covered with repository fakes. The health
test performs a real, short-timeout MongoDB ping and tolerates MongoDB being
unavailable. The actual-checkpoint test uses the local model file and performs
inference; it requires the checkpoint and inference dependencies to be present.
No test should use real user data. Dependency health can be checked with:

```powershell
.\.venv-backend\Scripts\python.exe -m pip check
```

Users may optionally maintain `allergies` and `ingredient_restrictions` arrays
through `PUT /users/me`. Recommendation generation skips optional active
ingredients when restrictions have been declared, lists recognized ingredient
exclusions, and advises checking full product labels.

## Ingredient compatibility

The ingredient catalog and deterministic checker use the same versioned source as
recommendations: `app/data/skincare_knowledge.json` (currently version `1.1.0`).
Supported entries are niacinamide, salicylic acid, benzoyl peroxide, hyaluronic
acid, ceramides, azelaic acid, retinoids, retinol, vitamin C, glycolic acid, and
lactic acid. Catalog and search endpoints are public; the
compatibility check requires a bearer token so it can apply the signed-in user's
profile. The request accepts 2–10 distinct ingredient IDs, names, or aliases:

```json
{
  "ingredients": ["glycolic_acid", "retinol"]
}
```

The response contains the selected ingredient details, every pair's assessment,
warnings, precautions, the profile skin type when present, and the knowledge-base
version. For this example, the glycolic-acid/retinol pair is
`careful_introduction`. Response excerpt:

```json
{
  "pair_assessments": [{
    "ingredient_ids": ["glycolic_acid", "retinol"],
    "category": "careful_introduction",
    "title": "Introduce separately and cautiously",
    "explanation": "Cleveland Clinic advises avoiding retinol when first starting glycolic acid because using multiple active products may cause irritation, dryness, or sensitivity. This is a cautious-introduction note, not a universal incompatibility claim.",
    "source_urls": ["https://health.clevelandclinic.org/glycolic-acid"]
  }],
  "overall_assessment": "use_caution"
}
```

Assessment categories:

- `careful_introduction`: a cited source recommends cautious introduction due to
  potential irritation; it does not mean the ingredients are always incompatible.
- `formulation_dependent`: a cited source indicates that product formulation or
  directions matter.
- `evidence_limited`: no pair-specific supported rule is present; this is neither
  a safety guarantee nor an incompatibility finding.
- `user_restricted`: a selected ingredient matches an allergy or restriction in
  the authenticated user's profile. Review the complete label; this tool does
  not assess allergies.

The overall assessment uses `user_restriction`, `use_caution`,
`formulation_dependent`, `evidence_limited`, or `not_applicable`. An unknown
profile restriction produces a warning for manual label checking. Skin type,
allergies, and restrictions are user-reported, not inferred from an image. The
stated skin type is returned with the check; because the evidence set does not
establish ingredient suitability by the app's skin-type labels, the checker does
not infer suitability for dry, oily, normal, or combination skin. A
sensitive-skin profile receives an additional general caution.

### Knowledge base maintenance and limits

Ingredient entries contain a stable ID, aliases, general purpose, suitability
notes, irritation concerns, precautions, and source IDs. Pair rules contain the
canonical ingredient IDs, category, explanation, and source IDs; source IDs map
to URLs in the same JSON file. To add an entry or rule, cite a reliable source
for the specific claim, prefer an irritation/formulation caution over an
unsupported incompatibility statement, and add tests for alias resolution and
the new rule. Increase the knowledge-base version when its content changes.

The checker receives ingredient names only. It cannot evaluate concentration,
formulation, pH, application schedule, or personal tolerance, and never
guarantees that a combination is safe. Introduce new products gradually, patch
test, follow product directions, and use sun protection with exfoliating acids.
Ask a qualified healthcare professional about known allergies, persistent
irritation, or product combinations that concern you. The knowledge base does
not include any source-backed rule categorizing a pair as universally
incompatible.

## Skin progress tracking

All progress endpoints require the authenticated user's bearer token and read
existing analysis records from MongoDB. Data is filtered by the current user;
the API does not accept a user ID in the request. History and chart data are
ordered oldest-to-newest and support `page` (default `1`) and `limit` (default
`20` for history, `100` for chart data; maximum `100`). Empty histories return
an empty `items` array and `total: 0`. Stored recommendations are referenced in
history when available, with a URL to the existing ownership-checked
recommendation retrieval endpoint. Progress reads do not regenerate or store
recommendations.

Example history and summary requests:

```text
GET /api/progress/history?page=1&limit=20
GET /api/progress/summary
```

An item in the history response includes saved measurement metadata and an
optional pointer to the saved recommendation:

```json
{
  "analysis_id": "analysis-earlier",
  "timestamp": "2026-01-01T10:00:00Z",
  "detection_count": 4,
  "average_confidence": 0.76,
  "model_name": "YOLO11n",
  "checkpoint": "best.pt",
  "model_version": null,
  "device": "cpu",
  "confidence_threshold": 0.25,
  "image_id": "image-earlier",
  "recommendation": {
    "recommendation_id": "recommendation-earlier",
    "analysis_id": "analysis-earlier",
    "created_at": "2026-01-01T10:05:00Z",
    "knowledge_base_version": "1.1.0",
    "ingredient_names": ["Salicylic acid"],
    "retrieval_url": "/api/recommendations/analysis-earlier"
  }
}
```

The summary response includes the first/latest dates, latest/previous counts,
and only a comparable change:

```json
{
  "success": true,
  "total_analyses": 2,
  "first_analysis_date": "2026-01-01T10:00:00Z",
  "latest_analysis_date": "2026-01-11T10:00:00Z",
  "latest_detection_count": 2,
  "previous_detection_count": 4,
  "detection_count_change": -2,
  "percentage_change": -50.0,
  "model_comparison_status": "model_metadata_unverified",
  "limitation_notice": "Detection counts and confidence are model observations, not clinical severity scores or evidence of medical improvement or worsening. Results can vary with lighting, camera angle, image quality, facial position, capture conditions, and model limitations.",
  "notes": [
    "A difference in model detections does not establish a change in skin health.",
    "Explicit model-version metadata is missing. The matching model name, checkpoint label, and confidence threshold do not prove that the checkpoint weights are identical."
  ]
}
```

Example comparison:

```text
GET /api/progress/compare/analysis-earlier/analysis-later
```

```json
{
  "success": true,
  "earlier_analysis": {
    "analysis_id": "analysis-earlier",
    "timestamp": "2026-01-01T10:00:00Z",
    "detection_count": 4,
    "average_confidence": 0.76,
    "model_name": "YOLO11n",
    "checkpoint": "best.pt",
    "model_version": null,
    "device": "cpu",
    "confidence_threshold": 0.25,
    "image_id": "image-earlier"
  },
  "later_analysis": {
    "analysis_id": "analysis-later",
    "timestamp": "2026-01-11T10:00:00Z",
    "detection_count": 2,
    "average_confidence": 0.8,
    "model_name": "YOLO11n",
    "checkpoint": "best.pt",
    "model_version": null,
    "device": "cpu",
    "confidence_threshold": 0.25,
    "image_id": "image-later"
  },
  "time_interval_days": 10.0,
  "detection_count_change": -2,
  "absolute_detection_count_difference": 2,
  "percentage_change": -50.0,
  "average_confidence_change": 0.04,
  "model_comparison_status": "model_metadata_unverified",
  "comparison_available": true,
  "notes": [
    "Detection-count changes describe model output only; they are not a medical improvement or worsening score.",
    "Explicit model-version metadata is missing. The matching model name, checkpoint label, and confidence threshold do not prove that the checkpoint weights are identical."
  ],
  "limitation_notice": "Detection counts and confidence are model observations, not clinical severity scores or evidence of medical improvement or worsening. Results can vary with lighting, camera angle, image quality, facial position, capture conditions, and model limitations."
}
```

`detection_count_change` is later minus earlier; the absolute difference is
non-negative. Percentage change uses the earlier count as its baseline. It is
`null` when that baseline is zero. Average confidence is calculated only when
every detection in both records has a valid confidence value; absent or
incomplete values remain `null`; average-confidence change is later minus
earlier. The service does not compare bounding boxes.

The comparison orders the requested records by timestamp. Different explicit
model versions, model names, or confidence thresholds are rejected with HTTP
409 and no detection comparison. If version tags are absent but model name,
checkpoint label, and confidence threshold match, counts are shown with
`model_comparison_status: "model_metadata_unverified"` and an explicit warning:
a matching filename does not prove that checkpoint weights are identical.
Records with the same explicit version and threshold report
`verified_same_version`.

Chart data returns only saved measurements, for example:

```json
{
  "success": true,
  "page": 1,
  "limit": 100,
  "total": 2,
  "total_pages": 1,
  "items": [
    {
      "analysis_id": "analysis-earlier",
      "timestamp": "2026-01-01T10:00:00Z",
      "detection_count": 4,
      "average_confidence": 0.76
    },
    {
      "analysis_id": "analysis-later",
      "timestamp": "2026-01-11T10:00:00Z",
      "detection_count": 2,
      "average_confidence": 0.8
    }
  ],
  "limitation_notice": "Detection counts and confidence are model observations, not clinical severity scores or evidence of medical improvement or worsening. Results can vary with lighting, camera angle, image quality, facial position, capture conditions, and model limitations."
}
```

`GET /api/progress/summary` reports the total, first/latest dates, latest and
previous saved detection counts, and a count difference only when model metadata
permits comparison. Every history, summary, comparison, and chart response
includes the limitation that detection counts do not measure clinical acne
severity or prove skin improvement/worsening. Images may differ in lighting,
camera angle, quality, facial position, and other capture conditions; the
one-class acne model also has its own limitations.
