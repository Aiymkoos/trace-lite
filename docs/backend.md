# Бэкенд TRACE Lite: как им пользоваться в `app.py`

Всё импортируем из одного места: `tracelite.api`. Функции ничего не печатают, не меняют вашу таблицу
и не помнят прошлый файл.

Проверить, что всё работает:

```powershell
python -m pytest -q
```

## Самый короткий пример

```python
from tracelite.api import analyse, case_frames, load_csv, neighbours

loaded = load_csv("data/transactions.csv")   # путь, байты или файл из st.file_uploader
if not loaded.ok:
    print(loaded.errors)                     # в Streamlit: st.error("\n\n".join(loaded.errors))

result = analyse(loaded.df, loaded.gaps, loaded.warning)
print(len(result.cases))                     # 27
print(result.cases[0]["title"])
```

`analyse` на 1000 операций работает меньше секунды. Чтобы не считать при каждом клике, оберните её
в `@st.cache_data`: результат для этого подходит.

## `load_csv(file)` → `LoadResult`

| Поле | Что внутри |
|---|---|
| `ok` | `True`, если файл подошёл |
| `errors` | почему файл не подошёл, готовыми фразами. Примеров плохих строк не больше 10 и строка с общим числом |
| `skipped` | пропущенные строки: «Строка 5 (T4, ACC0001 → ACC0002): сумма не число «abc».» Покажите их человеку, даже если `ok` равно `True` |
| `gaps` | счета из пропущенных строк и те, через которые рядом шли деньги: `{"ACC0001": "Пропущена строка 5 с переводом этого счёта. Оценка может быть неточной."}` |
| `warning` | пусто или предупреждение обо всём файле: «В строке 387 не указан отправитель. Чей это перевод, неизвестно, поэтому неточной может быть оценка любого счёта.» |
| `df` | таблица операций или `None` |
| `summary` | `transactions`, `accounts`, `total`, `start`, `end` |

Понимает UTF-8, UTF-8 с BOM, cp1251, разделители `,`, `;` и табуляцию. Плохие строки пропускаются, остальные считаются.
Файл не принимается, если нет нужной колонки или плохих строк больше 20% (до трёх прощаем всегда).
Время с поясом (`+05:00`, `Z`) берётся как написано. Строки в другом поясе пропускаются, а если их больше 20%, это ошибка:
непонятно, какой пояс верный.

## `analyse(df, gaps=None, warning="")` → `Analysis`

`gaps` и `warning` на оценки не влияют. Они попадают в `result.gaps` и `result.warning`: показывайте первое рядом с оценкой
счёта, второе под выпиской. В PDF они уже есть.
Без пропущенной строки цепочка рвётся, и у опасного счёта может остаться 0.

### `result.tx`: операции, порядок как в файле

Исходные колонки и ещё четыре:

| Колонка | Пример |
|---|---|
| `risk_score` | `100`, целое от 0 до 100 |
| `risk_level` | `"низкий"` 0–39, `"средний"` 40–69, `"высокий"` 70–100 |
| `reasons` | список из 1–3 строк |
| `case_ids` | `["D05"]` или `[]` |

### `result.accounts`: счета, самые рискованные сверху

| Колонка | Что это |
|---|---|
| `account`, `score`, `level` | счёт, оценка, уровень |
| `extra` | сколько баллов из `score` дано за участие в нескольких делах: +5 за каждое следующее. Дела, где счёт источник или только получил деньги, не считаются. До высокого риска эта прибавка не поднимает |
| `role` | `посредник`, `сборщик`, `участник круга`, `отправитель`, `получатель`, `источник`, `магазин`, `обычный счёт` |
| `reasons` | список из 1–3 строк |
| `n_in`, `n_out`, `sum_in`, `sum_out` | сколько пришло и ушло |
| `group_id` | номер группы, 1 самая большая. Пусто (`<NA>`) у магазинов и у тех, кто платил только в магазинах |

`источник` может быть жертвой, поэтому его оценка не выше средней. Красным его не рисуйте.

### `result.cases`: дела, самые рискованные сверху

Список словарей:

