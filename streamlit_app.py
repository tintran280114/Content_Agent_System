"""Guided end-to-end social content studio and operations dashboard."""

from __future__ import annotations

import os
import html as html_lib
import sqlite3
import sys
from pathlib import Path
from secrets import token_urlsafe

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from content_agent.ai.config import DEFAULT_ROUTES, Role
from content_agent.ai.connectivity import probe_all_connections
from content_agent.ai.models import ContentMode
from content_agent.ai.registry import create_role_provider
from content_agent.content_markdown import (
    GENERATE_TEMPLATE,
    PUBLISH_TEMPLATE,
    ContentMarkdownError,
    import_publish_document,
    metadata_summary,
    parse_content_markdown,
)
from content_agent.critics import render_post
from content_agent.meta_auth import (
    EncryptedTokenStore,
    MetaAuthError,
    ThreadsOAuthClient,
    ThreadsTokenManager,
    build_threads_authorization_url,
)
from content_agent.linkedin_auth import (
    LinkedInAuthError,
    LinkedInOAuthClient,
    LinkedInTokenManager,
    build_linkedin_authorization_url,
)
from content_agent.orchestrator import PipelineMode, PipelineOrchestrator, PipelineRunError
from content_agent.platform import SQLiteRunStore
from content_agent.policy import PolicyParseError, load_policy, parse_policy_text
from content_agent.policy_builder import (
    PolicyBuilderInput,
    render_policy_markdown,
    save_policy_markdown,
    split_lines,
)
from content_agent.publisher import (
    EnvironmentCredentialResolver,
    PolicyPublisherRouter,
    PublishError,
)
from content_agent.review import ReviewService
from content_agent.snapshot import install_sqlite_snapshot, save_rotating_snapshot

st.set_page_config(
    page_title="Content Operations",
    page_icon=str(ROOT / "assets" / "content-ops-mark.png"),
    layout="wide",
    initial_sidebar_state="expanded",
)

PROVIDER_CREDENTIALS = {
    "GEMINI_API_KEY": "Gemini · Research",
    "GROQ_API_KEY": "Groq · Copywriter & Critic",
}

META_CONFIGURATION = (
    "CONTENT_AGENT_TOKEN_ENCRYPTION_KEY",
    "CONTENT_AGENT_TOKEN_STORE",
    "META_REQUEST_TIMEOUT_SECONDS",
    "THREADS_APP_ID",
    "THREADS_APP_SECRET",
    "THREADS_REDIRECT_URI",
    "THREADS_TOKEN_REFRESH_DAYS",
)


