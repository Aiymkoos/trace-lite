"""TRACE Lite · основное окно и навигация."""
import streamlit as st

from tracelite.config import HIGH_FROM
from tracelite.words import plural
from ui import backend, config, component, panels, render

VIEWS = {"data": "Данные", "risks": "Риски", "case": "Дело", "quality": "Качество"}
STEPS = {"data": "загрузить выписку", "risks": "найти опасное", "case": "увидеть путь денег", "quality": "проверить точность"}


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
            # Объёмное число: 16 слоёв друг за другом, каждый на шаг глубже. Сохраняем объём без вращающихся монет.
            solid = "".join(f'<u style="--z:{k}"></u>' for k in range(16))
            st.html(f"""<div class="traceIntro done"><span>ВЫПИСКА РАЗОБРАНА</span>
            <h1><span class="cnt" style="--to:{found}"><i>{found}</i><b class="solid" aria-hidden="true">{solid}</b></span> <b class="what">{what}</b></h1>
            <p>Дело — это переводы, похожие на одну схему. Переводов: {total}, с&nbsp;высоким риском: {high}.</p>
            </div>""")
        else:
            st.html("""<div class="traceIntro"><span>АНАЛИЗ ПЕРЕВОДОВ</span>
            <h1>Куда ушли <em>деньги?</em></h1>
            <p>Мошенники прячут украденное: гонят деньги через чужие счета. Загрузите выписку, и TRACE Lite покажет весь путь.</p>
            </div>""")
        component.show_network()
        if "dataset" in state:
            st.empty()      # занимает место кнопки, чтобы она сразу исчезла
            return False
        return st.button("Демо-данные", type="primary", key="try_demo")


def next_step():
    """После загрузки сразу видно, что делать дальше."""
    found = len(st.session_state.dataset.result.cases)
    text = ("Посмотрите самые опасные дела. Программа уже поставила их первыми." if found else
            "Подозрительных схем не нашлось. Посмотрите список переводов и их оценки.")
    fresh = " fresh" if st.session_state.pop("just_opened", False) else ""
    with st.container(key="traceNext"):
        words, button = st.columns([3, 1], vertical_alignment="center")
        words.html(f'<div class="nextWords{fresh}"><b>Что дальше?</b><p>{text}</p></div>')
        if button.button("Смотреть опасные дела" if found else "Смотреть переводы", type="primary",
                         width="stretch", key="go_risks"):
            st.session_state.pending = "risks"
            st.rerun()


def upload():
    initial = "dataset" not in st.session_state
    demo = start_screen()
    if not initial:
        next_step()
        dataset = st.session_state.dataset
        panels.skipped_rows(dataset.skipped, len(dataset.original), dataset.result.gaps)
    with st.container(key="traceImport") if initial else st.expander("Открыть другую выписку"):
        col, extra = st.columns([4, 1])
        with col:
            source = st.file_uploader("Выписка с переводами · CSV", type="csv", key="upload")
        with extra:
            # «Открыть CSV» сверху: когда файл выбран, кнопка не должна уезжать из-под курсора.
            submit = st.button("Открыть CSV", width="stretch", disabled=source is None)
        # Слева и ниже: после загрузки экран сдвигается, и второй щелчок не должен попасть в демо.
        if not initial:
            demo = st.button("Демо-данные")
    if demo:
        open_file(backend.DEMO)
    elif submit and source is not None:
        open_file(source.getvalue(), source.name)


def run():
    st.set_page_config("TRACE Lite · " + config.TEAM, page_icon="↗", layout="wide")
    state = st.session_state
    st.html("<style>" + render.fonts(inline=False) + render.asset("shell.css") + render.asset("neon.css") +
            render.asset("trail_shell_base.css") + render.asset("trail_shell.css") + "</style>" + """
        <div class="traceBrand"><b>TRACE Lite</b><small>404 syndicate</small>
        <span>Оценка — подсказка. Решение принимает человек.</span></div>""")
    if "pending" in state:
        state.view = state.pop("pending")
    views = [v for v in VIEWS if config.QUALITY or v != "quality"]
    with st.container(key="traceNav"):
        view = st.radio("Раздел", views, format_func=VIEWS.get, horizontal=True,
                        captions=[STEPS[v] for v in views], key="view", label_visibility="collapsed")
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
