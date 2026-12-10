"""Inventory health analytics: ABC/XYZ, cover, E&Z, safety stock, actions.

All thresholds and financial assumptions are constants at the top so every
rule can be challenged and re-run in an interview or a real ERP extract.
"""
import numpy as np
import pandas as pd
from scipy.stats import norm

# --- classification thresholds ---------------------------------------------
ABC_CUTOFFS = (0.80, 0.95)          # cumulative consumption-value share
XYZ_CUTOFFS = (0.50, 1.00)          # demand CV: X <= .5 < Y <= 1 < Z
TARGET_COVER_WEEKS = {"A": 6, "B": 8, "C": 12}   # cycle-stock target by ABC
SERVICE_LEVEL = {"A": 0.98, "B": 0.95, "C": 0.90}
OBSOLETE_NO_ISSUE_WEEKS = 26        # no movement for 6+ months, no fwd demand
NON_MOVING_NO_ISSUE_WEEKS = 13      # no movement for a quarter
SLOW_COVER_WEEKS = 26               # > 6 months of forward cover
CANCEL_HORIZON_WEEKS = 26           # position beyond 6 months of demand
CARRYING_COST_PCT = 0.22            # capital + storage + insurance + handling
PROVISION_PCT = {"Obsolete": 0.90, "Non-moving": 0.50,
                 "Slow-moving": 0.25, "Excess": 0.10}
RECOVERY_PCT = {"Return to supplier": 0.80, "Transfer / reuse": 0.60,
                "Rework / repurpose": 0.45, "Consume first": 1.00,
                "Scrap / write-off": 0.05}


def abc_class(cum_share_before: float) -> str:
    if cum_share_before < ABC_CUTOFFS[0]:
        return "A"
    if cum_share_before < ABC_CUTOFFS[1]:
        return "B"
    return "C"


def xyz_class(cv: float) -> str:
    if cv <= XYZ_CUTOFFS[0]:
        return "X"
    if cv <= XYZ_CUTOFFS[1]:
        return "Y"
    return "Z"


def safety_stock(d_weekly: float, sigma_d: float, lt_weeks: float,
                 sigma_lt_weeks: float, service_level: float) -> float:
    """SS = z x sqrt(LT x sigma_d^2 + d^2 x sigma_LT^2).

    Covers demand variability over lead time AND lead-time variability at
    average demand. Project 1's simpler buffer ignored demand variance;
    this is the textbook combined-variability form.
    """
    z = norm.ppf(service_level)
    return float(z * np.sqrt(lt_weeks * sigma_d ** 2
                             + d_weekly ** 2 * sigma_lt_weeks ** 2))


def health_class(weeks_since_issue: float, forward_demand: float,
                 cover_weeks: float, target_weeks: float,
                 lt_weeks: float) -> str:
    """Mutually exclusive stock-health class, worst first."""
    if weeks_since_issue >= OBSOLETE_NO_ISSUE_WEEKS and forward_demand <= 0.01:
        return "Obsolete"
    if weeks_since_issue >= NON_MOVING_NO_ISSUE_WEEKS:
        return "Non-moving"
    if cover_weeks > SLOW_COVER_WEEKS:
        return "Slow-moving"
    if cover_weeks > target_weeks:
        return "Excess"
    if cover_weeks < lt_weeks:
        return "Shortage risk"
    return "Healthy"


def disposition_for(health: str, abc: str, age_over_12m_share: float,
                    has_open_po: bool) -> str:
    if health == "Obsolete":
        return "Scrap / write-off"
    if health == "Non-moving":
        return "Transfer / reuse" if abc in ("A", "B") else "Scrap / write-off"
    if health == "Slow-moving":
        return "Return to supplier" if has_open_po and age_over_12m_share < 0.3 \
            else "Consume first"
    return "Consume first"  # Excess: burn down before reordering


