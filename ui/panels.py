"""Кнопки Streamlit вызывают готовые функции команды только по запросу аналитика."""
import math
from datetime import timedelta
from html import escape

import networkx as nx
import plotly.graph_objects as go
import streamlit as st
from tracelite.config import HIGH_FROM
from tracelite.graph import make_edges, make_nodes

from ui import backend, config

api = backend.api


# Уровень риска виден по цвету, форме и размеру: рисунок поймёт и тот, кто плохо различает цвета.
SOURCE = "источник"
GROUPS = {
    "низкий": ("Низкий риск", "#96928c", "circle", 12),
    "средний": ("Средний риск или источник", "#ffb02e", "diamond", 18),
    "высокий": ("Высокий риск", "#ff4b33", "circle", 20),
}
CALM, RISKY = "rgba(150,146,140,.55)", "#ff4b33"


def risk_group(node):
    """Источник может быть жертвой, поэтому красным он не бывает, даже если оценка высокая."""
    return "средний" if node["role"] == SOURCE else node["level"]


def labelled(network, account):
    """Номера пишем у выбранного счёта, его прямых соседей и счетов с высоким риском. Остальные видны при наведении."""
    near = {account}
    for edge in network["edges"]:
        if account in (edge["source"], edge["target"]):
            near |= {edge["source"], edge["target"]}
    return near | {n["id"] for n in network["nodes"] if risk_group(n) == "высокий"}


PLACES = ["top center", "bottom center", "middle right", "middle left",
          "top right", "top left", "bottom right", "bottom left"]
RADIUS = 190   # столько пикселей от центра до дальнего счёта при высоте рисунка 620


def label_box(x, y, place, width=42, height=13, gap=11):
    """Прямоугольник, который займёт номер счёта, если поставить его в этом месте."""
    vertical, side = place.split()
    x += {"left": -gap - width / 2, "center": 0, "right": gap + width / 2}[side]
    y += {"top": gap + height / 2, "middle": 0, "bottom": -gap - height / 2}[vertical]
    return x - width / 2, y - height / 2, x + width / 2, y + height / 2


def label_places(nodes, named):
    """Где писать номера. Берём место из расчёта, а если оно занято другим номером или счётом, ищем свободное."""
    unit = RADIUS / max([1] + [max(abs(n["x"]), abs(n["y"])) for n in nodes])
    spots = {n["id"]: (n["x"] * unit, n["y"] * unit) for n in nodes}
    dots = {name: (x - 8, y - 8, x + 8, y + 8) for name, (x, y) in spots.items()}
    taken, places = [], {}
    for node in nodes:
        name = node["id"]
        if name not in named:
            continue

        def crowd(place):
            left, low, right, high = label_box(*spots[name], place)
            others = [(3, box) for box in taken] + [(1, box) for other, box in dots.items() if other != name]
            return sum(cost for cost, (a, b, c, d) in others if left < c and a < right and low < d and b < high)

        places[name] = min([node["label_at"], *PLACES], key=crowd)   # из равных остаётся первое, то есть исходное
        taken.append(label_box(*spots[name], places[name]))
    return places


def arrows(edges, by_id, account, name, color, width, size):
    """Все стрелки одного вида рисуем одной линией с разрывами: так быстрее, и в легенде будет одна строка."""
    xs, ys, gaps = [], [], []
    for edge in edges:
        a, b = by_id[edge["source"]], by_id[edge["target"]]
        xs += [a["x"], b["x"], None]
        ys += [a["y"], b["y"], None]
        gaps += [0, 19 if b["id"] == account else 11, 0]   # выбранный счёт крупнее, стрелка должна быть видна
    return go.Scatter(x=xs, y=ys, mode="lines+markers", name=name, hoverinfo="skip",
                      line=dict(color=color, width=width),
                      marker=dict(symbol="arrow", angleref="previous", color=color, opacity=1,
                                  size=[0, size, 0] * len(edges), standoff=gaps))


