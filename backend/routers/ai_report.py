import os
import json
import sys
import traceback
from pathlib import Path
from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

BACKEND_ENV = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(BACKEND_ENV)

api_key = os.getenv("GOOGLE_API_KEY")

_client = None
def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=api_key)
    return _client


class BusinessReportInsights(BaseModel):
    overall_assessment: str = Field(description="2-3 sentences assessing overall performance, citing figures exactly as supplied.")
    positive_observations: list[str] = Field(description="2-4 strengths, each tied to a supplied metric.")
    areas_of_concern: list[str] = Field(description="0-4 problems or risks, each tied to a supplied metric. Empty list if none.")
    notable_trends: list[str] = Field(description="0-4 unusual or noteworthy patterns visible in the supplied metrics.")
    business_recommendations: list[str] = Field(description="2-4 specific recommendations on pricing, product mix, margin, or inventory planning for a fuel station.")
    operational_recommendations: list[str] = Field(description="2-4 specific recommendations on staffing, shift coverage, or daily operations based on demand data.")

def _unavailable(reason: str) -> dict:
    return {
        "available": False,
        "message": "AI analysis is unavailable for this report. The numerical results below are still accurate.",
        "reason": reason,
    }

def _prompt_metrics(metrics: dict) -> dict:
    slim = {k: v for k, v in metrics.items() if k != "daily_revenue"}
    demand = dict(slim.get("demand") or {})
    demand.pop("hourly_transactions", None)
    slim["demand"] = demand
    return slim

def get_ai_report_insights(metrics: dict) -> dict:
    if (metrics.get("overview") or {}).get("total_transactions", 0) == 0:
        return _unavailable("No paid transactions in this period, so there is nothing to analyze.")

    period = metrics.get("period", {})
    prompt = f"""
You are a business analyst for a gas station (fuel + oil/lubricant products) in the Philippines.
The station owner will read your analysis. Currency is Philippine pesos.

Below are METRICS already calculated by the system for {period.get('start_date')} to {period.get('end_date')}.

STRICT RULES:
- Use ONLY the numbers in the metrics. Quote figures exactly as given. Do NOT calculate, estimate, round differently, or invent any figure.
- If a metric is null, missing, or marked unavailable (for example oil profit, operating expenses, net operating result), do not mention a value for it. You may say it is not available.
- Do not claim causes you cannot see in the data (no weather, holidays, competitor, or price-change claims).
- If the comparison is unavailable or flagged as partial, do not state a growth or decline.
- Respect data_limitations. Fuel profit uses FIFO batch costs. Oil/product profit is an ESTIMATE based on current average cost: when you mention oil profit or margin, call it an estimate. Do not claim exact oil profit.
- inventory_purchases are stock purchases, not expenses or losses; never describe them as costs that reduce profit.
- Oil products with cost_missing = true have NO recorded cost, so their profit and margin are not real (the system counts their sales as full profit). Never praise, rank or compare their margins; mention that their cost must be set, and note financial.oil_sales_without_cost (the sales amount involved) when discussing total gross profit.
- Recommendations must be specific to this station's data (fuel types, products, hours, days). No generic advice like "increase sales".
- Keep each list item to 1-2 sentences.

METRICS (JSON):
{json.dumps(_prompt_metrics(metrics), ensure_ascii=False, indent=1)}
"""
    resp = None
    try:
        client = _get_client()
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.2,
                response_mime_type="application/json",
                response_schema=BusinessReportInsights,
            )
        )
        data = BusinessReportInsights.model_validate(json.loads(resp.text))
        return {
            "available": True,
            "overall_assessment": data.overall_assessment.strip(),
            "positive_observations": [x for x in data.positive_observations if x],
            "areas_of_concern": [x for x in data.areas_of_concern if x],
            "notable_trends": [x for x in data.notable_trends if x],
            "business_recommendations": [x for x in data.business_recommendations if x],
            "operational_recommendations": [x for x in data.operational_recommendations if x],
            "model": "gemini-2.5-flash",
        }

    except Exception as e:
        print("\n=== GEMINI REPORT CALL FAILED ===", file=sys.stderr, flush=True)
        traceback.print_exc()

        if resp is not None and hasattr(resp, "text"):
            print("Response snippet:", (resp.text or "")[:300], file=sys.stderr)
        return _unavailable(f"{type(e).__name__}")