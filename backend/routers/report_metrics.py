from datetime import date, datetime, timedelta
from typing import Optional
from sqlmodel import Session, text
from routers.expenses import get_unified_expenses_summary

PERIOD_TYPES = ("daily", "weekly", "monthly", "custom")
MAX_CUSTOM_DAYS = 366
DAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]

def resolve_period(period_type: str, start: Optional[date] = None,
                   end: Optional[date] = None, ref_date: Optional[date] = None):

    if period_type not in PERIOD_TYPES:
        raise ValueError(f"period_type must be one of {', '.join(PERIOD_TYPES)}")
    today = date.today()
    ref = ref_date or today
    if ref > today:
        raise ValueError("The reporting date cannot be in the future.")

    if period_type == "daily":
        return ref, ref
    if period_type == "weekly":
        return ref - timedelta(days=6), ref
    if period_type == "monthly":
        return ref - timedelta(days=29), ref

    if not start or not end:
        raise ValueError("Custom reports need both a start date and an end date.")
    if end < start:
        raise ValueError("The end date cannot be earlier than the start date.")
    if end > today:
        raise ValueError("The end date cannot be in the future.")
    if (end - start).days + 1 > MAX_CUSTOM_DAYS:
        raise ValueError(f"Custom range is limited to {MAX_CUSTOM_DAYS} days.")
    return start, end

def previous_period(start: date, end: date):
    n = (end - start).days + 1
    prev_end = start - timedelta(days=1)
    return prev_end - timedelta(days=n - 1), prev_end

def _bounds(start: date, end: date):
    return (datetime.combine(start, datetime.min.time()),
            datetime.combine(end + timedelta(days=1), datetime.min.time()))

def _r(v, n=2):
    return round(float(v or 0), n)

def _pct_change(current: float, previous: float) -> Optional[float]:
    if not previous:
        return None
    return round((current - previous) / previous * 100, 2)

def _totals(session: Session, s: datetime, e: datetime) -> dict:
    p = {"s": s, "e": e}
    f_rev, f_liters, f_cnt = session.execute(text(
        "SELECT COALESCE(SUM(total_amount),0), COALESCE(SUM(liters_sold),0), COUNT(*) "
        "FROM sale WHERE sold_at >= :s AND sold_at < :e AND payment_status = 'paid'"), p).one()
    o_rev, o_qty, o_cnt = session.execute(text(
        "SELECT COALESCE(SUM(total_amount),0), COALESCE(SUM(quantity),0), COUNT(*) "
        "FROM oil_sale WHERE sold_at >= :s AND sold_at < :e AND payment_status = 'paid'"), p).one()
    return {
        "fuel_revenue": _r(f_rev), "fuel_liters": _r(f_liters), "fuel_transactions": int(f_cnt or 0),
        "oil_revenue": _r(o_rev), "oil_units": int(o_qty or 0), "oil_transactions": int(o_cnt or 0),
        "total_revenue": _r((f_rev or 0) + (o_rev or 0)),
        "total_transactions": int((f_cnt or 0) + (o_cnt or 0)),
    }

def _earliest_sale_date(session: Session) -> Optional[date]:
    vals = []
    for table in ("sale", "oil_sale"):
        v = session.execute(text(
            f"SELECT MIN(sold_at) FROM {table} WHERE payment_status = 'paid'")).scalar()
        if v:
            vals.append(datetime.fromisoformat(str(v)).date())
    return min(vals) if vals else None