def neighbour_figure(network, account):
    by_id = {n["id"]: n for n in network["nodes"]}
    risky = [e for e in network["edges"] if e["max_score"] >= HIGH_FROM]
    calm = [e for e in network["edges"] if e["max_score"] < HIGH_FROM]
    fig = go.Figure()
    if calm:
        fig.add_trace(arrows(calm, by_id, account, "Обычный перевод", CALM, 1, 9))
    if risky:
        fig.add_trace(arrows(risky, by_id, account, "Перевод с высоким риском", RISKY, 2.4, 13))
    places = label_places(network["nodes"], labelled(network, account))
    for group, (name, color, symbol, size) in GROUPS.items():
        nodes = [n for n in network["nodes"] if risk_group(n) == group]
        if not nodes:
            continue
        chosen = [n["id"] == account for n in nodes]
        fig.add_scatter(
            x=[n["x"] for n in nodes], y=[n["y"] for n in nodes], mode="markers+text", name=name,
            text=[escape(n["id"]) if n["id"] in places else "" for n in nodes],
            textposition=[places.get(n["id"], n["label_at"]) for n in nodes],
            textfont=dict(size=[15 if c else 12 for c in chosen], color="#f6f4f1"),
            marker=dict(color=color, symbol=symbol, opacity=1, size=[size + 10 if c else size for c in chosen],
                        line=dict(color=["#f6f4f1" if c else "#0b0b0c" for c in chosen],
                                  width=[3 if c else 1 for c in chosen])),
            hovertext=[f'{escape(n["id"])}<br>оценка {n["score"]}, {n["level"]} риск<br>{escape(n["role"])}'
                       for n in nodes],
            hovertemplate="%{hovertext}<extra></extra>", cliponaxis=False)
    ys = [n["y"] for n in network["nodes"]] or [0]
    flat = max(ys) - min(ys) < .5      # все счета в одну линию: высокий рисунок был бы почти пустым
    fig.update_layout(height=330 if flat else 620, margin=dict(l=70, r=70, t=80, b=30),
                      legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", itemsizing="constant",
                                  itemclick=False, itemdoubleclick=False, font=dict(size=13)),
                      xaxis=dict(visible=False), yaxis=dict(visible=False, scaleanchor="x"))
    return fig


def group_network(result, account):
    """Группа счёта (метод Louvain) и её рисунок. У магазинов группы нет: там платят все подряд."""
    group = next((g for g in api.account_groups(result) if account in g["accounts"]), None)
    if group is None:
        return None, None
    edges = make_edges(result.tx, group["accounts"])
    links = nx.Graph()
    links.add_nodes_from(group["accounts"])
    links.add_edges_from((e["source"], e["target"]) for e in edges)
    places = {name: (float(x), float(y)) for name, (x, y) in nx.spring_layout(links, iterations=300, seed=4).items()}
    return group, {"nodes": make_nodes(result, places, lambda place, _: "top center"), "edges": edges, "hidden": 0}


VIEWS = {1: "1 переход", 2: "2 перехода", "group": "Вся группа"}


