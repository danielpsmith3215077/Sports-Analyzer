"""
license_gate.py
Reusable Streamlit access gate for the main Sports Analyzer app. It validates a
license access token against the SaaS backend on EVERY rerun so that a paused
or revoked account loses access on its very next interaction.

Usage (put near the top of app.py, after st.set_page_config):
    from license_gate import enforce_license
    enforce_license()   # halts the app (st.stop) unless a valid token is present

Environment:
    SAAS_API_URL  backend base URL (default http://localhost:8000)
    APP_URL       this app's public URL (default http://localhost:8501)
    MARKETING_URL marketing site for enterprise invoice requests
                  (default https://sportsanalyzer-web.vercel.app)
"""

import os

import requests
import streamlit as st

API_URL = os.environ.get("SAAS_API_URL", "http://localhost:8000").rstrip("/")
APP_URL = os.environ.get("APP_URL", "http://localhost:8501").rstrip("/")
MARKETING_URL = os.environ.get(
    "MARKETING_URL", "https://sportsanalyzer-web.vercel.app"
).rstrip("/")
DEMO_ACCESS_TOKEN = os.environ.get("DEMO_ACCESS_TOKEN", "").strip()

_TOKEN_KEY = "access_token"


def _is_demo_token(token: str) -> bool:
    if not token:
        return False
    if DEMO_ACCESS_TOKEN and token == DEMO_ACCESS_TOKEN:
        return True
    return False


def _validate(token: str):
    """Returns the backend's /validate payload, or None if unreachable."""
    try:
        resp = requests.get(f"{API_URL}/validate/{token}", timeout=10)
        resp.raise_for_status()
        return resp.json()
    except Exception:  # noqa: BLE001
        return None


def _render_invoice_cta():
    st.subheader("Need access?")
    st.write(
        "Enterprise seats are provisioned by organization invoice. "
        "Request access on the marketing site — the owner will send an invoice "
        "and return your access token."
    )
    st.link_button(
        "Request enterprise access / Get an invoice",
        f"{MARKETING_URL}/#enterprise",
        use_container_width=True,
    )
    st.caption("Self-serve card checkout is retired.")


def _render_gate(error_message: str | None = None):
    st.title("🔒 Sports Analyzer — Access Required")
    if error_message:
        st.error(error_message)

    # Allow a token to arrive via ?token=... in the URL (e.g. from the access link).
    prefill = ""
    try:
        prefill = st.query_params.get("token", "") or ""
    except Exception:  # noqa: BLE001
        prefill = ""

    with st.form("license_form"):
        token = st.text_input(
            "Access token", value=prefill, type="password",
            placeholder="Paste your access token",
        )
        submitted = st.form_submit_button("Unlock", type="primary")
    if submitted and token.strip():
        st.session_state[_TOKEN_KEY] = token.strip()
        st.rerun()

    st.divider()
    _render_invoice_cta()
    st.stop()


def enforce_license():
    """Gate the app. Returns the validation payload if access is valid;
    otherwise renders the gate and halts execution via st.stop()."""
    # Adopt a token from the URL on first load if none is in session yet.
    if _TOKEN_KEY not in st.session_state:
        try:
            url_token = st.query_params.get("token", "")
        except Exception:  # noqa: BLE001
            url_token = ""
        if url_token:
            st.session_state[_TOKEN_KEY] = url_token

    token = st.session_state.get(_TOKEN_KEY)
    if not token:
        _render_gate()
        return None  # unreachable (st.stop) but keeps type-checkers happy

    # Re-validate on EVERY rerun so pause/revoke take effect immediately.
    result = _validate(token)
    if result is None:
        _render_gate(
            f"Could not reach the licensing server at {API_URL}. "
            "Please try again shortly."
        )
        return None

    if not result.get("valid"):
        status = result.get("status", "invalid")
        st.session_state.pop(_TOKEN_KEY, None)
        _render_gate(f"This access token is not valid (status: {status}).")
        return None

    # Valid — show a small expiry caption and a log-out control in the sidebar.
    days = result.get("days_remaining", 0)
    if _is_demo_token(token):
        st.info(
            "**DEMO MODE** — Investor preview. Request an enterprise invoice "
            "for full production access."
        )
    st.caption(f"✅ Access valid · plan: {result.get('plan_type', '?')} · expires in {days} days")
    with st.sidebar:
        st.markdown("### Account")
        st.write(f"Plan: `{result.get('plan_type', '?')}`")
        st.write(f"Expires in **{days}** days")
        if st.button("Log out"):
            st.session_state.pop(_TOKEN_KEY, None)
            st.rerun()
    return result