def _fuel_profit(session: Session, s: datetime, e: datetime) -> list:
    sql = text("""
        WITH sales_in_period AS (
            SELECT id, fuel_id, liters_sold, total_amount AS revenue
            FROM sale
            WHERE sold_at >= :s AND sold_at < :e AND payment_status = 'paid'
        ),
        cogs AS (
            SELECT s.fuel_id,
                   COALESCE(SUM(fsb.liters_consumed * fb.cost_per_liter), 0) AS total_cost,
                   COALESCE(SUM(fsb.liters_consumed), 0) AS liters_from_batches
            FROM sales_in_period s
            LEFT JOIN fuel_sale_batch fsb ON fsb.sale_id = s.id
            LEFT JOIN fuel_batch fb ON fb.id = fsb.batch_id
            GROUP BY s.fuel_id
        ),
        fallback_cost AS (
            SELECT fb.fuel_id,
                   CASE WHEN SUM(fb.liters_initial) > 0
                        THEN SUM(fb.liters_initial * fb.cost_per_liter) / SUM(fb.liters_initial)
                        ELSE 0 END AS avg_cost
            FROM fuel_batch fb GROUP BY fb.fuel_id
        ),
        agg AS (
            SELECT s.fuel_id, f.name AS fuel_name,
                   SUM(s.liters_sold) AS liters_sold, SUM(s.revenue) AS revenue,
                   COALESCE(c.total_cost, 0) AS cogs_from_fifo,
                   COALESCE(c.liters_from_batches, 0) AS liters_fifo,
                   COALESCE(fc.avg_cost, 0) AS fallback_avg_cost,
                   COUNT(*) AS txns
            FROM sales_in_period s
            JOIN fuel f ON f.id = s.fuel_id
            LEFT JOIN cogs c ON c.fuel_id = s.fuel_id
            LEFT JOIN fallback_cost fc ON fc.fuel_id = s.fuel_id
            GROUP BY s.fuel_id, f.name, c.total_cost, c.liters_from_batches, fc.avg_cost
        )
        SELECT fuel_id, fuel_name, liters_sold, revenue,
               (cogs_from_fifo + MAX(liters_sold - liters_fifo, 0) * fallback_avg_cost) AS total_cost,
               liters_fifo, txns
        FROM agg
    """)
    out = []
    for fuel_id, name, liters, revenue, total_cost, liters_fifo, txns in session.execute(
            sql, {"s": s, "e": e}).fetchall():
        liters, revenue, total_cost = float(liters or 0), float(revenue or 0), float(total_cost or 0)
        liters_fifo = float(liters_fifo or 0)
        cost_known = total_cost > 0
        if not cost_known and revenue > 0:
            last = session.execute(text(
                "SELECT cost_per_liter FROM fuel_batch WHERE fuel_id=:fid "
                "ORDER BY restocked_at DESC LIMIT 1"), {"fid": fuel_id}).fetchone()
            if last and last[0]:
                total_cost = liters * float(last[0])
                cost_known = True
        profit = revenue - total_cost if cost_known else None
        out.append({
            "fuel_id": fuel_id, "fuel_name": name,
            "transactions": int(txns or 0),
            "liters_sold": _r(liters), "revenue": _r(revenue),
            "cost_of_goods": _r(total_cost) if cost_known else None,
            "gross_profit": _r(profit) if cost_known else None,
            "margin_percent": _r(profit / revenue * 100) if cost_known and revenue else None,
            "avg_price_per_liter": _r(revenue / liters) if liters else None,
            "fifo_tracked_percent": _r(min(liters_fifo / liters, 1) * 100, 1) if liters else None,
        })
    out.sort(key=lambda x: x["revenue"], reverse=True)
    return out


def _oil_products(session: Session, s: datetime, e: datetime) -> list:
    rows = session.execute(text("""
        SELECT op.id, op.brand, op.name, SUM(os.quantity), SUM(os.total_amount), op.cost
        FROM oil_sale os JOIN oil_product op ON op.id = os.oil_product_id
        WHERE os.sold_at >= :s AND os.sold_at < :e AND os.payment_status = 'paid'
        GROUP BY op.id, op.brand, op.name, op.cost
        ORDER BY SUM(os.quantity) DESC
    """), {"s": s, "e": e}).fetchall()
    out = []
    for oil_id, brand, name, qty, revenue, cost in rows:
        qty, revenue, cost = int(qty or 0), float(revenue or 0), float(cost or 0)
        cogs = qty * cost
        out.append({
            "oil_id": oil_id, "brand": brand, "name": name,
            "quantity_sold": qty, "revenue": _r(revenue),
            "cost_per_unit": _r(cost), "cost_of_goods": _r(cogs),
            "gross_profit": _r(revenue - cogs),
            "margin_percent": _r((revenue - cogs) / revenue * 100) if revenue else None,
            "cost_missing": cost <= 0,
        })
    return out

