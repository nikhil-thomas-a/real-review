import os
import json
import re
from groq import Groq
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

vader = SentimentIntensityAnalyzer()

# ── Rule-based pre-filters ──────────────────────────────────────────────────

def rule_based_flags(review: dict) -> list[str]:
    """
    Return a list of suspicion flags for a review based on heuristics.
    These are signals, not verdicts.
    """
    flags = []
    text = review.get("text", "") or ""
    stars = review.get("stars")
    reviewer_count = review.get("reviewer_total_reviews")

    # Very short text with extreme rating
    if len(text.strip()) < 20 and stars in (1, 5):
        flags.append("Extreme rating with almost no explanation")

    # No text at all
    if not text.strip():
        flags.append("No review text — rating only")

    # First-time / throwaway reviewer
    if reviewer_count is not None and reviewer_count <= 2:
        flags.append(f"Reviewer has only {reviewer_count} total review(s) on Google")

    # Sentiment mismatch: says negative things but gives 5 stars (or vice versa)
    if text.strip() and stars is not None:
        sentiment = vader.polarity_scores(text)["compound"]
        if stars == 5 and sentiment < -0.3:
            flags.append("Positive rating but strongly negative language")
        elif stars == 1 and sentiment > 0.3:
            flags.append("Negative rating but strongly positive language")

    # Excessive punctuation / emoji patterns (spammy)
    exclamation_count = text.count("!")
    if exclamation_count >= 5:
        flags.append(f"Unusually high punctuation ({exclamation_count} exclamation marks)")

    # All caps
    words = text.split()
    if len(words) > 3:
        caps_ratio = sum(1 for w in words if w.isupper() and len(w) > 2) / len(words)
        if caps_ratio > 0.5:
            flags.append("Excessive use of ALL CAPS")

    # Generic filler phrases common in fake reviews
    generic_phrases = [
        "highly recommend", "five stars", "best ever", "perfect place",
        "amazing experience", "love this place", "great place", "must visit",
        "worst place", "never go back", "terrible service", "avoid at all costs"
    ]
    lower_text = text.lower()
    matched = [p for p in generic_phrases if p in lower_text]
    if len(matched) >= 2:
        flags.append(f"Contains multiple generic filler phrases: {', '.join(matched)}")

    return flags


# ── Groq LLM analysis ───────────────────────────────────────────────────────

def build_analysis_prompt(reviews: list[dict], place_name: str) -> str:
    reviews_json = []
    for r in reviews:
        reviews_json.append({
            "id": r["id"],
            "stars": r.get("stars"),
            "text": r.get("text", ""),
            "time_posted": r.get("time_posted", ""),
            "reviewer_total_reviews": r.get("reviewer_total_reviews"),
            "rule_flags": r.get("rule_flags", [])
        })

    return f"""You are an expert fake review detector analyzing Google Maps reviews for: "{place_name}"

Here are {len(reviews_json)} reviews to analyze:

{json.dumps(reviews_json, indent=2)}

For EACH review, determine:
1. verdict: "genuine", "suspicious", or "likely_fake"
2. confidence: 0-100 (how confident you are in the verdict)
3. reason: one concise sentence explaining why

Then provide an overall analysis:
- adjusted_rating: the mean star rating of only "genuine" reviews (float, 1 decimal)
- genuine_count: number of genuine reviews
- suspicious_count: number of suspicious reviews  
- fake_count: number of likely fake reviews
- summary: a 3-4 sentence paragraph summarizing what REAL customers actually say about this place. Focus on genuine reviews only. Be specific about what people praise or criticize.
- trust_score: 0-100 overall trust score for this place's reviews (100 = all genuine, 0 = all fake)
- trust_explanation: one sentence explaining the trust score

Respond ONLY with valid JSON in this exact format, no markdown:
{{
  "reviews": [
    {{"id": 0, "verdict": "genuine", "confidence": 85, "reason": "..."}}
  ],
  "overall": {{
    "adjusted_rating": 4.2,
    "genuine_count": 12,
    "suspicious_count": 3,
    "fake_count": 2,
    "summary": "...",
    "trust_score": 78,
    "trust_explanation": "..."
  }}
}}"""


def analyze_reviews(
    place_data: dict,
    api_key: str,
    model: str = "llama-3.3-70b-versatile",
    provider: str = "groq"
) -> dict:
    """
    Run rule-based flags + LLM analysis on scraped reviews.
    Returns enriched review data with verdicts and overall analysis.
    """
    reviews = place_data.get("reviews", [])
    place_name = place_data.get("place_name", "Unknown Place")

    if not reviews:
        return {**place_data, "analysis": None, "error": "No reviews to analyze"}

    # Step 1: Rule-based flags
    for r in reviews:
        r["rule_flags"] = rule_based_flags(r)

    # Step 2: LLM analysis
    try:
        if provider == "groq":
            client = Groq(api_key=api_key)
            base_url = None
        else:
            # OpenAI-compatible fallback (e.g. local Ollama)
            from openai import OpenAI
            client = OpenAI(api_key=api_key or "ollama", base_url="http://localhost:11434/v1")

        prompt = build_analysis_prompt(reviews, place_name)

        if provider == "groq":
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=4000,
            )
        else:
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=4000,
            )

        raw = response.choices[0].message.content
        clean = raw.replace("```json", "").replace("```", "").strip()
        llm_result = json.loads(clean)

        # Merge LLM verdicts back into reviews
        verdict_map = {r["id"]: r for r in llm_result.get("reviews", [])}
        for r in reviews:
            verdict_data = verdict_map.get(r["id"], {})
            r["verdict"] = verdict_data.get("verdict", "suspicious")
            r["confidence"] = verdict_data.get("confidence", 50)
            r["reason"] = verdict_data.get("reason", "")

        return {
            **place_data,
            "reviews": reviews,
            "analysis": llm_result.get("overall", {}),
            "model_used": model,
            "error": None
        }

    except json.JSONDecodeError as e:
        return {**place_data, "reviews": reviews, "analysis": None,
                "error": f"LLM returned invalid JSON: {str(e)}"}
    except Exception as e:
        return {**place_data, "reviews": reviews, "analysis": None,
                "error": f"LLM error: {str(e)}"}