def neighbours(result, account, depth):
    if depth == "group":
        group, network = group_network(result, account)
        if group is None:
            st.info("Счёт не входит в группу. Магазины мы в группы не включаем: там платят все подряд.")
            return
        st.markdown(f'**Группа {group["group_id"]}. Счетов: {group["size"]}, с высоким риском: {group["high_accounts"]}.** '
                    + ("Дела: " + ", ".join(group["case_ids"]) + "." if group["case_ids"] else "Дел нет."))
        st.caption("Эти счета чаще переводят друг другу, чем остальным. Группа не значит «сообщники» "
                   "и не влияет на оценку.")
    else:
        network = api.neighbours(result, account, depth)
    st.plotly_chart(neighbour_figure(network, account), width="stretch", config={"displayModeBar": False})
    st.caption(f"Белая обводка: выбранный счёт {account}. Подписаны его соседи и счета с высоким риском, "
               "остальные номера видны при наведении. Источник не красный: он может быть жертвой.")
    if network["hidden"]:
        st.caption(f'Скрыто счетов для читаемости графа — {network["hidden"]}.')
    with st.expander("Переводы между этими счетами"):
        st.dataframe([{"Откуда": e["source"], "Куда": e["target"], "Переводов": e["count"],
                       "Сумма": backend.money(e["amount"]), "Высшая оценка": e["max_score"],
                       "Операции": ", ".join(e["tx_ids"])}
                      for e in sorted(network["edges"], key=lambda e: -e["max_score"])], hide_index=True)


def skipped_rows(skipped, taken=None, gaps=(), warning=""):
    """Какие строки файла не взяли и почему. Молчать нельзя: без строки цепочка могла порваться."""
    if not skipped:
        return
    rest = "" if taken is None else f" Остальные посчитаны: {taken}."
    st.warning(f"Пропущено строк с ошибками: {len(skipped)}.{rest}", icon=":material/warning:")
    with st.container(height=260 if len(skipped) > 8 else "content", border=False):
        st.text("\n".join(skipped))
    if gaps:
        named = ", ".join(sorted(gaps)[:12]) + (f" и ещё {len(gaps) - 12}" if len(gaps) > 12 else "")
        st.markdown(f"**Оценка этих счетов может быть неточной:** {named}. Через них шли деньги рядом с пропущенным.")
    if warning:
        st.markdown(f"**{warning}**")
    st.caption("Без пропущенных строк цепочки рядом с ними могли порваться. Исправьте строки в файле и загрузите его снова.")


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
        if "quality" in state:
            skipped_rows(state.quality.skipped)


def wallets():
    state = st.session_state
    with st.expander("Кошельки · вероятные связи"):
        st.caption("Совпадение времени и суммы не подтверждает принадлежность кошелька.")
        source = st.file_uploader("Операции кошельков · CSV", type="csv", key=f"crypto_{state.revision}")
        upload = st.button("Сопоставить", disabled=source is None)
        demo = st.button("Пример с кошельками")
        if upload or demo:
            try:
                state.links, state.wallet_skipped = backend.wallets(
                    state.dataset, backend.CRYPTO if demo else source.getvalue())
                state.wallet_checked = True
            except ValueError as exc:
                st.error(str(exc))
            else:
                enriched()
                st.rerun()
        if state.get("wallet_checked"):
            skipped_rows(state.get("wallet_skipped"))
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


def say(answer, guessed=False):
    """Новый ответ на экране. Старый PDF был с прошлым ответом, поэтому его готовят заново."""
    st.session_state.update(answer=answer, guessed=guessed, pdf=None)


def say_topic(result, account, key, topics):
    """Нажали готовый вопрос или выбрали тему: отвечает программа, ИИ не нужен."""
    state = st.session_state
    picked = state[key]
    if isinstance(picked, list):   # вопрос работает как кнопка: после нажатия снова не выбран
        state[key], picked = [], picked[0] if picked else None
    if picked:
        say(api.answer_topic(result, account, topics[picked]))


