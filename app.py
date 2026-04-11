import os
from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
from dotenv import load_dotenv
from scraper import scrape
from analyzer import analyze_reviews

load_dotenv()

app = Flask(__name__)
CORS(app)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/analyze", methods=["POST"])
def analyze():
    data = request.get_json()

    query            = data.get("query", "").strip()
    api_key          = data.get("api_key", "").strip() or os.getenv("GROQ_API_KEY", "")
    places_api_key   = data.get("places_api_key", "").strip() or os.getenv("GOOGLE_PLACES_API_KEY", "")
    model            = data.get("model", "llama-3.3-70b-versatile")
    provider         = data.get("provider", "groq")
    max_reviews      = min(int(data.get("max_reviews", 30)), 60)
    manual_text      = data.get("manual_text", "").strip()
    manual_place     = data.get("manual_place", "").strip()

    if not query and not manual_text:
        return jsonify({"error": "Please provide a place name or paste reviews manually"}), 400

    if not api_key:
        return jsonify({"error": "LLM API key required (Groq key). Enter it in the config row."}), 400

    # Scrape
    place_data = scrape(
        query=query or manual_place or "Unknown Place",
        max_reviews=max_reviews,
        places_api_key=places_api_key or None,
        manual_text=manual_text or None,
        manual_place_name=manual_place or None,
    )

    if not place_data.get("reviews"):
        err = place_data.get("error", "No reviews found")
        return jsonify({"error": err}), 404

    # Analyze
    result = analyze_reviews(place_data, api_key=api_key, model=model, provider=provider)

    if result.get("error") and not result.get("analysis"):
        return jsonify({"error": result["error"]}), 500

    return jsonify(result)


if __name__ == "__main__":
    app.run(debug=True, port=5000)