def _demand(session: Session, s: datetime, e: datetime) -> dict:
    p = {"s": s, "e": e}
    cells = {}
    for table in ("sale", "oil_sale"):
        rows = session.execute(text(f"""
            SELECT CAST(strftime('%w', sold_at) AS INTEGER), CAST(strftime('%H', sold_at) AS INTEGER),
                   COUNT(*), COALESCE(SUM(total_amount),0)
            FROM {table}
            WHERE sold_at >= :s AND sold_at < :e AND payment_status = 'paid'
            GROUP BY 1, 2
        """), p).fetchall()
        for dow, hour, cnt, rev in rows:
            c = cells.setdefault((dow, hour), [0, 0.0])
            c[0] += cnt
            c[1] += float(rev or 0)
    if not cells:
        return {"available": False}

    hourly = [0] * 24
    by_dow = {d: [0, 0.0] for d in range(7)}
    for (dow, hour), (cnt, rev) in cells.items():
        hourly[hour] += cnt
        by_dow[dow][0] += cnt
        by_dow[dow][1] += rev

    best_i = max(range(22), key=lambda i: sum(hourly[i:i + 3]))
    top_hours = sorted(range(24), key=lambda h: hourly[h], reverse=True)[:3]
    days = sorted(by_dow.items(), key=lambda kv: kv[1][0], reverse=True)
    top_cells = sorted(cells.items(), key=lambda kv: kv[1][0], reverse=True)[:5]
    return {
        "available": True,
        "peak_window_3h": f"{best_i:02d}:00 - {best_i + 3:02d}:00",
        "peak_window_transactions": sum(hourly[best_i:best_i + 3]),
        "top_hours": [{"hour": f"{h:02d}:00", "transactions": hourly[h]} for h in top_hours if hourly[h]],
        "hourly_transactions": {f"{h:02d}:00": c for h, c in enumerate(hourly) if c},
        "busiest_days_of_week": [
            {"day": DAY_NAMES[d], "transactions": v[0], "revenue": _r(v[1])} for d, v in days if v[0]][:3],
        "high_demand_slots": [
            {"day": DAY_NAMES[d], "hour": f"{h:02d}:00", "transactions": v[0]} for (d, h), v in top_cells],
    }


def _daily_revenue(session: Session, s: datetime, e: datetime) -> dict:
    acc = {}
    for table in ("sale", "oil_sale"):
        for d, rev in session.execute(text(f"""
            SELECT DATE(sold_at), COALESCE(SUM(total_amount),0) FROM {table}
            WHERE sold_at >= :s AND sold_at < :e AND payment_status = 'paid' GROUP BY DATE(sold_at)
        """), {"s": s, "e": e}).fetchall():
            acc[str(d)] = acc.get(str(d), 0.0) + float(rev or 0)
    start_d, end_d = s.date(), (e - timedelta(microseconds=1)).date()
    series, cur = [], start_d
    while cur <= end_d:
        series.append({"date": cur.isoformat(), "revenue": _r(acc.get(cur.isoformat(), 0))})
        cur += timedelta(days=1)
    with_sales = [x for x in series if x["revenue"] > 0]
    return {
        "series": series,
        "days_in_period": len(series),
        "days_with_sales": len(with_sales),
        "best_day": max(with_sales, key=lambda x: x["revenue"]) if with_sales else None,
        "weakest_day_with_sales": min(with_sales, key=lambda x: x["revenue"]) if with_sales else None,
    }