def assistant(result, account):
    state = st.session_state
    place = f"{state.revision}_{account}"
    risky = dict(zip(result.accounts.account, result.accounts.score))[account] >= HIGH_FROM
    if risky:
        api.warm_up()   # пока человек смотрит на дело, модель загружается в память
    st.caption("Объяснение пишет ИИ на этом ноутбуке, обычно около 50 секунд." if risky else
               "Риск счёта не высокий, поэтому объяснение готово сразу, без ИИ.")
    explain = st.button("Объясни этот счёт", icon=":material/auto_awesome:")
    st.pills("Готовые вопросы, ответ сразу", list(api.READY_QUESTIONS), selection_mode="multi",
             key="ready_" + place, on_change=say_topic, args=(result, account, "ready_" + place, api.READY_QUESTIONS))
    with st.form("question_" + place):
        question = st.text_input("Свой вопрос", placeholder="Куда ушли деньги?")
        submit = st.form_submit_button("Спросить")
        st.caption("Телефоны, почту, ИИН, номера карт и имена программа убирает до отправки в ИИ. "
                   "ИИ видит только слова из словаря программы, поэтому лучше пишите номер счёта, а не имя.")
    if submit and not question.strip():
        st.info("Напишите вопрос, например: Куда ушли деньги?")
    elif submit:
        with st.spinner("ИИ думает…"):
            say(api.ask(result, account, question), guessed=True)
    elif explain:
        done = state.setdefault("explained", {})
        answer = done.get(place)
        if not answer:
            with st.spinner("ИИ думает…"):
                answer = api.explain(result, account)
        if answer.source == "model":   # второй раз ждать не нужно. Шаблон не запоминаем: вдруг ИИ включат позже
            done[place] = answer
        say(answer)
    answer = state.answer
    if not answer or answer.account != account:
        return None
    st.subheader(answer.label)
    st.text(answer.text)
    st.caption(f"Ответ о счёте {account}. {answer.note}".strip())   # имя из вопроса могло быть скрыто, а ответ всегда об этом счёте
    if state.get("guessed"):
        topics = {topic.capitalize(): topic for topic in api.TOPIC_NAMES}
        st.selectbox("Вопрос понят не так? Выберите тему", list(topics), index=None, key="topic_" + place,
                     placeholder="Тема вопроса", on_change=say_topic,
                     args=(result, account, "topic_" + place, topics))
    if answer.operations:
        st.caption("Проверка по операциям")
        for line in answer.operations:
            st.text(line)
    return answer


def dossier(result, case, account, answer):
    state = st.session_state
    with st.expander("Досье PDF и выгрузка", expanded=bool(state.pdf)):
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


def amount_range(amount):
    """Границы ползунка: от десятой части суммы до двойной, но не меньше 150 000 ₸. Настоящая сумма попадает точно."""
    step = 1000 if amount >= 200_000 else 100 if amount >= 20_000 else 10
    while max(amount, 150_000) / step > 1500:   # иначе у миллиардной суммы миллионы делений и ползунок тормозит
        step *= 10
    return amount - int(amount * 0.9 / step) * step, amount + math.ceil(max(amount, 150_000 - amount) / step) * step, step


def put_back(values):
    st.session_state.update(values)


@st.fragment
def what_if(case):
    """Ползунки суммы и времени. Меняется только копия данных, поэтому отчёты и results.csv прежние."""
    state = st.session_state
    dataset, place = state.dataset, f"{state.revision}_{case['id']}"
    table = dataset.original.set_index("transaction_id")
    with st.container(key="whatif"):
        st.html("""<div class="tryHead"><b>Проба, не настоящие данные</b>
        <p>Подвиньте сумму или время перевода и посмотрите, что скажет программа. Файл и отчёты не меняются.</p></div>""")
        left, right = st.columns([1, 1], gap="large")
        with left:
            if state.get("try_tx") in case["tx_ids"]:
                state["try_choice_" + place] = state.pop("try_tx")
            tx_id = st.selectbox("Перевод", case["tx_ids"], key="try_choice_" + place, format_func=lambda t: (
                f"{t} · {backend.money(table.loc[t, 'amount'])} · "
                f"{table.loc[t, 'sender_account']} → {table.loc[t, 'receiver_account']}"))
            amount, time = int(table.loc[tx_id, "amount"]), table.loc[tx_id, "timestamp"].to_pydatetime()
            low, high, step = amount_range(amount)
            keys = [f"try_amount_{state.revision}_{tx_id}", f"try_time_{state.revision}_{tx_id}"]
            for key, value in zip(keys, (amount, time)):
                state.setdefault(key, value)
            new_amount = st.select_slider("Сумма", range(low, high + 1, step), key=keys[0], format_func=backend.money)
            new_time = st.slider("Время", time - timedelta(hours=6), time + timedelta(hours=24),
                                 step=timedelta(minutes=5), format="DD.MM HH:mm", key=keys[1])
            changed = (new_amount, new_time) != (amount, time)
            st.button("Вернуть как было", key="try_back", disabled=not changed, on_click=put_back,
                      args=(dict(zip(keys, (amount, time))),))
        was = backend.verdict(dataset.result, tx_id)
        now = backend.what_if(dataset, tx_id, new_amount, new_time) if changed else was
        with right:
            st.html(verdicts(was, now, changed, backend.money(new_amount), new_time.strftime("%d.%m %H:%M")))