def _inject_styles() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap');

        :root {
          --ink: #0f172a;
          --ink-muted: #64748b;
          --brand: #0f766e;
          --brand-light: #14b8a6;
          --brand-glow: rgba(20, 184, 166, 0.15);
          --panel: #ffffff;
          --border: #e2e8f0;
        }

        html, body, [class*="css"], .stApp {
          font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
        }

        code, pre, [data-testid="stCode"] * {
          font-family: 'JetBrains Mono', monospace !important;
        }

        .stApp {
          background-color: #f8fafc;
          background-image: 
            radial-gradient(at 100% 0%, rgba(20, 184, 166, 0.05) 0px, transparent 45%),
            radial-gradient(at 0% 0%, rgba(99, 102, 241, 0.04) 0px, transparent 35%);
          background-attachment: fixed;
        }

        .block-container {
          max-width: 1200px;
          padding-top: 1.75rem;
          padding-bottom: 3.5rem;
        }

        /* Modern Workspace Hero Header */
        .workspace-header {
          display: flex;
          justify-content: space-between;
          align-items: center;
          margin: 0 0 1rem;
          padding: 0.9rem 1.35rem;
          background: #ffffff;
          border: 1px solid #e2e8f0;
          border-radius: 12px;
          box-shadow: 0 1px 3px rgba(0, 0, 0, 0.02);
          position: relative;
          overflow: hidden;
        }
        .workspace-header::before {
          content: '';
          position: absolute;
          top: 0; left: 0; right: 0; height: 3px;
          background: linear-gradient(90deg, #0f766e 0%, #14b8a6 50%, #6366f1 100%);
        }
        .workspace-header h1 {
          color: #0f172a;
          font-size: 1.3rem;
          font-weight: 800;
          letter-spacing: -0.025em;
          margin: 0.15rem 0 0;
          line-height: 1.2;
        }
        .workspace-header p {
          color: #64748b;
          margin: 0;
          font-size: 0.85rem;
          font-weight: 450;
        }
        .eyebrow {
          display: inline-flex;
          align-items: center;
          gap: 0.35rem;
          color: #0f766e;
          background: rgba(15, 118, 110, 0.08);
          padding: 0.18rem 0.6rem;
          border-radius: 9999px;
          font-size: 0.68rem;
          font-weight: 700;
          letter-spacing: 0.08em;
          text-transform: uppercase;
          border: 1px solid rgba(15, 118, 110, 0.15);
        }

        /* 100% Crisp Pure Light Sidebar */
        section[data-testid="stSidebar"],
        [data-testid="stSidebar"],
        [data-testid="stSidebarContent"],
        [data-testid="stSidebarUserContent"],
        section[data-testid="stSidebar"] > div {
          background-color: #ffffff !important;
          background: #ffffff !important;
        }
        section[data-testid="stSidebar"] {
          border-right: 1px solid #eef2f6 !important;
          box-shadow: 1px 0 10px rgba(15, 23, 42, 0.02) !important;
        }
        section[data-testid="stSidebar"] * {
          color-scheme: light !important;
        }
        section[data-testid="stSidebar"] h1,
        section[data-testid="stSidebar"] h2,
        section[data-testid="stSidebar"] h3 {
          color: #0f172a !important;
          font-weight: 750 !important;
          letter-spacing: -0.025em !important;
        }
        section[data-testid="stSidebar"] p,
        section[data-testid="stSidebar"] label,
        section[data-testid="stSidebar"] span {
          color: #334155 !important;
        }
        section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {
          color: #64748b !important;
          font-size: 0.82rem !important;
        }
        section[data-testid="stSidebar"] input {
          color: #0f172a !important;
          background-color: #ffffff !important;
          border: 1px solid #e2e8f0 !important;
          border-radius: 8px !important;
          transition: all 0.2s ease !important;
        }
        section[data-testid="stSidebar"] input:focus {
          border-color: #0f766e !important;
          background-color: #ffffff !important;
          box-shadow: 0 0 0 3px rgba(15, 118, 110, 0.12) !important;
        }
        section[data-testid="stSidebar"] button {
          color: #1e293b !important;
          background-color: #ffffff !important;
          border: 1px solid #e2e8f0 !important;
          border-radius: 8px !important;
          font-weight: 600 !important;
          box-shadow: 0 1px 2px rgba(0, 0, 0, 0.02) !important;
          transition: all 0.2s ease !important;
        }
        section[data-testid="stSidebar"] button p {
          color: inherit !important;
        }
        section[data-testid="stSidebar"] button:hover {
          background-color: #f8fafc !important;
          border-color: #cbd5e1 !important;
          color: #0f172a !important;
          transform: translateY(-1px);
        }
        section[data-testid="stSidebar"] details {
          background-color: #f8fafc !important;
          border: 1px solid #eef2f6 !important;
          border-radius: 10px !important;
          padding: 0.25rem 0.5rem !important;
          margin-bottom: 0.65rem !important;
        }
        section[data-testid="stSidebar"] summary {
          font-weight: 600 !important;
          color: #1e293b !important;
        }
        section[data-testid="stSidebar"] code {
          color: #0f766e !important;
          background: rgba(15, 118, 110, 0.08) !important;
          border-radius: 4px;
          padding: 0.12rem 0.35rem;
        }
        section[data-testid="stSidebar"] [data-testid="stMetric"] {
          background-color: #f8fafc !important;
          border: 1px solid #eef2f6 !important;
          border-radius: 10px !important;
          padding: 0.55rem 0.75rem !important;
        }
        section[data-testid="stSidebar"] [data-testid="stMetricValue"] {
          color: #0f172a !important;
          font-size: 1.35rem !important;
        }
        section[data-testid="stSidebar"] [data-testid="stMetricLabel"] p {
          color: #64748b !important;
          font-size: 0.72rem !important;
          font-weight: 600 !important;
          text-transform: uppercase;
        }

        /* Segmented Pill Tabs (Apple / Linear / Vercel style) */
        div[data-testid="stTabs"] [role="tablist"],
        div[data-baseweb="tab-list"],
        [data-testid="stTabs"] [role="tablist"] {
          background-color: #f1f5f9 !important;
          border: 1px solid #e2e8f0 !important;
          border-radius: 12px !important;
          padding: 4px !important;
          gap: 4px !important;
          margin-bottom: 1.25rem !important;
          display: flex !important;
          width: 100% !important;
        }
        div[data-testid="stTabs"] [role="tab"],
        div[data-baseweb="tab"],
        button[data-baseweb="tab"],
        [data-testid="stTabs"] button {
          background-color: transparent !important;
          border-radius: 8px !important;
          border: none !important;
          padding: 7px 18px !important;
          transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1) !important;
          cursor: pointer !important;
          position: relative !important;
        }
        div[data-testid="stTabs"] [role="tab"] p,
        div[data-baseweb="tab"] p,
        button[data-baseweb="tab"] p,
        [data-testid="stTabs"] button p {
          font-weight: 600 !important;
          font-size: 0.88rem !important;
          color: #64748b !important;
          margin: 0 !important;
          transition: all 0.2s ease !important;
        }
        div[data-testid="stTabs"] [role="tab"][aria-selected="true"],
        div[data-baseweb="tab"][aria-selected="true"],
        button[data-baseweb="tab"][aria-selected="true"],
        [data-testid="stTabs"] button[aria-selected="true"] {
          background-color: #ffffff !important;
          box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08), 0 1px 2px rgba(0, 0, 0, 0.04) !important;
        }
        div[data-testid="stTabs"] [role="tab"][aria-selected="true"] p,
        div[data-baseweb="tab"][aria-selected="true"] p,
        button[data-baseweb="tab"][aria-selected="true"] p,
        [data-testid="stTabs"] button[aria-selected="true"] p {
          color: #0f172a !important;
          font-weight: 750 !important;
        }
        div[data-testid="stTabs"] [role="tab"]:hover,
        div[data-baseweb="tab"]:hover,
        button[data-baseweb="tab"]:hover,
        [data-testid="stTabs"] button:hover {
          color: #0f172a !important;
          background-color: rgba(255, 255, 255, 0.6) !important;
        }
        div[data-testid="stTabs"] [role="tab"]:hover p,
        div[data-baseweb="tab"]:hover p,
        button[data-baseweb="tab"]:hover p,
        [data-testid="stTabs"] button:hover p {
          color: #0f172a !important;
        }
        /* Hide default underline / borders in Streamlit tabs */
        div[data-testid="stTabs"] [role="tab"] > div:nth-child(2),
        div[data-baseweb="tab-border"],
        div[data-baseweb="tab-highlight"],
        div[data-testid="stTabs"] hr {
          display: none !important;
          opacity: 0 !important;
          height: 0 !important;
        }

        /* Premium Buttons with Guaranteed Contrast */
        button[kind="primary"],
        button[data-testid="baseButton-primary"],
        div[data-testid="stForm"] button[kind="primary"],
        .stButton > button[kind="primary"] {
          background: linear-gradient(135deg, #0f766e 0%, #0d9488 100%) !important;
          color: #ffffff !important;
          border: none !important;
          border-radius: 10px !important;
          font-weight: 600 !important;
          box-shadow: 0 4px 14px rgba(15, 118, 110, 0.28) !important;
          transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1) !important;
          padding: 0.55rem 1.25rem !important;
        }
        button[kind="primary"] *,
        button[kind="primary"] p,
        button[kind="primary"] span,
        button[kind="primary"] div,
        button[data-testid="baseButton-primary"] *,
        button[data-testid="baseButton-primary"] p,
        button[data-testid="baseButton-primary"] span,
        div[data-testid="stForm"] button[kind="primary"] *,
        div[data-testid="stForm"] button[kind="primary"] p,
        .stButton > button[kind="primary"] *,
        .stButton > button[kind="primary"] p {
          color: #ffffff !important;
          font-weight: 650 !important;
          letter-spacing: 0.01em !important;
        }
        button[kind="primary"]:hover,
        button[data-testid="baseButton-primary"]:hover {
          transform: translateY(-1px) !important;
          box-shadow: 0 6px 20px rgba(15, 118, 110, 0.38) !important;
          filter: brightness(1.05) !important;
        }
        button[kind="secondary"],
        button[data-testid="baseButton-secondary"],
        .stButton > button[kind="secondary"] {
          background: #ffffff !important;
          color: #1e293b !important;
          border: 1px solid #cbd5e1 !important;
          border-radius: 10px !important;
          font-weight: 600 !important;
          box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04) !important;
          transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1) !important;
          padding: 0.55rem 1.25rem !important;
        }
        button[kind="secondary"] *,
        button[kind="secondary"] p,
        button[kind="secondary"] span,
        button[data-testid="baseButton-secondary"] *,
        button[data-testid="baseButton-secondary"] p,
        button[data-testid="baseButton-secondary"] span,
        .stButton > button[kind="secondary"] *,
        .stButton > button[kind="secondary"] p {
          color: #1e293b !important;
          font-weight: 600 !important;
        }
        button[kind="secondary"]:hover,
        button[data-testid="baseButton-secondary"]:hover {
          background: #f8fafc !important;
          border-color: #94a3b8 !important;
          transform: translateY(-1px) !important;
          box-shadow: 0 3px 8px rgba(0, 0, 0, 0.06) !important;
        }

        /* Modern Metric Cards */
        [data-testid="stMetric"] {
          background: #ffffff;
          border: 1px solid rgba(226, 232, 240, 0.85);
          border-radius: 14px;
          padding: 0.95rem 1.2rem;
          box-shadow: 0 1px 3px rgba(0, 0, 0, 0.02);
          transition: all 0.2s ease;
        }
        [data-testid="stMetric"]:hover {
          border-color: #cbd5e1;
          box-shadow: 0 8px 24px -4px rgba(15, 23, 42, 0.06);
          transform: translateY(-1px);
        }
        [data-testid="stMetricLabel"] p {
          font-size: 0.78rem !important;
          font-weight: 600 !important;
          color: #64748b !important;
          text-transform: uppercase;
          letter-spacing: 0.05em;
        }
        [data-testid="stMetricValue"] {
          color: #0f172a !important;
          font-weight: 800 !important;
          font-size: 1.6rem !important;
          letter-spacing: -0.03em;
        }

        /* Forms & Containers */
        div[data-testid="stForm"] {
          background: #ffffff;
          border: 1px solid rgba(226, 232, 240, 0.9);
          border-radius: 16px;
          padding: 1.4rem 1.5rem;
          box-shadow: 0 1px 4px rgba(0, 0, 0, 0.03);
        }

        /* Channel, Analytics & Help Cards */
        .channel-card, .analytics-channel, .help-card {
          background: #ffffff;
          border: 1px solid rgba(226, 232, 240, 0.85);
          border-top: 4px solid var(--platform, #0f766e);
          border-radius: 14px;
          padding: 1.2rem 1.25rem;
          box-shadow: 0 1px 3px rgba(0, 0, 0, 0.03);
          transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
        }
        .channel-card { min-height: 154px; margin: 0.25rem 0 0.8rem; }
        .analytics-channel { min-height: 116px; margin: 0.15rem 0 0.85rem; }
        .help-card { min-height: 142px; margin: 0.15rem 0 0.75rem; }
        .channel-card:hover, .analytics-channel:hover, .help-card:hover {
          transform: translateY(-3px);
          box-shadow: 0 12px 28px -6px rgba(15, 23, 42, 0.09);
          border-color: rgba(203, 213, 225, 0.9);
        }

        .platform-title {
          display: flex;
          align-items: center;
          gap: 0.65rem;
          color: #0f172a;
          font-weight: 750;
          font-size: 1.05rem;
          margin-bottom: 0.5rem;
        }
        .platform-mark {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          width: 2rem;
          height: 2rem;
          border-radius: 8px;
          color: #ffffff;
          background: var(--platform, #0f766e);
          font-weight: 800;
          font-size: 0.82rem;
        }
        .card-kicker { color: #64748b; font-size: 0.75rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; }
        .card-value { color: #0f172a; font-size: 1.4rem; font-weight: 800; margin: 0.15rem 0; letter-spacing: -0.02em; }
        .card-copy { color: #64748b; font-size: 0.85rem; line-height: 1.45; margin: 0; }

        /* Status Chips */
        .status-chip {
          display: inline-flex;
          align-items: center;
          gap: 0.35rem;
          border-radius: 9999px;
          padding: 0.2rem 0.65rem;
          margin: 0.1rem 0 0.45rem;
          color: #047857;
          background: #ecfdf5;
          border: 1px solid #a7f3d0;
          font-size: 0.76rem;
          font-weight: 700;
          letter-spacing: 0.02em;
        }

        /* Modern Empty State Card */
        .empty-state-card {
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
          text-align: center;
          padding: 2.75rem 2rem;
          background: #ffffff;
          border: 1.5px dashed #cbd5e1;
          border-radius: 16px;
          margin: 1rem 0 1.5rem;
          transition: all 0.2s ease;
        }
        .empty-state-card:hover {
          border-color: #0f766e;
          background: #fafcfc;
        }
        .empty-state-icon {
          font-size: 2.25rem;
          line-height: 1;
          margin-bottom: 0.75rem;
          filter: drop-shadow(0 2px 4px rgba(0, 0, 0, 0.04));
        }
        .empty-state-title {
          font-size: 1.15rem;
          font-weight: 750;
          color: #0f172a;
          margin-bottom: 0.35rem;
          letter-spacing: -0.015em;
        }
        .empty-state-desc {
          font-size: 0.88rem;
          color: #64748b;
          max-width: 480px;
          line-height: 1.5;
          margin: 0;
        }

        /* Channel Detail Metadata Card */
        .channel-detail-panel {
          background: #ffffff;
          border: 1px solid #e2e8f0;
          border-radius: 14px;
          padding: 1.1rem 1.35rem;
          margin: 0.75rem 0 1rem;
          box-shadow: 0 1px 3px rgba(0, 0, 0, 0.02);
        }
        .channel-detail-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
          gap: 0.85rem;
          margin-top: 0.5rem;
        }
        .channel-detail-item {
          background: #f8fafc;
          border: 1px solid #eef2f6;
          border-radius: 10px;
          padding: 0.75rem 0.95rem;
        }
        .channel-detail-label {
          font-size: 0.72rem;
          font-weight: 700;
          text-transform: uppercase;
          letter-spacing: 0.05em;
          color: #64748b;
          display: flex;
          align-items: center;
          gap: 0.35rem;
          margin-bottom: 0.25rem;
        }
        .channel-detail-val {
          font-size: 0.88rem;
          font-weight: 550;
          color: #1e293b;
          line-height: 1.4;
        }

        /* Help Center Guide Cards & Flow */
        .help-guide-card {
          background: #ffffff;
          border: 1px solid #e2e8f0;
          border-radius: 14px;
          padding: 1.15rem 1.35rem;
          margin-bottom: 0.85rem;
          box-shadow: 0 1px 3px rgba(0, 0, 0, 0.02);
          transition: transform 0.2s ease, border-color 0.2s ease;
        }
        .help-guide-card:hover {
          transform: translateY(-2px);
          border-color: #cbd5e1;
        }
        .help-flow-num {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          width: 1.75rem;
          height: 1.75rem;
          border-radius: 9999px;
          background: #0f766e;
          color: #ffffff;
          font-weight: 750;
          font-size: 0.82rem;
          margin-right: 0.5rem;
        }

        /* Modern Expanders */
        details {
          background: #ffffff;
          border: 1px solid #e2e8f0;
          border-radius: 12px;
          padding: 0.45rem 0.85rem;
          margin-bottom: 0.75rem;
          transition: all 0.2s ease;
        }
        details:hover {
          border-color: #cbd5e1;
        }
        summary {
          font-weight: 600 !important;
          color: #1e293b !important;
          cursor: pointer !important;
        }

        /* File Uploader */
        [data-testid="stFileUploader"] section {
          border: 2px dashed #cbd5e1 !important;
          border-radius: 14px !important;
          background: #f8fafc !important;
          transition: all 0.2s ease !important;
          padding: 1.25rem !important;
        }
        [data-testid="stFileUploader"] section:hover {
          border-color: #0f766e !important;
          background: #f0fdfa !important;
        }

        /* Inputs & Textareas */
        input, textarea, [data-baseweb="select"] {
          border-radius: 10px !important;
        }

        /* Dataframe Modern Styling */
        [data-testid="stDataFrame"] {
          border-radius: 14px !important;
          overflow: hidden !important;
          border: 1px solid #e2e8f0 !important;
          box-shadow: 0 1px 3px rgba(0, 0, 0, 0.02) !important;
        }

        /* Native Modal Dialog Center Styling */
        div[data-testid="stDialog"] div[role="dialog"],
        div[data-baseweb="modal"] div[role="dialog"] {
          border-radius: 18px !important;
          border: 1px solid #e2e8f0 !important;
          box-shadow: 0 25px 60px -15px rgba(15, 23, 42, 0.25), 0 0 0 1px rgba(226, 232, 240, 0.6) !important;
          background: #ffffff !important;
          max-height: 85vh !important;
          overflow-y: auto !important;
          padding: 1.5rem !important;
        }
        div[data-testid="stDialog"] div[role="dialog"]::-webkit-scrollbar,
        div[data-baseweb="modal"] div[role="dialog"]::-webkit-scrollbar {
          width: 6px;
        }
        div[data-testid="stDialog"] div[role="dialog"]::-webkit-scrollbar-track,
        div[data-baseweb="modal"] div[role="dialog"]::-webkit-scrollbar-track {
          background: #f8fafc;
          border-radius: 4px;
        }
        div[data-testid="stDialog"] div[role="dialog"]::-webkit-scrollbar-thumb,
        div[data-baseweb="modal"] div[role="dialog"]::-webkit-scrollbar-thumb {
          background: #cbd5e1;
          border-radius: 4px;
        }
        div[data-testid="stDialog"] div[role="dialog"]::-webkit-scrollbar-thumb:hover,
        div[data-baseweb="modal"] div[role="dialog"]::-webkit-scrollbar-thumb:hover {
          background: #94a3b8;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _database_path() -> Path:
    configured = Path(os.environ.get("CONTENT_AGENT_DB", ROOT / "artifacts" / "content_agent.sqlite3"))
    return configured if configured.is_absolute() else ROOT / configured


def _policy_paths() -> list[Path]:
    return sorted(path for path in (ROOT / "accounts").glob("*.md") if path.name != "template.md")


def _policy_catalog() -> tuple[dict[str, tuple[Path, object]], list[str]]:
    catalog: dict[str, tuple[Path, object]] = {}
    errors: list[str] = []
    for path in _policy_paths():
        try:
            policy = load_policy(path)
            catalog[policy.account_id] = (path, policy)
        except (PolicyParseError, ValueError) as exc:
            errors.append(str(exc))
    return catalog, errors


def _set_notice(level: str, message: str) -> None:
    st.session_state["notice"] = {"level": level, "message": message}


def _show_notice() -> None:
    notice = st.session_state.pop("notice", None)
    if not notice:
        return
    renderer = {
        "success": st.success,
        "warning": st.warning,
        "error": st.error,
        "info": st.info,
    }.get(notice["level"], st.info)
    renderer(notice["message"])


def _configured_secret(key: str) -> str:
    environment_value = os.environ.get(key, "").strip()
    if environment_value:
        return environment_value
    try:
        deployed_value = str(st.secrets.get(key, "")).strip()
    except Exception:
        deployed_value = ""
    return deployed_value


def _credential_source(key: str) -> str:
    manual = str(
        st.session_state.get(f"runtime_secret_{key}", "")
        or st.session_state.get(f"manual_token_input_{key}", "")
        or ""
    ).strip()
    if manual:
        return "manual"
    if _configured_secret(key):
        return "system"
    return "missing"


def _runtime_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    runtime = dict(os.environ)
    for credential in (*PROVIDER_CREDENTIALS, *META_CONFIGURATION):
        override = (
            st.session_state.get(f"runtime_secret_{credential}", "")
            or st.session_state.get(f"manual_token_input_{credential}", "")
            or ""
        ).strip()
        value = override or _configured_secret(credential)
        if value:
            runtime[credential] = value
    for key, raw_value in st.session_state.items():
        if key.startswith("runtime_secret_") and str(raw_value or "").strip():
            runtime[key.removeprefix("runtime_secret_")] = str(raw_value).strip()
        if key.startswith("manual_token_input_") and str(raw_value or "").strip():
            credential_ref = key.removeprefix("manual_token_input_")
            if credential_ref not in runtime and str(raw_value).strip():
                runtime[credential_ref] = str(raw_value).strip()
        if key.startswith("runtime_expiry_") and str(raw_value or "").strip():
            credential_ref = key.removeprefix("runtime_expiry_")
            runtime[f"{credential_ref}_EXPIRES_AT"] = str(raw_value).strip()
    if extra:
        runtime.update({key: value for key, value in extra.items() if value.strip()})
    return runtime


def _missing_provider_credentials() -> list[str]:
    runtime = _runtime_env()
    return [key for key in PROVIDER_CREDENTIALS if not runtime.get(key, "").strip()]


def _clear_manual_credentials() -> None:
    for credential in PROVIDER_CREDENTIALS:
        st.session_state.pop(f"runtime_secret_{credential}", None)
    st.session_state.pop("connection_probe_results", None)
    st.session_state["notice"] = {
        "level": "info",
        "message": "Session keys cleared. The workspace is using system configuration.",
    }


def _render_threads_post_card(
    account_id: str,
    platform: str,
    topic_tag: str | None,
    content: str,
    *,
    timestamp: str = "1 min",
) -> None:
    """Render a platform-aware social post preview without changing delivery data."""
    platform_key = platform.strip().casefold()
    is_threads = platform_key == "threads"
    themes = {
        "facebook": ("#1877f2", "f", "#ffffff", "#1c1e21", "#65676b", "#d8dadf", "Like · Comment · Share"),
        "linkedin": ("#0a66c2", "in", "#ffffff", "#191919", "#666666", "#d6d6d6", "Like · Comment · Repost · Send"),
        "threads": ("#101010", "@", "#101010", "#f5f5f5", "#a1a1aa", "#2a2a2a", "Like · Reply · Repost · Share"),
    }
    brand, mark, background, text_color, muted, border, actions = themes.get(
        platform_key, themes["linkedin"]
    )
    if is_threads and topic_tag and topic_tag.strip():
        clean_tag = topic_tag.strip().removeprefix("#")
        tag_html = (
            f'<span style="display: inline-flex; align-items: center; gap: 5px; background: #162638; '
            f'border: 1px solid #254160; color: #38bdf8; font-weight: 700; padding: 3px 11px; border-radius: 14px; '
            f'font-size: 13px; margin-left: 6px; box-shadow: 0 2px 8px rgba(56, 189, 248, 0.15);">'
            f'<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">'
            f'<circle cx="12" cy="6" r="2.5"/><circle cx="6" cy="16" r="2.5"/><circle cx="18" cy="16" r="2.5"/>'
            f'</svg>'
            f'{clean_tag}'
            f'</span>'
        )
    elif is_threads:
        tag_html = (
            '<span style="display: inline-flex; align-items: center; color: #8e8e93; font-size: 12px; font-style: italic; margin-left: 6px;">'
            '(No topic tag)'
            '</span>'
        )
    else:
        tag_html = ""

    formatted_content = html_lib.escape(content).replace("\n", "<br>")
    safe_account = html_lib.escape(account_id)

    card_html = (
        f'<div style="background:{background};color:{text_color};border:1px solid {border};border-top:6px solid {brand};border-radius:8px;padding:22px 24px;font-family:-apple-system,BlinkMacSystemFont,\'Segoe UI\',sans-serif;margin:10px 0 22px;box-shadow:0 14px 34px rgba(20,33,61,.16);">'
        f'<div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px;">'
        f'<div style="display: flex; align-items: center; gap: 10px;">'
        f'<div style="width:42px;height:42px;border-radius:4px;background:{brand};display:flex;align-items:center;justify-content:center;font-weight:800;color:#fff;font-size:18px;">'
        f'{mark}'
        f'</div>'
        f'<div style="display: flex; align-items: center; flex-wrap: wrap; gap: 4px; font-size: 15px; font-weight: 600;">'
        f'<span style="color:{text_color};font-weight:700;">{safe_account}</span>'
        f'{tag_html}'
        f'</div>'
        f'</div>'
        f'<span style="color:{muted};font-size:13px;font-weight:500;">{timestamp}</span>'
        f'</div>'
        f'<div style="font-size:15px;line-height:1.55;color:{text_color};margin-bottom:16px;word-break:break-word;">'
        f'{formatted_content}'
        f'</div>'
        f'<div style="color:{muted};font-size:13px;font-weight:650;padding-top:12px;border-top:1px solid {border};">'
        f'{actions}'
        f'</div>'
        f'</div>'
    )
    if hasattr(st, "html"):
        st.html(card_html)
    else:
        st.markdown(card_html, unsafe_allow_html=True)


def _post_preview_heading(platform: str) -> str:
    """Return accurate UI copy for the selected publishing platform."""
    if platform.strip().casefold() == "threads":
        return "**Threads post preview:**"
    if platform.strip().casefold() == "linkedin":
        return "**LinkedIn personal post preview:**"
    return f"**{platform.strip() or 'Channel'} post preview:**"


def _platform_label(platform: str, account_id: str = "") -> str:
    """Compact platform identity suitable for native Streamlit controls."""
    marks = {
        "facebook": "📘",
        "linkedin": "💼",
        "threads": "🧵",
        "x": "𝕏",
    }
    raw = platform.strip()
    name = raw.title() if raw.casefold() != "x" else "X"
    if not name:
        name = "Channel"
    mark = marks.get(raw.casefold(), "●")
    return f"{mark} {name}" + (f" · {account_id}" if account_id else "")


def _platform_theme(platform: str) -> tuple[str, str]:
    return {
        "facebook": ("#1877f2", "f"),
        "linkedin": ("#0a66c2", "in"),
        "threads": ("#111111", "@"),
        "x": ("#111827", "𝕏"),
    }.get(platform.strip().casefold(), ("#0f766e", "●"))


def _render_social_connections(catalog: dict[str, tuple[Path, object]]) -> None:
    """Render platform credentials without exposing their values."""

    facebook = [
        (account_id, policy)
        for account_id, (_, policy) in catalog.items()
        if policy.publishing.adapter == "facebook_page"
    ]
    threads = [
        (account_id, policy)
        for account_id, (_, policy) in catalog.items()
        if policy.publishing.adapter == "threads"
    ]
    linkedin = [
        (account_id, policy)
        for account_id, (_, policy) in catalog.items()
        if policy.publishing.adapter == "linkedin"
    ]
    st.caption(
        "🔒 Session tokens remain in memory. Persistent tokens are AES-encrypted on disk and never stored in Markdown or SQLite."
    )

    tab_fb, tab_threads, tab_li = st.tabs(
        [
            f"Facebook ({len(facebook)})",
            f"Threads ({len(threads)})",
            f"LinkedIn ({len(linkedin)})",
        ]
    )

    with tab_fb:
        if not facebook:
            st.caption("No Facebook Page account configured.")
        for account_id, policy in facebook:
            credential_ref = policy.publishing.credential_ref
            configured = bool(credential_ref and _runtime_env().get(credential_ref, "").strip())
            badge_color = "#047857" if configured else "#b45309"
            badge_bg = "#ecfdf5" if configured else "#fffbeb"
            badge_border = "#a7f3d0" if configured else "#fde68a"
            badge_text = "Configured" if configured else "Missing Env Key"
            icon = "✅" if configured else "⚠️"
            st.markdown(
                f"""
                <div style="background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 0.85rem 1rem; margin-bottom: 0.75rem; box-shadow: 0 1px 2px rgba(0,0,0,0.03);">
                  <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.4rem;">
                    <strong style="color: #0f172a; font-size: 0.95rem;">📘 {account_id}</strong>
                    <span style="font-size: 0.75rem; font-weight: 700; color: {badge_color}; background: {badge_bg}; border: 1px solid {badge_border}; padding: 0.2rem 0.55rem; border-radius: 9999px;">
                      {icon} {badge_text}
                    </span>
                  </div>
                  <div style="font-size: 0.8rem; color: #64748b; line-height: 1.5;">
                    <div>Page ID: <code style="background: #f1f5f9; color: #0f172a; padding: 0.12rem 0.4rem; border-radius: 4px; font-size: 0.78rem;">{policy.publishing.target_id}</code></div>
                    <div>Credential Ref: <code style="background: #f1f5f9; color: #0f172a; padding: 0.12rem 0.4rem; border-radius: 4px; font-size: 0.78rem;">{credential_ref or 'no credential_ref'}</code></div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with tab_threads:
        if not threads:
            st.caption("No Threads account configured.")
        else:
            selected_account = st.selectbox(
                "Threads account",
                options=[account_id for account_id, _ in threads],
                key="threads_connection_account",
            )
            policy = next(policy for account_id, policy in threads if account_id == selected_account)
            credential_ref = str(policy.publishing.credential_ref)
            runtime = _runtime_env(
                {
                    str(item_policy.publishing.credential_ref): _configured_secret(
                        str(item_policy.publishing.credential_ref)
                    )
                    for _, item_policy in threads
                    if item_policy.publishing.credential_ref
                }
            )
            status = None
            try:
                token_store = EncryptedTokenStore.from_env(runtime, base_dir=ROOT)
                manager = ThreadsTokenManager(env=runtime, store=token_store)
                status = manager.status(credential_ref)
                if status.configured:
                    st.success(
                        f"Threads token configured from `{status.source}`"
                        + (
                            f" · expires `{status.expires_at:%Y-%m-%d}`"
                            if status.expires_at
                            else " · expiry unknown"
                        )
                    )
                else:
                    st.warning("Threads is not connected.")
                if not status.persistent_rotation:
                    st.caption(
                        "Configure `CONTENT_AGENT_TOKEN_ENCRYPTION_KEY` to persist refreshed tokens."
                    )
            except MetaAuthError as exc:
                token_store = None
                manager = None
                st.error(f"Threads token store: {exc}")

            col_t1, col_t2 = st.columns([3, 2])
            with col_t1:
                manual_token = st.text_input(
                    f"{credential_ref} (session only)",
                    type="password",
                    key=f"manual_token_input_{credential_ref}",
                    placeholder=(
                        "Using secure system configuration"
                        if _configured_secret(credential_ref)
                        else "Paste a Threads long-lived token"
                    ),
                )
            with col_t2:
                token_days = st.number_input(
                    "Token validity (days)",
                    min_value=1,
                    max_value=60,
                    value=60,
                    key=f"threads_token_days_{credential_ref}",
                    help="Use the exact expires_in value returned by Meta when available.",
                )
            if st.button(
                "Activate Threads token",
                width="stretch",
                disabled=not bool(manual_token.strip()),
                key=f"save_threads_token_{credential_ref}",
            ):
                try:
                    refreshed_runtime = _runtime_env()
                    active_store = EncryptedTokenStore.from_env(refreshed_runtime, base_dir=ROOT)
                    active_manager = ThreadsTokenManager(env=refreshed_runtime, store=active_store)
                    record = active_manager.save_long_lived_token(
                        credential_ref,
                        access_token=manual_token,
                        expires_in=int(token_days) * 24 * 60 * 60,
                        user_id=str(policy.publishing.target_id),
                    )
                    st.session_state[f"runtime_secret_{credential_ref}"] = record.access_token
                    st.session_state[f"runtime_expiry_{credential_ref}"] = record.expires_at.isoformat()
                    _set_notice(
                        "success",
                        (
                            "Threads token encrypted and stored."
                            if active_store
                            else "Threads token activated for this browser session."
                        ),
                    )
                    st.rerun()
                except MetaAuthError as exc:
                    st.error(str(exc))

            if manager and status and status.configured and status.expires_at:
                if st.button(
                    "Refresh Threads token ngay",
                    width="stretch",
                    key=f"refresh_threads_token_{credential_ref}",
                ):
                    try:
                        record = manager.refresh(credential_ref)
                        st.session_state[f"runtime_secret_{credential_ref}"] = record.access_token
                        st.session_state[f"runtime_expiry_{credential_ref}"] = record.expires_at.isoformat()
                        _set_notice(
                            "success",
                            f"Threads token refreshed · expires `{record.expires_at:%Y-%m-%d}`.",
                        )
                        st.rerun()
                    except MetaAuthError as exc:
                        st.error(str(exc))

            with st.expander(
                "Threads OAuth setup",
                expanded=not bool(status and status.configured),
            ):
                st.caption(
                    "Configure a Meta App with the Threads use case and an exact redirect URI. "
                    "The App Secret remains server-side."
                )
                col_th1, col_th2 = st.columns(2)
                with col_th1:
                    app_id = st.text_input(
                        "Threads App ID",
                        value=_configured_secret("THREADS_APP_ID"),
                        key="threads_oauth_app_id",
                    )
                with col_th2:
                    app_secret_override = st.text_input(
                        "Threads App Secret",
                        type="password",
                        key="runtime_secret_THREADS_APP_SECRET",
                        placeholder=(
                            "Đang dùng system secret"
                            if _configured_secret("THREADS_APP_SECRET")
                            else "Dán App Secret"
                        ),
                    )
                redirect_uri = st.text_input(
                    "OAuth Redirect URI",
                    value=_configured_secret("THREADS_REDIRECT_URI") or "http://localhost:8501",
                    key="threads_oauth_redirect_uri",
                )
                state_key = f"threads_oauth_state_{credential_ref}"
                if state_key not in st.session_state:
                    st.session_state[state_key] = token_urlsafe(24)
                try:
                    authorization_url = build_threads_authorization_url(
                        app_id=app_id,
                        redirect_uri=redirect_uri,
                        state=st.session_state[state_key],
                        include_keyword_search=bool(policy.publishing.trend_search),
                    )
                except MetaAuthError:
                    authorization_url = "https://developers.facebook.com/apps/"
                st.link_button(
                    "1 · Authorize Threads",
                    authorization_url,
                    width="stretch",
                    disabled=not bool(app_id.strip() and redirect_uri.strip()),
                )
                callback_code = str(st.query_params.get("code", "") or "")
                callback_state = str(st.query_params.get("state", "") or "")
                authorization_code = st.text_input(
                    "2 · Authorization code",
                    value=callback_code,
                    key="threads_oauth_code",
                    help="The app reads the code after redirect; manual paste is also supported.",
                )
                if st.button(
                    "3 · Connect Threads",
                    type="primary",
                    width="stretch",
                    disabled=not bool(authorization_code.strip()),
                    key=f"exchange_threads_code_{credential_ref}",
                ):
                    try:
                        if callback_state and callback_state != st.session_state[state_key]:
                            raise MetaAuthError(
                                "threads_oauth_state",
                                "OAuth state does not match this browser session. Start the login flow again.",
                            )
                        app_secret = app_secret_override or _configured_secret("THREADS_APP_SECRET")
                        long_token, user_id, expires_in = ThreadsOAuthClient().exchange_code(
                            code=authorization_code,
                            app_id=app_id,
                            app_secret=app_secret,
                            redirect_uri=redirect_uri,
                        )
                        oauth_runtime = _runtime_env()
                        active_store = EncryptedTokenStore.from_env(oauth_runtime, base_dir=ROOT)
                        record = ThreadsTokenManager(
                            env=oauth_runtime,
                            store=active_store,
                        ).save_long_lived_token(
                            credential_ref,
                            access_token=long_token,
                            expires_in=expires_in,
                            user_id=user_id,
                        )
                        st.session_state[f"runtime_secret_{credential_ref}"] = record.access_token
                        st.session_state[f"runtime_expiry_{credential_ref}"] = record.expires_at.isoformat()
                        st.session_state[state_key] = token_urlsafe(24)
                        st.query_params.clear()
                        _set_notice(
                            "success",
                            f"Threads connected · User ID `{user_id}` · expires `{record.expires_at:%Y-%m-%d}`.",
                        )
                        st.rerun()
                    except MetaAuthError as exc:
                        st.error(f"Threads OAuth failed ({exc.code}): {exc}")

    with tab_li:
        if not linkedin:
            st.caption("No LinkedIn account configured.")
        else:
            linkedin_account = st.selectbox(
                "LinkedIn account",
                options=[account_id for account_id, _ in linkedin],
                key="linkedin_connection_account",
            )
            linkedin_policy = next(
                policy for account_id, policy in linkedin if account_id == linkedin_account
            )
            linkedin_ref = str(linkedin_policy.publishing.credential_ref)
            linkedin_runtime = _runtime_env()
            try:
                linkedin_manager = LinkedInTokenManager.from_env(linkedin_runtime, base_dir=ROOT)
                linkedin_manager.resolve(linkedin_ref)
                st.success(f"LinkedIn token configured for `{linkedin_account}`.")
            except LinkedInAuthError as exc:
                linkedin_manager = LinkedInTokenManager.from_env(linkedin_runtime, base_dir=ROOT)
                if exc.code == "linkedin_token_expired":
                    st.error(str(exc))
                else:
                    st.warning("LinkedIn is not connected.")

            col_li1, col_li2 = st.columns(2)
            with col_li1:
                manual_linkedin_token = st.text_input(
                    f"{linkedin_ref} (session only)",
                    type="password",
                    key=f"manual_token_input_{linkedin_ref}",
                    placeholder="Paste a LinkedIn access token",
                )
            with col_li2:
                person_urn = st.text_input(
                    "LinkedIn Person URN",
                    value=(
                        ""
                        if "REPLACE_WITH" in str(linkedin_policy.publishing.target_id)
                        else str(linkedin_policy.publishing.target_id)
                    ),
                    placeholder="urn:li:person:...",
                    key=f"linkedin_person_urn_{linkedin_ref}",
                )
            if st.button(
                "Activate LinkedIn token",
                disabled=not bool(manual_linkedin_token.strip() and person_urn.strip()),
                key=f"save_linkedin_token_{linkedin_ref}",
                width="stretch",
            ):
                try:
                    record = linkedin_manager.save(
                        linkedin_ref,
                        access_token=manual_linkedin_token,
                        person_urn=person_urn,
                        expires_in=60 * 24 * 60 * 60,
                    )
                    st.session_state[f"runtime_secret_{linkedin_ref}"] = record.access_token
                    st.session_state[f"runtime_expiry_{linkedin_ref}"] = record.expires_at.isoformat()
                    _set_notice("success", "LinkedIn token activated securely.")
                    st.rerun()
                except LinkedInAuthError as exc:
                    st.error(str(exc))

            with st.expander("LinkedIn OAuth setup", expanded=False):
                st.caption(
                    "Requires Share on LinkedIn and Sign in with LinkedIn using OpenID Connect. "
                    "Scopes: `openid profile w_member_social`."
                )
                col_lo1, col_lo2 = st.columns(2)
                with col_lo1:
                    linkedin_client_id = st.text_input(
                        "LinkedIn Client ID",
                        value=_configured_secret("LINKEDIN_CLIENT_ID"),
                        key="linkedin_oauth_client_id",
                    )
                with col_lo2:
                    linkedin_client_secret = st.text_input(
                        "LinkedIn Client Secret",
                        type="password",
                        key="runtime_secret_LINKEDIN_CLIENT_SECRET",
                        placeholder=(
                            "Đang dùng system secret"
                            if _configured_secret("LINKEDIN_CLIENT_SECRET")
                            else "Dán Client Secret"
                        ),
                    )
                linkedin_redirect_uri = st.text_input(
                    "LinkedIn OAuth Redirect URI",
                    value=_configured_secret("LINKEDIN_REDIRECT_URI") or "http://localhost:8501",
                    key="linkedin_oauth_redirect_uri",
                )
                linkedin_state_key = f"linkedin_oauth_state_{linkedin_ref}"
                if linkedin_state_key not in st.session_state:
                    st.session_state[linkedin_state_key] = token_urlsafe(24)
                try:
                    linkedin_authorization_url = build_linkedin_authorization_url(
                        client_id=linkedin_client_id,
                        redirect_uri=linkedin_redirect_uri,
                        state=st.session_state[linkedin_state_key],
                    )
                except LinkedInAuthError:
                    linkedin_authorization_url = "https://www.linkedin.com/developers/apps"
                st.link_button(
                    "1 · Authorize LinkedIn",
                    linkedin_authorization_url,
                    disabled=not bool(linkedin_client_id.strip() and linkedin_redirect_uri.strip()),
                    width="stretch",
                )
                linkedin_callback_code = str(st.query_params.get("code", "") or "")
                linkedin_callback_state = str(st.query_params.get("state", "") or "")
                linkedin_code = st.text_input(
                    "2 · LinkedIn authorization code",
                    value=linkedin_callback_code,
                    key="linkedin_oauth_code",
                )
                if st.button(
                    "3 · Connect LinkedIn",
                    type="primary",
                    disabled=not bool(linkedin_code.strip()),
                    key=f"exchange_linkedin_code_{linkedin_ref}",
                    width="stretch",
                ):
                    try:
                        # LinkedIn can return the callback in a fresh Streamlit browser
                        # session (especially through a development tunnel).  In that
                        # case the operator pastes the one-time code back into the
                        # initiating session and no callback state is present here.
                        # Validate state whenever it is supplied; do not reject the
                        # explicit manual-code path solely because it has no query
                        # parameters.
                        if (
                            linkedin_callback_state
                            and linkedin_callback_state != st.session_state[linkedin_state_key]
                        ):
                            raise LinkedInAuthError(
                                "linkedin_oauth_state",
                                "OAuth state does not match this browser session. Start again.",
                            )
                        active_secret = linkedin_client_secret or _configured_secret("LINKEDIN_CLIENT_SECRET")
                        token, oauth_person_urn, expires_in = LinkedInOAuthClient().exchange_code(
                            code=linkedin_code,
                            client_id=linkedin_client_id,
                            client_secret=active_secret,
                            redirect_uri=linkedin_redirect_uri,
                        )
                        active_manager = LinkedInTokenManager.from_env(_runtime_env(), base_dir=ROOT)
                        record = active_manager.save(
                            linkedin_ref,
                            access_token=token,
                            person_urn=oauth_person_urn,
                            expires_in=expires_in,
                        )
                        st.session_state[f"runtime_secret_{linkedin_ref}"] = record.access_token
                        st.session_state[f"runtime_expiry_{linkedin_ref}"] = record.expires_at.isoformat()
                        st.session_state[linkedin_state_key] = token_urlsafe(24)
                        st.query_params.clear()
                        _set_notice(
                            "success",
                            f"LinkedIn connected · Person URN `{oauth_person_urn}` · expires `{record.expires_at:%Y-%m-%d}`. "
                            "Update the account policy target_id to this Person URN before live publishing.",
                        )
                        st.rerun()
                    except LinkedInAuthError as exc:
                        st.error(f"LinkedIn OAuth failed ({exc.code}): {exc}")


@st.dialog("🌐 Channel Accounts & Authentication", width="large")
def _show_channel_accounts_dialog(catalog: dict[str, tuple[Path, object]]) -> None:
    _render_social_connections(catalog)


def _invalidate_snapshot_download() -> None:
    st.session_state.pop("snapshot_download_bundle", None)


def _snapshot_signature(database: Path, runs: list[dict[str, object]]) -> str:
    run_state = "|".join(
        f"{run.get('run_id')}:{run.get('state')}:{run.get('workflow_state')}:{run.get('updated_at')}"
        for run in runs
    )
    return f"{database.resolve()}::{run_state}"


def _snapshot_download_bundle(
    store: SQLiteRunStore,
    database: Path,
    runs: list[dict[str, object]],
) -> dict[str, object]:
    signature = _snapshot_signature(database, runs)
    current = st.session_state.get("snapshot_download_bundle")
    if current and current.get("signature") == signature:
        return current
    data = store.backup_bytes()
    saved = save_rotating_snapshot(
        data,
        database.parent / "snapshots",
        limit=20,
    )
    bundle = {
        "signature": signature,
        "name": saved.name,
        "data": data,
    }
    st.session_state["snapshot_download_bundle"] = bundle
    return bundle


def _render_connection_results() -> None:
    results = st.session_state.get("connection_probe_results", [])
    if not results:
        return
    for result in results:
        status = str(result["status"])
        icon = "✅" if status == "ready" else "⚠️" if status in {"rate_limited"} else "❌"
        st.caption(
            f"{icon} **{str(result['role']).title()}** · `{result['provider']}` · "
            f"`{result['model']}` · {result['message']} ({result['latency_ms']} ms)"
        )


def _render_snapshot_import(database: Path) -> None:
    st.info(
        "Advanced handoff only: import runs created by CLI or GitHub Actions. This does not generate content."
    )
    uploaded_snapshot = st.file_uploader(
        "Upload a non-empty SQLite snapshot",
        type=("sqlite3", "sqlite", "db"),
        key="snapshot_upload",
        help="Do not upload Markdown, Word files, API keys, or an empty database.",
    )
    if st.button(
        "Load SQLite snapshot",
        disabled=uploaded_snapshot is None,
        width="stretch",
    ):
        try:
            summary = install_sqlite_snapshot(
                uploaded_snapshot.getvalue(),
                database,
                require_runs=True,
            )
            _invalidate_snapshot_download()
            level = "success" if summary["human_review"] else "warning"
            _set_notice(
                level,
                f"Snapshot loaded: {summary['runs']} run(s), {summary['human_review']} waiting for approval.",
            )
            st.rerun()
        except (ValueError, OSError, sqlite3.DatabaseError) as exc:
            st.error(str(exc))


def _set_review_result(
    *,
    action: str,
    level: str,
    title: str,
    message: str,
    run_id: str,
    draft_id: str,
    state: str,
    actor: str,
) -> None:
    st.session_state["review_action_result"] = {
        "action": action,
        "level": level,
        "title": title,
        "message": message,
        "run_id": run_id,
        "draft_id": draft_id,
        "state": state,
        "actor": actor,
    }


def _show_review_result(database: Path) -> None:
    result = st.session_state.get("review_action_result")
    if not result:
        return
    with st.container(border=True):
        renderer = {
            "success": st.success,
            "warning": st.warning,
            "error": st.error,
            "info": st.info,
        }.get(result["level"], st.info)
        renderer(f"{result['title']}: {result['message']}")
        columns = st.columns(4)
        columns[0].metric("Action", result["action"])
        columns[1].metric("New state", result["state"])
        columns[2].metric("Run", result["run_id"][:8])
        columns[3].metric("Audit", "Recorded")
        st.caption(f"Run ID: `{result['run_id']}` · Draft ID: `{result['draft_id']}`")
        if result["action"] == "approve" and result["level"] == "success":
            st.markdown("**Next step:** open **3 · Publish** and run a dry-run first.")
            st.code(
                f"python run.py --publish-approved {result['run_id']} "
                f'--database "{database}" --publish-mode dry-run',
                language="powershell",
            )
        if st.button("Dismiss latest result", key="dismiss_review_result"):
            st.session_state.pop("review_action_result", None)
            st.rerun()


def _show_generation_result(store: SQLiteRunStore) -> None:
    result = st.session_state.get("generation_result")
    if not result:
        return
    run_id = result["run_id"]
    try:
        draft = store.get_current_draft(run_id)
        request = store.get_content_request(run_id)
        workflow = store.get_workflow(run_id)
        critic = store.get_latest_critic(run_id)
        policy = store.get_policy(run_id)
    except (KeyError, ValueError):
        st.session_state.pop("generation_result", None)
        return
    origin = "AI generation" if request.mode == ContentMode.GENERATE else "Markdown import"
    st.success(
        f"{origin} completed · state `{workflow['state']}` · "
        f"score `{critic.score if critic else 'not scored'}`"
    )
    topic_tag = getattr(draft, "topic_tag", None) or policy.publishing.topic_tag or (
        policy.publishing.topic_tag_candidates[0]
        if policy.publishing.topic_tag_candidates
        else None
    )
    st.markdown(_post_preview_heading(policy.platform))
    _render_threads_post_card(
        account_id=policy.account_id,
        platform=policy.platform,
        topic_tag=topic_tag,
        content=render_post(draft),
    )
    st.text_area(
        "Generated post" if request.mode == ContentMode.GENERATE else "Imported final post",
        value=render_post(draft),
        height=180,
        disabled=True,
        key=f"generated_post_{run_id}",
    )
    st.caption(
        f"Topic: **{request.topic}** · Mode: `{request.mode.value}` · "
        f"Task: `{request.task.value}` · Source: `{request.source_type.value}`"
    )
    with st.expander("View the exact input used for this post"):
        st.write(f"**Content brief:** {request.instructions or 'None'}")
        if request.source_content:
            st.text_area(
                "Source content",
                value=request.source_content,
                height=180,
                disabled=True,
                key=f"generated_source_{run_id}",
            )
        else:
            st.write("No source content; the post was created from the topic and policy.")
    st.caption(f"Run ID: `{run_id}` · Request ID: `{request.request_id}` · Draft ID: `{draft.draft_id}`")
    if workflow["state"] == "human_review":
        st.info("The post is waiting in **2 · Review & approve**.")
    elif workflow["state"] in {"approved", "dry_run"}:
        st.info("The post is ready in **3 · Publish**.")


def _publish_result_panel() -> None:
    result = st.session_state.get("publish_result")
    if not result:
        return
    renderer = st.success if result["status"] in {"published", "dry_run"} else st.warning
    renderer(
        f"Publish result: `{result['status']}` · destination `{result['destination']}` · {result['reason']}"
    )
    if result.get("topic_tag"):
        st.info(f"**Published Threads topic tag:** `{result['topic_tag']}`")
    st.caption(
        f"Publish ID: `{result['publish_id']}` · Remote post: `{result.get('remote_post_id') or 'none'}`"
    )


load_dotenv(ROOT / ".env", override=False)
_inject_styles()
database_path = _database_path()

try:
    store = SQLiteRunStore(database_path)
except Exception as exc:
    st.error(f"The SQLite operations store could not start ({type(exc).__name__}).")
    st.stop()

review_service = ReviewService(store, publish_on_approve=False)
catalog, policy_errors = _policy_catalog()
runs = store.list_runs()
queue = store.list_review_queue()
usage = store.usage_summary()
snapshot_bundle = _snapshot_download_bundle(store, database_path, runs)


def _approve_review_and_open_publish(run_id: str, draft_id: str, version: int) -> None:
    """Approve from the one-click review gate, then select the Publish tab."""

    try:
        review_service.approve(
            run_id,
            actor="Dashboard user",
            note="Dashboard approval after a passing AI review.",
            expected_version=version,
        )
        updated = store.get_workflow(run_id)
        _set_review_result(
            action="approve",
            level="success",
            title="Approved successfully",
            message="The approval is audited and the post is ready for dry-run.",
            run_id=run_id,
            draft_id=draft_id,
            state=str(updated["state"]),
            actor="Dashboard user",
        )
        st.session_state["publish_run"] = run_id
        st.session_state["workspace_tabs"] = "Publish"
    except (ValueError, KeyError, RuntimeError) as exc:
        st.session_state["review_approval_error"] = f"Approval failed: {exc}"


with st.sidebar:
    st.logo(str(ROOT / "assets" / "content-ops-mark.png"), size="large")
    st.title("Content Operations")
    st.caption("Centralized content studio & operations.")
    st.divider()

    # Live Integration Health Overview
    missing_ai = _missing_provider_credentials()
    ai_status_icon = "🟢" if not missing_ai else "🟡"
    ai_status_text = "AI Ready" if not missing_ai else "Key Needed"

    st.markdown(
        f"""
        <div style="background:#f8fafc; border:1px solid #eef2f6; border-radius:10px; padding:0.55rem 0.8rem; margin-bottom:0.75rem;">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.35rem;">
            <span style="font-size:0.72rem; font-weight:750; color:#475569; text-transform:uppercase; letter-spacing:0.05em;">System Status</span>
            <span style="font-size:0.68rem; font-weight:600; color:#0f766e; background:rgba(15,118,110,0.08); border:1px solid rgba(15,118,110,0.18); border-radius:9999px; padding:0.08rem 0.45rem;">LIVE</span>
          </div>
          <div style="display:flex; justify-content:space-between; align-items:center; font-size:0.8rem; padding:0.2rem 0; border-bottom:1px solid #f1f5f9;">
            <span style="color:#64748b;">AI Engines</span>
            <span style="font-weight:650; color:#0f172a;">{ai_status_icon} {ai_status_text}</span>
          </div>
          <div style="display:flex; justify-content:space-between; align-items:center; font-size:0.8rem; padding:0.2rem 0;">
            <span style="color:#64748b;">Channels</span>
            <span style="font-weight:650; color:#0f172a;">🌐 {len(catalog)} Active</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.popover("⚙️ AI Connections", use_container_width=True):
        st.markdown("### AI Connections")
        st.caption("Leave blank to use system .env configuration.")
        for credential, label in PROVIDER_CREDENTIALS.items():
            manual_value = st.text_input(
                label,
                type="password",
                key=f"runtime_secret_{credential}",
                placeholder=(
                    "Using system configuration"
                    if _configured_secret(credential)
                    else "Paste a session API key"
                ),
                help=f"Leave blank to use `{credential}` from system configuration.",
            )
            if manual_value.strip():
                status_text = "Session key active"
            elif _configured_secret(credential):
                status_text = "System key active"
            else:
                status_text = "Not configured"
            st.markdown(
                f'<span class="status-chip">{status_text}</span>',
                unsafe_allow_html=True,
            )

        btn_c1, btn_c2 = st.columns(2)
        with btn_c1:
            test_clicked = st.button(
                "Test AI connections",
                type="secondary",
                width="stretch",
                help="Validate credentials, endpoints, and models without generating content.",
            )
        with btn_c2:
            st.button(
                "Clear session keys",
                width="stretch",
                help="Return to secure system configuration.",
                on_click=_clear_manual_credentials,
            )
        if test_clicked:
            with st.spinner("Checking provider endpoints…"):
                results = probe_all_connections(env=_runtime_env())
            st.session_state["connection_probe_results"] = [
                result.model_dump(mode="json") for result in results
            ]
            if all(result.ready for result in results):
                _set_notice("success", "All AI connections are ready.")
            else:
                _set_notice(
                    "error",
                    "At least one AI connection is unavailable. Open AI connections for details.",
                )
            st.rerun()
        _render_connection_results()

    btn_accounts = st.button(
        "🌐 Channel Accounts",
        type="secondary",
        width="stretch",
        key="btn_channel_accounts_modal",
        help="Open centered modal to manage credentials, tokens, and OAuth authorization for connected channels.",
    )
    if btn_accounts or bool(st.query_params.get("code")):
        _show_channel_accounts_dialog(catalog)

    st.divider()
    col_q1, col_q2 = st.columns(2)
    col_q1.metric("In Review", len(queue))
    col_q2.metric("Published", sum(1 for run in runs if run.get("workflow_state") == "published"))

st.markdown(
    """
    <section class="workspace-header">
      <div><span class="eyebrow">CONTENT OPERATIONS</span><h1>Publishing workspace</h1></div>
      <p>One controlled workflow from draft to delivery.</p>
    </section>
    """,
    unsafe_allow_html=True,
)
_show_notice()
_show_review_result(database_path)

create_tab, review_tab, publish_tab, accounts_tab, analytics_tab, help_tab = st.tabs(
    [
        "Create",
        "Review",
        "Publish",
        "Channels",
        "Analytics",
        "Help",
    ],
    key="workspace_tabs",
    on_change="rerun",
)

with create_tab:
    st.markdown(
        """
        <div style="margin-bottom: 1.15rem;">
          <h2 style="margin: 0; font-size: 1.4rem; font-weight: 800; color: #0f172a; letter-spacing: -0.025em;">Create content</h2>
          <p style="margin: 0.2rem 0 0; color: #64748b; font-size: 0.88rem;">Select a destination channel and import your Markdown content draft.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not catalog:
        st.error("No valid channel is configured. Add one in **4 · Channels**.")
    else:
        selected_account = st.selectbox(
            "Channel",
            options=list(catalog),
            format_func=lambda account_id: (
                f"{_platform_label(catalog[account_id][1].platform, account_id)} · "
                f"{catalog[account_id][1].tone}"
            ),
            help="Channel policy is stored separately; never place tokens or passwords in content Markdown.",
        )

        with st.expander("📥 Starter Templates & Markdown Guidelines", expanded=False):
            t_col1, t_col2 = st.columns(2)
            with t_col1:
                st.download_button(
                    "📄 Download Generate template (AI)",
                    data=GENERATE_TEMPLATE,
                    file_name="content-generate.md",
                    mime="text/markdown",
                    width="stretch",
                    help="AI pipeline: research, multi-agent draft, policy critique.",
                )
            with t_col2:
                st.download_button(
                    "📝 Download Publish template (Direct)",
                    data=PUBLISH_TEMPLATE,
                    file_name="content-publish.md",
                    mime="text/markdown",
                    width="stretch",
                    help="Direct import: bypass AI generation and send directly to Review queue.",
                )
            st.caption(
                "ℹ️ Markdown drafts contain front matter and body sections. Secrets and credentials are never stored in Markdown files."
            )
            for role in (Role.RESEARCH, Role.COPYWRITER, Role.CRITIC):
                route = DEFAULT_ROUTES[role]
                source = _credential_source(route.credential_env)
                st.caption(f"**{role.value.title()}**: `{route.provider}` · {source}")

        content_upload = st.file_uploader(
            "Upload content Markdown *",
            type=("md", "markdown"),
            accept_multiple_files=False,
            key="content_markdown_upload",
            help="One UTF-8 file, up to 100 KB. Never upload tokens, API keys, or cookies.",
        )
        parsed_document = None
        if content_upload is None:
            st.markdown(
                """
                <div style="background:#f8fafc; border:1px solid #eef2f6; border-radius:10px; padding:0.6rem 0.9rem; margin-top:0.2rem; margin-bottom:0.75rem; display:flex; gap:0.65rem; align-items:center;">
                  <span style="font-size:1.05rem;">💡</span>
                  <span style="font-size:0.83rem; color:#64748b;">
                    Drop your <code>.md</code> draft here. Use <strong>Starter Templates</strong> above for AI generation or direct copy import.
                  </span>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            try:
                parsed_document = parse_content_markdown(
                    content_upload.getvalue(),
                    source_name=content_upload.name,
                )
                preview = (
                    parsed_document.final_content
                    if parsed_document.mode == ContentMode.PUBLISH
                    else parsed_document.source_content or parsed_document.instructions
                )
                mode_color = "#0f766e" if parsed_document.mode == ContentMode.GENERATE else "#2563eb"
                mode_bg = "rgba(15, 118, 110, 0.08)" if parsed_document.mode == ContentMode.GENERATE else "rgba(37, 99, 235, 0.08)"
                mode_border = "rgba(15, 118, 110, 0.2)" if parsed_document.mode == ContentMode.GENERATE else "rgba(37, 99, 235, 0.2)"
                mode_label = "🤖 AI Autonomous Generation" if parsed_document.mode == ContentMode.GENERATE else "⚡ Direct Copy Import"

                st.markdown(
                    f"""
                    <div style="background:#ffffff; border:1px solid #e2e8f0; border-radius:12px; padding:0.95rem 1.25rem; margin:0.65rem 0; box-shadow:0 1px 3px rgba(0,0,0,0.02);">
                      <div style="display:flex; gap:0.45rem; flex-wrap:wrap; margin-bottom:0.4rem; align-items:center;">
                        <span style="display:inline-flex; align-items:center; gap:0.3rem; padding:0.18rem 0.65rem; border-radius:9999px; font-size:0.75rem; font-weight:700; color:{mode_color}; background:{mode_bg}; border:1px solid {mode_border};">
                          {mode_label}
                        </span>
                        <span class="status-chip">Task: {parsed_document.task.value}</span>
                        <span class="status-chip">Pipeline: {parsed_document.pipeline}</span>
                      </div>
                      <div style="font-weight:750; color:#0f172a; font-size:1.05rem; letter-spacing:-0.015em;">{html_lib.escape(parsed_document.topic)}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                with st.expander("👁️ View Parsed Content & Structure", expanded=False):
                    st.text_area(
                        "Parsed content",
                        value=preview,
                        height=140,
                        disabled=True,
                        key="parsed_markdown_preview",
                    )
                    st.json(dict(metadata_summary(parsed_document)))
                    if "image" in parsed_document.block_types:
                        st.warning(
                            "Image Markdown is preserved, but current text adapters do not upload binary media."
                        )
            except ContentMarkdownError as exc:
                st.error(f"Invalid Markdown: {exc}")

        process_markdown = st.button(
            "Continue with Markdown",
            type="primary",
            width="stretch",
            disabled=parsed_document is None,
            help="Generate uses AI. Publish imports final copy into the review queue.",
        )
        if process_markdown and parsed_document is not None:
            try:
                policy_path = catalog[selected_account][0]
                if parsed_document.mode == ContentMode.GENERATE:
                    missing = _missing_provider_credentials()
                    if missing:
                        raise ValueError(
                            "Missing AI credentials: "
                            + ", ".join(missing)
                            + ". Dán key tạm trong Kết nối AI hoặc cấu hình key hệ thống."
                        )
                    runtime = _runtime_env()

                    def provider_factory(role, **kwargs):
                        return create_role_provider(role, env=runtime, **kwargs)

                    with st.spinner("Researching, writing, and evaluating content…"):
                        result = PipelineOrchestrator(
                            store,
                            provider_factory=provider_factory,
                            publisher=PolicyPublisherRouter(
                                store,
                                mode="dry-run",
                                env=runtime,
                            ),
                        ).run(
                            request=parsed_document.to_content_request(),
                            policy_path=policy_path,
                            mode=PipelineMode(parsed_document.pipeline),
                        )
                    run_id = result.run_id
                    state = result.workflow_state.value
                    message = (
                        f"Content created for {result.policy.account_id} · state `{state}`."
                    )
                else:
                    with st.spinner("Validating policy and creating an auditable draft…"):
                        imported = import_publish_document(
                            store,
                            policy_path=policy_path,
                            document=parsed_document,
                        )
                    run_id = imported.run_id
                    state = imported.workflow_state.value
                    message = (
                        f"Final copy imported for {imported.policy.account_id} · state `{state}`."
                    )
                    if not imported.hard_rule_passed:
                        message += " Hard-rule violations must be resolved in Review."
                st.session_state["generation_result"] = {"run_id": str(run_id)}
                _set_notice("success", message)
                _invalidate_snapshot_download()
                st.rerun()
            except PipelineRunError as exc:
                if exc.code == "network":
                    st.error(
                        f"Không kết nối được AI provider sau ba lần thử. Run `{exc.run_id}` "
                        "đã được lưu. Mở **Kết nối AI → Kiểm tra 3 kết nối** và kiểm tra "
                        "internet/proxy/firewall."
                    )
                elif exc.code in {"authentication", "permission_denied"}:
                    st.error(
                        f"Provider từ chối credential hoặc permission. Run `{exc.run_id}` "
                        "đã được lưu. Hãy cập nhật key rồi kiểm tra kết nối."
                    )
                else:
                    st.error(
                        f"Generation failed at `{exc.step.value}` ({exc.code}). "
                        f"Run `{exc.run_id}` is saved for investigation: {exc}"
                    )
            except (ContentMarkdownError, PolicyParseError, ValueError, RuntimeError) as exc:
                st.error(str(exc))
    _show_generation_result(store)

with review_tab:
    st.header("Review")
    st.caption("Inspect the current revision and choose one action.")
    if not queue:
        st.markdown(
            """
            <div class="empty-state-card">
              <div class="empty-state-icon">📋</div>
              <div class="empty-state-title">No posts in review queue</div>
              <p class="empty-state-desc">All caught up! Generate new content in <strong>1 · Create content</strong> using a channel policy with <code>approval_required: true</code> to review, edit, and approve posts here.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        labels = {
            row["run_id"]: (
                f"{row['account_id']} · score {row.get('score', 'n/a')} · "
                f"{row['topic'][:55]} · {row['run_id'][:8]}"
            )
            for row in queue
        }
        selected_run = st.selectbox(
            "Review item",
            options=list(labels),
            format_func=lambda run_id: labels[run_id],
            key="review_run",
        )
        item = next(row for row in queue if row["run_id"] == selected_run)
        draft = store.get_current_draft(selected_run)
        content_request = store.get_content_request(selected_run)
        policy = store.get_policy(selected_run)
        critic = store.get_latest_critic(selected_run)

        left, right = st.columns([1.65, 1], gap="large")
        with left:
            st.subheader("Post preview")
            st.caption(
                f"Account `{policy.account_id}` · {policy.platform} · Publisher `{policy.publishing.adapter}`"
            )
            with st.expander("Source and brief", expanded=False):
                st.write(f"**Topic:** {content_request.topic}")
                st.write(f"**Task:** `{content_request.task.value}`")
                st.write(f"**Writing brief:** {content_request.instructions or 'No extra instructions'}")
                if content_request.source_content:
                    source_label = content_request.source_name or "Pasted content"
                    st.text_area(
                        f"Source · {source_label}",
                        value=content_request.source_content,
                        height=150,
                        disabled=True,
                        key=f"review_source_{selected_run}",
                    )
                else:
                    st.write("**Source content:** None — created from topic and policy.")
            topic_tag = getattr(draft, "topic_tag", None) or policy.publishing.topic_tag or (
                policy.publishing.topic_tag_candidates[0]
                if policy.publishing.topic_tag_candidates
                else None
            )
            st.markdown(_post_preview_heading(policy.platform))
            _render_threads_post_card(
                account_id=policy.account_id,
                platform=policy.platform,
                topic_tag=topic_tag,
                content=render_post(draft),
            )
            st.text_area(
                "Current post text",
                value=render_post(draft),
                height=160,
                disabled=True,
            )
            st.download_button(
                "Download post as Markdown",
                data=render_post(draft),
                file_name=f"{policy.account_id}-{selected_run[:8]}.md",
                mime="text/markdown",
            )
        with right:
            st.metric("Critic score", critic.score if critic else "Unavailable")
            st.metric("Pass threshold", policy.threshold)
            st.metric("AI rewrites", item["rewrite_count"])
            if critic:
                st.markdown("**Violations**")
                st.write(critic.violations or ["None"])
                st.markdown("**Suggestions**")
                st.write(critic.suggestions or ["None"])
            if item.get("last_error_code"):
                st.warning(f"{item['last_error_code']}: {item['last_error_message']}")

        critic_passed = bool(
            critic
            and critic.rule_passed
            and critic.score >= policy.threshold
            and critic.decision.casefold() == "pass"
        )
        if critic_passed:
            st.success(
                f"AI review passed · Score {critic.score}/{policy.threshold} · "
                f"{len(critic.violations)} policy violation(s)."
            )
            if st.button(
                "Approve and continue to Publish",
                type="primary",
                width="stretch",
                key="approve_and_continue",
                on_click=_approve_review_and_open_publish,
                args=(str(selected_run), str(draft.draft_id), int(item["version"])),
            ):
                pass
            approval_error = st.session_state.pop("review_approval_error", None)
            if approval_error:
                st.error(approval_error)
        else:
            score_text = f"{critic.score}/{policy.threshold}" if critic else "unavailable"
            st.warning(
                f"AI review is not ready for approval · Score {score_text}. "
                "Edit, reject, or generate a revised post before publishing."
            )

        with st.expander("More actions", expanded=False):
            edit_tab, reject_tab, audit_tab = st.tabs(["Edit", "Reject", "Audit trail"])
            with edit_tab:
                with st.form("edit_form"):
                    edited_content = st.text_area(
                        "Edited post content",
                        value=draft.content,
                        height=200,
                    )
                    edited_topic_tag = st.text_input(
                        "Threads topic tag",
                        value=getattr(draft, "topic_tag", "") or policy.publishing.topic_tag or "",
                        key=f"edit_topic_tag_{selected_run}",
                        help="Optional topic tag displayed beside the Threads username.",
                    )
                    note = st.text_area(
                        "Edit note",
                        placeholder="Explain what changed and why.",
                        key="edit_note",
                    )
                    submitted = st.form_submit_button("Save as a new revision", width="stretch")
                    if submitted:
                        try:
                            edited = review_service.edit(
                                selected_run,
                                actor="Dashboard user",
                                content=edited_content,
                                topic_tag=edited_topic_tag,
                                note=note,
                                expected_version=int(item["version"]),
                            )
                            updated = store.get_workflow(selected_run)
                            _set_review_result(
                                action="edit",
                                level="success",
                                title="Edit saved",
                                message="A new immutable revision was created; approval is still required.",
                                run_id=str(selected_run),
                                draft_id=str(edited.draft_id),
                                state=str(updated["state"]),
                                actor="Dashboard user",
                            )
                            st.rerun()
                        except (ValueError, KeyError, RuntimeError) as exc:
                            st.error(f"Edit failed: {exc}")
            with reject_tab:
                with st.form("reject_form"):
                    note = st.text_area(
                        "Rejection reason",
                        placeholder="Explain why this post must not publish.",
                        key="reject_note",
                    )
                    submitted = st.form_submit_button("Reject and close publisher guard", width="stretch")
                    if submitted:
                        try:
                            updated = review_service.reject(
                                selected_run,
                                actor="Dashboard user",
                                note=note,
                                expected_version=int(item["version"]),
                            )
                            _set_review_result(
                                action="reject",
                                level="success",
                                title="Rejected",
                                message="The publisher guard remains closed.",
                                run_id=str(selected_run),
                                draft_id=str(draft.draft_id),
                                state=str(updated["state"]),
                                actor="Dashboard user",
                            )
                            st.rerun()
                        except (ValueError, KeyError, RuntimeError) as exc:
                            st.error(f"Rejection failed: {exc}")
            with audit_tab:
                review_actions = store.get_review_actions(selected_run)
                if review_actions:
                    actions_df = pd.DataFrame(review_actions)
                    if "created_at" in actions_df.columns:
                        actions_df["created_at"] = pd.to_datetime(actions_df["created_at"], errors="coerce")
                    st.dataframe(
                        actions_df,
                        column_config={
                            "action_id": None,
                            "run_id": None,
                            "created_at": st.column_config.DatetimeColumn("Action Time", format="YYYY-MM-DD HH:mm:ss"),
                            "action": st.column_config.TextColumn("Action"),
                            "actor": st.column_config.TextColumn("Actor"),
                            "note": st.column_config.TextColumn("Audit Note"),
                            "draft_id": None,
                            "expected_version": None,
                        },
                        width="stretch",
                        hide_index=True,
                    )
                else:
                    st.caption("No review actions recorded.")
                review_events = store.get_events(selected_run)
                if review_events:
                    rev_events_df = pd.DataFrame(review_events)
                    if "created_at" in rev_events_df.columns:
                        rev_events_df["created_at"] = pd.to_datetime(rev_events_df["created_at"], errors="coerce")
                    st.dataframe(
                        rev_events_df,
                        column_config={
                            "event_id": None,
                            "run_id": None,
                            "created_at": st.column_config.DatetimeColumn("Event Time", format="YYYY-MM-DD HH:mm:ss"),
                            "kind": st.column_config.TextColumn("Event Kind"),
                            "message": st.column_config.TextColumn("Message"),
                            "entity_id": None,
                        },
                        width="stretch",
                        hide_index=True,
                    )
                else:
                    st.caption("No events recorded.")

with publish_tab:
    st.header("Publish")
    st.caption("Choose an approved post, validate the destination, and deliver.")
    _publish_result_panel()
    eligible = [run for run in runs if run.get("workflow_state") in {"passed", "approved", "dry_run"}]
    if not eligible:
        st.markdown(
            """
            <div class="empty-state-card">
              <div class="empty-state-icon">🚀</div>
              <div class="empty-state-title">No approved posts ready to publish</div>
              <p class="empty-state-desc">There are currently no approved posts ready for publishing. Review and approve a post in <strong>2 · Review</strong> to perform safe dry-runs and trigger live platform delivery.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        publish_run = st.selectbox(
            "Approved post",
            options=[run["run_id"] for run in eligible],
            format_func=lambda run_id: next(
                f"{run['account_id']} · {run['topic'][:60]} · {run.get('workflow_state')} · {run_id[:8]}"
                for run in eligible
                if run["run_id"] == run_id
            ),
            key="publish_run",
        )
        publish_policy = store.get_policy(publish_run)
        publish_request = store.get_content_request(publish_run)
        publish_draft = store.get_current_draft(publish_run)
        st.caption(
            f"Topic: {publish_request.topic} · task `{publish_request.task.value}` · "
            f"source `{publish_request.source_type.value}`"
        )
        publish_topic_tag = getattr(publish_draft, "topic_tag", None) or publish_policy.publishing.topic_tag or (
            publish_policy.publishing.topic_tag_candidates[0]
            if publish_policy.publishing.topic_tag_candidates
            else None
        )
        st.markdown(_post_preview_heading(publish_policy.platform))
        _render_threads_post_card(
            account_id=publish_policy.account_id,
            platform=publish_policy.platform,
            topic_tag=publish_topic_tag,
            content=render_post(publish_draft),
        )
        st.text_area(
            "Post text to deliver",
            value=render_post(publish_draft),
            height=160,
            disabled=True,
            key="publish_preview",
        )
        destination = f"{publish_policy.publishing.adapter}:{publish_policy.publishing.target_id or 'mock'}"
        st.write(
            f"**Destination:** `{destination}` · "
            f"**Credential reference:** `{publish_policy.publishing.credential_ref or 'none'}`"
        )
        dry_column, live_column = st.columns(2, gap="large")
        with dry_column:
            st.subheader("Optional safety check")
            st.caption("Dry-run does not resolve the platform token or call an external API.")
            if st.button(
                "Run publishing dry-run",
                type="secondary",
                width="stretch",
                key="publish_dry_run",
            ):
                try:
                    with st.spinner("Validating destination and delivery guard…"):
                        receipt = PolicyPublisherRouter(
                            store,
                            mode="dry-run",
                            env=_runtime_env(),
                        ).publish(publish_run)
                    st.session_state["publish_result"] = receipt.model_dump(mode="json")
                    st.rerun()
                except (PublishError, ValueError, KeyError) as exc:
                    st.error(f"Dry-run failed: {exc}")
        with live_column:
            st.subheader("Publish live")
            st.caption("The approved post will be sent to the selected external account.")
            credential_ref = publish_policy.publishing.credential_ref
            session_token = ""
            if credential_ref:
                token_configured = bool(_configured_secret(credential_ref))
                with st.expander(f"🔑 {credential_ref} session override", expanded=not token_configured):
                    session_token = st.text_input(
                        f"Optional {credential_ref} override",
                        type="password",
                        key=f"publish_token_{publish_run}",
                        placeholder=(
                            "Using secure configuration"
                            if token_configured
                            else "Paste current platform token"
                        ),
                        help=(
                            "Leave blank to use the secure token from .env. A pasted token replaces it "
                            "only for this browser session and is not saved to .env, Markdown, or SQLite. "
                            "Facebook requires a Page Access Token, not a User Access Token."
                        ),
                    )
            raw_target = str(publish_policy.publishing.target_id or "")
            placeholder_target = raw_target.startswith("000") or "REPLACE_WITH" in raw_target
            if placeholder_target:
                st.warning("Live publishing is locked because this policy still has a placeholder target ID.")
            live_confirmed = st.checkbox(
                "I confirm the account, content, and destination are correct.",
                value=False,
                key=f"publish_confirmation_{publish_run}",
            )
            if st.button(
                "Publish now",
                type="primary",
                width="stretch",
                disabled=placeholder_target or not live_confirmed,
                key="publish_live",
            ):
                try:
                    configured_token = (
                        session_token or _configured_secret(credential_ref) if credential_ref else ""
                    )
                    extra = {credential_ref: configured_token} if credential_ref and configured_token else {}
                    with st.spinner("Sending the approved post through the guarded publisher…"):
                        receipt = PolicyPublisherRouter(
                            store,
                            mode="live",
                            credential_resolver=(
                                EnvironmentCredentialResolver(extra)
                                if session_token and credential_ref
                                else None
                            ),
                            env=_runtime_env(extra),
                        ).publish(publish_run)
                    st.session_state["publish_result"] = receipt.model_dump(mode="json")
                    st.rerun()
                except (PublishError, ValueError, KeyError) as exc:
                    st.error(f"Live publishing failed: {exc}")
        with st.expander("Delivery receipts"):
            publish_attempts = store.get_publish_attempts(publish_run)
            if publish_attempts:
                attempts_df = pd.DataFrame(publish_attempts)
                if "created_at" in attempts_df.columns:
                    attempts_df["created_at"] = pd.to_datetime(attempts_df["created_at"], errors="coerce")
                st.dataframe(
                    attempts_df,
                    column_config={
                        "attempt_id": None,
                        "run_id": None,
                        "created_at": st.column_config.DatetimeColumn("Delivered At", format="YYYY-MM-DD HH:mm:ss"),
                        "mode": st.column_config.TextColumn("Mode"),
                        "adapter": st.column_config.TextColumn("Adapter"),
                        "success": st.column_config.CheckboxColumn("Success"),
                        "status_code": st.column_config.NumberColumn("Status"),
                        "remote_post_id": st.column_config.TextColumn("Remote Post ID"),
                        "error_message": st.column_config.TextColumn("Error"),
                    },
                    width="stretch",
                    hide_index=True,
                )
            else:
                st.caption("No delivery receipts recorded yet.")

with accounts_tab:
    chan_hdr_c1, chan_hdr_c2 = st.columns([3, 1])
    with chan_hdr_c1:
        st.header("Channels")
        st.caption("Manage publishing destinations and content rules.")
    with chan_hdr_c2:
        st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)
        if st.button("🌐 Channel Accounts", type="secondary", width="stretch", key="btn_accounts_tab_modal", help="Open credentials & OAuth modal"):
            _show_channel_accounts_dialog(catalog)
    if policy_errors:
        for error in policy_errors:
            st.error(error)
    existing_tab, builder_tab, upload_tab = st.tabs(
        ["Current channels", "Add channel", "Advanced Markdown"], key="channel_tabs"
    )
    with existing_tab:
        with st.expander("Account setup and removal guide", expanded=False):
            st.markdown(
                """
                **Add an account:** use **Add channel**, complete the publishing configuration,
                generate the policy, then save it. Store tokens only in local secure configuration
                or the session-only connection fields—never in the policy file.

                **Replace an account:** save a policy with the same account slug and enable
                **Replace an existing channel with the same slug**. Update the local credential
                matching its `credential_ref` before testing live publishing.

                **Pause an account:** change `active: true` to `active: false` in the policy,
                then upload and replace it from **Advanced Markdown**. It will no longer be
                selected by future runs, while audit history remains available.

                **Remove an account permanently:** delete `accounts/<account-slug>.md` from the
                repository and commit that change. This removes it from future channel discovery;
                historical SQLite records are intentionally retained.

                See `docs/channel_setup_guide_vi.md` in the repository for the complete
                Vietnamese hand-off guide and platform-specific test steps.
                """
            )
        if catalog:
            channel_items = list(catalog.items())
            for offset in range(0, len(channel_items), 3):
                channel_columns = st.columns(3)
                for column, (account_id, (_, policy)) in zip(
                    channel_columns, channel_items[offset : offset + 3]
                ):
                    color, mark = _platform_theme(policy.platform)
                    state = "Active" if policy.active else "Paused"
                    column.markdown(
                        f"""
                        <div class="channel-card" style="--platform:{color}">
                          <div class="platform-title"><span class="platform-mark">{mark}</span>
                            <span>{html_lib.escape(account_id)}</span></div>
                          <div class="card-kicker">{html_lib.escape(policy.platform)} · {state}</div>
                          <p class="card-copy">{html_lib.escape(policy.tone)}</p>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            inspect_account = st.selectbox(
                "Select channel",
                options=list(catalog),
                format_func=lambda account_id: _platform_label(
                    catalog[account_id][1].platform, account_id
                ),
                key="inspect_policy",
            )
            inspect_path, inspect_policy = catalog[inspect_account]
            st.markdown(
                f"""
                <div class="channel-detail-panel">
                  <div style="font-weight:750; color:#0f172a; font-size:1.02rem; margin-bottom:0.6rem; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:0.5rem;">
                    <div style="display:flex; align-items:center; gap:0.45rem;">
                      <span>📋 Strategy & Editorial Identity</span>
                      <span class="status-chip">{html_lib.escape(inspect_policy.platform)} · {'Active' if inspect_policy.active else 'Paused'}</span>
                    </div>
                    <span style="font-size:0.75rem; color:#64748b; font-family:'JetBrains Mono',monospace;">{html_lib.escape(inspect_path.name)}</span>
                  </div>
                  <div class="channel-detail-grid">
                    <div class="channel-detail-item">
                      <div class="channel-detail-label">🎯 Target Audience</div>
                      <div class="channel-detail-val">{html_lib.escape(inspect_policy.audience or 'General social audience')}</div>
                    </div>
                    <div class="channel-detail-item">
                      <div class="channel-detail-label">🎭 Tone & Voice</div>
                      <div class="channel-detail-val">{html_lib.escape(inspect_policy.tone or 'Practical, engaging')}</div>
                    </div>
                    <div class="channel-detail-item" style="grid-column: 1 / -1;">
                      <div class="channel-detail-label">⛳ Primary Objective / Goal</div>
                      <div class="channel-detail-val">{html_lib.escape(inspect_policy.goal or 'Build trust and deliver actionable ideas')}</div>
                    </div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            with st.expander("View policy Markdown"):
                st.code(inspect_path.read_text(encoding="utf-8"), language="markdown")
                st.download_button(
                    "Download policy",
                    data=inspect_path.read_bytes(),
                    file_name=inspect_path.name,
                    mime="text/markdown",
                )
            with st.expander("Channel inventory"):
                st.dataframe(
                    [
                        {
                            "account_id": account_id,
                            "platform": policy.platform,
                            "active": policy.active,
                            "publisher": policy.publishing.adapter,
                            "approval_required": policy.publishing.approval_required,
                            "file": path.name,
                        }
                        for account_id, (path, policy) in catalog.items()
                    ],
                    column_config={
                        "account_id": st.column_config.TextColumn("Channel ID"),
                        "platform": st.column_config.TextColumn("Platform"),
                        "active": st.column_config.CheckboxColumn("Active"),
                        "publisher": st.column_config.TextColumn("Adapter"),
                        "approval_required": st.column_config.CheckboxColumn("Approval Req."),
                        "file": st.column_config.TextColumn("Policy File"),
                    },
                    width="stretch",
                    hide_index=True,
                )
        else:
            st.info("No valid policies found.")
    with builder_tab:
        st.info(
            "Complete the form to generate and validate a channel policy."
        )
        with st.form("policy_builder_form"):
            identity_left, identity_right = st.columns(2)
            with identity_left:
                display_name = st.text_input("Display name", value="My Social Account")
                account_id = st.text_input(
                    "Account slug",
                    value="my-social-account",
                    help="Lowercase letters, numbers, and hyphens only.",
                )
                platform = st.selectbox(
                    "Platform",
                    options=("Facebook", "Threads", "LinkedIn"),
                )
                language = st.text_input("Language", value="Vietnamese")
            with identity_right:
                audience = st.text_area(
                    "Audience",
                    value="Small business owners and social content teams.",
                    height=90,
                )
                tone = st.text_area(
                    "Tone of voice",
                    value="Practical, friendly, trustworthy, and concise.",
                    height=90,
                )
            goal = st.text_area(
                "Goal & objectives",
                value="Help the audience apply useful ideas and encourage qualified engagement.",
                height=90,
            )
            with st.expander("🛡️ Content Guardrails & Voice Rules", expanded=False):
                constraints_text = st.text_area(
                    "Hard constraints · one per line",
                    value=(
                        "Do not promise guaranteed results.\n"
                        "Use concrete and actionable language.\n"
                        "Keep a human accountable for final publication."
                    ),
                    height=120,
                )
                banned_text = st.text_area(
                    "Banned terms · one per line",
                    value="guaranteed\nrevolutionary",
                    height=90,
                )
                hashtags_text = st.text_area(
                    "Required hashtags · one per line",
                    value="#ResponsibleAI",
                    height=90,
                )
                examples_text = st.text_area(
                    "Voice examples · 2–3 posts, one per line",
                    value=(
                        "Start with one useful experiment, measure the outcome, and keep a human owner.\n"
                        "Treat every AI draft as a proposal that still needs evidence and review."
                    ),
                    height=120,
                )
            with st.expander("⚖️ Critic Threshold & Scoring Rubric", expanded=False):
                length_col, threshold_col = st.columns(2)
                with length_col:
                    max_length = st.number_input(
                        "Maximum post length",
                        min_value=1,
                        max_value=10_000,
                        value=500,
                    )
                with threshold_col:
                    threshold = st.slider("Critic pass threshold", 0, 100, 80)
                st.markdown("**Scoring rubric — must total 100**")
                rubric_columns = st.columns(4)
                compliance = rubric_columns[0].number_input(
                    "Policy",
                    min_value=0,
                    max_value=100,
                    value=40,
                )
                clarity = rubric_columns[1].number_input(
                    "Clarity",
                    min_value=0,
                    max_value=100,
                    value=25,
                )
                usefulness = rubric_columns[2].number_input(
                    "Usefulness",
                    min_value=0,
                    max_value=100,
                    value=25,
                )
                originality = rubric_columns[3].number_input(
                    "Originality",
                    min_value=0,
                    max_value=100,
                    value=10,
                )
            with st.expander("🚀 Publishing Destination & Credentials", expanded=False):
                adapter = {
                    "Facebook": "facebook_page",
                    "Threads": "threads",
                    "LinkedIn": "linkedin",
                }[platform]
                st.caption(f"{platform} publishing is configured automatically.")
                approval_required = st.checkbox(
                    "Require human approval before publishing",
                    value=True,
                )
                target_id = st.text_input(
                    {
                        "Facebook": "Facebook Page ID",
                        "Threads": "Threads User ID",
                        "LinkedIn": "LinkedIn Person URN",
                    }[platform],
                )
                credential_ref = st.text_input(
                    "Token environment variable · uppercase name only",
                    placeholder=f"{platform.upper()}_MY_ACCOUNT_TOKEN",
                )
                if platform == "Threads":
                    topic_tag = st.text_input("Fallback topic tag")
                    topic_candidates_text = st.text_area(
                        "Topic tag candidates · one per line, maximum five",
                        height=90,
                    )
                    trend_search = st.checkbox("Select the most active configured topic tag")
                else:
                    topic_tag = ""
                    topic_candidates_text = ""
                    trend_search = False
            build_policy = st.form_submit_button(
                "Generate channel configuration",
                type="primary",
                width="stretch",
            )
            if build_policy:
                try:
                    values = PolicyBuilderInput(
                        display_name=display_name,
                        account_id=account_id,
                        goal=goal,
                        audience=audience,
                        platform=platform,
                        tone=tone,
                        language=language,
                        constraints=split_lines(constraints_text),
                        banned_terms=split_lines(banned_text),
                        required_hashtags=split_lines(hashtags_text),
                        examples=split_lines(examples_text),
                        threshold=int(threshold),
                        max_length=int(max_length),
                        policy_compliance_weight=int(compliance),
                        clarity_weight=int(clarity),
                        usefulness_weight=int(usefulness),
                        originality_weight=int(originality),
                        adapter=adapter,
                        target_id=target_id,
                        credential_ref=credential_ref,
                        approval_required=approval_required,
                        topic_tag=topic_tag,
                        topic_tag_candidates=split_lines(topic_candidates_text),
                        trend_search=trend_search,
                    )
                    st.session_state["policy_editor"] = render_policy_markdown(values)
                    st.success("Channel configuration generated and validated.")
                except (PolicyParseError, ValueError) as exc:
                    st.error(f"Could not generate channel configuration: {exc}")

        if "policy_editor" in st.session_state:
            st.subheader("Review and save channel")
            st.caption(
                "Review the summary and save. Markdown editing is optional and intended for administrators."
            )
            with st.expander("Edit policy Markdown", expanded=False):
                policy_editor = st.text_area(
                    "Policy Markdown",
                    key="policy_editor",
                    height=600,
                    help="Advanced policy contract editing.",
                )
            try:
                preview_policy = parse_policy_text(policy_editor, source="<policy-studio>")
                st.success(
                    f"Valid channel: `{preview_policy.account_id}` · "
                    f"{preview_policy.platform} · {preview_policy.publishing.adapter}"
                )
                summary_columns = st.columns(3)
                summary_columns[0].metric("Platform", preview_policy.platform)
                summary_columns[1].metric("Critic threshold", preview_policy.threshold)
                summary_columns[2].metric(
                    "Approval",
                    "Required" if preview_policy.publishing.approval_required else "Not required",
                )
                overwrite = st.checkbox(
                    "Replace an existing channel with the same slug",
                    key="policy_overwrite",
                )
                save_col, download_col = st.columns(2)
                with save_col:
                    if st.button(
                        "Save channel",
                        type="primary",
                        width="stretch",
                    ):
                        try:
                            saved_path, saved_policy = save_policy_markdown(
                                policy_editor,
                                ROOT / "accounts",
                                overwrite=overwrite,
                            )
                            _set_notice(
                                "success",
                                f"Saved {saved_path.name}. Channel `{saved_policy.account_id}` is ready.",
                            )
                            st.rerun()
                        except (OSError, ValueError, FileExistsError) as exc:
                            st.error(str(exc))
                with download_col:
                    st.download_button(
                        "Download configuration",
                        data=policy_editor,
                        file_name=f"{preview_policy.account_id}.md",
                        mime="text/markdown",
                        width="stretch",
                    )
            except PolicyParseError as exc:
                st.error(f"Markdown validation failed: {exc}")
    with upload_tab:
        st.markdown(
            "Administrator area: import an existing account policy `.md` file."
        )
        policy_upload = st.file_uploader(
            "Upload account policy Markdown",
            type=("md", "markdown"),
            key="policy_upload",
        )
        if policy_upload is not None:
            try:
                uploaded_markdown = policy_upload.getvalue().decode("utf-8")
                uploaded_policy = parse_policy_text(
                    uploaded_markdown,
                    source=policy_upload.name,
                )
                st.success(f"Valid policy `{uploaded_policy.account_id}` for {uploaded_policy.platform}.")
                st.code(uploaded_markdown, language="markdown")
                overwrite_upload = st.checkbox(
                    "Replace existing policy with the same slug",
                    key="upload_policy_overwrite",
                )
                if st.button(
                    "Save uploaded policy",
                    type="primary",
                    key="save_uploaded_policy",
                ):
                    save_policy_markdown(
                        uploaded_markdown,
                        ROOT / "accounts",
                        overwrite=overwrite_upload,
                    )
                    _set_notice(
                        "success",
                        f"Imported `{uploaded_policy.account_id}` into accounts/.",
                    )
                    st.rerun()
            except (UnicodeDecodeError, PolicyParseError, OSError, ValueError) as exc:
                st.error(f"Policy upload failed: {exc}")

with analytics_tab:
    st.header("Analytics")
    st.caption("Monitor workflow activity and channel readiness at a glance.")
    platform_activity: dict[str, dict[str, int]] = {}
    for account_id, (_, policy) in catalog.items():
        summary = platform_activity.setdefault(policy.platform, {"channels": 0, "runs": 0})
        summary["channels"] += 1
        summary["runs"] += sum(1 for run in runs if run.get("account_id") == account_id)
    if platform_activity:
        activity_columns = st.columns(min(4, len(platform_activity)))
        for column, (platform, summary) in zip(
            activity_columns, sorted(platform_activity.items())
        ):
            color, mark = _platform_theme(platform)
            column.markdown(
                f"""
                <div class="analytics-channel" style="--platform:{color}">
                  <div class="platform-title"><span class="platform-mark">{mark}</span>
                    <span>{html_lib.escape(platform)}</span></div>
                  <div class="card-value">{summary['runs']} runs</div>
                  <p class="card-copy">{summary['channels']} configured channel(s)</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
    analytics_metrics = st.columns(4)
    analytics_metrics[0].metric("Runs", len(runs))
    analytics_metrics[1].metric("In review", len(queue))
    analytics_metrics[2].metric("Ready", sum(1 for run in runs if run.get("workflow_state") in {"approved", "dry_run"}))
    analytics_metrics[3].metric("Published", sum(1 for run in runs if run.get("workflow_state") == "published"))
    run_tab, score_tab, usage_tab, data_tab = st.tabs(
        ["Run history", "Score history", "Tokens & quota", "Data transfer"],
        key="analytics_tabs",
    )
    with run_tab:
        if not runs:
            st.info("No runs yet. Generate content in **1 · Create content**.")
        else:
            runs_df = pd.DataFrame(runs)
            if not runs_df.empty:
                if "created_at" in runs_df.columns:
                    runs_df["created_at"] = pd.to_datetime(runs_df["created_at"], errors="coerce")
                if "score" in runs_df.columns:
                    runs_df["score"] = pd.to_numeric(runs_df["score"], errors="coerce").fillna(0).clip(0, 100)
            
            run_column_config = {
                "run_id": None,
                "current_draft_id": None,
                "created_at": st.column_config.DatetimeColumn("Created", format="YYYY-MM-DD HH:mm"),
                "account_id": st.column_config.TextColumn("Channel", width="small"),
                "topic": st.column_config.TextColumn("Topic", width="medium"),
                "workflow_state": st.column_config.TextColumn("Status", width="small"),
                "score": st.column_config.ProgressColumn("Critic Score", min_value=0, max_value=100, format="%d"),
                "rewrite_count": st.column_config.NumberColumn("Rewrites", format="%d", width="small"),
                "task": st.column_config.TextColumn("Task", width="small"),
                "pipeline": st.column_config.TextColumn("Pipeline", width="small"),
                "source_type": None,
                "state": None,
            }
            st.dataframe(runs_df, column_config=run_column_config, width="stretch", hide_index=True)
            history_run = st.selectbox(
                "Inspect run",
                options=[run["run_id"] for run in runs],
                format_func=lambda run_id: next(
                    f"{run['account_id']} · {run['topic'][:60]} · "
                    f"{run.get('workflow_state') or run['state']} · {run_id[:8]}"
                    for run in runs
                    if run["run_id"] == run_id
                ),
                key="history_run",
            )
            history_request = store.get_content_request(history_run)
            st.caption(
                f"Task `{history_request.task.value}` · source "
                f"`{history_request.source_type.value}` · request `{history_request.request_id}`"
            )
            with st.expander("Original topic, brief, and source content"):
                st.write(f"**Topic:** {history_request.topic}")
                st.write(f"**Writing brief:** {history_request.instructions or 'None'}")
                if history_request.source_content:
                    st.text_area(
                        "Stored source content",
                        value=history_request.source_content,
                        height=150,
                        disabled=True,
                        key=f"history_source_{history_run}",
                    )
                else:
                    st.write("No source content was supplied.")
            try:
                history_draft = store.get_current_draft(history_run)
            except KeyError:
                history_draft = None
            if history_draft is None:
                st.warning(
                    "This run failed before a valid draft was created. Inspect Events "
                    "for the safe error code and retry guidance."
                )
            else:
                st.text_area(
                    "Persisted post",
                    value=render_post(history_draft),
                    height=180,
                    disabled=True,
                )
            detail_tabs = st.tabs(
                ["Events", "Revisions", "Critics", "Reviews", "Publishing", "Artifacts"],
                key="analytics_detail_tabs",
            )
            hist_events = store.get_events(history_run)
            if hist_events:
                hist_events_df = pd.DataFrame(hist_events)
                if "created_at" in hist_events_df.columns:
                    hist_events_df["created_at"] = pd.to_datetime(hist_events_df["created_at"], errors="coerce")
                detail_tabs[0].dataframe(
                    hist_events_df,
                    column_config={
                        "event_id": None,
                        "run_id": None,
                        "created_at": st.column_config.DatetimeColumn("Event Time", format="YYYY-MM-DD HH:mm:ss"),
                        "kind": st.column_config.TextColumn("Kind"),
                        "message": st.column_config.TextColumn("Message"),
                        "entity_id": None,
                    },
                    width="stretch",
                    hide_index=True,
                )
            else:
                detail_tabs[0].caption("No events recorded.")
            detail_tabs[1].json(store.get_draft_revisions(history_run))
            detail_tabs[2].json(store.get_critic_results(history_run))
            hist_actions = store.get_review_actions(history_run)
            if hist_actions:
                hist_actions_df = pd.DataFrame(hist_actions)
                if "created_at" in hist_actions_df.columns:
                    hist_actions_df["created_at"] = pd.to_datetime(hist_actions_df["created_at"], errors="coerce")
                detail_tabs[3].dataframe(
                    hist_actions_df,
                    column_config={
                        "action_id": None,
                        "run_id": None,
                        "created_at": st.column_config.DatetimeColumn("Action Time", format="YYYY-MM-DD HH:mm:ss"),
                        "action": st.column_config.TextColumn("Action"),
                        "actor": st.column_config.TextColumn("Actor"),
                        "note": st.column_config.TextColumn("Audit Note"),
                        "draft_id": None,
                        "expected_version": None,
                    },
                    width="stretch",
                    hide_index=True,
                )
            else:
                detail_tabs[3].caption("No review actions recorded.")
            hist_attempts = store.get_publish_attempts(history_run)
            if hist_attempts:
                hist_attempts_df = pd.DataFrame(hist_attempts)
                if "created_at" in hist_attempts_df.columns:
                    hist_attempts_df["created_at"] = pd.to_datetime(hist_attempts_df["created_at"], errors="coerce")
                detail_tabs[4].dataframe(
                    hist_attempts_df,
                    column_config={
                        "attempt_id": None,
                        "run_id": None,
                        "created_at": st.column_config.DatetimeColumn("Timestamp", format="YYYY-MM-DD HH:mm:ss"),
                        "mode": st.column_config.TextColumn("Mode"),
                        "adapter": st.column_config.TextColumn("Adapter"),
                        "success": st.column_config.CheckboxColumn("Success"),
                        "status_code": st.column_config.NumberColumn("Status"),
                        "remote_post_id": st.column_config.TextColumn("Remote Post ID"),
                        "error_message": st.column_config.TextColumn("Error"),
                    },
                    width="stretch",
                    hide_index=True,
                )
            else:
                detail_tabs[4].caption("No publish attempts recorded.")
            detail_tabs[5].json(store.get_artifacts(history_run))
    with score_tab:
        score_rows = store.score_history()
        if score_rows:
            score_frame = pd.DataFrame(score_rows)
            score_frame["created_at"] = pd.to_datetime(score_frame["created_at"], errors="coerce")
            if "score" in score_frame.columns:
                score_frame["score"] = pd.to_numeric(score_frame["score"], errors="coerce").fillna(0).clip(0, 100)
            st.line_chart(score_frame, x="created_at", y="score", color="account_id")
            st.dataframe(
                score_frame,
                column_config={
                    "run_id": None,
                    "created_at": st.column_config.DatetimeColumn("Evaluated At", format="YYYY-MM-DD HH:mm"),
                    "score": st.column_config.ProgressColumn("Critic Score", min_value=0, max_value=100, format="%d"),
                    "account_id": st.column_config.TextColumn("Channel"),
                    "decision": st.column_config.TextColumn("Decision"),
                    "rule_passed": st.column_config.CheckboxColumn("Rule Passed"),
                },
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("No Critic scores yet.")
    with usage_tab:
        st.subheader("Tokens & Quota Consumption")
        st.caption("Track tokens, retries, and API provider consumption across content runs.")

        tot = usage.get("total", {})
        total_tokens = tot.get("total_tokens", 0) or 0
        input_tokens = tot.get("input_tokens", 0) or 0
        output_tokens = tot.get("output_tokens", 0) or 0
        retry_rate = tot.get("retry_rate", 0.0) or 0.0

        u_col1, u_col2, u_col3, u_col4 = st.columns(4)
        u_col1.metric("Total Tokens", f"{total_tokens:,}")
        u_col2.metric("Prompt Tokens", f"{input_tokens:,}")
        u_col3.metric("Completion Tokens", f"{output_tokens:,}")
        u_col4.metric("Retry Rate", f"{retry_rate * 100:.1f}%")

        if usage.get("by_run"):
            st.markdown("##### Token Breakdown per Post / Account")
            by_run_df = pd.DataFrame(usage["by_run"])
            st.dataframe(
                by_run_df,
                column_config={
                    "run_id": st.column_config.TextColumn("Run ID", width="small"),
                    "account_id": st.column_config.TextColumn("Channel", width="small"),
                    "total_tokens": st.column_config.NumberColumn("Total Tokens", format="%d"),
                    "input_tokens": st.column_config.NumberColumn("Input Tokens", format="%d"),
                    "output_tokens": st.column_config.NumberColumn("Output Tokens", format="%d"),
                    "estimated_cost_usd": st.column_config.NumberColumn("Cost (USD)", format="$%.4f"),
                },
                width="stretch",
                hide_index=True,
            )

        if usage.get("by_provider"):
            st.markdown("##### Provider & Model Breakdown")
            by_prov_df = pd.DataFrame(usage["by_provider"])
            st.dataframe(
                by_prov_df,
                column_config={
                    "provider": st.column_config.TextColumn("Provider"),
                    "model": st.column_config.TextColumn("Model"),
                    "total_tokens": st.column_config.NumberColumn("Total Tokens", format="%d"),
                    "input_tokens": st.column_config.NumberColumn("Input Tokens", format="%d"),
                    "output_tokens": st.column_config.NumberColumn("Output Tokens", format="%d"),
                },
                width="stretch",
                hide_index=True,
            )

        if not usage.get("by_run") and not usage.get("by_provider"):
            st.info("No detailed provider token telemetry recorded yet. Metrics will populate on your next generation run.")

    with data_tab:
        st.subheader("Collision-Safe SQLite Snapshots")
        st.caption(
            "The application operates on one canonical operational database to guarantee consistency. "
            "Downloads produce an immutable snapshot with a timestamp and unique suffix; local storage retains at most 20 snapshots."
        )
        snapshot_directory = database_path.parent / "snapshots"
        retained = (
            len(list(snapshot_directory.glob("content-agent-*.sqlite3")))
            if snapshot_directory.exists()
            else 0
        )
        data_col1, data_col2 = st.columns([1, 2])
        with data_col1:
            st.metric("Retained Snapshots", retained)
        with data_col2:
            st.markdown(
                f"""
                <div style="background:#ffffff; border:1px solid #e2e8f0; border-radius:12px; padding:0.85rem 1.1rem; margin-top:0.25rem;">
                  <div style="font-size:0.75rem; font-weight:700; color:#64748b; text-transform:uppercase; letter-spacing:0.05em; margin-bottom:0.25rem;">Prepared Snapshot Package</div>
                  <div style="font-family:'JetBrains Mono',monospace; font-size:0.85rem; color:#0f766e; font-weight:600;">{html_lib.escape(str(snapshot_bundle["name"]))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        st.download_button(
            "Download prepared unique snapshot",
            data=snapshot_bundle["data"],
            file_name=str(snapshot_bundle["name"]),
            mime="application/vnd.sqlite3",
            width="stretch",
            type="primary",
            on_click=_invalidate_snapshot_download,
            key="analytics_snapshot_download",
        )
        st.divider()
        st.subheader("Import a run snapshot")
        _render_snapshot_import(database_path)

with help_tab:
    st.header("Help center")
    st.caption("A concise, step-by-step operating guide for creating, reviewing, and safely publishing content.")
    help_columns = st.columns(3)
    step_themes = [
        ("#0f766e", "01", "Create", "Select destination channel, choose template, and import Markdown draft."),
        ("#4f46e5", "02", "Review", "Inspect generated copy, evaluate Critic scores, and record human approval."),
        ("#2563eb", "03", "Publish", "Perform dry-run verification first, then execute safe live delivery."),
    ]
    for column, (accent, number, title, copy) in zip(help_columns, step_themes):
        column.markdown(
            f"""
            <div class="help-card" style="--platform:{accent}">
              <div class="card-kicker">Step {number}</div>
              <div class="card-value">{title}</div>
              <p class="card-copy">{copy}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    quick_tab, connection_tab, safety_tab, admin_tab = st.tabs(
        ["Quick start", "Connections", "Safe publishing", "Admin tools"], key="help_tabs"
    )
    with quick_tab:
        for num, title, text in (
            (
                "1",
                "Select Channel & Prepare Markdown",
                "In <strong>Create content</strong>, pick your destination account. Download a starter template (<code>content-generate.md</code> for AI multi-agent creation, or <code>content-publish.md</code> for manual copy import).",
            ),
            (
                "2",
                "Multi-Agent AI Pipeline",
                "During generation, Research, Copywriter, and Critic agents execute sequentially to ensure tone, formatting constraints, and policy compliance.",
            ),
            (
                "3",
                "Human-in-the-Loop Review",
                "In <strong>Review</strong>, inspect the proposed post, view critique suggestions, and approve it. You can edit copy at any time (creating an immutable revision).",
            ),
            (
                "4",
                "Dry-run Verification & Live Delivery",
                "In <strong>Publish</strong>, always execute a dry-run first to simulate endpoint connectivity and payload validity before confirming live publishing.",
            ),
        ):
            st.markdown(
                f"""
                <div class="help-guide-card">
                  <div style="display:flex; align-items:flex-start; gap:0.75rem;">
                    <span class="help-flow-num">{num}</span>
                    <div>
                      <div style="font-weight:750; color:#0f172a; font-size:0.95rem;">{title}</div>
                      <div style="color:#64748b; font-size:0.85rem; margin-top:0.25rem; line-height:1.45;">{text}</div>
                    </div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        st.info("💡 Approved posts are read directly from SQLite — no secondary upload is needed.")

    with connection_tab:
        st.markdown(
            """
            <div class="channel-detail-panel">
              <div style="font-weight:750; color:#0f172a; font-size:1rem; margin-bottom:0.75rem;">🔑 API Keys & Social Authentication</div>
              <div class="channel-detail-grid">
                <div class="channel-detail-item">
                  <div class="channel-detail-label">🤖 AI Provider Engines</div>
                  <div class="channel-detail-val">Configure keys in the sidebar (OpenAI, Anthropic, Gemini, Groq, Mistral). Unfilled keys default securely to system environment variables.</div>
                </div>
                <div class="channel-detail-item">
                  <div class="channel-detail-label">🌐 Social Channel OAuth</div>
                  <div class="channel-detail-val">Open <strong>Channel Accounts</strong> in the sidebar to view status, paste session tokens, or complete LinkedIn OAuth 2.0 authorization.</div>
                </div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with safety_tab:
        st.markdown(
            """
            <div class="channel-detail-panel">
              <div style="font-weight:750; color:#0f172a; font-size:1rem; margin-bottom:0.75rem;">🛡️ Publishing Safety & Operational Guardrails</div>
              <div style="display:flex; flex-direction:column; gap:0.65rem;">
                <div class="channel-detail-item">
                  <div class="channel-detail-label">🔒 Zero Secret Leakage</div>
                  <div class="channel-detail-val">Never put credentials, tokens, or passwords inside Markdown files. All secrets are AES-encrypted on disk or injected via environment variables.</div>
                </div>
                <div class="channel-detail-item">
                  <div class="channel-detail-label">🧪 Mandatory Dry-Run Verification</div>
                  <div class="channel-detail-val">Perform a dry-run simulation before every new destination delivery to verify channel targets, account permissions, and formatting.</div>
                </div>
                <div class="channel-detail-item">
                  <div class="channel-detail-label">📜 Immutable Audit Trail</div>
                  <div class="channel-detail-val">Every human review decision, edit, critique result, and publish attempt is permanently recorded in SQLite.</div>
                </div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with admin_tab:
        with st.expander("💻 Useful CLI Commands", expanded=False):
            st.code(
                """# List all configured channels
python run.py --list-accounts

# Generate content via terminal
python run.py --account responsible-ai-lab --topic "AI Ethics Campaign"

# Dry-run publish an approved run
python run.py --publish-approved RUN_ID --publish-mode dry-run

# Run full test suite
python -m pytest -q""",
                language="powershell",
            )
        with st.expander("📄 Channel Policy Reference & Blank Template", expanded=False):
            st.write(
                "A channel policy defines the audience, tone, hard constraints, quality threshold, "
                "AI model routing, and publishing destination adapter."
            )
            st.download_button(
                "Download blank policy template",
                data=(ROOT / "accounts" / "template.md").read_bytes(),
                file_name="account-policy-template.md",
                mime="text/markdown",
                type="secondary",
            )