def _payment_mix(session: Session, s: datetime, e: datetime) -> list:
    acc = {}
    for table in ("sale", "oil_sale"):
        for method, cnt, rev in session.execute(text(f"""
            SELECT COALESCE(payment_method,'unknown'), COUNT(*), COALESCE(SUM(total_amount),0)
            FROM {table} WHERE sold_at >= :s AND sold_at < :e AND payment_status = 'paid'
            GROUP BY payment_method
        """), {"s": s, "e": e}).fetchall():
            a = acc.setdefault(method, [0, 0.0])
            a[0] += cnt
            a[1] += float(rev or 0)
    total = sum(v[1] for v in acc.values())
    return sorted(({"method": m, "transactions": v[0], "revenue": _r(v[1]),
                    "revenue_share_percent": _r(v[1] / total * 100, 1) if total else None}
                   for m, v in acc.items()), key=lambda x: x["revenue"], reverse=True)



def _expenses(session: Session, start: date, end: date) -> dict:
    try:
        summ = get_unified_expenses_summary(start_date=start, end_date=end, session=session)["summary"]
    except Exception as exc:
        return {"available": False, "reason": f"Expense records could not be read ({type(exc).__name__})."}
    return {
        "available": True,
        "operating_expenses": _r(summ["operational_expenses"]),
        "fuel_restock_purchases": _r(summ["fuel_restock_expenses"]),
        "oil_restock_purchases": _r(summ["oil_restock_expenses"]),
    }

def rolling_dates(rolling_days: int, now: Optional[datetime] = None):
    now = now or datetime.now()
    return (now - timedelta(days=rolling_days)).date(), now.date()

