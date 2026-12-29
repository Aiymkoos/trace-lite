"""TRACE Lite · основное окно и навигация."""
import streamlit as st

from tracelite.config import HIGH_FROM
from tracelite.words import plural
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
    state.update(dataset=dataset, revision=state.get("revision", 0)+1, selected=first, wallet_checked=False,
                 focus_account=None, selected_tx=None, wallet_mode=False,
                 links=[], annotations={}, answer=None, pdf=None, enriched=0, just_opened=True)
    st.rerun()      # число дел наверху уже нарисовано по прошлой выписке, рисуем заново


def start_screen():
    """До загрузки: заголовок, живая сеть и кнопка. После загрузки точки той же сети собраны в дела."""
    state = st.session_state
    with st.container(key="traceLanding"):
        if "dataset" in state:
            found, total = len(state.dataset.result.cases), len(state.dataset.result.tx)
            high = int((state.dataset.result.tx["risk_score"] >= HIGH_FROM).sum())
            what = plural(found, "дело", "дела", "дел")
            st.html(f"""<div class="traceIntro done"><span>ВЫПИСКА РАЗОБРАНА</span>
            <h1>{found} {what}</h1>
            <p>Переводов: {total}, с&nbsp;высоким риском: {high}. Каждая точка это один перевод.</p>
            </div>""")
        else:
            st.html("""<div class="traceIntro"><h1>Проследите путь денег</h1>
            <p>Загрузите выписку CSV или откройте демо. Изучите подозрительные операции, связи счетов и последовательность переводов. Оценка риска помогает проверить дело, но не является доказательством.</p>
            </div>""")
        component.show_network()
        if "dataset" in state:
            st.empty()      # занимает место кнопки, чтобы она сразу исчезла
            return False
        return st.button("Демо-данные", type="primary", key="try_demo")


def upload():
    initial = "dataset" not in st.session_state
    demo = start_screen()
    with st.container(key="traceImport"):
        col, extra = st.columns([4, 1])
        with col:
            source = st.file_uploader("Выписка с переводами · CSV", type="csv", key="upload")
        with extra:
            # «Открыть CSV» сверху: когда файл выбран, кнопка не должна уезжать из-под курсора.
            submit = st.button("Открыть CSV", width="stretch", disabled=source is None)
        # Слева и ниже: после загрузки экран сдвигается, и второй щелчок не должен попасть в демо.
        if not initial:
            demo = st.button("Демо-данные")
        if st.session_state.pop("just_opened", False):
            st.success("Выписка загружена. Выберите раздел «Риски».")
    if demo:
        open_file(backend.DEMO)
    elif submit and source is not None:
        open_file(source.getvalue(), source.name)


def run():
    st.set_page_config("TRACE Lite · " + config.TEAM, page_icon="↗", layout="wide")
    state = st.session_state
    st.html("<style>" + render.fonts(inline=False) + render.asset("shell.css") + render.asset("workbench_shell.css") + "</style>" + """
        <div class="traceBrand"><b>TRACE Lite</b><small>Анализ переводов · 404 syndicate</small>
        <span>Оценка — подсказка. Решение принимает человек.</span></div>""")
    if "pending" in state:
        state.view = state.pop("pending")
    views = [v for v in VIEWS if config.QUALITY or v != "quality"]
    with st.container(key="traceNav"):
        view = st.radio("Раздел", views, format_func=VIEWS.get, horizontal=True,
                        key="view", label_visibility="collapsed")
    if view != "data":
        state.pop("just_opened", None)
    # Всё, что бывает над окном, лежит в одном блоке. Так окно не меняет место, и браузер не загружает его заново.
    with st.container(key="traceTop"):
        if "dataset" not in state:
            if view != "data":
                st.info(f"Раздел «{VIEWS[view]}» откроется, когда появится выписка. Нажмите «Демо-данные» или загрузите свой CSV.")
            upload()
            return
        if config.QUALITY and "quality" not in state:
            state.quality = backend.quality(backend.QUALITY)
        if view == "data":
            upload()
        elif view == "quality":
            panels.quality_source()
    component.show(view)
    if view == "case":
        panels.case_tools()
