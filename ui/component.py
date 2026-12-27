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


def receive(key):
    state = st.session_state
    event = state.get(key)
    if not isinstance(event, dict):
        return
    if event.get("view") in ("data", "risks", "case", "quality"):
        state.pending = event["view"]
    if state.dataset.result.case(event.get("caseId")):
        state.selected = event["caseId"]
    target = event.get("inspectAccount")
    if isinstance(target, str) and target in state.dataset.result.accounts.account.values:
        state.neighbour_target = target
    else:
        state.neighbour_target = None
    if isinstance(event.get("annotations"), dict):
        state.annotations = event["annotations"]


def show(view):
    state = st.session_state
    key = f"desk_{state.revision}_{state.enriched}"
    if state.get("payload_key") != key:
        state.payload = backend.safe_json(state.dataset.snapshot(state.links, state.get("quality")))
        state.payload_key = key
    workspace()(payload=state.payload, view=view, caseId=state.selected,
                annotations=state.annotations, key=key, on_change=lambda: receive(key),
                default=None, height=730)
