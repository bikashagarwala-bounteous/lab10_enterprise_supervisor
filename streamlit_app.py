import os
import time
import uuid

import requests
import streamlit as st

API_BASE = os.environ.get("API_BASE_URL", "http://localhost:8000")

st.set_page_config(
    page_title="Enterprise Supervisor",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Styles ────────────────────────────────────────────────────────
st.markdown("""
<style>
    .agent-badge {
        display: inline-block;
        padding: 3px 10px;
        border-radius: 12px;
        font-size: 13px;
        font-weight: 600;
        margin: 2px;
    }
    .badge-analyst   { background: #1e3a5f; color: #60a5fa; }
    .badge-writer    { background: #1e3d2f; color: #4ade80; }
    .badge-reviewer  { background: #3d2a1e; color: #fb923c; }
    .badge-cached    { background: #2d1f3d; color: #c084fc; }
    .badge-fallback  { background: #3d1f1f; color: #f87171; }
    .score-high { color: #4ade80; font-weight: 700; font-size: 20px; }
    .score-mid  { color: #fb923c; font-weight: 700; font-size: 20px; }
    .score-low  { color: #f87171; font-weight: 700; font-size: 20px; }
    .metric-card {
        background: #1e1e2e;
        border: 1px solid #2e2e3e;
        border-radius: 8px;
        padding: 12px 16px;
        margin: 4px 0;
    }
    .stAlert { border-radius: 8px; }
</style>
""", unsafe_allow_html=True)


# ── Helpers ───────────────────────────────────────────────────────
def api_get(path: str, timeout: int = 5) -> dict | list | None:
    try:
        r = requests.get(f"{API_BASE}{path}", timeout=timeout)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        return None


def api_post(path: str, payload: dict, timeout: int = 180) -> dict | None:
    try:
        r = requests.post(f"{API_BASE}{path}", json=payload, timeout=timeout)
        r.raise_for_status()
        return r.json()
    except requests.exceptions.Timeout:
        st.error("Request timed out. The report is still generating — check history by session ID.")
        return None
    except Exception as e:
        st.error(f"API error: {e}")
        return None


def agent_badge(name: str) -> str:
    label = name.replace("_", " ").replace("(", " (")
    if "analyst" in name:
        cls = "badge-analyst"
    elif "writer" in name:
        cls = "badge-writer"
    elif "reviewer" in name:
        cls = "badge-reviewer"
    elif "cached" in name:
        cls = "badge-cached"
    else:
        cls = "badge-fallback"
    return f'<span class="agent-badge {cls}">{label}</span>'


def score_html(score: int) -> str:
    cls = "score-high" if score >= 8 else "score-mid" if score >= 5 else "score-low"
    return f'<span class="{cls}">{score}/10</span>'


def check_health() -> tuple[bool, dict]:
    data = api_get("/health")
    if data is None:
        return False, {}
    return data.get("status") == "ok", data


# ── Sidebar ───────────────────────────────────────────────────────
with st.sidebar:
    st.title("Enterprise Supervisor")
    st.caption("Multi-agent report pipeline")
    st.divider()

    healthy, health_data = check_health()

    if healthy:
        st.success("All services online")
    else:
        st.error("Some services unavailable")

    if health_data:
        checks = health_data.get("checks", {})
        for svc, status in checks.items():
            if svc == "cache_stats":
                continue
            icon = "🟢" if status == "ok" else "🔴"
            st.caption(f"{icon}  {svc}: {status}")

        cache_stats = checks.get("cache_stats", {})
        if cache_stats and "error" not in cache_stats:
            st.divider()
            st.caption("Cache Stats")
            col1, col2 = st.columns(2)
            col1.metric("Hits", cache_stats.get("hits", 0))
            col2.metric("Memory", cache_stats.get("used_memory_human", "—"))

    st.divider()
    if st.button("Refresh Status"):
        st.rerun()

    st.divider()
    st.caption("Powered by Gemini 2.5 Flash")


# ── Main tabs ─────────────────────────────────────────────────────
tab_generate, tab_history, tab_lookup = st.tabs(
    ["Generate Report", "Session History", "Lookup by Session"]
)


# ── TAB 1: Generate ───────────────────────────────────────────────
with tab_generate:
    st.header("Generate Report")

    with st.form("report_form"):
        query = st.text_area(
            "Query",
            placeholder="e.g. Analyze Q3 2024 performance: revenue grew 18% YoY, top product is SaaS licenses at 45%, churn rate 3.2%, NPS 68. Write an executive report.",
            height=120,
        )
        col1, col2, col3 = st.columns([2, 2, 1])
        user_id = col1.text_input("User ID", value="demo-user")
        session_id = col2.text_input(
            "Session ID (optional)",
            placeholder="Leave blank to auto-generate",
        )
        use_cache = col3.checkbox("Use cache", value=True)
        submitted = st.form_submit_button("Generate", width='stretch', type="primary")

    if submitted:
        if not query.strip():
            st.warning("Please enter a query.")
        elif not healthy:
            st.error("API is not reachable. Make sure docker compose is running.")
        else:
            sid = session_id.strip() or str(uuid.uuid4())
            st.info(f"Session ID: `{sid}`  — save this to look up the report later.")

            with st.status("Running pipeline...", expanded=True) as status_box:
                st.write("Sending request to supervisor...")
                t0 = time.time()
                result = api_post(
                    "/report",
                    {"query": query, "session_id": sid, "user_id": user_id, "use_cache": use_cache},
                )
                elapsed = round(time.time() - t0, 1)

                if result:
                    status_box.update(label=f"Done in {elapsed}s", state="complete")

            if result:
                # Agent path
                path = result.get("agent_path", [])
                if path:
                    st.markdown("**Agent path:**")
                    st.markdown(
                        " → ".join(agent_badge(a) for a in path),
                        unsafe_allow_html=True,
                    )
                elif result.get("cache_hit"):
                    st.markdown(
                        agent_badge("cached") + " Served from cache",
                        unsafe_allow_html=True,
                    )

                # Metrics row
                m1, m2, m3 = st.columns(3)
                m1.metric("Duration", f"{elapsed}s")
                m2.metric("Cache hit", "Yes" if result.get("cache_hit") else "No")
                score = result.get("reviewer_score", 0)
                m3.markdown(f"**Reviewer Score**")
                m3.markdown(score_html(score), unsafe_allow_html=True)

                # Errors
                errors = result.get("errors", [])
                if errors:
                    with st.expander("Warnings / partial errors"):
                        for e in errors:
                            st.caption(e)

                # Final report
                st.divider()
                final = result.get("final_report", "")
                if final:
                    st.subheader("Final Report")
                    st.markdown(final)
                else:
                    st.warning("No final report returned. Check errors above.")

                # Raw JSON toggle
                with st.expander("Raw JSON response"):
                    st.json(result)


# ── TAB 2: Session History ────────────────────────────────────────
with tab_history:
    st.header("Session History")
    st.caption("Enter a session ID to view the full message history from MongoDB.")

    h_session = st.text_input("Session ID", key="history_input")
    if st.button("Fetch History", key="fetch_history"):
        if not h_session.strip():
            st.warning("Enter a session ID.")
        else:
            history = api_get(f"/history/{h_session.strip()}")
            if history is None:
                st.error("Could not fetch history. Check the session ID or API status.")
            elif not history:
                st.info("No messages found for this session.")
            else:
                st.success(f"{len(history)} messages found.")
                for msg in history:
                    role = msg.get("role", "unknown")
                    ts = msg.get("timestamp", "")

                    if role == "supervisor":
                        with st.expander(f"Supervisor → {msg.get('next_agent', '?')}  |  iteration {msg.get('iteration', '?')}"):
                            st.caption(f"Reasoning: {msg.get('reasoning', '—')}")
                            st.caption(f"Timestamp: {ts}")

                    elif role == "data_analyst":
                        with st.expander("Data Analyst output"):
                            st.markdown(msg.get("content", ""))
                            st.caption(f"Timestamp: {ts}")

                    elif role == "writer":
                        with st.expander("Writer draft (preview)"):
                            st.markdown(msg.get("content", ""))
                            st.caption(f"Timestamp: {ts}")

                    elif role == "reviewer":
                        approved = msg.get("approved", False)
                        score = msg.get("score", 0)
                        icon = "Approved" if approved else "Needs revision"
                        with st.expander(f"Reviewer — score {score}/10 — {icon}"):
                            st.caption(f"Timestamp: {ts}")

                    else:
                        with st.expander(f"[{role}]"):
                            st.json(msg)


# ── TAB 3: Lookup Report ──────────────────────────────────────────
with tab_lookup:
    st.header("Lookup Saved Report")
    st.caption("Retrieve a previously generated and saved report by session ID.")

    r_session = st.text_input("Session ID", key="report_input")
    if st.button("Fetch Report", key="fetch_report"):
        if not r_session.strip():
            st.warning("Enter a session ID.")
        else:
            report_data = api_get(f"/report/{r_session.strip()}")
            if report_data is None:
                st.error("Report not found or API error.")
            else:
                score = report_data.get("score", 0)
                created = report_data.get("created_at", "")
                st.success(f"Report found — Score: {score}/10 — Created: {created}")
                st.divider()
                st.markdown(report_data.get("final_report", "No content."))
                with st.expander("Raw JSON"):
                    st.json(report_data)
