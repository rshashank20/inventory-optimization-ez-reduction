# Inventory Optimization & Excess/Obsolete (E&Z) Reduction

A Buyer I portfolio project for a precision-equipment factory: a
stock-health and working-capital study with a buyer execution layer.
It classifies stock, right-sizes buffers and prices excess/obsolete
inventory, then converts the findings into a follow-up queue a buyer
can work day to day — PO acknowledgement, shipment follow-up and
receiving/billing exception resolution.
It classifies every SKU by consumption value (ABC) and demand variability
(XYZ), measures cover against target, separates obsolete / non-moving /
slow-moving / excess stock from movement history, right-sizes safety stock
with combined demand and lead-time variability, and converts the findings
into a disposition action list with owners, recovery estimates and a
provision number Finance can book against.

![Dashboard preview](docs/dashboard_preview.png)

> **Data honesty:** the dataset is a **reproducible synthetic scenario**
> (fixed seed). The base factory scenario — 60 purchased production parts,
> 12 suppliers, inventory snapshot, open POs — is shared with the companion
> MRP supply-continuity project and committed as `data/raw/base_*.csv`;
> this project extends it with 15 consumable/spare SKUs, 52 weeks of
> consumption history and stock aging (`src/generate_data.py`). It is not
> real company data and supplier names are fictional. The value is the
> classification rules, formulas and decision outputs, which transfer to
> real ERP extracts (MB52 / MC.9 / ME2N-style) with the same schema.

## Headline findings

Computed from `data/processed/` and regenerated on every build, so the
numbers below cannot drift from the data.

<!-- KPI:START -->
Scenario: 75 SKUs (52 MRP-planned production parts,
23 reorder-point consumables/spares/fasteners), 52-week
consumption history, snapshot 14 Dec 2026.

| Metric | Value |
|---|---|
| Total inventory value | **₹3.86 crore** |
| Excess above target cover + safety stock | **₹0.55 crore (14.1% of inventory)** |
| Obsolete SKUs (no issue 26+ weeks, no forward demand) | **8 SKUs, ₹29.1 lakh** |
| Non-moving / slow-moving SKUs | **8 / 0** |
| Provision estimate on excess/E&Z | **₹36.2 lakh** |
| Disposition recovery estimate | **₹13.7 lakh** |
| PO cancel/reschedule candidates (stock-position based) | **18 parts, ₹1.69 crore** |
| Safety-stock right-sizing release (current > recommended) | **₹18.2 lakh** |
| Carrying cost of excess at 22%/yr | **₹12.0 lakh per year** |
| Working-capital release, base / conservative | **₹1.49 crore / ₹0.94 crore** |

**The story:** the factory carries ₹3.86 crore of stock and ₹0.55 crore of it sits above target cover, while 24 SKUs simultaneously hold less than one lead time of cover. The problem is mix and lifecycle discipline, not total spend: dead and slow stock funds itself out of the same working capital that should buffer A-items.

**Sensitivity:** raising every SKU to 98% service lifts safety-stock value from ₹140.0 lakh (95%) to ₹174.8 lakh; a 20% demand drop would push excess from ₹0.55 crore to ₹0.58 crore if ordering does not react.
<!-- KPI:END -->

## Try it

| Option | How |
|---|---|
| No install | Open `dashboard.html` (self-contained) or `Inventory_Optimization_EZ_Reduction.xlsx` |
| Interactive | `pip install -r requirements.txt && streamlit run app.py` (buyer workspace: Today, Supplier commitments, Inventory actions, Policy & risk) |
| Rebuild everything | `pip install -r requirements-dev.txt && python src/build_outputs.py && pytest -q` |

## Why this maps to the Buyer I role

