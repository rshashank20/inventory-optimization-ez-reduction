# Analysis — Inventory Optimization & E&Z Reduction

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
   recommended safety stock is ₹0.55 crore
   (14.1% of the ₹3.86 crore
   inventory). The top 5 parts account for
   53% of that excess, so a short disposition
   list captures most of the value.
2. **Dead stock is a real pool, not rounding error.**
   8 SKUs have had no issue for 26+ weeks and no forward
   demand (₹29.1 lakh); another 8
   are non-moving for a quarter or more. The provision estimate on all
   excess/E&Z is ₹36.2 lakh.
3. **Buffers are mis-sized in both directions — and net too small.**
   Right-sizing safety stock with combined demand + lead-time variability
   releases ₹18.2 lakh where current buffers are
   too high, but 57 SKUs need *more* buffer
   than they carry: recommended safety stock is
   ₹1.69 crore against
   ₹67.1 lakh today. The honest sequence
   is to fund the buffer correction from E&Z disposition and PO cancels,
   not to cut every buffer and trade working capital for stockouts.
4. **Open orders amplify the problem on some parts.**
   18 parts hold free stock + open PO above the
   maximum stock level; ₹1.69 crore of open PO
   value is a cancel/reschedule candidate on stock position alone.
5. **The role alignment has a clear boundary.** The project demonstrates
   buying execution from existing operational data, but does not claim to
   perform RFQ evaluation or negotiate a lowest-cost award. Those need quotes,
   specifications, quality evidence and supplier communication that are not in
   this synthetic scenario.

## Top disposition actions

- **Vacuum Flange** (P001, Obsolete): ₹8.1 lakh excess → scrap / write-off, recovery ₹0.4 lakh, owner Finance.
- **Power Supply Module** (P014, Obsolete): ₹6.4 lakh excess → scrap / write-off, recovery ₹0.3 lakh, owner Finance.
- **Pneumatic Cylinder** (P034, Obsolete): ₹4.9 lakh excess → scrap / write-off, recovery ₹0.2 lakh, owner Finance.
- **Flow Sensor** (P025, Obsolete): ₹4.8 lakh excess → scrap / write-off, recovery ₹0.2 lakh, owner Finance.
- **Hex Nut M8 SS** (P054, Non-moving): ₹4.8 lakh excess → scrap / write-off, recovery ₹0.2 lakh, owner Finance.

## Recommendations (prioritised)

1. **Dispose of obsolete stock first** (provision, scrap/return, free the
   warehouse space); every month of delay costs carrying cost with no
   consumption path. Carrying cost on all excess is
   ₹12.0 lakh per year at
   22%.
2. **Cancel/reschedule the PO candidates** before the next MRP cycle
   regenerates demand signals against an already-full stock position.
3. **Reset buffers by segment**: A-items at 98% service with weekly review,
   C-items at 90% with monthly review; reorder points only for
   consumables/spares/fasteners, MRP for production components.
4. **Add an E&Z gate to engineering changes**: when a part is superseded,
   disposition of residual stock and open POs is decided in the same change,
   not discovered two quarters later in an aging report.

## Value pools and the boundary with the MRP project

Working-capital release here is **₹1.49 crore base /
₹0.94 crore conservative** (disposition recovery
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
