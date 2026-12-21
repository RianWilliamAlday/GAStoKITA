import json
import threading
from datetime import date, datetime
from typing import Optional, Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlmodel import Session, text
from db.database import get_session
from routers.report_metrics import build_report_metrics, resolve_period, rolling_dates
from routers.ai_report import get_ai_report_insights
from routers.report_pdf import build_report_pdf
from services.auth import require_admin

router = APIRouter(prefix="/business-reports", tags=["Business Performance Reports"], dependencies=[Depends(require_admin)])

_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS business_performance_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_name TEXT NOT NULL,
    period_type TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    ai_insights_json TEXT,
    report_status TEXT NOT NULL,
    regenerated_from INTEGER
)
"""
_INDEX_SQL = ("CREATE INDEX IF NOT EXISTS ix_bpr_generated_at "
              "ON business_performance_reports (generated_at DESC)")

def ensure_report_table(session: Session) -> None:
    session.execute(text(_TABLE_SQL))
    session.execute(text(_INDEX_SQL))
    session.commit()

_limited_lock = threading.Lock()

def _todays_snapshot(session: Session, period_type: str, start: date, end: date) -> Optional[dict]:
    row = session.execute(text("""
        SELECT id FROM business_performance_reports
        WHERE period_type = :ptype AND start_date = :start AND end_date = :end
          AND substr(generated_at, 1, 10) = :today AND report_status != 'completed_no_ai'
        ORDER BY id DESC LIMIT 1
    """), {"ptype": period_type, "start": start.isoformat(), "end": end.isoformat(),
           "today": date.today().isoformat()}).fetchone()
    return _load(session, row[0]) if row else None

class GenerateRequest(BaseModel):
    period_type: Literal["daily", "weekly", "monthly", "custom"]
    start_date: Optional[date] = None   
    end_date: Optional[date] = None     
    ref_date: Optional[date] = None     
    rolling_days: Optional[int] = None  

def _label(period_type: str, start: date, end: date, rolling_days: Optional[int] = None) -> str:
    if period_type == "custom" and rolling_days:
        title = "Last Year" if rolling_days in (365, 366) else f"Last {rolling_days} Days"
    else:
        title = period_type.title()
    if start == end:
        return f"{title} Report - {start.isoformat()}"
    return f"{title} Report - {start.isoformat()} to {end.isoformat()}"

def _create_snapshot(session: Session, period_type: str, start: date, end: date,
                     regenerated_from: Optional[int] = None, rolling_days: Optional[int] = None) -> dict:
    metrics = build_report_metrics(session, period_type, start, end, rolling_days=rolling_days)
    start = date.fromisoformat(metrics["period"]["start_date"])
    end = date.fromisoformat(metrics["period"]["end_date"])
    ai = get_ai_report_insights(metrics)                   
    status = "completed" if ai.get("available") else "completed_no_ai"
    if metrics["overview"]["total_transactions"] == 0:
        status = "completed_no_data"
    generated_at = datetime.now().isoformat(timespec="seconds")
    name = _label(period_type, start, end, rolling_days)
    result = session.execute(text("""
        INSERT INTO business_performance_reports
            (report_name, period_type, start_date, end_date, generated_at,
             metrics_json, ai_insights_json, report_status, regenerated_from)
        VALUES (:name, :ptype, :start, :end, :gen, :metrics, :ai, :status, :src)
    """), {"name": name, "ptype": period_type, "start": start.isoformat(), "end": end.isoformat(),
           "gen": generated_at, "metrics": json.dumps(metrics, ensure_ascii=False),
           "ai": json.dumps(ai, ensure_ascii=False), "status": status, "src": regenerated_from})
    session.commit()
    return _load(session, result.lastrowid)

def _row_to_report(row) -> dict:
    return {
        "id": row[0], "report_name": row[1], "period_type": row[2], "start_date": row[3],
        "end_date": row[4], "generated_at": row[5], "metrics": json.loads(row[6]),
        "ai_insights": json.loads(row[7]) if row[7] else None,
        "report_status": row[8], "regenerated_from": row[9],
    }

def _load(session: Session, report_id: int) -> dict:
    row = session.execute(text("""
        SELECT id, report_name, period_type, start_date, end_date, generated_at,
               metrics_json, ai_insights_json, report_status, regenerated_from
        FROM business_performance_reports WHERE id = :id
    """), {"id": report_id}).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Report not found.")
    return _row_to_report(row)

@router.post("/generate")
def generate_report(body: GenerateRequest, session: Session = Depends(get_session)):
    ensure_report_table(session)
    rolling = None
    if body.period_type in ("weekly", "monthly") and body.ref_date is None:
        rolling = 7 if body.period_type == "weekly" else 30
    elif body.period_type == "custom" and body.rolling_days:
        if not 1 <= body.rolling_days <= 366:
            raise HTTPException(status_code=400, detail="rolling_days must be between 1 and 366.")
        rolling = body.rolling_days
    try:
        if rolling:
            start, end = rolling_dates(rolling)
        else:
            start, end = resolve_period(body.period_type, body.start_date, body.end_date, body.ref_date)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if body.period_type == "custom":
        return _create_snapshot(session, body.period_type, start, end, rolling_days=rolling)
    with _limited_lock:
        existing = _todays_snapshot(session, body.period_type, start, end)
        if existing:
            return {**existing, "reused": True}
        return _create_snapshot(session, body.period_type, start, end, rolling_days=rolling)

@router.get("")
def list_reports(limit: int = 50, session: Session = Depends(get_session)):
    ensure_report_table(session)
    rows = session.execute(text("""
        SELECT id, report_name, period_type, start_date, end_date, generated_at, report_status,
               regenerated_from, metrics_json
        FROM business_performance_reports ORDER BY generated_at DESC, id DESC LIMIT :limit
    """), {"limit": max(1, min(limit, 200))}).fetchall()
    out = []
    for r in rows:
        overview = json.loads(r[8]).get("overview", {})
        out.append({"id": r[0], "report_name": r[1], "period_type": r[2], "start_date": r[3],
                    "end_date": r[4], "generated_at": r[5], "report_status": r[6],
                    "regenerated_from": r[7], "total_revenue": overview.get("total_revenue"),
                    "total_transactions": overview.get("total_transactions")})
    return out

@router.get("/{report_id}")
def get_report(report_id: int, session: Session = Depends(get_session)):
    ensure_report_table(session)
    return _load(session, report_id)

@router.post("/{report_id}/regenerate")
def regenerate_report(report_id: int, session: Session = Depends(get_session)):
    old = _load(session, report_id)
    start, end = date.fromisoformat(old["start_date"]), date.fromisoformat(old["end_date"])
    rolling = (old["metrics"].get("period") or {}).get("rolling_days")
    if rolling:
        start, end = rolling_dates(rolling)
    if old["period_type"] == "custom":
        return _create_snapshot(session, old["period_type"], start, end, regenerated_from=report_id, rolling_days=rolling)
    with _limited_lock:
        if _todays_snapshot(session, old["period_type"], start, end):
            raise HTTPException(status_code=429, detail=(
                f"A {old['period_type']} report for {start.isoformat()} to {end.isoformat()} was already "
                "generated today. Daily, weekly and monthly reports can be generated once per day."))
        return _create_snapshot(session, old["period_type"], start, end, regenerated_from=report_id, rolling_days=rolling)

@router.get("/{report_id}/pdf")
def export_report_pdf(report_id: int, session: Session = Depends(get_session)):
    ensure_report_table(session)
    report = _load(session, report_id)
    pdf = build_report_pdf(report)
    filename = f"GAStoKITA_Report_{report['start_date']}_to_{report['end_date']}_#{report['id']}.pdf".replace("#", "")
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})