| Ключ | Пример |
|---|---|
| `id` | `"D05"`. Номер зависит от файла: в другом файле D05 это другое дело |
| `kind` | `Цепочка`, `Круг`, `Сборщик`, `Под порог`, `Ночная серия`, `Два города`, `Необычная сумма` |
| `title` | `"Цепочка от 24 ноября: 476 000 ₸ через 4 посредников"` |
| `score` | самая высокая оценка среди операций дела |
| `tx_ids`, `accounts` | номера операций и счета по порядку |
| `roles` | `{"ACC0158": "источник", "ACC0148": "посредник", ...}` |
| `reasons` | что каждый счёт делал именно в этом деле: `{"ACC0158": "Первый отправитель в цепочке ...", ...}` |
| `points` | сколько баллов это дело дало счёту. Меньше, чем `score` счёта: значит, оценка пришла из другого дела или есть прибавка `extra` |
| `total` | сколько денег вошло в схему. Одни и те же деньги несколько раз не считаем |
| `started_at`, `finished_at` | время первой и последней операции |
| `steps` | список: `tx_id`, `time`, `sender`, `receiver`, `amount`, `text` |

`result.case("D05")` вернёт дело по номеру или `None`.

В списке `result.accounts` причины общие, по всем делам сразу. На экране дела показывайте `case["reasons"]`,
иначе у ночной серии окажется причина от круга.

**Что показать, если дел нет.** Файл без подозрительных переводов это нормальный результат: `result.cases`
пустой, `case_frames` возвращает пустые списки, `st.selectbox` возвращает `None`. Проверьте это до вкладки
с делом и напишите, что всё посчитано, а не сломалось:

```python
if not result.cases:
    print("Подозрительных схем не нашли.")   # в Streamlit: st.success(...), а вкладку дела не рисуем
    print(len(result.safe_notes), "заметок «Почему это не мошенничество»")
```

### `result.connectors`: «Связной»

Счета, которые есть в двух и более делах: `account`, `score`, `count`, `case_ids`, `text`.
Готовая фраза лежит в `text`.

### `result.safe_notes`: «Почему это не мошенничество»

Список: `kind` (`Зарплата`, `Сбор на подарок`, `Крупная покупка`), `title`, `text`, `account`, `tx_ids`, `total`.

### `result.shops`

Счета, похожие на магазин.

## `neighbours(result, account, depth=1, max_nodes=40)`: граф счёта

`depth`: 1 или 2 шага. Координаты уже посчитаны и при каждом запуске одинаковы.

```python
graph = neighbours(result, "ACC0162", depth=2)
graph["nodes"][0]   # {"id", "score", "level", "role", "is_shop", "x", "y", "label_at"}, первым идёт сам счёт
graph["edges"][0]   # {"source", "target", "amount", "count", "max_score", "tx_ids"}
graph["hidden"]     # сколько счетов не поместилось: покажите «Скрыто счетов: N»
```

Стрелка одна на пару счетов: `amount` это сумма, `count` число переводов. Неизвестный счёт даёт пустой граф.

Деньги идут слева направо: слева те, кто переводил счёту, справа те, кому переводил он. Кто делал и то и другое,
стоит сверху или снизу. `label_at` говорит, с какой стороны писать подпись, чтобы она не закрыла стрелки.

Готовый рисунок для Plotly, можно забрать в `app.py`:

```python
import plotly.graph_objects as go

GREY, RED, YELLOW, BLUE = "#c5ccd3", "#c0392b", "#d98e04", "#7f95a3"


def node_color(node):
    """Цвет по уровню риска. Источник может быть жертвой, поэтому он никогда не красный."""
    if node["role"] == "источник":
        return YELLOW
    return {"высокий": RED, "средний": YELLOW, "низкий": BLUE}.get(node["level"], GREY)


def arrow(start, end, color, width=3):
    return go.Scatter(
        x=[start[0], end[0]], y=[start[1], end[1]], mode="lines+markers", showlegend=False, hoverinfo="skip",
        line=dict(width=width, color=color),
        marker=dict(symbol="arrow", size=16, angleref="previous", standoff=16, color=color))


def graph_figure(graph):
    """Счёт в центре и его соседи. Стрелка красная, если среди переводов есть перевод с высоким риском.
    Роль видна при наведении: вместе с ней подписи не помещаются."""
    if not graph["nodes"]:
        return go.Figure()
    places = {node["id"]: (node["x"], node["y"]) for node in graph["nodes"]}
    lines = [arrow(places[edge["source"]], places[edge["target"]], RED if edge["max_score"] >= 70 else GREY, 2)
             for edge in graph["edges"]]
    nodes = graph["nodes"]
    lines.append(go.Scatter(
        x=[node["x"] for node in nodes], y=[node["y"] for node in nodes], mode="markers+text", showlegend=False,
        text=[node["id"] for node in nodes], textposition=[node["label_at"] for node in nodes], cliponaxis=False,
        hovertext=[f"{node['id']}: оценка {node['score']}, {node['role']}" for node in nodes], hoverinfo="text",
        marker=dict(size=22, color=[node_color(node) for node in nodes])))
    figure = go.Figure(lines)
    figure.update_xaxes(visible=False)
    figure.update_yaxes(visible=False, scaleanchor="x")   # чтобы круг не сплющило в овал
    figure.update_layout(height=600, margin=dict(l=60, r=60, t=40, b=40), plot_bgcolor="white")
    return figure


around = graph_figure(neighbours(result, "ACC0162"))   # в Streamlit: st.plotly_chart(around)
```

