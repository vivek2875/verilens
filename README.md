# Verilens

Verilens is a multimodal misinformation and evidence fact-checking system. It helps users analyse claims from text, images, documents, and news articles, then presents a confidence-based verdict supported by gathered evidence.

## What it does

- Accepts claims and multimodal content for analysis
- Retrieves and evaluates supporting or conflicting evidence
- Produces explainable verdicts with confidence scores
- Supports claim history, evaluation metrics, and article X-Ray analysis

## Technologies used

- **Frontend:** Next.js, React, TypeScript, Tailwind CSS, shadcn/ui
- **Backend:** Next.js API routes and Python
- **AI / ML:** OpenAI CLIP, Ollama, Gemini integration, scikit-learn
- **Data & database:** Drizzle ORM, Neon PostgreSQL, Supabase
- **Validation & utilities:** Zod, React Hook Form, UploadThing
- **Testing & research:** pytest, YAML-based agent configuration, evaluation and ablation scripts

## Run locally

```bash
npm install
npm run dev
```

For the Python analysis service, install the dependencies in `requirements.txt` and run:

```bash
python ml/server.py
```

> Configure any optional API keys locally in your own `.env` file. Never commit credentials.
