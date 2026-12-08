# SkinSense AI frontend

A dependency-free browser interface for the FastAPI backend. The public landing page links into sign-up and sign-in. The authenticated dashboard includes skin analysis, saved history, routine guidance, India-focused product discovery, ingredient search and compatibility, educational resources, progress summaries, and profile preferences.

## Run locally

Start the backend as described in `backend/README.md`, then serve this folder from an allowed local CORS origin. From the repository root, for example:

```powershell
py -m http.server 5500 --directory frontend
```

Open <http://localhost:5500>. The API address defaults to `http://127.0.0.1:8000` and can be changed in the header. The access token is stored in this browser's local storage; logging out removes it.

The backend must have a working MongoDB connection for account, profile, history, and recommendation features. Image analysis also requires a usable model checkpoint configured through `MODEL_CHECKPOINT_PATH` or the backend default path.

The interface displays model detections and backend-provided guidance as general information. It does not present detection counts as clinical severity or evidence of improvement.

Analysis details, progress comparisons, and notifications are retrieved from the authenticated backend APIs. The product catalog and educational resource list remain static frontend content because the backend does not expose product or learning-resource endpoints.

The dashboard's analysis totals, progress summary, unread count, recent notifications, and saved routine preview use authenticated API responses. The dashboard only retrieves an existing routine; if none is saved, open My Routine to request guidance. History images load when an analysis detail is opened rather than being fetched for every history item.
