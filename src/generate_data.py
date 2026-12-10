"""Generate the extended inventory scenario (seeded, reproducible).

Provenance
----------
The base factory scenario (60 purchased production parts, 12 suppliers,
inventory snapshot, 180 open PO lines) is shared with the companion
MRP supply-continuity project and committed here as ``data/raw/base_*.csv``
plus ``suppliers.csv`` so this repository is standalone. This script
extends that scenario with what an inventory-health study needs and the
base scenario does not carry:

* 15 consumable / spare SKUs (independent demand -> reorder-point planning),
* 52 weeks of consumption (issue) history per SKU with lifecycle patterns
  (stable, declining, non-moving, obsolete) so slow/non-moving/obsolete
  classification is derived from movement, not asserted,
* stock-aging buckets consistent with each SKU's movement pattern,
* a planning type per SKU: MRP for production components (dependent
  demand), reorder point for consumables/spares (independent demand).

Everything generated here is a synthetic scenario. It is not real
company data; supplier names are fictional.
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
SEED = 7
WEEKS = 52
SNAPSHOT_DATE = pd.Timestamp("2026-12-14")  # same planning date as Project 1

# name, category, unit cost INR, lead days, MOQ, lot multiple, weekly demand,
# criticality, supplier, on-hand cover weeks (deliberately varied)
CONSUMABLES = [
    ("Vacuum Pump Oil 1L", "Consumables", 1450, 14, 24, 12, 18, "Major", "SUP05", 9),
    ("HEPA Filter Cartridge", "Consumables", 3200, 28, 10, 5, 6, "Critical", "SUP05", 14),
    ("Nitrile Gloves (Box)", "Consumables", 420, 7, 100, 50, 140, "Minor", "SUP12", 5),
    ("Cleanroom Wipes (Pack)", "Consumables", 680, 10, 50, 25, 85, "Minor", "SUP12", 16),
    ("O-Ring Kit FKM", "Spares", 890, 21, 20, 10, 12, "Major", "SUP05", 22),
    ("Stepper Motor Spare", "Spares", 18400, 45, 2, 1, 0.7, "Critical", "SUP03", 30),
    ("Servo Drive Spare", "Spares", 26500, 56, 1, 1, 0.4, "Critical", "SUP03", 40),
    ("Pressure Gauge Spare", "Spares", 4100, 30, 5, 5, 1.6, "Major", "SUP07", 18),
    ("Solenoid Coil Spare", "Spares", 2350, 24, 10, 5, 3.2, "Major", "SUP06", 7),
    ("Ball Bearing 6204", "Spares", 760, 18, 20, 10, 9, "Major", "SUP02", 11),
    ("Timing Belt GT2", "Spares", 540, 16, 20, 10, 7, "Minor", "SUP06", 26),
    ("Thermal Paste Syringe", "Consumables", 310, 12, 50, 25, 44, "Minor", "SUP12", 4),
    ("IPA Solvent 5L", "Consumables", 980, 9, 20, 10, 26, "Minor", "SUP12", 13),
    ("Legacy Controller Board", "Spares", 14200, 60, 1, 1, 0.5, "Major", "SUP03", 34),
    ("Calibration Gas Cylinder", "Consumables", 5600, 35, 4, 2, 1.1, "Critical", "SUP07", 8),
]


def _lifecycle(rng: np.random.Generator, n: int) -> list[str]:
    """Assign demand lifecycles: mostly stable, a tail that creates E&Z."""
    labels = (["obsolete"] * 7 + ["non_moving"] * 8 + ["declining"] * 10
              + ["stable"] * (n - 25))
    rng.shuffle(labels)
    return labels


def _history(rng, base_demand: float, lifecycle: str, intermittent: bool):
    """52 weekly issue quantities ending at the snapshot week."""
    cv = 0.85 if intermittent else rng.uniform(0.25, 0.65)
    weeks = np.arange(WEEKS)
    if lifecycle == "obsolete":
        death_week = int(rng.integers(8, 20))  # last movement 32-44 wks ago
        level = np.where(weeks < death_week, base_demand, 0.0)
    elif lifecycle == "non_moving":
        death_week = int(rng.integers(27, 39))  # last movement 13-25 wks ago
        level = np.where(weeks < death_week, base_demand * 0.8, 0.0)
    elif lifecycle == "declining":
        level = base_demand * np.linspace(1.5, 0.35, WEEKS)
    else:
        level = base_demand * np.linspace(0.9, 1.1, WEEKS)
    if intermittent:
        # Spares issue in bursts: many zero weeks, occasional demand spikes.
        hits = rng.random(WEEKS) < 0.35
        qty = np.where(hits, rng.gamma(2.0, 0.5, WEEKS) * level / 0.35, 0.0)
    else:
        qty = rng.normal(level, np.maximum(level * cv, 0.05))
    qty = np.maximum(np.round(qty), 0)
    qty[level == 0] = 0
    return qty.astype(int)


def _aging(rng, on_hand: int, lifecycle: str) -> tuple[int, int, int, int]:
    """Split on-hand into age buckets (0-3m, 3-6m, 6-12m, >12m)."""
    if lifecycle == "obsolete":
        shares = np.array([0.0, 0.05, 0.35, 0.60])
    elif lifecycle == "non_moving":
        shares = np.array([0.0, 0.15, 0.45, 0.40])
    elif lifecycle == "declining":
        shares = np.array([0.25, 0.30, 0.30, 0.15])
    else:
        shares = np.array([0.62, 0.24, 0.10, 0.04])
    shares = shares * rng.uniform(0.85, 1.15, 4)
    shares = shares / shares.sum()
    buckets = np.floor(shares * on_hand).astype(int)
    buckets[np.argmax(shares)] += on_hand - buckets.sum()
    return tuple(int(b) for b in buckets)


def main() -> None:
    rng = np.random.default_rng(SEED)
    base_items = pd.read_csv(RAW / "base_item_master.csv")
    base_inv = pd.read_csv(RAW / "base_inventory_snapshot.csv")
    base_pos = pd.read_csv(RAW / "base_open_purchase_orders.csv")
    suppliers = pd.read_csv(RAW / "suppliers.csv")
    sup_cv = suppliers.set_index("supplier_id").lead_time_cv

    # --- extend item master with consumables / spares ---------------------
    new_rows, new_inv, new_pos = [], [], []
    for i, (name, cat, cost, lt, moq, lot, dem, crit, sup, cover) in enumerate(CONSUMABLES, 61):
        pid = f"P{i:03d}"
        on_hand = int(round(dem * cover))
        ss = int(np.ceil(1.65 * dem * np.sqrt(lt / 7) * sup_cv[sup]))
        new_rows.append(dict(part_id=pid, part_name=name, category=cat,
                             unit_cost_inr=cost, lead_time_days=lt, moq=moq,
                             lot_multiple=lot, primary_supplier_id=sup,
                             alternate_supplier_id="", criticality=crit,
                             avg_weekly_demand=dem, safety_stock=ss, abc_class=""))
        new_inv.append(dict(part_id=pid, on_hand_qty=on_hand,
                            allocated_qty=int(on_hand * 0.05),
                            quality_hold_qty=0, warehouse="MRO Stores"))
        if i % 3 == 0:  # a few open POs on consumables too
            qty = int(moq * rng.integers(1, 4))
            eta = SNAPSHOT_DATE + pd.Timedelta(days=int(rng.integers(5, 40)))
            new_pos.append(dict(
                po_id=f"PO27{i:03d}", po_line=1, part_id=pid, supplier_id=sup,
                order_date=(eta - pd.Timedelta(days=lt)).date(), promised_date=eta.date(),
                revised_eta=eta.date(), ordered_qty=qty, received_qty=0,
                open_qty=qty, unit_price_inr=cost, ack_status="Acknowledged",
                receipt_exception=False, billing_exception=False,
                buyer="Buyer-2", open_value_inr=qty * cost))

    items = pd.concat([base_items, pd.DataFrame(new_rows)], ignore_index=True)
    inventory = pd.concat([base_inv, pd.DataFrame(new_inv)], ignore_index=True)
    pos = pd.concat([base_pos, pd.DataFrame(new_pos)], ignore_index=True)

    # Planning type: dependent-demand production parts are MRP-planned;
    # consumables/spares/fasteners have independent demand -> reorder point.
    items["planning_type"] = np.where(
        items.category.isin(["Consumables", "Spares", "Fasteners"]),
        "Reorder point", "MRP")
    items = items.drop(columns=["abc_class"])  # ABC is computed by the engine

    # --- consumption history + aging --------------------------------------
    lifecycles = _lifecycle(rng, len(items))
    # The legacy controller board is obsolete by construction (superseded).
    lifecycles[items.part_name.tolist().index("Legacy Controller Board")] = "obsolete"
    items["lifecycle"] = lifecycles

    hist_rows, aging_rows = [], []
    inv_idx = inventory.set_index("part_id")
    for row, lifecycle in zip(items.itertuples(), lifecycles):
        intermittent = row.category == "Spares"
        qty = _history(rng, row.avg_weekly_demand, lifecycle, intermittent)
        for w, q in enumerate(qty):
            hist_rows.append(dict(part_id=row.part_id, week=w + 1,
                                  week_start=(SNAPSHOT_DATE
                                              - pd.Timedelta(weeks=WEEKS - 1 - w)).date(),
                                  issue_qty=int(q)))
        b = _aging(rng, int(inv_idx.loc[row.part_id, "on_hand_qty"]), lifecycle)
        aging_rows.append(dict(part_id=row.part_id, qty_0_3m=b[0], qty_3_6m=b[1],
                               qty_6_12m=b[2], qty_over_12m=b[3]))

    items.to_csv(RAW / "item_master.csv", index=False)
    inventory.to_csv(RAW / "inventory_snapshot.csv", index=False)
    pos.to_csv(RAW / "open_purchase_orders.csv", index=False)
    pd.DataFrame(hist_rows).to_csv(RAW / "consumption_history.csv", index=False)
    pd.DataFrame(aging_rows).to_csv(RAW / "stock_aging.csv", index=False)
    print(f"items={len(items)} history_rows={len(hist_rows)} open_po_lines={len(pos)}")


if __name__ == "__main__":
    main()