## `case_frames(result, case_id)`: Play

```python
play = case_frames(result, "D05")
play["nodes"]       # счета с координатами и ролями в этом деле
play["edges"]       # стрелки, как в neighbours
frame = play["frames"][0]
frame["text"]           # "11:52: ACC0158 отправил 476 000 ₸ на ACC0148"
frame["time"], frame["tx_id"], frame["step"]
frame["edge"]           # ("ACC0158", "ACC0148"), стрелка этого шага
frame["active_nodes"]   # счета, до которых деньги уже дошли
frame["active_edges"]   # стрелки, которые уже закрашены
frame["moved"]          # сумма всех переводов к этому шагу
```

Готовый рисунок для Plotly. Функции `arrow` и `node_color` и цвета возьмите из примера выше:

```python
def play_figure(play):
    if not play["nodes"]:   # дела нет: пустой рисунок вместо ошибки
        return go.Figure()
    places = {node["id"]: (node["x"], node["y"]) for node in play["nodes"]}
    xs, ys = [p[0] for p in places.values()], [p[1] for p in places.values()]
    names = [f"{node['id']}<br>{node['role']}" for node in play["nodes"]]
    label_at = [node["label_at"] for node in play["nodes"]]

    def picture(active_nodes, active_edges):
        lines = []
        for edge in play["edges"]:
            color = RED if (edge["source"], edge["target"]) in active_edges else GREY
            lines.append(arrow(places[edge["source"]], places[edge["target"]], color))
        colors = [node_color(node) if node["id"] in active_nodes else GREY for node in play["nodes"]]
        lines.append(go.Scatter(
            x=xs, y=ys, mode="markers+text", text=names, textposition=label_at, showlegend=False,
            cliponaxis=False, marker=dict(size=26, color=colors)))
        return lines

    frames = [go.Frame(name="0", data=picture([], []))]
    frames += [go.Frame(name=str(f["step"]), data=picture(f["active_nodes"], f["active_edges"]))
               for f in play["frames"]]
    several_days = play["frames"][0]["time"].date() != play["frames"][-1]["time"].date()
    when = "%d.%m %H:%M" if several_days else "%H:%M"   # «22.11 13:56», если дело дольше суток
    labels = ["старт"] + [f["time"].strftime(when) for f in play["frames"]]
    figure = go.Figure(data=frames[0].data, frames=frames)
    figure.update_xaxes(visible=False, range=[min(xs) - 0.6, max(xs) + 0.6])
    figure.update_yaxes(visible=False, range=[min(ys) - 0.7, max(ys) + 0.7])
    figure.update_layout(
        height=max(480, 50 * len(set(ys))), margin=dict(l=60, r=60, t=40, b=20), plot_bgcolor="white",
        updatemenus=[dict(type="buttons", direction="left", x=0, y=-0.05, buttons=[
            dict(label="Play", method="animate", args=[None, dict(frame=dict(duration=900), fromcurrent=True)]),
            dict(label="Пауза", method="animate", args=[[None], dict(mode="immediate")])])],
        sliders=[dict(x=0.2, len=0.8, y=-0.02, steps=[
            dict(label=label, method="animate", args=[[str(i)], dict(mode="immediate")])
            for i, label in enumerate(labels)])])
    return figure


figure = play_figure(play)   # в Streamlit: st.plotly_chart(figure)
```

