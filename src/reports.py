"""Excel workbook, static HTML dashboard, preview chart and doc updates."""
import html
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
NAVY, TEAL, AMBER, RED = "16324F", "0E7C7B", "E8A33D", "C0392B"
INR = '#,##0'
INR_LAKH = '#,##0,," cr"'


def cr(v):  # rupees -> crore string
    return f"₹{v / 1e7:.2f} crore"


def lakh(v):
    return f"₹{v / 1e5:.1f} lakh"


def build_buyer_execution_queue(pos, health, snapshot_date="2026-12-14"):
    """Turn routine PO exceptions into a prioritised buyer follow-up queue."""
    cols = ["part_id", "part_name", "criticality", "health_class",
            "cover_weeks", "lt_weeks"]
    queue = pos.merge(health[cols], on="part_id", how="left").copy()
    queue["revised_eta"] = pd.to_datetime(queue["revised_eta"])
    queue["days_to_eta"] = (queue["revised_eta"] - pd.Timestamp(snapshot_date)).dt.days
    shortage = queue.health_class.eq("Shortage risk")
    queue["attention_reason"] = ""
    queue.loc[queue.billing_exception, "attention_reason"] = "Billing exception"
    queue.loc[queue.receipt_exception, "attention_reason"] = "Receiving exception"
    queue.loc[queue.days_to_eta < 0, "attention_reason"] = "Past due delivery"
    queue.loc[queue.ack_status.eq("Pending"), "attention_reason"] = "Supplier acknowledgement pending"
    queue.loc[queue.ack_status.eq("Revised date proposed"), "attention_reason"] = "Supplier proposed revised date"
    queue.loc[shortage & (queue.days_to_eta <= queue.lt_weeks * 7),
              "attention_reason"] = "Shortage risk — pull in / expedite"
    queue = queue[queue.attention_reason.ne("")].copy()
    queue["recommended_action"] = "Follow up and confirm revised ETA"
    queue.loc[queue.attention_reason.eq("Billing exception"), "recommended_action"] = "Resolve invoice / payment exception"
    queue.loc[queue.attention_reason.eq("Receiving exception"), "recommended_action"] = "Resolve receipt and quality disposition"
    queue.loc[queue.attention_reason.eq("Past due delivery"), "recommended_action"] = "Expedite shipment and escalate supplier"
    queue.loc[queue.attention_reason.eq("Shortage risk — pull in / expedite"), "recommended_action"] = "Request pull-in; align planning and manufacturing"
    queue["priority"] = "P2"
    queue.loc[queue.attention_reason.isin(["Past due delivery", "Receiving exception", "Billing exception"]), "priority"] = "P1"
    queue.loc[queue.attention_reason.eq("Shortage risk — pull in / expedite"), "priority"] = "P1"
    queue = queue[["priority", "po_id", "part_id", "part_name", "supplier_id",
                   "buyer", "revised_eta", "days_to_eta", "open_qty", "open_value_inr",
                   "criticality", "health_class", "attention_reason", "recommended_action"]]
    return queue.sort_values(["priority", "days_to_eta", "open_value_inr"],
                             ascending=[True, True, False])


def _sheet(wb, title, df, widths=None, money_cols=(), pct_cols=()):
    ws = wb.create_sheet(title)
    hdr_fill = PatternFill("solid", fgColor=NAVY)
    for c, col in enumerate(df.columns, 1):
        cell = ws.cell(row=1, column=c, value=col)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = hdr_fill
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    for r, row in enumerate(df.itertuples(index=False), 2):
        for c, val in enumerate(row, 1):
            cell = ws.cell(row=r, column=c, value=val)
            if df.columns[c - 1] in money_cols and isinstance(val, (int, float)):
                cell.number_format = INR
            if df.columns[c - 1] in pct_cols and isinstance(val, (int, float)):
                cell.number_format = '0.0%'
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for c, col in enumerate(df.columns, 1):
        w = (widths or {}).get(col, min(max(len(str(col)) + 2, 12), 34))
        ws.column_dimensions[get_column_letter(c)].width = w
    return ws


