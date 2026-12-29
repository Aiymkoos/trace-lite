"""Простой «лист бумаги» поверх matplotlib: пишет сверху вниз и сам начинает новую страницу."""
import io
import re
from functools import lru_cache

# matplotlib подключаем внутри функций: он грузится больше секунды, а нужен только для PDF.

WIDTH, HEIGHT = 8.27, 11.69          # A4 в дюймах
LEFT, RIGHT = 0.7, WIDTH - 0.7       # поля
TOP, BOTTOM = HEIGHT - 0.7, 0.8
TABLE_SIZE = 8                       # размер шрифта в таблицах
CELL_GAP = 0.1                       # пустое место между колонками, дюймы
LINE = 1.5                           # расстояние между строками в долях от размера шрифта
DARK, GREY, PALE = "#1f2a33", "#6b7780", "#d5dbe0"


class Sheet:
    def __init__(self, footer):
        self.footer = footer
        self.pages = []
        self.new_page()

    def new_page(self):
        # Figure без pyplot: pyplot хранит общее состояние, а Streamlit обслуживает людей параллельно.
        from matplotlib.figure import Figure
        self.page = Figure(figsize=(WIDTH, HEIGHT))
        self.pages.append(self.page)
        self.y = TOP

    def need(self, height):
        """Если до низа страницы не хватает места, открывает новую."""
        if self.y - height < BOTTOM:
            self.new_page()

    def put(self, x, y, text, size=10, color=DARK, bold=False, align="left"):
        # parse_math=False: иначе знак $ в названии счёта matplotlib примет за формулу.
        self.page.text(x / WIDTH, y / HEIGHT, text, size=size, color=color, ha=align, va="top",
                       weight="bold" if bold else "normal", parse_math=False)

    def text(self, text, size=10, color=DARK, bold=False, indent=0.0):
        """Абзац с переносом по словам."""
        step = size * LINE / 72
        for line in split_lines(text, RIGHT - LEFT - indent, size, bold):
            self.need(step)
            self.put(LEFT + indent, self.y, line, size, color, bold)
            self.y -= step

    def heading(self, text):
        self.need(1.0)  # заголовок не должен остаться один внизу страницы
        self.y -= 0.18
        self.text(text, size=12, bold=True)
        self.y -= 0.04

    def bullets(self, texts):
        for text in texts:
            self.need(0.22)
            self.put(LEFT, self.y, "•")
            self.text(text, indent=0.18)

    def picture(self, height):
        """Место под рисунок во всю ширину. Возвращает оси matplotlib."""
        self.need(height)
        self.y -= height
        axes = self.page.add_axes([LEFT / WIDTH, self.y / HEIGHT, (RIGHT - LEFT) / WIDTH, height / HEIGHT])
        axes.axis("off")
        self.y -= 0.1
        return axes

    def table(self, header, rows, widths, right=()):
        """widths: ширина колонок в дюймах. right: номера колонок, прижатых вправо (суммы)."""
        self.need(0.8)
        self.table_row(header, widths, right, bold=True)
        for row in rows:
            if self.y - self.row_height(row, widths) < BOTTOM:
                self.new_page()
                self.table_row(header, widths, right, bold=True)  # шапка повторяется на каждой странице
            self.table_row(row, widths, right)

    def row_height(self, cells, widths, bold=False):
        lines = max(len(cell_lines(cell, width, bold)) for cell, width in zip(cells, widths))
        return 0.23 + 0.15 * (lines - 1)

    def table_row(self, cells, widths, right, bold=False):
        x = LEFT
        for number, (cell, width) in enumerate(zip(cells, widths)):
            for n, text in enumerate(cell_lines(cell, width, bold)):
                if number in right:
                    self.put(x + width - 0.1, self.y - 0.15 * n, text, TABLE_SIZE, bold=bold, align="right")
                else:
                    self.put(x, self.y - 0.15 * n, text, TABLE_SIZE, bold=bold)
            x += width
        self.y -= self.row_height(cells, widths, bold)
        from matplotlib.lines import Line2D
        line = [(self.y + 0.06) / HEIGHT] * 2
        self.page.add_artist(Line2D([LEFT / WIDTH, RIGHT / WIDTH], line, linewidth=0.6,
                                    color=DARK if bold else PALE))

    def to_pdf(self):
        for number, page in enumerate(self.pages, start=1):
            page.text(LEFT / WIDTH, 0.45 / HEIGHT, self.footer, size=8, color=GREY, parse_math=False)
            page.text(RIGHT / WIDTH, 0.45 / HEIGHT, f"Страница {number} из {len(self.pages)}",
                      size=8, color=GREY, ha="right")
        from matplotlib import rc_context
        from matplotlib.backends.backend_pdf import PdfPages
        buffer = io.BytesIO()
        with rc_context({"pdf.fonttype": 42}):  # 42: текст в PDF можно выделить и скопировать
            with PdfPages(buffer) as pdf:
                for page in self.pages:
                    pdf.savefig(page)
        return buffer.getvalue()


# ---------- Перенос строк ----------

def cell_lines(cell, width, bold=False):
    """Длинный текст в ячейке переносится, но не больше чем на три строки.

    Если в ячейке два значения с новой строки (отправитель и получатель), то по три строки на каждое.
    """
    result = []
    for part in str(cell).split("\n"):
        lines = split_lines(part, width - CELL_GAP, TABLE_SIZE, bold)
        result += lines if len(lines) <= 3 else [*lines[:2], lines[2][:-1] + "…"]
    return result


def split_lines(text, width, size, bold=False):
    """Делит текст на строки не шире width дюймов. Суммы не рвёт, слишком длинное слово режет."""
    space = width * 72 / size  # ширина строки в размерах шрифта
    lines = []
    for paragraph in keep_sums_whole(text).splitlines() or [""]:
        line = ""
        for word in paragraph.split(" "):
            longer = f"{line} {word}" if line else word
            if text_width(longer, bold) <= space:
                line = longer
                continue
            if line:
                lines.append(line)
            *full, line = cut_word(word, space, bold)
            lines += full
        lines.append(line)
    return lines


def cut_word(word, space, bold):
    """Номер счёта из 20 знаков шире колонки: режем его на куски, чтобы он не наехал на соседнюю."""
    pieces = [""]
    for letter in word:
        if pieces[-1] and text_width(pieces[-1] + letter, bold) > space:
            pieces.append("")
        pieces[-1] += letter
    return pieces


def keep_sums_whole(text):
    """Ставит неразрывный пробел внутри «498 600 ₸», иначе сумма разорвётся между строками."""
    return re.sub(r"(?<=\d) (?=\d{3}(?!\d)|₸)", "\u00a0", text)


def text_width(text, bold=False):
    return sum(letter_width(letter, bold) for letter in text)


@lru_cache(maxsize=None)
def letter_width(letter, bold):
    """Ширина буквы в долях от размера шрифта. Берём из самого шрифта, на глаз получается неточно."""
    from matplotlib.font_manager import FontProperties, findfont, get_font
    font = get_font(findfont(FontProperties(weight="bold" if bold else "normal")))
    font.set_size(100, 72)
    return font.load_char(ord(letter)).linearHoriAdvance / 65536 / 100
