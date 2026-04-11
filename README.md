# TruthCheck — Fake Review Detector

Detects fake Google Maps reviews using rule-based heuristics + an open LLM (Groq / Ollama). Recomputes the actual rating from genuine reviews only and gives you an AI summary of what real customers say.

## How it works

```
Google Maps URL / place name
        ↓
Playwright scrapes reviews (headless browser)
        ↓
Rule-based flags (sentiment mismatch, throwaway accounts, generic phrases...)
        ↓
LLM classifies each review: genuine / suspicious / likely_fake
        ↓
Adjusted rating + trust score + AI summary
```

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
playwright install chromium
```

### 2. Add your API key

```bash
cp .env.example .env
# Edit .env and add your Groq key (free at console.groq.com)
```

### 3. Run

```bash
python app.py
```

Open http://localhost:5000

## LLM providers

| Provider | Cost | Setup |
|---|---|---|
| **Groq** (default) | Free tier | Get key at console.groq.com |
| **Ollama** | Free, local | Install ollama.ai, run `ollama pull llama3.2` |

You can switch providers in the UI — no restart needed.

## Supported models (Groq)

- `llama-3.3-70b-versatile` — best accuracy (default)
- `llama-3.1-8b-instant` — faster, lower accuracy
- `mixtral-8x7b-32768` — good balance
- `gemma2-9b-it` — lightweight

## Fake review signals detected

- Extreme rating (1 or 5 stars) with no explanation text
- Throwaway accounts (reviewer has ≤ 2 total Google reviews)
- Sentiment mismatch (says negative things, gives 5 stars)
- Excessive punctuation or ALL CAPS
- Generic filler phrases ("highly recommend", "best ever", etc.)
- Rating-only reviews with no text

## Disclaimer

Results are probabilistic estimates, not legal determinations. A "likely fake" verdict means the review shows multiple signals of inauthenticity — it does not definitively prove fabrication.