def build_report_metrics(session: Session, period_type: str, start: date, end: date,
                         rolling_days: Optional[int] = None, now: Optional[datetime] = None) -> dict:
    if rolling_days:
        now = now or datetime.now()
        s, e = now - timedelta(days=rolling_days), now
        ps, pe = s - timedelta(days=rolling_days), s
        start, end = s.date(), now.date()
        p_start, p_end = ps.date(), pe.date()
        span_days = rolling_days
    else:
        s, e = _bounds(start, end)
        p_start, p_end = previous_period(start, end)
        ps, pe = _bounds(p_start, p_end)
        span_days = (end - start).days + 1
    cur = _totals(session, s, e)

    prev = _totals(session, ps, pe)
    earliest = _earliest_sale_date(session)
    comparison = {"previous_start": p_start.isoformat(), "previous_end": p_end.isoformat(),
                  "available": False}
    if earliest is None or earliest > p_end:
        comparison["note"] = "No paid sales recorded in the previous equivalent period."
    else:
        partial = earliest > p_start
        comparison.update({
            "available": prev["total_transactions"] > 0,
            "previous_revenue": prev["total_revenue"],
            "previous_transactions": prev["total_transactions"],
            "previous_fuel_liters": prev["fuel_liters"],
            "revenue_change_percent": _pct_change(cur["total_revenue"], prev["total_revenue"]),
            "transactions_change_percent": _pct_change(cur["total_transactions"], prev["total_transactions"]),
            "fuel_liters_change_percent": _pct_change(cur["fuel_liters"], prev["fuel_liters"]),
        })
        if partial:
            comparison["note"] = (f"System data only starts on {earliest.isoformat()}, so the previous "
                                  "period is only partly covered and the comparison is not like-for-like.")

    daily = _daily_revenue(session, s, e)
    fuel = _fuel_profit(session, s, e)
    oils = _oil_products(session, s, e)
    demand = _demand(session, s, e)

    fuel_costed = [f for f in fuel if f["gross_profit"] is not None]
    best_fuel = max(fuel, key=lambda f: f["revenue"])["fuel_name"] if fuel else None
    best_margin = max(fuel_costed, key=lambda f: f["margin_percent"])["fuel_name"] if fuel_costed else None

    fuel_rev = cur["fuel_revenue"]
    fuel_cogs = _r(sum(f["cost_of_goods"] for f in fuel_costed)) if fuel_costed else None
    fuel_gp = _r(sum(f["gross_profit"] for f in fuel_costed)) if fuel_costed else None
    oil_rev = cur["oil_revenue"]
    oil_uncosted = [o for o in oils if o["cost_missing"]]
    oil_uncosted_rev = _r(sum(o["revenue"] for o in oil_uncosted))
    oil_cogs = _r(sum(o["cost_of_goods"] for o in oils))
    oil_gp = _r(sum(o["gross_profit"] for o in oils))
    oil_costed = [o for o in oils if not o["cost_missing"]]
    best_oil_margin = max(oil_costed, key=lambda o: o["margin_percent"] or 0) if oil_costed else None

    exp = _expenses(session, start, end)
    op_exp = exp.get("operating_expenses") if exp["available"] else None

    fuel_complete = fuel_rev == 0 or fuel_gp is not None
    total_cogs = _r((fuel_cogs or 0) + oil_cogs) if fuel_complete else None
    total_gp = _r((fuel_gp or 0) + oil_gp) if fuel_complete else None
    net = _r(total_gp - op_exp) if total_gp is not None and op_exp is not None else None
    missing_txt = (f" It includes PHP {oil_uncosted_rev:,.2f} of oil sales from {len(oil_uncosted)} product(s) with "
                   "no cost set, counted as full profit exactly as the Analytics dashboard does.") if oil_uncosted else ""
    if net is not None:
        net_note = ("Net operating result = total gross profit minus recorded operational expenses. "
                    "It is an estimate because oil cost uses each product's current average cost." + missing_txt)
    elif total_gp is None:
        net_note = "Not reported: fuel cost data is missing, so a reliable net result cannot be calculated."
    else:
        net_note = "Not reported: operational expense records could not be read."

    financial = {
        "total_revenue": cur["total_revenue"],
        "fuel_revenue": fuel_rev,
        "oil_revenue": oil_rev,
        "fuel_cost_of_goods": fuel_cogs,
        "fuel_gross_profit": fuel_gp,
        "fuel_gross_margin_percent": _r(fuel_gp / fuel_rev * 100) if fuel_gp is not None and fuel_rev else None,
        "oil_cost_of_goods": oil_cogs,
        "oil_gross_profit": oil_gp,
        "oil_gross_margin_percent": _r(oil_gp / oil_rev * 100) if oil_rev else None,
        "oil_profit_is_estimate": True,
        "oil_sales_without_cost": oil_uncosted_rev,
        "total_cost_of_goods": total_cogs,
        "total_gross_profit": total_gp,
        "total_gross_margin_percent": _r(total_gp / cur["total_revenue"] * 100)
        if total_gp is not None and cur["total_revenue"] else None,
        "operating_expenses": op_exp,
        "operating_expenses_percent_of_revenue": _r(op_exp / cur["total_revenue"] * 100)
        if op_exp is not None and cur["total_revenue"] else None,
        "inventory_purchases": {
            "fuel_restock": exp.get("fuel_restock_purchases"),
            "oil_restock": exp.get("oil_restock_purchases"),
            "note": "Stock purchases made in the period. Informational only: not an operating expense "
                    "and not deducted from profit (their cost reaches profit through cost of goods).",
        } if exp["available"] else None,
        "net_operating_result": net,
        "net_operating_result_note": net_note,
        "scope_note": "Gross profit covers fuel (FIFO batch cost) and oil (current average cost, estimated), "
                      "calculated the same way as the Analytics dashboard. Operating expenses are recorded "
                      "operational expenses only (restock purchases excluded).",
    }

    limitations = [
        "All figures use paid sales only (payment_status = 'paid') for fuel and oil.",
        "Oil/product profit is an estimate: it uses each product's current weighted-average cost "
        "(updated on every restock), not the cost at the moment of each sale. The Analytics dashboard "
        "uses the same method.",
        "Operating expenses include recorded operational expenses only; fuel and oil restock purchases "
        "are shown separately as inventory purchases and are not deducted.",
    ]
    if oil_uncosted:
        names = ", ".join(f"{(o['brand'] or '').strip()} {o['name']}".strip() for o in oil_uncosted[:5])
        more = f" and {len(oil_uncosted) - 5} more" if len(oil_uncosted) > 5 else ""
        limitations.append(f"{len(oil_uncosted)} oil product(s) sold have no cost set ({names}{more}). Like the Analytics "
                           f"dashboard, their sales (PHP {oil_uncosted_rev:,.2f}) are counted as full profit, so total "
                           "gross profit is overstated by that amount. Set their cost in Inventory to correct it.")
    if rolling_days:
        limitations.append(f"Sales cover a rolling window of the last {rolling_days} days up to the moment the report "
                           "was generated (same as the Analytics dashboard). Operating expenses are counted by calendar "
                           "date, including the whole first day.")
    if not exp["available"]:
        limitations.append(exp["reason"])
    if any(f["fifo_tracked_percent"] is not None and f["fifo_tracked_percent"] < 99.9 for f in fuel):
        limitations.append("Some fuel liters had no FIFO batch link, so an average batch cost was used "
                           "for those liters (see fifo_tracked_percent per fuel type).")
    if comparison.get("note"):
        limitations.append(comparison["note"])
    if cur["total_transactions"] == 0:
        limitations.append("No paid transactions were recorded in this period.")

    return {
        "period": {"type": period_type, "start_date": start.isoformat(), "end_date": end.isoformat(),
                   "days": span_days, "rolling_days": rolling_days,
                   "from_datetime": s.isoformat(timespec="minutes") if rolling_days else None,
                   "to_datetime": e.isoformat(timespec="minutes") if rolling_days else None},
        "overview": {**cur,
                     "average_transaction_value": _r(cur["total_revenue"] / cur["total_transactions"])
                     if cur["total_transactions"] else None,
                     "average_daily_revenue": _r(cur["total_revenue"] / span_days),
                     "days_with_sales": daily["days_with_sales"],
                     "days_in_period": daily["days_in_period"],
                     "best_day": daily["best_day"],
                     "weakest_day_with_sales": daily["weakest_day_with_sales"],
                     "comparison": comparison},
        "daily_revenue": daily["series"],
        "fuel": {"by_type": fuel, "total_liters": cur["fuel_liters"], "total_revenue": fuel_rev,
                 "best_selling_fuel": best_fuel, "highest_margin_fuel": best_margin},
        "oil": {"available": bool(oils), "top_products": oils[:10],
                "total_revenue": oil_rev, "total_units": cur["oil_units"],
                "total_cost_of_goods": oil_cogs, "total_gross_profit": oil_gp,
                "gross_margin_percent": _r(oil_gp / oil_rev * 100) if oil_rev else None,
                "revenue_without_cost": oil_uncosted_rev,
                "highest_margin_product": (f"{(best_oil_margin['brand'] or '').strip()} {best_oil_margin['name']}".strip()
                                           if best_oil_margin else None),
                "products_without_cost": len(oil_uncosted),
                "profit_available": bool(oils),
                "profit_basis": "estimate using current weighted-average cost per unit"},
        "demand": demand,
        "purchase_patterns": {
            "avg_fuel_transaction_value": _r(fuel_rev / cur["fuel_transactions"]) if cur["fuel_transactions"] else None,
            "avg_liters_per_fuel_transaction": _r(cur["fuel_liters"] / cur["fuel_transactions"]) if cur["fuel_transactions"] else None,
            "avg_oil_transaction_value": _r(cur["oil_revenue"] / cur["oil_transactions"]) if cur["oil_transactions"] else None,
            "payment_mix": _payment_mix(session, s, e),
        },
        "financial": financial,
        "data_limitations": limitations,
    }