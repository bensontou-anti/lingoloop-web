# LingoLoop

YouTube-powered language immersion web app built with **FastAPI**, **SQLite**, and the **LingoLoop Editorial** desktop UI (**Discover** and **My Lessons** sessions).

## Features

- **Discover:** YouTube URL ingest with **Scenario 1** (Native → Target translation), **Scenario 2** (Target → Native AI assist), and **Auto** detection, interest filters, and starter library across **Dutch**, **English**, **Mandarin** (Pinyin), and **Cantonese** (Jyutping).
- **My Lessons:** Strictly gated **3-Watch** workflow (Watch 1 Translated Context → Watch 2 Target Subtitles + character-aligned `<ruby>` Pinyin/Jyutping → Watch 3 Pure Listening) followed by **3 Progressive Practice Sessions** and AI-selected CEFR vocabulary.

## Local Run

```bash
pip install -r requirements.txt
# Optional: set GEMINI_API_KEY in .env
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Deploy to Firebase Hosting + Cloud Run

`firebase.json` and `.firebaserc` target Firebase project **`language-learning-b2214`**, serving `app/static` on Firebase Hosting and routing `/api/**` to the `lingoloop-api` Cloud Run service in `us-central1`.

### Option A — Automated via GitHub Actions
In your GitHub repository settings:
1. Add Repository Secrets: `GCP_SA_KEY` (service account JSON with Cloud Run Admin + Firebase Hosting Admin) or `FIREBASE_TOKEN`, and optionally `GEMINI_API_KEY`.
2. Run the **Test & Deploy to Firebase** workflow (or push to `main`).

### Option B — Manual CLI (Internal Testing Channel or Live)
```bash
gcloud run deploy lingoloop-api \
  --source . \
  --region us-central1 \
  --project language-learning-b2214 \
  --allow-unauthenticated \
  --set-env-vars GEMINI_API_KEY="YOUR_KEY",LINGOLOOP_DB_PATH=/tmp/lingoloop.db

# Internal testing preview URL (expires in 14 days):
firebase hosting:channel:deploy internal-test --expires 14d --project language-learning-b2214

# Or deploy to live production hosting:
firebase deploy --only hosting --project language-learning-b2214
```