Серый кружок это счёт, до которого деньги ещё не дошли. Дальше цвет говорит об уровне риска, а роль всегда
подписана словом, поэтому рисунок понятен и тем, кто плохо различает цвета.

## Что обязательно должно быть на экране

- Фраза «Оценка — подсказка. Решение принимает человек».
- Кнопка «Отметить для проверки». Слов «виновен», «мошенник» и «заблокировать» на экране быть не должно.

## Бонусы

Тоже импортируем из `tracelite.api`.

### Качество: `check_quality(file, known=None)` → `Quality`

Файл как обычный, но с колонкой `label`: 1 для операций из схем, 0 для обычных.

```python
from tracelite.api import check_quality

quality = check_quality("data/quality_demo.csv")
if quality.ok:
    print(quality.found, "из", quality.marked)     # 68 из 80
    print(quality.recall, quality.precision)       # 0.85 0.971
    quality.missed                                 # таблица пропусков, 12 строк
    quality.false_alarms                           # таблица ложных тревог, 2 строки
```

Если `ok` равно `False`, покажите `quality.errors`, а пропущенные строки лежат в `quality.skipped`. `recall` и `precision` бывают `None`, когда делить не на что:
покажите «не посчитать», а не 0%. Подпишите, что этот файл мы придумали сами.

Часть проверочного файла может повторять выписку, на которой мы писали правила. Передайте её в `known`, и функция посчитает
ещё раз без повторов. Сравниваются все колонки, кроме номера операции.

```python
quality = check_quality("data/quality_demo.csv", known="data/transactions.csv")
quality.repeated, quality.rows                     # 895 из 1062
quality.fresh.found, quality.fresh.marked          # 66 из 80
len(quality.fresh.false_alarms)                    # 3
```

Если повторов нет или кроме них ничего нет, `quality.fresh` равно `None`.

### Группы: `account_groups(result)`

Номер группы каждого счёта уже есть в `result.accounts["group_id"]`, по нему удобно красить граф.
Эта функция даёт сводку по группам:

```python
from tracelite.api import account_groups

groups = account_groups(result)    # 13 групп, самая большая первой
groups[0]   # {"group_id", "size", "accounts", "top_account", "top_score", "high_accounts", "case_ids"}
```

Пишите «тесно связаны», а не «сообщники».

### Отчёт: байты для `st.download_button`

```python
from tracelite.api import account_csv, account_pdf, case_pdf

pdf = account_pdf(result, "ACC0188")
table = account_csv(result, "ACC0188")
dossier = case_pdf(result, "D05")
# st.download_button("Скачать PDF", pdf, "ACC0188.pdf", "application/pdf")
```

В досье можно добавить след в крипту и справку: `case_pdf(result, case_id, links, answer)`.
Справка должна быть о счёте из этого дела, иначе будет `ValueError`: проверьте `answer.account in case["accounts"]`.

### ИИ-следователь: `explain(result, account)` и `ask(result, account, question)` → `Answer`

```python
from tracelite.api import ask, explain

answer = explain(result, "ACC0162")
answer = ask(result, "ACC0162", "Куда ушли деньги?")
answer.text     # сам ответ
answer.label    # подпись под ответом, показывать обязательно. Какие бывают, смотрите ниже
answer.source   # "model": текст написала модель, "template": текст написала программа
answer.note     # пояснение: «Тема вопроса: куда деньги.», «ИИ не запущен.» Можно мелко, но рядом с ответом
answer.account  # о каком счёте ответ
answer.operations  # ["T000744, 24 ноября 2026, 12:14: ACC0148 отправил 464 900 ₸ на ACC0162; оценка 100", ...]
```

| `answer.label` | Когда |
|---|---|
| «Черновик для аналитика» | «Объясни» у счёта с высоким риском: текст написала модель, программа его проверила |
| «Тему вопроса определил ИИ, ответ собрала программа» | ответ на вопрос, который программа сама не узнала |
| «Ответ программы, без ИИ» | готовый вопрос с кнопки, тема из списка или очевидный вопрос («Есть ли тут кольцо?») |
| «Шаблон, без ИИ» | «Объясни» при среднем и низком риске, вопрос о вине или с номером операции, счёта или дела, ИИ не запущен |

