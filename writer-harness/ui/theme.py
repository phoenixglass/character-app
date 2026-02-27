from __future__ import annotations

from datetime import datetime

import streamlit as st


def apply_theme() -> None:
    st.markdown(
        """
        <style>
        .main .block-container {
          max-width: 1100px;
          padding-top: 0.8rem;
          padding-bottom: 5rem;
          padding-left: 3rem;
          padding-right: 3rem;
        }
        .masthead {border-bottom:1px solid #d8d8d8; margin-bottom:0.8rem; padding-bottom:0.5rem;}
        .masthead-title {font-size:1.8rem; font-weight:700; letter-spacing:0.02em;}
        .sticky-actions {position: sticky; bottom: 0; background: rgba(255,255,255,0.97); border-top:1px solid #ddd; padding:0.5rem 0; z-index:999;}
        .pill-note {padding:0.5rem 0.75rem; border:1px solid #ddd; border-radius:12px; background:#fafafa; margin-bottom:0.4rem;}
        @media (max-width: 900px){
          .main .block-container {
            max-width: 100%;
            padding-left: 1rem;
            padding-right: 1rem;
          }
          [data-testid="stHorizontalBlock"] {
            flex-direction: column;
            gap: 0.75rem;
          }
          [data-testid="stHorizontalBlock"] > [data-testid="column"] {
            width: 100% !important;
            flex: 1 1 100% !important;
            min-width: 100% !important;
          }
          .masthead-title {font-size: 1.3rem;}
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def masthead() -> None:
    st.markdown(
        f"""
        <div class='masthead'>
          <div style='font-size:0.72rem;color:#777;text-transform:uppercase;'>{datetime.now().strftime('%A • %d %b %Y')}</div>
          <div class='masthead-title'>Writer Harness — Studio Cockpit</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
