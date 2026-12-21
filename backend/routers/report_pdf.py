from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.graphics.shapes import Drawing
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether)

BRAND = colors.HexColor("#1F3A5F")
LIGHT = colors.HexColor("#EEF2F7")

def _peso(v):
    return "N/A" if v is None else f"PHP {v:,.2f}"

def _num(v, d=2, suffix=""):
    return "N/A" if v is None else f"{v:,.{d}f}{suffix}"

def _pct(v):
    return "N/A" if v is None else f"{v:+.2f}%"

def _table(rows, col_widths, header=True):
    t = Table(rows, colWidths=col_widths, repeatRows=1 if header else 0)
    style = [("FONTSIZE", (0, 0), (-1, -1), 8.5),
             ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C5CCD6")),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT])]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), BRAND), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                  ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
    t.setStyle(TableStyle(style))
    return t

def build_report_pdf(report: dict) -> bytes:
    m, ai = report["metrics"], report.get("ai_insights") or {}
    ss = getSampleStyleSheet()
    title = ParagraphStyle("t", parent=ss["Title"], textColor=BRAND, fontSize=20, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=BRAND, fontSize=13, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.5, leading=13)
    bullet = ParagraphStyle("bl", parent=body, leftIndent=12, bulletIndent=2)
    small = ParagraphStyle("s", parent=body, fontSize=8, textColor=colors.HexColor("#555555"))

    def P(text, style=body):
        return Paragraph(escape(str(text)), style)

    def bullets(items):
        return [Paragraph(escape(str(i)), bullet, bulletText="\u2022") for i in items] or [P("None noted.", small)]

    period = m["period"]
    ov = m["overview"]
    story = [
        Paragraph("GAStoKITA Business Performance Report", title),
        P("U-Fuel Station", small), Spacer(1, 4),
        _table([["Reporting period", (f"Last {period['days']} days: {period['from_datetime'].replace('T', ' ')} to "
                           f"{period['to_datetime'].replace('T', ' ')}") if period.get("from_datetime")
                          else f"{period['start_date']} to {period['end_date']} ({period['days']} day(s))"],
                ["Report", report["report_name"]],
                ["Generated", str(report["generated_at"]).replace("T", " ")],
                ["Report ID", f"#{report['id']}"]], [40 * mm, 130 * mm], header=False),
    ]

    if not ai.get("available"):
        story += [Spacer(1, 6), _table(
            [["AI analysis was unavailable for this report. All numerical results are still valid."]],
            [170 * mm], header=False)]

    cmp_ = ov["comparison"]
    story += [Paragraph("A. Business Performance Overview", h2), _table([
        ["Metric", "Value"],
        ["Total sales revenue", _peso(ov["total_revenue"])],
        ["Total transactions", f"{ov['total_transactions']:,}"],
        ["Average transaction value", _peso(ov["average_transaction_value"])],
        ["Average daily revenue", _peso(ov["average_daily_revenue"])],
        ["Days with sales", f"{ov['days_with_sales']} of {ov['days_in_period']}"],
    ], [85 * mm, 85 * mm])]
    if cmp_.get("available"):
        story += [Spacer(1, 4), _table([
            ["Vs. previous period", cmp_["previous_start"] + " to " + cmp_["previous_end"], "Change"],
            ["Revenue", _peso(cmp_["previous_revenue"]), _pct(cmp_["revenue_change_percent"])],
            ["Transactions", f"{cmp_['previous_transactions']:,}", _pct(cmp_["transactions_change_percent"])],
            ["Fuel liters", _num(cmp_["previous_fuel_liters"]), _pct(cmp_["fuel_liters_change_percent"])],
        ], [55 * mm, 70 * mm, 45 * mm])]
    else:
        story += [P("Comparison with the previous period: not available. " + cmp_.get("note", ""), small)]
    if cmp_.get("available") and cmp_.get("note"):
        story += [P(cmp_["note"], small)]

    series = m.get("daily_revenue") or []
    if len(series) >= 2:
        d = Drawing(170 * mm, 55 * mm)
        ch = VerticalBarChart()
        ch.x, ch.y, ch.width, ch.height = 35, 18, 400, 85
        ch.data = [[x["revenue"] for x in series]]
        ch.bars[0].fillColor = BRAND
        step = max(1, -(-len(series) // 12))
        ch.categoryAxis.categoryNames = [x["date"][5:] if i % step == 0 else "" for i, x in enumerate(series)]
        ch.categoryAxis.labels.fontSize = 6
        ch.categoryAxis.labels.angle = 0
        ch.categoryAxis.labels.boxAnchor = "n"
        ch.categoryAxis.labels.fontSize = 7
        ch.categoryAxis.labels.dy = -2
        ch.valueAxis.labels.fontSize = 7
        ch.valueAxis.valueMin = 0
        d.add(ch)
        story += [Spacer(1, 4), P("Daily revenue (PHP)", small), d]

    fuel = m["fuel"]
    story += [Paragraph("B. Fuel Performance", h2)]
    if fuel["by_type"]:
        rows = [["Fuel", "Liters", "Revenue", "Gross profit", "Margin"]]
        for f in fuel["by_type"]:
            rows.append([f["fuel_name"], _num(f["liters_sold"]), _peso(f["revenue"]),
                         _peso(f["gross_profit"]), _num(f["margin_percent"], 2, "%")])
        story += [_table(rows, [35 * mm, 30 * mm, 40 * mm, 40 * mm, 25 * mm]),
                  P(f"Total fuel volume: {_num(fuel['total_liters'])} L. Best-selling fuel by revenue: "
                    f"{fuel['best_selling_fuel']}."
                    + (f" Highest margin: {fuel['highest_margin_fuel']}." if fuel.get("highest_margin_fuel") else ""), small)]
    else:
        story += [P("No fuel sales in this period.")]

    oil = m["oil"]
    story += [Paragraph("C. Oil and Product Performance", h2)]
    if oil["top_products"]:
        rows = [["Product", "Qty", "Revenue", "Est. cost", "Est. profit", "Margin"]]
        rows += [[f"{o['brand'] or ''} {o['name']}".strip(), f"{o['quantity_sold']:,}", _peso(o["revenue"]),
                  "not set*" if o.get("cost_missing") else _peso(o["cost_of_goods"]),
                  _peso(o["gross_profit"]),
                  _num(o["margin_percent"], 1, "%")]
                 for o in oil["top_products"]]
        story += [_table(rows, [48 * mm, 14 * mm, 28 * mm, 28 * mm, 28 * mm, 18 * mm]),
                  P("Oil profit is an estimate: cost = units sold x the product's current average cost "
                    "(the same method as the Analytics dashboard)."
                    + (" *No cost is recorded for this product, so its profit equals its full sales; set the cost "
                       "in Inventory." if any(o.get("cost_missing") for o in oil["top_products"]) else ""), small)]
    else:
        story += [P("No oil/product sales in this period.")]

    dm = m["demand"]
    story += [Paragraph("D. Customer Activity and Demand", h2)]
    if dm.get("available"):
        story += [P(f"Peak 3-hour window: {dm['peak_window_3h']} ({dm['peak_window_transactions']:,} transactions).")]
        story += [_table([["Top hours", "Transactions"]] + [[h["hour"], f"{h['transactions']:,}"] for h in dm["top_hours"]],
                         [60 * mm, 40 * mm]), Spacer(1, 4)]
        story += [_table([["Busiest days", "Transactions", "Revenue"]] +
                         [[x["day"], f"{x['transactions']:,}", _peso(x["revenue"])] for x in dm["busiest_days_of_week"]],
                         [60 * mm, 40 * mm, 50 * mm]), Spacer(1, 4)]
        story += [_table([["High-demand slots", "Hour", "Transactions"]] +
                         [[x["day"], x["hour"], f"{x['transactions']:,}"] for x in dm["high_demand_slots"]],
                         [60 * mm, 40 * mm, 40 * mm])]
    else:
        story += [P("No transactions available to analyze demand.")]
    pp = m["purchase_patterns"]
    story += [Spacer(1, 4), P(f"Average fuel transaction: {_peso(pp['avg_fuel_transaction_value'])} "
                              f"({_num(pp['avg_liters_per_fuel_transaction'])} L). "
                              f"Average oil transaction: {_peso(pp['avg_oil_transaction_value'])}.")]
    if pp["payment_mix"]:
        story += [_table([["Payment method", "Transactions", "Revenue", "Share"]] +
                         [[x["method"], f"{x['transactions']:,}", _peso(x["revenue"]),
                           _num(x["revenue_share_percent"], 1, "%")] for x in pp["payment_mix"]],
                         [50 * mm, 35 * mm, 50 * mm, 30 * mm])]

    fin = m["financial"]
    fin_rows = [
        ["Item", "Amount"],
        ["Total revenue", _peso(fin["total_revenue"])],
        ["Fuel cost of goods (FIFO)", _peso(fin["fuel_cost_of_goods"])],
        ["Fuel gross profit", _peso(fin["fuel_gross_profit"])],
        ["Oil cost of goods (estimated)", _peso(fin["oil_cost_of_goods"])],
        ["Oil gross profit (estimated)", _peso(fin["oil_gross_profit"])],
        ["Total gross profit", _peso(fin["total_gross_profit"])],
        ["Total gross margin", _num(fin["total_gross_margin_percent"], 2, "%")],
        ["Operating expenses", _peso(fin["operating_expenses"])],
        ["Operating expenses (% of revenue)", _num(fin["operating_expenses_percent_of_revenue"], 2, "%")],
        ["Net operating result (estimated)", _peso(fin["net_operating_result"])],
    ]
    story += [Paragraph("E. Financial Performance", h2), _table(fin_rows, [85 * mm, 85 * mm]), P(fin["scope_note"], small), P(fin["net_operating_result_note"], small)]
    inv = fin.get("inventory_purchases")
    if inv:
        story += [Spacer(1, 4), _table([
            ["Stock purchases (informational)", "Amount"],
            ["Fuel restock", _peso(inv["fuel_restock"])],
            ["Oil restock", _peso(inv["oil_restock"])],
        ], [85 * mm, 85 * mm]), P(inv["note"], small)]

    story += [Paragraph("F. AI-Generated Business Insights", h2)]
    if ai.get("available"):
        story += [P(ai["overall_assessment"])]
        for label, key in [("Positive observations", "positive_observations"),
                           ("Areas of concern", "areas_of_concern"),
                           ("Notable trends", "notable_trends"),
                           ("Business recommendations", "business_recommendations"),
                           ("Operational recommendations", "operational_recommendations")]:
            story += [KeepTogether([Paragraph(f"<b>{label}</b>", body), Spacer(1, 2)] + bullets(ai.get(key, [])))]
            story += [Spacer(1, 3)]
        story += [P("Insights were generated by AI from the calculated figures above and should be reviewed "
                    "by the station owner before acting on them.", small)]
    else:
        story += [P(ai.get("message", "AI analysis is unavailable for this report."))]

    story += [Paragraph("Data notes", h2)] + [Paragraph(escape(x), bullet, bulletText="\u2022") for x in m["data_limitations"]]

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.grey)
        canvas.drawString(20 * mm, 10 * mm, f"GAStoKITA - Report #{report['id']} - generated {str(report['generated_at'])[:16].replace('T', ' ')}")
        canvas.drawRightString(190 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
                      bottomMargin=18 * mm, title=report["report_name"], author="GAStoKITA").build(
        story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()