def write_excel(kpi, health, actions, po_candidates, matrix, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "README"
    lines = [
        "Inventory Optimization & Excess/Obsolete (E&Z) Reduction",
        "",
        "Synthetic, seeded scenario (same factory as the companion MRP project,",
        "extended with consumables/spares and 52-week consumption history).",
        "Not real company data. See README.md for formulas and assumptions.",
        "",
        f"SKUs: {kpi['skus']}  |  Inventory value: {cr(kpi['inventory_value_inr'])}",
        f"Excess value: {cr(kpi['excess_value_inr'])} ({kpi['excess_pct_of_inventory']:.1f}% of inventory)",
        f"Obsolete value: {lakh(kpi['obsolete_value_inr'])}  |  Provision: {lakh(kpi['provision_inr'])}",
        "",
        "Sheets: KPI Dashboard | ABC-XYZ | Item Health | E&Z Actions |",
        "Safety Stock | PO Candidates | Data Dictionary",
    ]
    for r, line in enumerate(lines, 1):
        ws.cell(row=r, column=1, value=line).font = Font(
            bold=(r == 1), size=14 if r == 1 else 11)
    ws.column_dimensions["A"].width = 95

    kpi_rows = pd.DataFrame([
        ("Inventory value", cr(kpi["inventory_value_inr"])),
        ("Excess value", f"{cr(kpi['excess_value_inr'])} ({kpi['excess_pct_of_inventory']:.1f}%)"),
        ("Obsolete SKUs / value", f"{kpi['obsolete_skus']} / {lakh(kpi['obsolete_value_inr'])}"),
        ("Non-moving SKUs", kpi["non_moving_skus"]),
        ("Slow-moving SKUs", kpi["slow_moving_skus"]),
        ("Provision estimate", lakh(kpi["provision_inr"])),
        ("Disposition recovery estimate", lakh(kpi["disposition_recovery_inr"])),
        ("PO cancel/reschedule candidates", f"{kpi['po_cancel_candidate_lines']} parts / {cr(kpi['po_cancel_candidate_value_inr'])}"),
        ("Safety-stock right-sizing release", lakh(kpi["safety_stock_release_inr"])),
        ("Carrying cost of excess / yr", lakh(kpi["carrying_cost_excess_inr_yr"])),
        ("Working-capital release (base)", cr(kpi["wc_release_base_inr"])),
        ("Working-capital release (conservative)", cr(kpi["wc_release_conservative_inr"])),
    ], columns=["Metric", "Value"])
    _sheet(wb, "KPI Dashboard", kpi_rows, {"Metric": 42, "Value": 30})

    _sheet(wb, "ABC-XYZ", matrix,
           money_cols=("inventory_value_inr", "excess_value_inr"))

    item_health = health[[
        "part_id", "part_name", "category", "planning_type", "abc_class",
        "xyz_class", "segment", "health_class", "on_hand_qty", "free_qty",
        "forward_weekly_demand", "cover_weeks", "target_cover_weeks",
        "weeks_since_last_issue", "inventory_value_inr", "excess_qty",
        "excess_value_inr", "provision_inr"]].copy()
    item_health["cover_weeks"] = item_health.cover_weeks.replace(
        [float("inf")], 999).round(1)
    ws = _sheet(wb, "Item Health", item_health.sort_values(
        "excess_value_inr", ascending=False),
        money_cols=("inventory_value_inr", "excess_value_inr", "provision_inr"))
    col = get_column_letter(list(item_health.columns).index("excess_value_inr") + 1)
    ws.conditional_formatting.add(
        f"{col}2:{col}{len(item_health) + 1}",
        ColorScaleRule(start_type="min", start_color="F2F7FB",
                       end_type="max", end_color="E8A33D"))

    _sheet(wb, "E&Z Actions", actions,
           money_cols=("excess_value_inr", "provision_inr", "recovery_value_inr"),
           pct_cols=("recovery_pct",))

    ss = health[["part_id", "part_name", "planning_type", "abc_class",
                 "service_level", "forward_weekly_demand", "demand_std_weekly",
                 "lt_weeks", "safety_stock", "safety_stock_recommended",
                 "safety_stock_value_delta_inr", "reorder_point"]].copy()
    ss = ss.sort_values("safety_stock_value_delta_inr", ascending=False)
    ws = _sheet(wb, "Safety Stock", ss,
                money_cols=("safety_stock_value_delta_inr",),
                pct_cols=("service_level",))
    col = get_column_letter(list(ss.columns).index("safety_stock_value_delta_inr") + 1)
    ws.conditional_formatting.add(
        f"{col}2:{col}{len(ss) + 1}",
        CellIsRule(operator="greaterThan", formula=["0"],
                   fill=PatternFill("solid", fgColor="FDEBD0")))

    _sheet(wb, "PO Candidates", po_candidates,
           money_cols=("cancel_candidate_value_inr",))

    dictionary = pd.DataFrame([
        ("abc_class", "A/B/C by cumulative annual consumption value (80/95% cutoffs)"),
        ("xyz_class", "X/Y/Z by weekly demand CV (<=0.5 / <=1.0 / >1.0)"),
        ("planning_type", "MRP = dependent-demand production part; Reorder point = consumable/spare/fastener"),
        ("forward_weekly_demand", "Mean weekly issues, last 13 weeks"),
        ("cover_weeks", "Free qty (usable - allocated) / forward weekly demand"),
        ("excess_qty", "Free qty above max stock level (target cover x demand + recommended safety stock)"),
        ("health_class", "Obsolete / Non-moving / Slow-moving / Excess / Healthy / Shortage risk (mutually exclusive)"),
        ("provision_inr", "Excess value x provision % by health class (90/50/25/10%)"),
        ("safety_stock_recommended", "z x sqrt(LT x sigma_d^2 + d^2 x sigma_LT^2), z by ABC service level"),
        ("reorder_point", "d x LT + safety stock; reorder-point SKUs only"),
        ("cancel_candidate_value_inr", "Open PO qty above max stock level, valued at unit cost"),
    ], columns=["Field", "Definition"])
    _sheet(wb, "Data Dictionary", dictionary, {"Field": 32, "Definition": 100})
    wb.save(path)


def write_preview(kpi, health, actions, path):
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6),
                             gridspec_kw={"width_ratios": [1.1, 1.3, 1]})
    order = ["Obsolete", "Non-moving", "Slow-moving", "Excess",
             "Healthy", "Shortage risk"]
    colors = {"Obsolete": "#C0392B", "Non-moving": "#E67E22",
              "Slow-moving": "#E8A33D", "Excess": "#F2C572",
              "Healthy": "#0E7C7B", "Shortage risk": "#16324F"}
    by_health = health.groupby("health_class").excess_value_inr.sum() / 1e5
    vals = [by_health.get(o, 0) for o in order]
    axes[0].barh(order[::-1], vals[::-1],
                 color=[colors[o] for o in order[::-1]])
    axes[0].set_xlabel("Excess value (₹ lakh)")
    axes[0].set_title("Excess value by stock-health class")

    top = actions.head(10).iloc[::-1]
    axes[1].barh(top.part_name, top.excess_value_inr / 1e5, color="#16324F")
    axes[1].set_xlabel("Excess value (₹ lakh)")
    axes[1].set_title("Top 10 excess / E&Z parts")

    matrix = health.pivot_table(index="abc_class", columns="xyz_class",
                                values="excess_value_inr", aggfunc="sum",
                                fill_value=0) / 1e5
    matrix = matrix.reindex(index=["A", "B", "C"], columns=["X", "Y", "Z"],
                            fill_value=0)
    im = axes[2].imshow(matrix, cmap="YlOrBr")
    axes[2].set_xticks(range(3), ["X stable", "Y variable", "Z erratic"])
    axes[2].set_yticks(range(3), ["A", "B", "C"])
    for i in range(3):
        for j in range(3):
            axes[2].text(j, i, f"{matrix.iloc[i, j]:.0f}", ha="center",
                         va="center", fontsize=10)
    axes[2].set_title("Excess ₹ lakh by ABC-XYZ segment")
    fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)