| Buyer I responsibility | Where it is proven here |
|---|---|
| Ensure supply continuity with speed and quality | Shortage-risk SKUs, safety-stock actions and P1 expedite prompts |
| Follow up orders, delivery, receiving and billing | Prioritised buyer follow-up queue (`buyer_execution_queue.csv`) built from acknowledgement, ETA, receipt and billing exceptions |
| Manage pull-ins / pushouts with suppliers | Expedited shortage lines and stock-position PO candidates; Planning validation is explicit before any cancellation/pushout |
| Drive inventory and E&Z reduction | Excess/E&Z classification, disposition actions and provision (`ez_actions.csv`) |
| Material cost management | Carrying cost of excess, recovery and working-capital release scenarios |
| Collaborate cross-functionally | Each E&Z action names Buyer, Planning or Finance; the cockpit separates production protection from cash-release work |
| RFQs and lowest-cost sourcing | Not simulated: this project uses existing PO and inventory data, so it does not invent supplier quotes or negotiated outcomes |

RFQ and total-cost negotiation are **not** covered here; they belong to a
separate sourcing project.

## Planning-type distinction (important)

Production components have **dependent demand** — they are planned by MRP
from the production schedule, and safety stock is a buffer inside that
calculation. Consumables, spares and fasteners have **independent demand** —
they are planned by **reorder point** (`ROP = d × LT + safety stock`).
Applying reorder points to production parts, or MRP logic to gloves and
pump oil, is a category error; the item master carries `planning_type`
explicitly and the engine respects it.

## Method

- **ABC** by cumulative annual consumption value (A to 80%, B to 95%, C rest).
  **XYZ** by weekly demand coefficient of variation (X ≤ 0.5, Y ≤ 1.0, Z > 1.0).
  Policy by segment: target cycle cover A 6 / B 8 / C 12 weeks; service
  level A 98% / B 95% / C 90%.
- **Forward demand** = mean weekly issues over the last 13 weeks, so dying
  parts are judged on current demand, not last year's.
- **Excess** = free stock (usable − allocated) above the maximum stock
  level (target cover × forward demand + recommended safety stock).
- **Health classes** (mutually exclusive, worst first): Obsolete = no issue
  26+ weeks and no forward demand; Non-moving = no issue 13+ weeks;
  Slow-moving = cover > 26 weeks; Excess = cover above target;
  Shortage risk = cover below one lead time; otherwise Healthy.
- **Safety stock** = `z × sqrt(LT × σd² + d² × σLT²)` — demand variability
  over lead time plus lead-time variability at average demand, with σLT
  from each supplier's lead-time CV.
- **Provision** = excess value × 90% (obsolete) / 50% (non-moving) /
  25% (slow-moving) / 10% (excess). **Recovery** by disposition:
  return-to-supplier 80%, transfer/reuse 60%, rework 45%, consume-first
  100%, scrap 5%. **Carrying cost** 22%/yr on excess value. All are
  documented assumptions in `src/inventory_engine.py`, not negotiated facts.

## Boundary with the companion MRP project

The MRP project answers *when* material is needed and claims timing
push-outs (₹2.07 crore of cash deferred). This project answers *whether*
stock and open orders are needed at all — excess value, disposition
recovery, provision and stock-position PO cancel candidates. A rescheduled
PO can appear in both lenses, so **the two value pools must not be added
together**.

## Assumptions and limitations

- Synthetic scenario with deliberately stressed lifecycles; thresholds
  (13/26 weeks, cover targets, provision/recovery %) are stated constants,
  ready to be replaced by company policy.
- Safety-stock formula assumes roughly normal demand and lead time;
  intermittent spares (Z class) need judgement beyond the formula.
- Recovery requires supplier agreement (returns) or an internal consumer
  (transfers); scenarios apply haircuts for exactly this reason.
- No capacity, shelf-life or engineering-change data; in a real plant the
  obsolete list would be cross-checked against ECNs before write-off.

## Repository layout

```
src/generate_data.py     scenario extension (consumables, history, aging)
src/inventory_engine.py  ABC/XYZ, cover, E&Z rules, safety stock, actions
src/build_outputs.py     pipeline: KPIs + all deliverables
src/reports.py           Excel, HTML dashboard, preview chart, doc updates
app.py                   Streamlit dashboard
data/raw/                base scenario + generated history (seeded)
data/processed/          item health, E&Z actions, PO candidates, KPIs
tests/                   formula, classification and consistency tests
```