**`answer.note` у ответа на вопрос тоже показывайте:** там написано, как понят вопрос («Тема вопроса: ночь.»).
На 69 новых вопросах тема была не та в 4, и по этой строке человек сразу увидит, что ответ о другом.
Там же написано, какие личные данные программа убрала до отправки в ИИ: «До отправки в ИИ скрыто: имя, телефон.»
Телефоны, почту, ИИН и карты она узнаёт по виду, частые имена по списку, а слова не из словаря прячет все:
«скрыто: незнакомые слова». Пройти может только имя, которое само обычное слово. Предупредите об этом рядом с полем вопроса.

**Строки `answer.operations` показывайте всегда.** В «Объясни» модель может ошибиться так, что проверка этого
не заметит. Поэтому сразу под её словами должно стоять то, что посчитала программа об операциях из ответа.
Если всё уже сказано в самом ответе, список пустой. В досье эти строки печатаются сами.

На ноутбуке без видеокарты «Объясни» идёт примерно 50 секунд, с двумя попытками до 101, а ответ на вопрос
сразу или около 4 секунд, первый до 20. Вызывайте только по кнопке и внутри `st.spinner("Думаю…")`.
Ответ сохраните в `st.session_state`, иначе Streamlit спросит модель заново при каждом клике. Ключ это счёт
вместе с вопросом: если хранить один общий ответ, после смены дела на экране останется справка о чужом счёте.

```
# account и question выбраны на экране
answers = st.session_state.setdefault("answers", {})
if st.button("Спросить ИИ"):
    with st.spinner("Думаю…"):
        answers[account, question] = ask(result, account, question)
answer = answers.get((account, question))      # для другого счёта или вопроса тут будет None
if answer:
    st.caption(answer.label)
    st.write(answer.text.replace("\n", "  \n"))   # два пробела, чтобы строки ответа не слиплись в одну
    st.caption(answer.note)
    if answer.operations:
        st.markdown("**Операции из ответа (посчитано программой)**")
        for line in answer.operations:
            st.write(line)
st.download_button("Досье", case_pdf(result, case["id"], links, answer), f"{case['id']}.pdf")
```

**Прогрев.** Вызовите `warm_up()` в начале `app.py`. Она загружает модель в фоне и сразу возвращается, ошибок не
показывает. Повторный вызов ничего не запускает, поэтому её можно вызывать при каждом обновлении экрана.

**Кнопки с готовыми вопросами и выбор темы.** Модель тут не нужна, ответ приходит сразу и работает без Ollama:

```python
from tracelite.api import READY_QUESTIONS, TOPIC_NAMES, answer_topic, warm_up

warm_up()
for question, topic in READY_QUESTIONS.items():      # «Куда ушли деньги?» -> «куда деньги», всего 8
    answer = answer_topic(result, "ACC0162", topic)  # label «Ответ программы, без ИИ»
TOPIC_NAMES       # список тем: если ИИ понял вопрос не так, человек выберет тему сам
```

Неизвестная тема даёт `ValueError`. Если человек сам напишет готовый вопрос, `ask` тоже ответит сразу.

Когда загрузили новый файл, старые ответы больше не подходят: `st.session_state.pop("answers", None)`.

### Крипто: `load_crypto(file)`, `link_wallets(result, df)`, `add_wallets(play, links)`

```python
from tracelite.api import add_wallets, link_wallets, load_crypto

crypto = load_crypto("data/crypto_demo.csv")       # такой же LoadResult, как у load_csv
links = link_wallets(result, crypto.df)            # 5 связей
links[0]["text"]        # «Вероятная связь: через 85 минут после того, как на ACC0055 пришло ...»
links[0]["ambiguous"]   # True, если подходит не один вариант: покажите все

play = case_frames(result, links[0]["case_id"])
play = add_wallets(play, [link for link in links if link["case_id"] == links[0]["case_id"]])
figure = play_figure(play)
```

У кошелька `role` равно `кошелёк`, а `score` и `level` равны `None`. Стрелка к кошельку в Play остаётся серой.
Ещё в связи есть `case_id`, `account`, `amount`, `wallet`, `crypto_tx_id`, `crypto_amount`, `time`, `minutes`, `share`.

### Ошибки

`account_pdf`, `account_csv`, `explain` и `ask` с неизвестным счётом, а `case_pdf` с неизвестным делом
или со справкой о счёте не из этого дела выдают `ValueError` с понятным текстом.
Если выбирать счёт и дело из списка, такого не случится.