def write_dashboard(kpi, health, actions, buyer_queue, path):
    cards = [
        ("P1 buyer follow-ups", str(kpi["buyer_p1_followups"]), "Resolve today"),
        ("Open PO exposure", cr(kpi["open_po_value_inr"]), "Supplier commitments"),
        ("Past-due / exception lines", str(kpi["buyer_exception_lines"]), "Delivery, receipt or billing"),
        ("Shortage-risk SKUs", str(kpi["shortage_risk_skus"]), "Protect production"),
    ]
    card_html = "".join(
        f'<div class="card"><div class="label">{html.escape(k)}</div>'
        f'<div class="value">{html.escape(str(v))}</div><div class="detail">{html.escape(d)}</div></div>'
        for k, v, d in cards)
    rows = "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in [
            r.part_id, r.part_name, r.segment if hasattr(r, "segment") else "",
            r.health_class, f"{r.excess_qty:,.0f}", lakh(r.excess_value_inr),
            r.disposition, lakh(r.recovery_value_inr), r.owner, r.priority])
        + "</tr>" for r in actions.head(10).itertuples())
    queue_rows = "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in [
            r.priority, r.po_id, r.part_name, r.supplier_id, r.revised_eta.date(),
            r.attention_reason, r.recommended_action]) + "</tr>"
        for r in buyer_queue.head(15).itertuples())
    seg = health.groupby("segment").agg(
        skus=("part_id", "count"),
        excess=("excess_value_inr", "sum")).reset_index()
    seg_rows = "".join(
        f"<tr><td>{r.segment}</td><td>{r.skus}</td><td>{lakh(r.excess)}</td></tr>"
        for r in seg.itertuples())
    doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>Inventory Optimization &amp; E&amp;Z Reduction</title>
