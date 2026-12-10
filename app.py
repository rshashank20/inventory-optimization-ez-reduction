"""Inventory optimization and E&Z reduction: stock health, safety stock and buyer execution queue."""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).parent
PROC = ROOT / "data" / "processed"

st.set_page_config(page_title="Material Flow | Buyer Workspace", layout="wide")
st.markdown("""<style>
    .stApp { background: #f3f5f8; color: #19283a; }
    [data-testid="stSidebar"] { background: #10233f; }
    [data-testid="stSidebar"] * { color: #dce8f7 !important; }
    .hero { padding: .4rem 0 1rem; }.eyebrow { color: #168b74; font-size: .75rem; font-weight: 800; letter-spacing: .1em; }
    .hero h1 { margin: .25rem 0; font-size: 2.1rem; }.hero p { color: #627185; max-width: 850px; }
    [data-testid="stMetric"] { background: white; padding: .9rem; border: 1px solid #e3e8ee; border-radius: 12px; }
    .callout { background: #e9f8f4; border-left: 4px solid #18a787; padding: 1rem; border-radius: 6px; }
</style>""", unsafe_allow_html=True)

kpi = json.loads((PROC / "kpi_summary.json").read_text())
health = pd.read_csv(PROC / "item_health.csv")
actions = pd.read_csv(PROC / "ez_actions.csv")
candidates = pd.read_csv(PROC / "po_cancel_candidates.csv")
matrix = pd.read_csv(PROC / "abc_xyz_matrix.csv")
queue = pd.read_csv(PROC / "buyer_execution_queue.csv")

st.sidebar.title("MATERIAL FLOW")
st.sidebar.caption("BUYER I WORKSPACE")
view = st.sidebar.radio("Navigate", ["Today", "Supplier commitments", "Inventory actions", "Policy & risk"])
st.sidebar.divider()
st.sidebar.caption("Synthetic training scenario\nSnapshot: 14 Dec 2026\nNot real company data")

if view == "Today":
    st.markdown("<div class='hero'><div class='eyebrow'>BUYER CONTROL TOWER</div><h1>Keep material moving. Release cash responsibly.</h1><p>Start with supplier commitments that could affect production, then work the E&amp;Z opportunities. The queues are deliberately separate so timing benefits are not double-counted as inventory savings.</p></div>", unsafe_allow_html=True)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("P1 buyer follow-ups", kpi["buyer_p1_followups"], "Resolve today")
    c2.metric("Open PO exposure", f"₹{kpi['open_po_value_inr']/1e7:.2f} cr")
    c3.metric("Exceptions / past due", kpi["buyer_exception_lines"])
    c4.metric("Shortage-risk SKUs", kpi["shortage_risk_skus"])
    left, right = st.columns([1.6, 1])
    with left:
        st.subheader("Today’s supplier follow-up queue")
        st.dataframe(queue.head(15), use_container_width=True, hide_index=True)
    with right:
        st.subheader("Decision rule")
        st.markdown("<div class='callout'><b>Protect production first.</b><br>Expedite shortage-risk items and close receipt or billing exceptions. Then obtain acknowledgement or a firm revised ETA. Planning validates any cancellation or pushout.</div>", unsafe_allow_html=True)
        st.subheader("Inventory opportunity")
        st.metric("Excess above policy cover", f"₹{kpi['excess_value_inr']/1e7:.2f} cr", f"{kpi['excess_pct_of_inventory']:.1f}% of inventory")
        st.metric("Obsolete stock", f"{kpi['obsolete_skus']} SKUs", f"₹{kpi['obsolete_value_inr']/1e5:.1f} lakh")

elif view == "Supplier commitments":
    st.title("Supplier commitments")
    st.caption("Routine buyer follow-up: shipment, acknowledgement, receiving and billing exceptions.")
    priority = st.multiselect("Priority", ["P1", "P2"], default=["P1", "P2"])
    reason = st.multiselect("Reason", sorted(queue.attention_reason.unique()), default=sorted(queue.attention_reason.unique()))
    filtered = queue[queue.priority.isin(priority) & queue.attention_reason.isin(reason)]
    st.dataframe(filtered, use_container_width=True, hide_index=True)
    st.subheader("PO candidates for planning review")
    st.caption("Stock-position candidates, not automatic cancellations. Validate demand and supplier commitments before action.")
    st.dataframe(candidates, use_container_width=True, hide_index=True)

elif view == "Inventory actions":
    st.title("Inventory actions")
    st.caption("E&Z reduction is a cross-functional action queue, with production protection kept visible.")
    priority = st.multiselect("Action priority", ["P1", "P2", "P3"], default=["P1", "P2", "P3"])
    st.dataframe(actions[actions.priority.isin(priority)], use_container_width=True, hide_index=True)
    st.subheader("Stock health")
    health_filter = st.multiselect("Health class", sorted(health.health_class.unique()), default=sorted(health.health_class.unique()))
    columns = ["part_id", "part_name", "planning_type", "segment", "health_class", "free_qty", "cover_weeks", "weeks_since_last_issue", "excess_value_inr"]
    st.dataframe(health[health.health_class.isin(health_filter)][columns].sort_values("excess_value_inr", ascending=False), use_container_width=True, hide_index=True)

else:
    st.title("Policy & risk")
    st.caption("The classification, buffering and planning rules behind the queues.")
    left, right = st.columns(2)
    with left:
        st.subheader("ABC-XYZ exposure")
        st.dataframe(matrix, use_container_width=True, hide_index=True)
        st.subheader("Safety-stock actions")
        ss = health[["part_id", "part_name", "planning_type", "abc_class", "service_level", "safety_stock", "safety_stock_recommended", "safety_stock_value_delta_inr", "reorder_point"]].sort_values("safety_stock_value_delta_inr", ascending=False)
        st.dataframe(ss, use_container_width=True, hide_index=True)
    with right:
        st.subheader("Controls")
        st.markdown("""
        - MRP applies to dependent-demand production material; reorder points apply only to consumables, spares and fasteners.
        - Obsolete: no issue for 26+ weeks and no forward demand. Non-moving: no issue for 13+ weeks. Slow-moving: more than 26 weeks of cover.
        - Recommended safety stock combines demand and lead-time variability; intermittent demand needs buyer and planner judgement.
        - Recovery, provision and cancellation values are scenarios, not booked savings or supplier agreements.
        """)
