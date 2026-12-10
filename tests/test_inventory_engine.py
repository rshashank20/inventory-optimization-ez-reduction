import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from inventory_engine import (abc_class, disposition_for, health_class,
                              safety_stock, xyz_class)

PROC = ROOT / "data" / "processed"


def test_abc_thresholds():
    assert abc_class(0.0) == "A"
    assert abc_class(0.79) == "A"
    assert abc_class(0.80) == "B"
    assert abc_class(0.94) == "B"
    assert abc_class(0.95) == "C"


def test_xyz_thresholds():
    assert xyz_class(0.5) == "X"
    assert xyz_class(0.51) == "Y"
    assert xyz_class(1.0) == "Y"
    assert xyz_class(1.01) == "Z"
    assert xyz_class(np.inf) == "Z"


def test_safety_stock_hand_check():
    # d=100/wk, sigma_d=30, LT=4wk, sigma_LT=1wk, 95% service (z=1.6449)
    # SS = 1.6449 * sqrt(4*900 + 10000*1) = 1.6449 * sqrt(13600) = 191.8
    assert safety_stock(100, 30, 4, 1, 0.95) == pytest.approx(191.8, abs=0.5)
    # No variability -> no safety stock.
    assert safety_stock(100, 0, 4, 0, 0.95) == 0
    # Higher service level -> more buffer.
    assert safety_stock(100, 30, 4, 1, 0.98) > safety_stock(100, 30, 4, 1, 0.95)


def test_health_class_boundaries():
    # Obsolete: no issue 26+ weeks and no forward demand.
    assert health_class(30, 0.0, np.inf, 6, 4) == "Obsolete"
    # Same silence but forward demand exists -> non-moving, not obsolete.
    assert health_class(30, 5.0, 10, 6, 4) == "Non-moving"
    assert health_class(13, 5.0, 10, 6, 4) == "Non-moving"
    assert health_class(2, 5.0, 30, 6, 4) == "Slow-moving"
    assert health_class(2, 5.0, 10, 6, 4) == "Excess"
    assert health_class(1, 5.0, 2, 6, 4) == "Shortage risk"
    assert health_class(1, 5.0, 5, 6, 4) == "Healthy"


def test_disposition_rules():
    assert disposition_for("Obsolete", "A", 0.9, False) == "Scrap / write-off"
    assert disposition_for("Non-moving", "A", 0.5, False) == "Transfer / reuse"
    assert disposition_for("Non-moving", "C", 0.5, False) == "Scrap / write-off"
    assert disposition_for("Excess", "B", 0.1, True) == "Consume first"


@pytest.fixture(scope="module")
def outputs():
    health = pd.read_csv(PROC / "item_health.csv")
    actions = pd.read_csv(PROC / "ez_actions.csv")
    candidates = pd.read_csv(PROC / "po_cancel_candidates.csv")
    kpi = json.loads((PROC / "kpi_summary.json").read_text())
    return health, actions, candidates, kpi


def test_health_classes_partition_skus(outputs):
    health, _, _, kpi = outputs
    assert len(health) == kpi["skus"] == 75
    counts = health.health_class.value_counts()
    assert counts.sum() == 75  # mutually exclusive, exhaustive
    assert counts.get("Obsolete", 0) == kpi["obsolete_skus"]


def test_excess_and_provision_reconcile(outputs):
    health, actions, _, kpi = outputs
    assert health.excess_value_inr.sum() == pytest.approx(
        kpi["excess_value_inr"], rel=1e-6)
    assert health.provision_inr.sum() == pytest.approx(
        kpi["provision_inr"], rel=1e-6)
    # Every rupee of excess has exactly one disposition action.
    assert actions.excess_value_inr.sum() == pytest.approx(
        kpi["excess_value_inr"], rel=1e-6)
    assert actions.part_id.is_unique
    assert (actions.recovery_value_inr
            <= actions.excess_value_inr + 1e-6).all()


def test_no_double_count_wc_release(outputs):
    _, actions, candidates, kpi = outputs
    recovery = actions.recovery_value_inr.sum()
    cancel = candidates.cancel_candidate_value_inr.sum()
    assert kpi["wc_release_base_inr"] == pytest.approx(
        recovery + 0.8 * cancel, rel=1e-6)
    assert kpi["wc_release_conservative_inr"] < kpi["wc_release_base_inr"]
    # Cancel candidates never exceed the open PO quantity they came from.
    assert (candidates.cancel_candidate_qty
            <= candidates.open_po_qty + 1e-6).all()


def test_reorder_point_only_for_independent_demand(outputs):
    health, _, _, _ = outputs
    mrp = health[health.planning_type == "MRP"]
    rop = health[health.planning_type == "Reorder point"]
    assert mrp.reorder_point.isna().all()
    assert rop.reorder_point.notna().all()
    assert set(rop.category) <= {"Consumables", "Spares", "Fasteners"}


def test_aging_buckets_sum_to_on_hand():
    aging = pd.read_csv(ROOT / "data" / "raw" / "stock_aging.csv")
    inv = pd.read_csv(ROOT / "data" / "raw" / "inventory_snapshot.csv")
    merged = aging.merge(inv, on="part_id")
    bucket_sum = merged[["qty_0_3m", "qty_3_6m", "qty_6_12m",
                         "qty_over_12m"]].sum(axis=1)
    assert (bucket_sum == merged.on_hand_qty).all()


def test_readme_kpi_block_matches_data(outputs):
    _, _, _, kpi = outputs
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "<!-- KPI:START -->" in readme
    assert f"₹{kpi['inventory_value_inr']/1e7:.2f} crore" in readme
    assert f"{kpi['obsolete_skus']} SKUs" in readme