<style>*{{box-sizing:border-box}}body{{margin:0;font-family:Inter,system-ui,sans-serif;background:#f3f5f8;color:#19283a}}.shell{{display:grid;grid-template-columns:250px 1fr;min-height:100vh}}aside{{background:#10233f;color:#dce8f7;padding:2rem 1.4rem}}.brand{{font-weight:800;font-size:1.25rem;color:#fff}}.brand span{{display:block;color:#59d0b2;font-size:.75rem;letter-spacing:.12em;margin-top:.35rem}}nav{{margin-top:3rem;display:grid;gap:.9rem;font-size:.9rem}}nav b{{color:#fff}}.scope{{position:absolute;bottom:2rem;font-size:.78rem;line-height:1.5;color:#9eb1c9;max-width:190px}}main{{padding:2.4rem;max-width:1500px}}.eyebrow{{color:#168b74;font-weight:700;text-transform:uppercase;letter-spacing:.08em;font-size:.75rem}}h1{{font-size:2rem;margin:.35rem 0}}h2{{font-size:1.1rem;margin:2rem 0 .7rem}}.note{{color:#627185;max-width:850px;line-height:1.5}}.cards{{display:grid;grid-template-columns:repeat(4,minmax(170px,1fr));gap:1rem;margin:1.8rem 0}}.card{{background:#fff;border-radius:14px;padding:1.15rem;border:1px solid #e3e8ee;box-shadow:0 3px 12px #172c4810}}.label{{font-size:.72rem;color:#607086;text-transform:uppercase;letter-spacing:.06em;font-weight:700}}.value{{font-size:1.65rem;font-weight:800;margin:.55rem 0 .2rem}}.detail{{font-size:.78rem;color:#748197}}section{{background:#fff;border:1px solid #e3e8ee;border-radius:14px;padding:1.2rem;margin-top:1rem}}table{{border-collapse:collapse;width:100%}}th,td{{padding:.65rem .55rem;border-bottom:1px solid #edf0f3;text-align:left;font-size:.84rem;vertical-align:top}}th{{color:#66758a;text-transform:uppercase;font-size:.68rem;letter-spacing:.05em}}tr:last-child td{{border:0}}.split{{display:grid;grid-template-columns:1.4fr 1fr;gap:1rem}}.callout{{background:#e9f8f4;border-left:4px solid #18a787;padding:1rem;border-radius:6px;line-height:1.45}}@media(max-width:900px){{.shell{{grid-template-columns:1fr}}aside{{display:none}}.cards{{grid-template-columns:repeat(2,1fr)}}.split{{grid-template-columns:1fr}}main{{padding:1.3rem}}}}</style></head>
<body><div class="shell"><aside><div class="brand">INVENTORY<span>OPTIMIZATION &amp; E&amp;Z</span></div><nav><b>Today&apos;s priorities</b><span>Supplier commitments</span><span>Production protection</span><span>Inventory actions</span><span>Performance view</span></nav><p class="scope">Synthetic training scenario<br>{kpi['skus']} SKUs · snapshot 14 Dec 2026<br>Not real company data.</p></aside><main><div class="eyebrow">Buyer I · inventory &amp; E&amp;Z reduction</div><h1>Keep material moving. Release cash responsibly.</h1>
<p class="note">A decision-first buyer cockpit combining supplier follow-up, production risk and E&amp;Z actions. It distinguishes immediate execution work from inventory opportunities.</p>
<div class="cards">{card_html}</div><div class="split"><section><h2>Today&apos;s supplier follow-up queue</h2><table><tr><th>Priority</th><th>PO</th><th>Part</th><th>Supplier</th><th>ETA</th><th>Reason</th><th>Next action</th></tr>{queue_rows}</table></section><section><h2>Buyer&apos;s decision rule</h2><div class="callout"><b>Protect production first.</b><br>Expedite shortage-risk items and close receiving or billing exceptions. Then confirm pending supplier commitments. Do not cancel or defer a PO until planning validates the stock position.</div><h2>Inventory opportunity</h2><p><b>{cr(kpi['excess_value_inr'])}</b> sits above policy cover; <b>{kpi['obsolete_skus']} SKUs</b> are obsolete. The E&amp;Z queue below is a separate value pool from timing push-outs.</p></section></div>
<section><h2>Top E&amp;Z disposition actions</h2>
<table><tr><th>Part</th><th>Name</th><th>Segment</th><th>Health</th><th>Excess qty</th>
<th>Excess value</th><th>Disposition</th><th>Recovery</th><th>Owner</th><th>Priority</th></tr>
{rows}</table></section><section><h2>ABC-XYZ inventory opportunity</h2><table><tr><th>Segment</th><th>SKUs</th><th>Excess value</th></tr>{seg_rows}</table></section>
<p class="note">Value guardrail: supplier pull-ins/pushouts manage timing; the E&amp;Z list addresses stock that is not needed. Do not add those value pools together.</p></main></div></body></html>"""
    Path(path).write_text(doc, encoding="utf-8")


def kpi_block(kpi):
    return f"""<!-- KPI:START -->
Scenario: {kpi['skus']} SKUs ({kpi['mrp_skus']} MRP-planned production parts,
{kpi['rop_skus']} reorder-point consumables/spares/fasteners), 52-week
consumption history, snapshot 14 Dec 2026.

| Metric | Value |
|---|---|
| Total inventory value | **{cr(kpi['inventory_value_inr'])}** |
| Excess above target cover + safety stock | **{cr(kpi['excess_value_inr'])} ({kpi['excess_pct_of_inventory']:.1f}% of inventory)** |
| Obsolete SKUs (no issue 26+ weeks, no forward demand) | **{kpi['obsolete_skus']} SKUs, {lakh(kpi['obsolete_value_inr'])}** |
| Non-moving / slow-moving SKUs | **{kpi['non_moving_skus']} / {kpi['slow_moving_skus']}** |
| Provision estimate on excess/E&Z | **{lakh(kpi['provision_inr'])}** |
| Disposition recovery estimate | **{lakh(kpi['disposition_recovery_inr'])}** |
| PO cancel/reschedule candidates (stock-position based) | **{kpi['po_cancel_candidate_lines']} parts, {cr(kpi['po_cancel_candidate_value_inr'])}** |
| Safety-stock right-sizing release (current > recommended) | **{lakh(kpi['safety_stock_release_inr'])}** |
| Carrying cost of excess at {kpi['carrying_cost_pct']:.0%}/yr | **{lakh(kpi['carrying_cost_excess_inr_yr'])} per year** |
| Working-capital release, base / conservative | **{cr(kpi['wc_release_base_inr'])} / {cr(kpi['wc_release_conservative_inr'])}** |

**The story:** {kpi['story']}

**Sensitivity:** {kpi['sensitivity_text']}
<!-- KPI:END -->"""


def update_readme(kpi, path):
    text = Path(path).read_text(encoding="utf-8")
    block = kpi_block(kpi)
    if "<!-- KPI:START -->" in text:
        text = re.sub(r"<!-- KPI:START -->.*?<!-- KPI:END -->", block, text,
                      flags=re.S)
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    Path(path).write_text(text, encoding="utf-8")


def write_analysis(kpi, health, actions, path):
    top = actions.head(5)
    top_lines = "\n".join(
        f"- **{r.part_name}** ({r.part_id}, {r.health_class}): "
        f"{lakh(r.excess_value_inr)} excess → {r.disposition.lower()}, "
        f"recovery {lakh(r.recovery_value_inr)}, owner {r.owner}."
        for r in top.itertuples())
    text = f"""# Analysis — Inventory Optimization & E&Z Reduction

Synthetic seeded scenario; numbers below are computed from
`data/processed/` and regenerated on every build.

## Buyer I operating view

The project combines daily buyer execution with inventory optimisation. The
dashboard starts with a prioritised PO follow-up queue built from supplier
acknowledgement, ETA, receiving and billing exceptions, then separates that
work from E&Z disposition. This reflects the operating order: protect
production, confirm supplier commitments, resolve transaction exceptions,
then release avoidable inventory.

The queue is analytical triage, not an automated supplier message, PO
cancellation or payment approval. Buyer, planner and supplier validation is
required before execution.

## Findings

1. **Excess is concentrated, not uniform.** Excess above target cover plus
   recommended safety stock is {cr(kpi['excess_value_inr'])}
   ({kpi['excess_pct_of_inventory']:.1f}% of the {cr(kpi['inventory_value_inr'])}
   inventory). The top 5 parts account for
   {kpi['top5_excess_share_pct']:.0f}% of that excess, so a short disposition
   list captures most of the value.
2. **Dead stock is a real pool, not rounding error.**
   {kpi['obsolete_skus']} SKUs have had no issue for 26+ weeks and no forward
   demand ({lakh(kpi['obsolete_value_inr'])}); another {kpi['non_moving_skus']}
   are non-moving for a quarter or more. The provision estimate on all
   excess/E&Z is {lakh(kpi['provision_inr'])}.
3. **Buffers are mis-sized in both directions — and net too small.**
   Right-sizing safety stock with combined demand + lead-time variability
   releases {lakh(kpi['safety_stock_release_inr'])} where current buffers are
   too high, but {kpi['safety_stock_increase_skus']} SKUs need *more* buffer
   than they carry: recommended safety stock is
   {cr(kpi['safety_stock_recommended_value_inr'])} against
   {lakh(kpi['safety_stock_current_value_inr'])} today. The honest sequence
   is to fund the buffer correction from E&Z disposition and PO cancels,
   not to cut every buffer and trade working capital for stockouts.
4. **Open orders amplify the problem on some parts.**
   {kpi['po_cancel_candidate_lines']} parts hold free stock + open PO above the
   maximum stock level; {cr(kpi['po_cancel_candidate_value_inr'])} of open PO
   value is a cancel/reschedule candidate on stock position alone.
5. **The role alignment has a clear boundary.** The project demonstrates
   buying execution from existing operational data, but does not claim to
   perform RFQ evaluation or negotiate a lowest-cost award. Those need quotes,
   specifications, quality evidence and supplier communication that are not in
   this synthetic scenario.

## Top disposition actions

{top_lines}

## Recommendations (prioritised)

1. **Dispose of obsolete stock first** (provision, scrap/return, free the
   warehouse space); every month of delay costs carrying cost with no
   consumption path. Carrying cost on all excess is
   {lakh(kpi['carrying_cost_excess_inr_yr'])} per year at
   {kpi['carrying_cost_pct']:.0%}.
2. **Cancel/reschedule the PO candidates** before the next MRP cycle
   regenerates demand signals against an already-full stock position.
3. **Reset buffers by segment**: A-items at 98% service with weekly review,
   C-items at 90% with monthly review; reorder points only for
   consumables/spares/fasteners, MRP for production components.
4. **Add an E&Z gate to engineering changes**: when a part is superseded,
   disposition of residual stock and open POs is decided in the same change,
   not discovered two quarters later in an aging report.

## Value pools and the boundary with the MRP project

Working-capital release here is **{cr(kpi['wc_release_base_inr'])} base /
{cr(kpi['wc_release_conservative_inr'])} conservative** (disposition recovery
plus a haircut on PO cancel candidates; safety-stock release is future
avoidance and is reported separately). The companion MRP project separately
claims timing push-outs of ₹2.07 crore. Those are *when* cash is spent; this
project is about *whether* the stock/order is needed at all. **Do not add the
two figures together** — a rescheduled PO can appear in both lenses.

## Risks and limitations

- Recovery percentages and provision rates are documented assumptions, not
  negotiated outcomes; return-to-supplier needs supplier agreement.
- Forward demand is a 13-week trailing mean; a demand recovery on
  "non-moving" parts would change classification — review before scrapping
  anything with an alternate use.
- Safety-stock formula assumes roughly normal demand/lead time; intermittent
  spares (Z class) need judgement on top of the formula.
"""
    Path(path).write_text(text, encoding="utf-8")
