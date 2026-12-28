"""TRACE Lite · основное окно и навигация."""
import base64

import streamlit as st

from ui import backend, config, component, panels, render

VIEWS = {"data": "Данные", "risks": "Риски", "case": "Дело", "quality": "Качество"}


def open_file(source, name="transactions.csv"):
    state = st.session_state
    try:
        dataset = backend.load(source, name)
        preview = dataset.snapshot()
        backend.safe_json(preview)
    except (ValueError, OSError) as error:
        st.error("Выписку не удалось загрузить.")
        st.text(str(error))
        return
    except Exception:
        st.error("Не удалось обработать выписку. Проверьте формат дат, сумм и идентификаторов.")
        return
    first = next((t["cases"][0] for t in preview["operations"]
                  if t["id"] == "T000743" and t["cases"]), None)
    if not first and dataset.result.cases:
        first = dataset.result.cases[0]["id"]
    initial = "dataset" not in state
    state.update(dataset=dataset, revision=state.get("revision", 0)+1, selected=first, wallet_checked=False,
                 neighbour_target=None, selected_tx=None, wallet_mode=False,
                 links=[], annotations={}, answer=None, pdf=None, enriched=0)
    if initial:
        st.rerun()
    st.success("Выписка загружена. Выберите раздел «Риски».")


def start_screen():
    # Гравировка повторяет мотив печати в графе и не использует внешние ресурсы.
    # st.html вырезает теги svg, поэтому печать вставлена картинкой вместе со своей анимацией.
    loops = "".join(f'<ellipse rx="152" ry="105" transform="rotate({angle})"/>' for angle in range(0, 180, 5))
    seal = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="-200 -200 400 400" fill="none" stroke="#25f4c8">
          <style>.lace{{animation:turn 96s linear infinite}}.trackInk{{animation:ink 13s linear infinite}}
            @keyframes turn{{to{{transform:rotate(360deg)}}}}@keyframes ink{{to{{stroke-dashoffset:-400}}}}
            @media(prefers-reduced-motion:reduce){{*{{animation:none!important}}}}</style>
          <circle r="188" opacity=".32" stroke-width=".8"/>
          <circle r="179" stroke-dasharray="1 5.25" stroke-width="7" opacity=".55"/>
          <g class="lace" stroke-width=".65" opacity=".72">{loops}</g>
          <circle r="91" opacity=".75"/><circle r="85" opacity=".4"/>
          <circle class="trackInk" r="165" stroke="#ffb02e" stroke-width="3" stroke-dasharray="42 358"/>
          <g transform="translate(-43 -47) scale(2.2)" stroke="none" fill="#ffb02e">
            <path d="M2 14 11 5h27l-4 4H12l-5 5Zm8 0 3-3h19l-3 3H10Zm5 2h5v16l-5 5Zm7 0h4v10l-4 4Z"/>
            <path d="m2 20 4-4 4 4-4 4Z"/>
          </g>
        </svg>"""
    seal = base64.b64encode(seal.encode()).decode()
    with st.container(key="traceLanding"):
        st.html(f"""<div class="traceIntro">
        <img class="traceSeal" alt="" src="data:image/svg+xml;base64,{seal}">
        <span>АНАЛИЗ ПЕРЕВОДОВ</span>
        <h1>Куда ушли деньги?</h1>
        <p>Загрузите выписку. TRACE Lite объединит связанные переводы в дела и покажет путь денег по шагам.</p>
        </div>""")
        return st.button("Демо-данные", type="primary", key="try_demo")


def upload():
    initial = "dataset" not in st.session_state
    demo = start_screen() if initial else False
    with st.container(key="traceImport"):
        col, extra = st.columns([4, 1], vertical_alignment="bottom")
        with col:
            source = st.file_uploader("Выписка с переводами · CSV", type="csv", key="upload")
        with extra:
            if not initial:
                demo = st.button("Демо-данные", width="stretch", type="primary")
            submit = st.button("Открыть CSV", width="stretch", disabled=source is None)
    if demo:
        open_file(backend.DEMO)
    elif submit and source is not None:
        open_file(source.getvalue(), source.name)


def run():
    st.set_page_config("TRACE Lite · " + config.TEAM, page_icon="↗", layout="wide")
    state = st.session_state
    st.html("<style>" + render.fonts(inline=False) + render.asset("shell.css") + render.asset("neon.css") + "</style>" + """
        <div class="traceBrand"><b>TRACE Lite</b><small>404 syndicate</small>
        <span>Оценка — подсказка. Решение принимает человек.</span></div>""")
    if "pending" in state:
        state.view = state.pop("pending")
    views = [v for v in VIEWS if config.QUALITY or v != "quality"]
    with st.container(key="traceNav"):
        view = st.radio("Раздел", views, format_func=VIEWS.get, horizontal=True,
                        key="view", label_visibility="collapsed")
    if view == "data" or "dataset" not in state:
        upload()
    if "dataset" not in state:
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