def analyse(items, inventory, history, aging, pos, suppliers):
    """Return (item_health, ez_actions, po_candidates, abc_xyz_matrix)."""
    sup_cv = suppliers.set_index("supplier_id").lead_time_cv
    hist = history.pivot(index="part_id", columns="week", values="issue_qty")
    stats = pd.DataFrame(index=hist.index)
    stats["avg_weekly_issue_52w"] = hist.mean(axis=1)
    stats["forward_weekly_demand"] = hist.iloc[:, -13:].mean(axis=1)
    stats["demand_std_weekly"] = hist.std(axis=1, ddof=1).fillna(0)
    # Recent-window sigma for safety stock: full-year sigma is inflated by
    # lifecycle trend (declining/dead parts), which is not demand noise.
    stats["demand_std_recent"] = hist.iloc[:, -26:].std(axis=1, ddof=1).fillna(0)
    stats["demand_cv"] = np.where(stats.avg_weekly_issue_52w > 0,
                                  stats.demand_std_weekly
                                  / stats.avg_weekly_issue_52w, np.inf)
    last_issue_week = hist.apply(
        lambda r: r[r > 0].index.max() if (r > 0).any() else 0, axis=1)
    stats["weeks_since_last_issue"] = 52 - last_issue_week

    df = items.set_index("part_id").join(stats).join(
        inventory.set_index("part_id")).join(aging.set_index("part_id"))
    df["annual_consumption_value"] = (df.avg_weekly_issue_52w * 52
                                      * df.unit_cost_inr)
    df = df.sort_values("annual_consumption_value", ascending=False)
    cum_before = (df.annual_consumption_value.cumsum()
                  - df.annual_consumption_value) / df.annual_consumption_value.sum()
    df["abc_class"] = [abc_class(c) for c in cum_before]
    df["xyz_class"] = [xyz_class(c) for c in df.demand_cv]
    df["segment"] = df.abc_class + df.xyz_class

    df["usable_qty"] = df.on_hand_qty - df.quality_hold_qty
    df["free_qty"] = df.usable_qty - df.allocated_qty
    df["inventory_value_inr"] = df.on_hand_qty * df.unit_cost_inr
    df["lt_weeks"] = df.lead_time_days / 7
    df["cover_weeks"] = np.where(df.forward_weekly_demand > 0.01,
                                 df.free_qty / df.forward_weekly_demand, np.inf)
    df["target_cover_weeks"] = df.abc_class.map(TARGET_COVER_WEEKS)

    # Safety stock: recommended (combined variability) vs current buffer.
    df["sigma_lt_weeks"] = df.lt_weeks * df.primary_supplier_id.map(sup_cv)
    df["service_level"] = df.abc_class.map(SERVICE_LEVEL)
    df["safety_stock_recommended"] = [
        int(np.ceil(safety_stock(r.forward_weekly_demand, r.demand_std_recent,
                                 r.lt_weeks, r.sigma_lt_weeks, r.service_level)))
        if r.forward_weekly_demand > 0.01 else 0
        for r in df.itertuples()]
    df["safety_stock_value_delta_inr"] = (
        (df.safety_stock - df.safety_stock_recommended) * df.unit_cost_inr)
    df["reorder_point"] = np.where(
        df.planning_type == "Reorder point",
        np.ceil(df.forward_weekly_demand * df.lt_weeks
                + df.safety_stock_recommended), np.nan)

    # Excess vs maximum stock level (target cycle cover + safety stock).
    df["max_stock_qty"] = (df.target_cover_weeks * df.forward_weekly_demand
                           + df.safety_stock_recommended)
    df["excess_qty"] = np.maximum(df.free_qty - df.max_stock_qty, 0).round(0)
    df["excess_value_inr"] = df.excess_qty * df.unit_cost_inr

    open_po = pos.groupby("part_id").agg(open_po_qty=("open_qty", "sum"),
                                         open_po_value=("open_value_inr", "sum"),
                                         open_po_lines=("po_id", "count"))
    df = df.join(open_po).fillna({"open_po_qty": 0, "open_po_value": 0,
                                  "open_po_lines": 0})
    df["health_class"] = [
        health_class(r.weeks_since_last_issue, r.forward_weekly_demand,
                     r.cover_weeks, r.target_cover_weeks, r.lt_weeks)
        for r in df.itertuples()]
    df["provision_inr"] = (df.health_class.map(PROVISION_PCT).fillna(0)
                           * df.excess_value_inr)
    df["age_over_12m_share"] = np.where(df.on_hand_qty > 0,
                                        df.qty_over_12m / df.on_hand_qty, 0)
    df["carrying_cost_excess_inr_yr"] = df.excess_value_inr * CARRYING_COST_PCT

    # --- E&Z disposition actions (one per part with excess) ---------------
    act = df[df.excess_qty > 0].copy()
    act["disposition"] = [
        disposition_for(r.health_class, r.abc_class, r.age_over_12m_share,
                        r.open_po_lines > 0) for r in act.itertuples()]
    act["recovery_pct"] = act.disposition.map(RECOVERY_PCT)
    act["recovery_value_inr"] = act.excess_value_inr * act.recovery_pct
    act["owner"] = np.where(act.disposition == "Scrap / write-off", "Finance",
                     np.where(act.disposition == "Return to supplier", "Buyer",
                              "Planning"))
    act["priority"] = np.where(act.health_class == "Obsolete", "P1",
                        np.where(act.excess_value_inr >= 500_000, "P1",
                          np.where(act.excess_value_inr >= 100_000, "P2", "P3")))
    actions = act.reset_index()[[
        "part_id", "part_name", "category", "abc_class", "xyz_class",
        "health_class", "excess_qty", "excess_value_inr", "provision_inr",
        "disposition", "recovery_pct", "recovery_value_inr", "owner",
        "priority"]].sort_values("excess_value_inr", ascending=False)

    # --- PO cancel / reschedule candidates (stock-position based) ---------
    # Distinct from Project 1's timing push-outs: here the trigger is that
    # free stock + open PO exceeds the maximum stock level, so part of the
    # open order is not needed at all, not merely needed later.
    df["position_qty"] = df.free_qty + df.open_po_qty
    # Pipeline stock legitimately exceeds the on-hand maximum, so the
    # cancel trigger is a half-year position horizon, not max stock level.
    df["position_horizon_qty"] = (CANCEL_HORIZON_WEEKS
                                  * df.forward_weekly_demand
                                  + df.safety_stock_recommended)
    df["surplus_vs_max_qty"] = np.maximum(
        df.position_qty - df.position_horizon_qty, 0)
    cand = df[(df.open_po_qty > 0) & (df.surplus_vs_max_qty > 0)].copy()
    cand["cancel_candidate_qty"] = np.minimum(cand.open_po_qty,
                                              cand.surplus_vs_max_qty).round(0)
    cand = cand[cand.cancel_candidate_qty > 0]
    cand["cancel_candidate_value_inr"] = (cand.cancel_candidate_qty
                                          * cand.unit_cost_inr)
    po_candidates = cand.reset_index()[[
        "part_id", "part_name", "abc_class", "health_class", "free_qty",
        "open_po_qty", "position_horizon_qty", "cancel_candidate_qty",
        "cancel_candidate_value_inr"]].sort_values(
        "cancel_candidate_value_inr", ascending=False)

    matrix = (df.groupby(["abc_class", "xyz_class"])
                .agg(skus=("part_name", "count"),
                     inventory_value_inr=("inventory_value_inr", "sum"),
                     excess_value_inr=("excess_value_inr", "sum"))
                .reset_index())
    health = df.reset_index()
    return health, actions, po_candidates, matrix
