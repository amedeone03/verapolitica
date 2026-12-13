"""Milestone 6: Ask VeraPolitica side panel smoke checks (static assets)."""

from __future__ import annotations

from tests.ui.test_public_ui import public_demo_client


def test_ask_panel_assets_are_linked_and_mounted(tmp_path):
    with public_demo_client(tmp_path) as client:
        page = client.get("/app/")
        styles = client.get("/app/ask-panel.css")
        script = client.get("/app/ask-panel.js")
        app = client.get("/app/app.js")

    assert page.status_code == 200
    assert 'href="./ask-panel.css"' in page.text
    assert styles.status_code == 200
    assert script.status_code == 200
    assert "ask-panel.css" in styles.headers.get("content-type", "") or styles.text

    assert "mountAskPanel" in app.text
    assert 'from "./ask-panel.js"' in app.text
    assert "mountAskPanel({ ask:" in app.text

    assert "role=\"dialog\"" in script.text or 'role="dialog"' in script.text
    assert "aria-modal" in script.text
    assert "Escape" in script.text
    assert "SESSION_KEY" in script.text or "verapolitica.ask.panel.thread" in script.text
    assert "POST /ask" in script.text or "ask(q" in script.text


def test_ask_panel_escapes_answers_and_guards_urls(tmp_path):
    with public_demo_client(tmp_path) as client:
        script = client.get("/app/ask-panel.js").text

    assert "escapeHtml" in script
    assert "safeExternalUrl" in script
    assert "safeInternalHref" in script
    assert "javascript:" in script  # blocked explicitly
    assert "payload.answer" in script
    assert "escapeHtml(payload.answer" in script
    assert "noopener noreferrer" in script
    # Conversation must not be posted as retrieval context.
    assert "factual" in script.casefold() or "non è una fonte" in script or "not a source" in script.casefold()
    assert "pledge_ids: pin" in script
    assert "sessionStorage" in script


def test_ask_panel_responsive_and_a11y_hooks(tmp_path):
    with public_demo_client(tmp_path) as client:
        css = client.get("/app/ask-panel.css").text
        script = client.get("/app/ask-panel.js").text

    assert "@media (max-width: 767px)" in css
    assert "@media (min-width: 768px)" in css
    assert "ask-panel-fab" in css
    assert "ask-panel-backdrop" in css
    assert "prefers-reduced-motion" in css
    assert "aria-labelledby" in script
    assert "data-ask-panel-open" in script
    assert "focus" in script
    assert "Tab" in script
    assert "Prove insufficienti" in script