def verdicts(was, now, changed, amount, time):
    def side(head, v):
        reasons = "".join(f"<li>{escape(r)}</li>" for r in v["reasons"])
        return (f'<div class="trySide" data-level="{v["level"]}"><small>{head}</small><strong>{v["score"]}</strong>'
                f'<em>{v["level"]} риск</em><span>Схема: {escape(", ".join(v["schemes"])) or "не найдена"}</span>'
                f"<ul>{reasons}</ul></div>")
    if not changed:
        return '<div class="tryBox">' + side("Сейчас", was) + '<p class="tryWait">Двигайте ползунки, и здесь появится новая оценка.</p></div>'
    high = "" if was["high"] == now["high"] else (
        f'<p class="tryAll">Операций с высоким риском во всей выписке: было {was["high"]}, стало бы {now["high"]}.</p>')
    return ('<div class="tryBox">' + side("Сейчас", was) + side(f"Если бы {amount} в {time}", now) + high + "</div>")


def case_tools():
    state = st.session_state
    result = state.dataset.result
    case = result.case(state.selected)
    if case is None and result.cases:
        case = result.cases[0]
    accounts = list(result.accounts.account)
    if case:
        accounts = case["accounts"]
    focus = state.get("focus_account")
    if focus and focus not in accounts:
        accounts = [*accounts, focus]
    key = f"detail_{state.revision}_{state.selected}"
    if state.pop("focus_new", False) and focus:
        state[key] = focus
    # На виду один вопрос к ИИ. Проба, досье и таблицы свёрнуты рядом.
    left, right = st.container(key="caseMore").columns([3, 2], gap="large")
    with left:
        st.subheader("Спросить ИИ о счёте")
        scores = dict(zip(result.accounts.account, result.accounts.score))
        here = case["points"] if case else {}     # сначала главный в этом деле, а не тот, кто отличился в другом
        riskiest = max(range(len(accounts)), key=lambda i: (here.get(accounts[i], 0), scores[accounts[i]]))
        # Начальное значение задаём, только если счёт ещё не выбран на графе.
        start = {} if key in state else {"index": riskiest}
        account = st.selectbox("Счёт для подробного разбора", accounts, key=key, **start)
        if account in result.gaps:
            st.warning(result.gaps[account], icon=":material/warning:")
        answer = assistant(result, account) if config.ASSISTANT else None
    with right:
        if config.REPORT:
            dossier(result, case, account, answer)
        if config.CRYPTO:
            wallets()
        with st.expander(f"Связи счёта {account} таблицей"):
            depth = st.radio("Показать соседей", list(VIEWS), horizontal=True, format_func=VIEWS.get)
            neighbours(result, account, depth)
    if case and config.WHAT_IF:
        # Кнопка «А что если?» в окне дела раскрывает этот блок.
        with st.container(key="tryBox"), st.expander("А что если изменить сумму или время?",
                                                     expanded=state.get("try_case") == (state.revision, case["id"])):
            what_if(case)
