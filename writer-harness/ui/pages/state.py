from __future__ import annotations

import streamlit as st

from harness.consequence import load_trajectory_state
from ui.layout import workspace_root


def render() -> None:
    st.subheader("Story State Dashboard")
    try:
        traj = load_trajectory_state(workspace_root())
    except Exception as exc:  # noqa: BLE001
        st.error(f"Unable to load trajectory state: {exc}")
        return

    c1, c2, c3 = st.columns(3)
    c1.metric("Regime", traj.meta_phase.regime)
    c2.metric("Regime stability", f"{traj.meta_phase.regime_stability:.2f}")
    c3.metric("Must events pending", len(traj.must_events_pending))

    st.markdown("#### Phoenix/Him state")
    p1, p2 = st.columns(2)
    p1.json(traj.phoenix.model_dump())
    p2.json(traj.him.model_dump())

    st.markdown("#### Recent outcomes")
    st.json([item.model_dump() for item in traj.last_scene_outcomes])

    st.markdown("#### Recent decisions")
    st.json([item.model_dump() for item in traj.decision_ledger_recent])
