from __future__ import annotations

import streamlit as st


def apply_theme() -> None:
    st.markdown(
        """
        <style>
        :root {
          --bg-primary: #F5F5F7;
          --bg-panel: #FFFFFF;
          --line: #D2D2D7;
          --text-primary: #1D1D1F;
          --text-secondary: #6E6E73;
          --accent: #0A84FF;
          --danger: #FF453A;
        }

        .stApp {
          background: var(--bg-primary);
          color: var(--text-primary);
          font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", Inter, "Segoe UI", sans-serif;
        }

        .main .block-container {
          max-width: 100%;
          padding-top: 1.2rem;
          padding-bottom: 2rem;
          padding-left: 1.25rem;
          padding-right: 1.25rem;
        }

        [data-testid="stHorizontalBlock"] > [data-testid="column"] {
          border-right: 1px solid var(--line);
          padding-right: 1rem;
        }

        [data-testid="stHorizontalBlock"] > [data-testid="column"]:last-child {
          border-right: none;
          padding-right: 0;
        }

        [data-testid="column"] .stRadio > div {
          gap: 0.2rem;
        }

        [data-testid="column"] .stRadio label {
          background: transparent;
          border: 1px solid transparent;
          border-radius: 10px;
          padding: 0.4rem 0.55rem;
          color: var(--text-secondary);
          transition: background-color .18s ease, color .18s ease, border-color .18s ease;
        }

        [data-testid="column"] .stRadio label:hover {
          background: #ECECEF;
          color: var(--text-primary);
        }

        [data-testid="column"] .stRadio label:has(input:checked) {
          background: #E9EEF8;
          border-color: var(--line);
          color: var(--text-primary);
        }

        .stTextArea textarea {
          font-family: "New York", "Source Serif 4", Georgia, serif;
          color: var(--text-primary);
          background: #FBFBFC;
          border: none;
          line-height: 1.6;
          font-size: 1.02rem;
          padding: 1.2rem;
        }

        .stButton > button {
          border-radius: 9px;
          border: 1px solid var(--line);
          background: var(--bg-panel);
          color: var(--text-primary);
          box-shadow: none;
          transition: background-color .16s ease, border-color .16s ease;
        }

        .stButton > button:hover {
          border-color: #B7B7BE;
          background: #F0F0F2;
          color: var(--text-primary);
        }


        .sticky-actions {
          position: sticky;
          bottom: 0;
          background: rgba(245,245,247,0.94);
          border-top: 1px solid var(--line);
          padding: .45rem 0;
          margin-top: .6rem;
          backdrop-filter: blur(2px);
        }

        .pill-note {
          padding: 0.5rem 0.6rem;
          border: 1px solid var(--line);
          border-radius: 10px;
          background: var(--bg-panel);
          color: var(--text-secondary);
        }
        .context-panel {
          background: var(--bg-panel);
          border: 1px solid var(--line);
          border-radius: 12px;
          padding: 0.8rem;
        }

        .context-title {
          color: var(--text-primary);
          font-size: .82rem;
          font-weight: 600;
          letter-spacing: .04em;
          text-transform: uppercase;
          margin-bottom: .55rem;
        }

        h1,h2,h3,h4 {
          color: var(--text-primary);
          letter-spacing: .01em;
          font-weight: 600;
        }

        p, label, .stCaption {
          color: var(--text-secondary);
        }

        .stAlert { border-color: var(--line); }
        .stException { border-color: var(--danger); }
        </style>
        """,
        unsafe_allow_html=True,
    )
