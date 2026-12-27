"""TRACE Lite · основное окно и навигация."""
import streamlit as st

from ui import backend, config, component, panels

VIEWS = {"data": "Данные", "risks": "Риски", "case": "Дело", "quality": "Качество"}


def open_file(source, name="transactions.csv"):
    state = st.session_state
    try:
        dataset = backend.load(source, name)
        preview = dataset.snapshot()
        backend.safe_json(preview)
    except (ValueError, OSError) as error:
        st.error(str(error))
        return
    except Exception:
        st.error("Не удалось обработать выписку. Проверьте формат дат, сумм и идентификаторов.")
        return
    first = next((t["cases"][0] for t in preview["operations"]
                  if t["id"] == "T000743" and t["cases"]), None)
    if not first and dataset.result.cases:
        first = dataset.result.cases[0]["id"]
    state.update(dataset=dataset, revision=state.get("revision", 0)+1, selected=first, wallet_checked=False,
                 neighbour_target=None,
                 links=[], annotations={}, answer=None, pdf=None, enriched=0)
    st.success("Выписка загружена. Выберите раздел «Риски».")


def upload():
    col, extra = st.columns([4, 1])
    with col:
        source = st.file_uploader("Выписка с переводами · CSV", type="csv", key="upload")
    with extra:
        if st.button("Демо-данные", width="stretch", type="primary"):
            open_file(backend.DEMO)
        if st.button("Открыть CSV", width="stretch", disabled=source is None):
            open_file(source.getvalue(), source.name)


def run():
    st.set_page_config("TRACE Lite · " + config.TEAM, page_icon="↗", layout="wide")
    state = st.session_state
    st.html("""<style>
        .block-container{padding-top:2rem;padding-bottom:2rem;max-width:1920px}
        header[data-testid=stHeader]{height:1.75rem;background:transparent}
        [data-testid=stRadio] label p{font-size:1.08rem;font-weight:600}
        [data-testid=stRadio] [role=radiogroup]{gap:1.7rem}
        .mast{display:flex;align-items:baseline;flex-wrap:wrap;gap:10px 22px}
        .mast b{color:#ffbf77;font-size:1.5rem}.mast small{color:#98ded3;font:1rem monospace}
        .mast span{margin-left:auto;color:#c4d7d2}
        </style><div class="mast"><b>TRACE Lite</b><small>404 syndicate</small>
        <span>Оценка — подсказка. Решение принимает человек.</span></div>""")
    if "pending" in state:
        state.view = state.pop("pending")
    views = [v for v in VIEWS if config.QUALITY or v != "quality"]
    view = st.radio("Раздел", views, format_func=VIEWS.get, horizontal=True,
                    key="view", label_visibility="collapsed")
    if view == "data":
        upload()
    if "dataset" not in state:
        st.info("Откройте раздел «Данные» и загрузите выписку или выберите «Демо-данные».")
        return
    if config.QUALITY and "quality" not in state:
        state.quality = backend.quality(backend.QUALITY)
    if view == "quality":
        panels.quality_source()
    if view != "case":
        state.neighbour_target = None
    if state.neighbour_target:
        panels.account_graph(state.dataset.result, state.neighbour_target)
        return
    component.show(view)
    if view == "case":
        panels.case_tools()
