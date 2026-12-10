"""Run the full pipeline: data -> analytics -> KPIs -> all deliverables."""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_data
import reports
from inventory_engine import CARRYING_COST_PCT, analyse, safety_stock

ROOT = Path(__file__).resolve().parents[1]
RAW, PROC = ROOT / "data" / "raw", ROOT / "data" / "processed"


def main() -> None:
    generate_data.main()
    items = pd.read_csv(RAW / "item_master.csv")
    inventory = pd.read_csv(RAW / "inventory_snapshot.csv")
    history = pd.read_csv(RAW / "consumption_history.csv")
    aging = pd.read_csv(RAW / "stock_aging.csv")
    pos = pd.read_csv(RAW / "open_purchase_orders.csv")
    suppliers = pd.read_csv(RAW / "suppliers.csv")

    health, actions, po_candidates, matrix = analyse(
        items, inventory, history, aging, pos, suppliers)
    buyer_queue = reports.build_buyer_execution_queue(pos, health)

    PROC.mkdir(parents=True, exist_ok=True)
    health_out = health.drop(columns=["lifecycle"], errors="ignore")
    health_out.to_csv(PROC / "item_health.csv", index=False)
    actions.to_csv(PROC / "ez_actions.csv", index=False)
    po_candidates.to_csv(PROC / "po_cancel_candidates.csv", index=False)
    buyer_queue.to_csv(PROC / "buyer_execution_queue.csv", index=False)
    matrix.to_csv(PROC / "abc_xyz_matrix.csv", index=False)
    health[["part_id", "part_name", "planning_type", "abc_class",
            "service_level", "safety_stock", "safety_stock_recommended",
            "safety_stock_value_delta_inr", "reorder_point"]].to_csv(
        PROC / "safety_stock.csv", index=False)

    inv_value = health.inventory_value_inr.sum()
    excess_value = health.excess_value_inr.sum()
    obsolete = health[health.health_class == "Obsolete"]
    ss_release = health.loc[health.safety_stock_value_delta_inr > 0,
                            "safety_stock_value_delta_inr"].sum()
    recovery = actions.recovery_value_inr.sum()
    cancel_value = po_candidates.cancel_candidate_value_inr.sum()
    open_po_value = pos.open_value_inr.sum()

    # Sensitivity: safety-stock value at flat 95% vs 98% service, and the
    # excess impact if forward demand falls 20%.
    def ss_value(service):
        return sum(
            safety_stock(r.forward_weekly_demand, r.demand_std_recent,
                         r.lt_weeks, r.sigma_lt_weeks, service)
            * r.unit_cost_inr
            for r in health.itertuples() if r.forward_weekly_demand > 0.01)
    ss95, ss98 = ss_value(0.95), ss_value(0.98)
    excess_demand_down = (
        (health.free_qty - (health.target_cover_weeks
                            * health.forward_weekly_demand * 0.8
                            + health.safety_stock_recommended))
        .clip(lower=0) * health.unit_cost_inr).sum()

    top5_share = (actions.head(5).excess_value_inr.sum() / excess_value * 100
                  if excess_value else 0)
    kpi = {
        "snapshot_date": "2026-12-14",
        "skus": int(len(health)),
        "mrp_skus": int((health.planning_type == "MRP").sum()),
        "rop_skus": int((health.planning_type == "Reorder point").sum()),
        "inventory_value_inr": round(float(inv_value), 2),
        "excess_value_inr": round(float(excess_value), 2),
        "excess_pct_of_inventory": round(float(excess_value / inv_value * 100), 1),
        "excess_skus": int((health.excess_qty > 0).sum()),
        "obsolete_skus": int(len(obsolete)),
        "obsolete_value_inr": round(float(obsolete.excess_value_inr.sum()), 2),
        "non_moving_skus": int((health.health_class == "Non-moving").sum()),
        "slow_moving_skus": int((health.health_class == "Slow-moving").sum()),
        "healthy_skus": int((health.health_class == "Healthy").sum()),
        "shortage_risk_skus": int((health.health_class == "Shortage risk").sum()),
        "provision_inr": round(float(health.provision_inr.sum()), 2),
        "disposition_actions": int(len(actions)),
        "disposition_recovery_inr": round(float(recovery), 2),
        "po_cancel_candidate_lines": int(len(po_candidates)),
        "po_cancel_candidate_value_inr": round(float(cancel_value), 2),
        "open_po_value_inr": round(float(open_po_value), 2),
        "buyer_followup_lines": int(len(buyer_queue)),
        "buyer_p1_followups": int((buyer_queue.priority == "P1").sum()),
        "buyer_exception_lines": int(buyer_queue.attention_reason.isin(
            ["Past due delivery", "Receiving exception", "Billing exception"]).sum()),
        "safety_stock_release_inr": round(float(ss_release), 2),
        "safety_stock_current_value_inr": round(float(
            (health.safety_stock * health.unit_cost_inr).sum()), 2),
        "safety_stock_recommended_value_inr": round(float(
            (health.safety_stock_recommended * health.unit_cost_inr).sum()), 2),
        "safety_stock_increase_skus": int(
            (health.safety_stock_value_delta_inr < 0).sum()),
        "carrying_cost_pct": CARRYING_COST_PCT,
        "carrying_cost_excess_inr_yr": round(
            float(health.carrying_cost_excess_inr_yr.sum()), 2),
        "wc_release_base_inr": round(float(recovery + 0.8 * cancel_value), 2),
        "wc_release_conservative_inr": round(
            float(0.7 * recovery + 0.5 * cancel_value), 2),
        "top5_excess_share_pct": round(float(top5_share), 1),
        "sensitivity": {
            "safety_stock_value_95pct_inr": round(float(ss95), 2),
            "safety_stock_value_98pct_inr": round(float(ss98), 2),
            "excess_if_demand_minus_20pct_inr": round(
                float(excess_demand_down), 2),
        },
    }
    kpi["story"] = (
        f"the factory carries {reports.cr(inv_value)} of stock and "
        f"{reports.cr(excess_value)} of it sits above target cover, while "
        f"{kpi['shortage_risk_skus']} SKUs simultaneously hold less than one "
        f"lead time of cover. The problem is mix and lifecycle discipline, "
        f"not total spend: dead and slow stock funds itself out of the same "
        f"working capital that should buffer A-items.")
    kpi["sensitivity_text"] = (
        f"raising every SKU to 98% service lifts safety-stock value from "
        f"{reports.lakh(ss95)} (95%) to {reports.lakh(ss98)}; a 20% demand "
        f"drop would push excess from {reports.cr(excess_value)} to "
        f"{reports.cr(excess_demand_down)} if ordering does not react.")
    (PROC / "kpi_summary.json").write_text(json.dumps(kpi, indent=2))

    reports.write_excel(kpi, health, actions, po_candidates, matrix,
                        ROOT / "Inventory_Optimization_EZ_Reduction.xlsx")
    reports.write_dashboard(kpi, health, actions, buyer_queue, ROOT / "dashboard.html")
    reports.write_preview(kpi, health, actions,
                          ROOT / "docs" / "dashboard_preview.png")
    reports.update_readme(kpi, ROOT / "README.md")
    reports.write_analysis(kpi, health, actions, ROOT / "ANALYSIS.md")
    print(json.dumps(kpi, indent=2))


if __name__ == "__main__":
    main()
