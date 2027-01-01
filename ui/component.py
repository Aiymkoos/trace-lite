"""Streamlit v1. В каталоге компонента нет выписок, ответов и заметок."""
import atexit
from pathlib import Path
from tempfile import TemporaryDirectory

import streamlit as st
from streamlit.components.v1 import declare_component

from ui import backend, render


@st.cache_resource
def workspace():
    temp = TemporaryDirectory(prefix="trace-view-")
    atexit.register(temp.cleanup)
    (Path(temp.name) / "index.html").write_text(render.bundle(), encoding="utf-8")
    return declare_component("trace_workspace", path=temp.name)


@st.cache_resource
def network():
    """Живая сеть первого экрана. Шрифты берёт там же, где и остальной сайт."""
    temp = TemporaryDirectory(prefix="trace-field-")
    atexit.register(temp.cleanup)
    page = render.asset("field.html").replace(
        "/* __FONTS__ */", render.fonts(inline=False).replace("url(app/static/", "url(../../app/static/"))
    (Path(temp.name) / "index.html").write_text(page, encoding="utf-8")
    return declare_component("trace_field", path=temp.name)


def open_from_network():
    event, state = st.session_state.get("field"), st.session_state
    if isinstance(event, dict) and state.dataset.result.case(event.get("caseId")):
        state.update(selected=event["caseId"], selected_tx=None, wallet_mode=False, focus_account=None, pending="case",
                     jump=dict(caseId=event["caseId"], click=event.get("click")))


def show_network():
    """Ключ постоянный: точки не пересоздаются, а перелетают из сети в дела."""
    state = st.session_state
    loaded = "dataset" in state
    if loaded and state.get("field_key") != state.revision:
        state.field_payload, state.field_key = backend.field(state.dataset.snapshot()), state.revision
    # ready: сюда вернулись из другого раздела, собирать точки заново не нужно.
    ready = loaded and state.get("field_seen") == state.revision
    network()(payload=state.field_payload if loaded else None, ready=ready, key="field", default=None,
              on_change=open_from_network if loaded else None, height=400)
    if loaded:
        state.field_seen = state.revision


def receive(key):
    state = st.session_state
    event = state.get(key)
    if not isinstance(event, dict):
        return
    if event.get("view") in ("data", "risks", "case", "quality"):
        state.pending = event["view"]
    selected = state.dataset.result.case(event.get("caseId"))
    if selected and selected["id"] != getattr(state, "selected", None):
        state.focus_account = None
    if selected:
        state.selected = selected["id"]
        # Передаём идентификатор, поскольку добавление кошельков меняет номера шагов.
        tx_id = event.get("txId")
        linked_ids = {item["crypto_tx_id"] for item in state.links if item["case_id"] == state.selected}
        state.selected_tx = (tx_id if isinstance(tx_id, str) and
                             (tx_id in selected["tx_ids"] or tx_id in linked_ids) else None)
        state.wallet_mode = bool(event.get("walletMode") and linked_ids)
    target = event.get("inspectAccount")
    if isinstance(target, str) and target in state.dataset.result.accounts.account.values:
        # Счёт стал центром графа «Связи счёта». Под делом открываем разбор этого же счёта.
        state.focus_account, state.focus_new = target, True
    tried = event.get("tryTx")
    if selected and tried in selected["tx_ids"]:
        state.try_tx, state.try_case = tried, (state.revision, selected["id"])
    if isinstance(event.get("annotations"), dict):
        state.annotations = event["annotations"]


def show(view):
    state = st.session_state
    key = f"desk_{state.revision}_{state.enriched}"
    if state.get("payload_key") != key:
        state.payload = backend.safe_json(state.dataset.snapshot(state.links, state.get("quality")))
        state.payload_key = key
    workspace()(payload=state.payload, view=view, caseId=state.selected,
                txId=state.selected_tx, walletMode=state.wallet_mode,
                annotations=state.annotations, jump=state.get("jump"), key=key, on_change=lambda: receive(key),
                default=None, height=730)
