"""Кнопки Streamlit вызывают готовые функции команды только по запросу аналитика."""
from html import escape

import plotly.graph_objects as go
import streamlit as st

from ui import backend, config

api = backend.api


def neighbours(result, account, depth):
    network = api.neighbours(result, account, depth)
    by_id = {n["id"]: n for n in network["nodes"]}
    fig = go.Figure()
    for edge in network["edges"]:
        a, b = by_id[edge["source"]], by_id[edge["target"]]
        fig.add_annotation(x=b["x"], y=b["y"], ax=a["x"], ay=a["y"], xref="x", yref="y",
                           axref="x", ayref="y", text="", showarrow=True, arrowhead=2,
                           arrowwidth=1.7, arrowcolor="#6dbeb2", standoff=13, startstandoff=12)
    nodes = list(by_id.values())
    fig.add_scatter(x=[n["x"] for n in nodes], y=[n["y"] for n in nodes], mode="markers+text",
                    text=[escape(n["id"]) for n in nodes],
                    textposition=[n["label_at"] for n in nodes],
                    marker=dict(size=[24 if n["id"] == account else 17 for n in nodes],
                                color=["#ffbf77" if n["id"] == account else "#69caba" for n in nodes]),
                    hovertext=[f'{n["score"]} · {n["level"]} · {escape(n["role"])}' for n in nodes],
                    hovertemplate="%{text}<br>%{hovertext}<extra></extra>", cliponaxis=False)
    fig.update_layout(height=560, margin=dict(l=86, r=86, t=45, b=45),
                      xaxis=dict(visible=False), yaxis=dict(visible=False, scaleanchor="x"))
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    if network["hidden"]:
        st.caption(f'Скрыто счетов для читаемости графа — {network["hidden"]}.')
    with st.expander("Переводы между этими счетами"):
        st.dataframe([{"Откуда": e["source"], "Куда": e["target"], "Переводов": e["count"],
                       "Сумма": backend.money(e["amount"]), "Операции": ", ".join(e["tx_ids"])}
                      for e in network["edges"]], hide_index=True)


def enriched():
    state = st.session_state
    state.enriched += 1
    state.pdf = None


def quality_source():
    state = st.session_state
    with st.expander("Выборка для проверки · " + state.get("quality_name", backend.QUALITY.name)):
        st.caption("Загрузите отдельную выписку с колонкой label. Значения 1 и 0 отмечают схему и обычную операцию.")
        source = st.file_uploader("Выписка с разметкой", type="csv")
        submit = st.button("Проверить разметку", disabled=source is None)
        reset = st.button("Вернуть учебную выборку")
        if submit or reset:
            try:
                state.quality = backend.quality(backend.QUALITY if reset else source.getvalue())
                state.quality_name = backend.QUALITY.name if reset else source.name
            except ValueError as exc:
                st.error(str(exc))
            else:
                enriched()
                st.rerun()


def wallets():
    state = st.session_state
    with st.expander("Кошельки · вероятные связи"):
        st.caption("Совпадение времени и суммы не подтверждает принадлежность кошелька.")
        source = st.file_uploader("Операции кошельков · CSV", type="csv", key=f"crypto_{state.revision}")
        upload = st.button("Сопоставить", disabled=source is None)
        demo = st.button("Пример с кошельками")
        if upload or demo:
            try:
                state.links = backend.wallets(state.dataset, backend.CRYPTO if demo else source.getvalue())
                state.wallet_checked = True
            except ValueError as exc:
                st.error(str(exc))
            else:
                enriched()
                st.rerun()
        if state.links:
            st.write("Вероятные связи найдены в делах " + ", ".join(sorted({l["case_id"] for l in state.links})))
            st.caption("Откройте такое дело и нажмите «Кошельки» над графом.")
            if st.button("Убрать кошельки"):
                state.links = []
                state.wallet_checked = False
                enriched()
                st.rerun()
        elif state.get("wallet_checked"):
            st.info("В этом файле вероятных связей с делами не найдено.")


def assistant(result, account):
    state = st.session_state
    with st.form("question_" + str(state.revision) + "_" + account):
        question = st.text_input("Вопрос о счёте", placeholder="Почему изменилась роль счёта?")
        submit = st.form_submit_button("Объясни этот счёт")
    if submit:
        with st.spinner("Готовим справку по выписке…"):
            state.answer = (api.ask(result, account, question) if question.strip()
                            else api.explain(result, account))
        state.pdf = None
    answer = state.answer
    if answer and answer.account == account:
        st.subheader(answer.label)
        st.text(answer.text)
        if answer.note:
            st.caption(answer.note)
        if answer.operations:
            st.caption("Проверка по операциям")
            for line in answer.operations:
                st.text(line)
        return answer
    return None


def dossier(result, case, account, answer):
    state = st.session_state
    with st.expander("Досье и выгрузка"):
        choice = st.radio("Материалы", ["Счёт", "Дело"] if case else ["Счёт"], horizontal=True)
        target = case["id"] if choice == "Дело" else account
        if st.button("Подготовить досье"):
            try:
                with st.spinner("Готовим PDF…"):
                    pdf = (api.case_pdf(result, target, state.links, answer)
                           if choice == "Дело" else api.account_pdf(result, account))
                    state.pdf = (target, choice, account, pdf)
            except (ValueError, OSError, RuntimeError):
                st.error("Не удалось подготовить PDF. Можно скачать операции счёта в CSV.")
        if state.pdf and state.pdf[:3] == (target, choice, account):
            st.download_button("Досье · PDF", state.pdf[3], "TRACE-report.pdf", "application/pdf",
                               on_click="ignore")
        st.download_button("Операции счёта · CSV", api.account_csv(result, account),
                           "TRACE-account.csv", "text/csv", on_click="ignore")


def case_tools():
    state = st.session_state
    result = state.dataset.result
    case = result.case(state.selected)
    if case is None and result.cases:
        case = result.cases[0]
    accounts = list(result.accounts.account)
    if case:
        accounts = case["accounts"]
    left, right = st.columns(2)
    with left:
        st.subheader("Счёт в деле " + case["id"] if case else "Счёт из выписки")
        account = st.selectbox("Счёт для подробного разбора", accounts,
                               key=f"detail_{state.revision}_{state.selected}")
        answer = assistant(result, account) if config.ASSISTANT else None
    with right:
        if config.REPORT:
            dossier(result, case, account, answer)
        if config.CRYPTO:
            wallets()
    depth = st.radio("Расширить граф счёта", [0, 1, 2], horizontal=True,
                     format_func=["Только дело", "1 переход", "2 перехода"].__getitem__)
    if depth:
        neighbours(result, account, depth)


def account_graph(result, account):
    st.subheader("Связи счёта " + account)
    col, close = st.columns([3, 1])
    depth = col.radio("Показать соседей", [1, 2], horizontal=True,
                      format_func={1: "1 переход", 2: "2 перехода"}.get)
    if close.button("Вернуться к делу"):
        st.session_state.neighbour_target = None
        st.rerun()
    neighbours(result, account, depth)
