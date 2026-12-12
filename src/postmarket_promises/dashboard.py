"""Render the results as a macro-free Excel dashboard with native charts.

Every figure shown is a formula pointing at the "Datos" sheet, so the workbook can be audited.
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell

BLACK, WHITE, GRID = "#000000", "#FFFFFF", "#D4D4D8"
CRIMSON, COBALT, EMERALD, PLUM = "#C4122F", "#1D4FC4", "#00916E", "#8E3B9E"
DISPLAY, BODY = "Arial Black", "Arial"
PCT = '0 %'
MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre")
TYPES = {
    "Pediatric Research Equity Act": "Pediátricos",
    "Accelerated Approval": "Aprobación acelerada",
    "506B PMC": "Compromisos acordados",
    "505 (o)(3)": "Seguridad",
    "Animal Efficacy": "Eficacia en animales",
}
STATUSES = {
    "Delayed": "Retrasado", "Ongoing": "En curso", "Pending": "Pendiente", "Fulfilled": "Cumplido",
    "Submitted": "Entregado, en revisión", "Released": "Liberado", "Terminated": "Cancelado sin informe",
}
TERMS = {
    "Pediatric Research Equity Act": "Pediátrico (frente a seguridad)",
    "Accelerated Approval": "Aprobación acelerada (frente a seguridad)",
    "506B PMC": "Compromiso acordado (frente a seguridad)",
    "Per 5 years left": "Por cada 5 años más de plazo",
    "CDER": "Fármacos (CDER) frente a biológicos (CBER)",
}
SPELLING = {  # only where capitalizing the key would misspell the company
    "abbvie": "AbbVie", "astrazeneca": "AstraZeneca", "bristol myers squibb": "Bristol Myers Squibb",
    "glaxosmithkline": "GlaxoSmithKline", "merck sharp": "Merck Sharp & Dohme", "modernatx": "ModernaTX",
    "springworks therapeutics": "SpringWorks Therapeutics", "ucb": "UCB", "legacy sezc": "Legacy Pharma",
}


def company(key: str) -> str:
    return SPELLING.get(key, key.title())


def spanish(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.day} de {MONTHS[d.month - 1]} de {d.year}"


def whole(share: float) -> int:
    """Percentage rounded half up, matching how Excel displays it."""
    return int(share * 100 + 0.5)


def decimal(value: float, places: int = 2) -> str:
    return f"{value:.{places}f}".replace(".", ",")


def thousands(value: int) -> str:
    return f"{value:,}".replace(",", " ") if value >= 10_000 else str(value)


class Book:
    """Thin layer over xlsxwriter: cached formats, hard-shadow panels and linked cells."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        # Text is never promoted to formulas or links, which blocks spreadsheet injection.
        self.wb = xlsxwriter.Workbook(path, {"strings_to_formulas": False, "strings_to_urls": False,
                                             "strings_to_numbers": False})
        self._formats = {}

    def fmt(self, **props):
        props = {"font_name": BODY, "font_size": 11, "valign": "vcenter"} | props
        key = tuple(sorted(props.items()))
        if key not in self._formats:
            self._formats[key] = self.wb.add_format(props)
        return self._formats[key]

    def sheet(self, name: str, columns: list[int], tab: str):
        ws = self.wb.add_worksheet(name)
        ws.hide_gridlines(2)
        ws.set_tab_color(tab)
        for i, width in enumerate(columns):
            ws.set_column_pixels(i, i, width)
        ws.set_landscape()
        ws.set_paper(9)
        ws.fit_to_pages(1, 1)
        ws.set_margins(0.3, 0.3, 0.3, 0.3)
        return ws

    def panel(self, ws, r0: int, c0: int, r1: int, c1: int, fill: str = WHITE) -> None:
        """Thick-bordered block with a flat offset shadow on column c1+1 and row r1+1."""
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                edges = {side: 5 for side, on in (("top", r == r0), ("bottom", r == r1),
                                                  ("left", c == c0), ("right", c == c1)) if on}
                ws.write_blank(r, c, None, self.fmt(bg_color=fill, **edges))
        shadow = self.fmt(bg_color=BLACK)
        for r in range(r0 + 1, r1 + 2):
            ws.write_blank(r, c1 + 1, None, shadow)
        for c in range(c0 + 1, c1 + 2):
            ws.write_blank(r1 + 1, c, None, shadow)

    def put(self, ws, r0: int, c0: int, r1: int, c1: int, value, *, link: tuple | None = None, **props):
        """Write text, or a formula to a Datos cell (link = (formula, cached value)), merging if needed."""
        fmt = self.fmt(**props)
        if (r0, c0) != (r1, c1):
            ws.merge_range(r0, c0, r1, c1, "", fmt)
        if link:
            ws.write_formula(r0, c0, link[0], fmt, link[1])
        elif isinstance(value, str):
            ws.write_string(r0, c0, value, fmt)
        else:
            ws.write_number(r0, c0, value, fmt)


class DataSheet:
    """The single place where numbers are stored; everything else links here."""

    def __init__(self, book: Book):
        self.book, self.row, self.cells, self.ranges = book, 0, {}, {}
        self.ws = None

    def create(self) -> None:
        self.ws = self.book.sheet("Datos", [430] + [120] * 10, BLACK)
        self.book.put(self.ws, 0, 0, 0, 9, "Datos que alimentan el dashboard. Porcentajes guardados como fracciones.",
                      bold=True, font_size=12)
        self.row = 2

    def table(self, name: str, headers: list[str], rows: list[list]) -> None:
        head = self.book.fmt(bold=True, font_color=WHITE, bg_color=BLACK, border=1, text_wrap=True)
        for c, text in enumerate(headers):
            self.ws.write_string(self.row, c, text, head)
        first = self.row + 1
        for r, row in enumerate(rows, start=first):
            for c, value in enumerate(row):
                number = isinstance(value, (int, float))
                cell = self.book.fmt(border=1, num_format="0.0000" if isinstance(value, float) else "#,##0")
                (self.ws.write_number if number else self.ws.write_string)(r, c, value, cell)
                self.cells[name, row[0], c] = (f"=Datos!{xl_rowcol_to_cell(r, c, True, True)}", value)
        self.ranges[name] = (first, first + len(rows) - 1)
        self.row = first + len(rows) + 1

    def link(self, name: str, key, column: int) -> tuple:
        return self.cells[name, key, column]

    def ref(self, name: str, column: int, first: int | None = None, last: int | None = None) -> list:
        start, end = self.ranges[name]
        return ["Datos", start if first is None else start + first, column,
                end if last is None else start + last, column]


def finish(chart, size: tuple[int, int]) -> None:
    chart.set_chartarea({"border": {"none": True}, "fill": {"color": WHITE}})
    chart.set_plotarea({"fill": {"none": True}})
    chart.set_size({"width": size[0], "height": size[1]})


def axis_font(size: int = 10, bold: bool = False) -> dict:
    return {"name": BODY, "size": size, "bold": bold, "color": BLACK}


def column_chart(book: Book, data: DataSheet, size: tuple[int, int]):
    """Owed studies by year of their first deadline, stacked by the status FDA gives them."""
    chart = book.wb.add_chart({"type": "column", "subtype": "stacked"})
    for i, (name, color) in enumerate((("Retrasado o cancelado", CRIMSON), ("En plazo, según la FDA", WHITE)), start=1):
        chart.add_series({"name": name, "categories": data.ref("calendario", 0), "values": data.ref("calendario", i),
                          "fill": {"color": color}, "border": {"color": BLACK, "width": 2}, "gap": 25})
    chart.set_x_axis({"name": "Año de la primera fecha límite", "name_font": axis_font(11), "num_font": axis_font(),
                      "line": {"color": BLACK, "width": 2.5}, "major_tick_mark": "none"})
    chart.set_y_axis({"name": "Estudios", "name_font": axis_font(11), "num_font": axis_font(), "num_format": "#,##0",
                      "line": {"none": True}, "major_tick_mark": "none", "min": 0,
                      "major_gridlines": {"visible": True, "line": {"color": GRID, "width": 0.75}}})
    chart.set_legend({"position": "top", "font": axis_font(11, bold=True)})
    finish(chart, size)
    return chart


def bar_chart(book: Book, data: DataSheet, name: str, column: int, colors: list[str], number: str, top: float,
              size: tuple[int, int], errors: tuple[list[float], list[float]] | None = None, last: int | None = None):
    """Horizontal bars, one color per row, with the value inside the base or at the end."""
    chart = book.wb.add_chart({"type": "bar"})
    series = {
        "name": name, "gap": 45,
        "categories": data.ref(name, 0, last=last), "values": data.ref(name, column, last=last),
        "fill": {"color": WHITE}, "border": {"color": BLACK, "width": 2.25},
        "points": [{"fill": {"color": c}, "border": {"color": BLACK, "width": 2.25}} for c in colors],
        "data_labels": {"value": True, "position": "inside_base" if errors else "outside_end",
                        "num_format": number, "font": axis_font(11, bold=True)},
    }
    if errors:
        series["data_labels"]["custom"] = [
            {"font": axis_font(11, bold=True) | {"color": WHITE if c in (CRIMSON, COBALT, PLUM) else BLACK}}
            for c in colors]
        series["x_error_bars"] = {"type": "custom", "end_style": 0, "line": {"color": BLACK, "width": 2.5},
                                  "minus_values": errors[0], "plus_values": errors[1]}
    chart.add_series(series)
    chart.set_y_axis({"reverse": True, "num_font": axis_font(11, bold=True),
                      "line": {"color": BLACK, "width": 2.5}, "major_tick_mark": "none"})
    chart.set_x_axis({"visible": False, "min": 0, "max": top, "major_gridlines": {"visible": False}})
    chart.set_legend({"none": True})
    finish(chart, size)
    return chart


def fill_data(data: DataSheet, res: dict) -> dict[str, list[list]]:
    data.create()
    o, child = res["overview"], res["pediatric"]
    data.table("indicadores", ["Indicador", "Valor", "IC 95 % inf.", "IC 95 % sup."], [
        ["Sin informe y con la primera fecha límite pasada", res["past_first_share"], *res["past_first_ci"]],
        ["Retrasados o cancelados, según la FDA", res["late_status_share"], *res["late_status_ci"]],
        ["Pediátricos vencidos, según la primera fecha conocida", child["first_share"], *child["first_ci"]],
        ["Pediátricos vencidos, según la fecha publicada hoy", child["published_share"], *child["published_ci"]],
        ["Vencidos hace más de 5 años", o["over_5_years"]], ["Vencidos hace más de 1 año", o["over_1_year"]],
        ["Mediana de años desde la primera fecha límite", res["median_years_past"]],
        ["Estudios en la base", o["studies"]], ["Estudios sin informe final", o["owed"]],
        ["Con fecha límite", o["with_deadline"]], ["Laboratorios", o["companies"]],
        ["Diferencia entre laboratorios frente a la esperable por azar", res["company_effect"]["observed_over_chance"]],
        ["Laboratorios que reúnen la mitad de los retrasos", res["concentration"]["companies_half_late"]],
        ["Laboratorios que reúnen la mitad de los estudios", res["concentration"]["companies_half_owed"]],
    ])
    years = res["timeline"]
    ends = {years[0]["year"]: "≤{}", years[-1]["year"]: "≥{}"}
    tables = {
        "calendario": [[ends.get(r["year"], "{}").format(r["year"]), r["late"], r["on_time"]] for r in years],
        "tipos": [[TYPES[r["type"]], r["first_share"], r["first_low"], r["first_high"], r["published_share"],
                   r["past_first"], r["with_deadline"], r["late_share"], r["studies"]] for r in res["types"]],
        "fechas": [["Fecha que la FDA muestra hoy", child["published_share"]],
                   ["Primera fecha conocida", child["first_share"]],
                   ["Si todas las prórrogas sin fecha original también vencieron", child["ceiling"]]],
        "laboratorios": [[company(r["company_key"]), r["late_share"], r["late"], r["studies"], r["past_first"],
                          r["products"]] for r in res["companies"]],
        "antiguos": [[r["study_id"], r["product"], company(r["company_key"]), TYPES[r["type"]],
                      spanish(r["first_due"]), r["years_past"]] for r in res["oldest"]],
        "ajuste_antes": [[TERMS[r["term"]], r["or"], r["low"], r["high"]] for r in res["adjusted_before_deadline"]],
        "ajuste_todos": [[TERMS[r["term"]], r["or"], r["low"], r["high"]] for r in res["adjusted_all"]],
        "criterios": [["Primera fecha conocida (criterio principal)", res["past_first_share"]],
                      ["Primera fecha conocida, con 6 meses de margen", res["grace_share"]],
                      ["Fecha publicada hoy", res["past_published_share"]]],
        "estados": [[STATUSES[r["status"]], r["studies"], r["studies"] / o["studies"]] for r in res["statuses"]],
    }
    adjusted_headers = ["Característica", "Razón de momios", "IC 95 % inf.", "IC 95 % sup."]
    headers = {
        "calendario": ["Primera fecha límite", "Retrasado o cancelado", "En plazo, según la FDA"],
        "tipos": ["Tipo", "Vencidos", "IC 95 % inf.", "IC 95 % sup.", "Vencidos con la fecha publicada", "N.º vencidos",
                  "Con fecha", "Retrasados según la FDA", "Estudios"],
        "fechas": ["Fecha usada (estudios pediátricos)", "Vencidos"],
        "laboratorios": ["Laboratorio", "Retrasados", "N.º retrasados", "Estudios", "Vencidos", "Productos"],
        "antiguos": ["Estudio", "Producto", "Laboratorio", "Tipo", "Primera fecha límite", "Años desde entonces"],
        "ajuste_antes": adjusted_headers, "ajuste_todos": adjusted_headers,
        "criterios": ["Criterio", "Vencidos"], "estados": ["Estado", "Estudios", "Parte del total"],
    }
    for name, rows in tables.items():
        data.table(name, headers[name], rows)
    return tables


def header(book: Book, ws, c1: int, title: str, text: str) -> None:
    for row, height in enumerate((18, 14, 54, 50, 14, 26)):
        ws.set_row_pixels(row, height)
    for r in (1, 4):
        book.put(ws, r, 1, r, c1, "", bg_color=BLACK)
    for r in (2, 3):
        ws.write_blank(r, 1, None, book.fmt(bg_color=BLACK))
    book.put(ws, 2, 2, 2, c1, title, font_name=DISPLAY, font_size=26, font_color=WHITE, bg_color=BLACK)
    book.put(ws, 3, 2, 3, c1, text, font_size=12, font_color=WHITE, bg_color=BLACK, text_wrap=True,
             valign="top")


def rows_px(ws, start: int, heights) -> None:
    for row, height in enumerate(heights, start=start):
        ws.set_row_pixels(row, height)


def summary_sheet(book: Book, ws, data: DataSheet, res: dict, tables: dict) -> None:
    last = 22
    o, child = res["overview"], res["pediatric"]
    header(book, ws, last, "Aprobado, con estudios pendientes",
           "Estudios que los laboratorios deben a la FDA después de aprobarse un medicamento y cuyo informe final no "
           f"ha llegado.\nBase pública de la FDA, publicación del {spanish(res['release'])}.")
    cards = [
        (CRIMSON, WHITE, "Primera fecha límite vencida", "Sin informe y con la primera fecha límite pasada", PCT,
         f"De {thousands(o['with_deadline'])} estudios sin informe final"),
        (COBALT, WHITE, "Retrasados, según la FDA", "Retrasados o cancelados, según la FDA", PCT,
         f"Incluye {o['late_before_deadline']} que aún no llegan a su fecha final"),
        (PLUM, WHITE, "Pediátricos vencidos", "Pediátricos vencidos, según la primera fecha conocida", PCT,
         f"Con la fecha que la FDA muestra hoy serían {whole(child['published_share'])} %"),
        (EMERALD, BLACK, "Vencidos hace más de 5 años", "Vencidos hace más de 5 años", "#,##0",
         f"El más antiguo debía entregarse en {res['oldest'][0]['first_due'][:4]}"),
    ]
    rows_px(ws, 6, (10, 26, 62, 40, 10, 10, 24))
    for i, (fill, ink, label, key, number, note) in enumerate(cards):
        c0 = 1 + 6 * i
        book.panel(ws, 6, c0, 10, c0 + 3, fill)
        style = {"font_color": ink, "bg_color": fill, "right": 5}
        book.put(ws, 7, c0 + 1, 7, c0 + 3, label, bold=True, font_size=12, **style)
        book.put(ws, 8, c0 + 1, 8, c0 + 3, None, link=data.link("indicadores", key, 1), num_format=number,
                 font_name=DISPLAY, font_size=34, align="left", **style)
        book.put(ws, 9, c0 + 1, 9, c0 + 3, note, text_wrap=True, valign="top", **style)

    rows_px(ws, 13, (10, 36, 24, *[27] * 12, 10, 10, 24))
    book.panel(ws, 13, 1, 28, 16)
    book.put(ws, 14, 2, 14, 16, "Lo vencido se acumula desde hace años", font_name=DISPLAY, font_size=16,
             right=5)
    book.put(ws, 15, 2, 15, 16, "Estudios sin informe final, según el año de su primera fecha límite. Base de "
             f"{MONTHS[int(res['release'][5:7]) - 1]} de {res['release'][:4]}", right=5)
    ws.insert_chart(16, 2, column_chart(book, data, (850, 322)), {
        "object_position": 1, "description": "Estudios sin informe por año límite: " + "; ".join(
            f"{r[0]}: {r[1] + r[2]}" for r in tables["calendario"])})
    style = {"font_color": WHITE, "bg_color": CRIMSON, "right": 5}
    book.panel(ws, 13, 19, 28, 22, CRIMSON)
    book.put(ws, 14, 20, 15, 22, "Cómo leerlo", font_name=DISPLAY, font_size=16, **style)
    book.put(ws, 16, 20, 17, 22, f"{decimal(res['median_years_past'], 1)} años", font_name=DISPLAY, font_size=24,
             align="left", **style)
    book.put(ws, 18, 20, 19, 22, "lleva vencida la mitad de los estudios fuera de fecha, como mínimo.", font_size=12,
             text_wrap=True, valign="top", **style)
    book.put(ws, 20, 20, 23, 22, "La FDA puede dar prórrogas. Vencido significa que pasó la primera fecha, no que "
             "haya incumplimiento legal.", text_wrap=True, valign="top", **style)
    book.put(ws, 24, 20, 27, 22, "La FDA retira los estudios cerrados al cabo de un año. Por eso aquí no se puede "
             "calcular qué parte se cumple en total.", text_wrap=True, valign="top", **style)

    rows_px(ws, 31, (10, 36, 40, *[32] * 8, 62, 10, 10, 24))
    types, dates = tables["tipos"], tables["fechas"]
    blocks = [
        (1, "Los pediátricos van más atrasados",
         "Estudios sin informe final cuya primera fecha límite ya pasó, según el tipo de obligación",
         bar_chart(book, data, "tipos", 1, [PLUM] + [WHITE] * (len(types) - 1), PCT, 0.5, (555, 254),
                   ([r[1] - r[2] for r in types], [r[3] - r[1] for r in types])),
         "Los de aprobación acelerada deben confirmar que el fármaco funciona. Son pocos "
         f"({next(r['with_deadline'] for r in res['types'] if r['type'] == 'Accelerated Approval')}), y su intervalo "
         "es amplio. Línea: IC 95 %.",
         ", ".join(f"{r[0]}: {whole(r[1])} %" for r in types)),
        (13, "La prórroga borra la fecha original",
         "Estudios pediátricos vencidos, según la fecha límite que se use",
         bar_chart(book, data, "fechas", 1, [WHITE, PLUM], PCT, 0.5, (555, 254), last=1),
         "Al conceder una prórroga pediátrica, la FDA sustituye la fecha original. Suele quedar solo en las notas: "
         f"se recuperó en {child['recovered']} de {child['extended']} prórrogas.",
         ", ".join(f"{r[0]}: {whole(r[1])} %" for r in dates[:2])),
    ]
    for c0, title, subtitle, chart, note, text in blocks:
        book.panel(ws, 31, c0, 43, c0 + 9)
        book.put(ws, 32, c0 + 1, 32, c0 + 9, title, font_name=DISPLAY, font_size=16, right=5)
        book.put(ws, 33, c0 + 1, 33, c0 + 9, subtitle, text_wrap=True, valign="top", right=5)
        book.put(ws, 42, c0 + 1, 42, c0 + 9, note, text_wrap=True, right=5)
        ws.insert_chart(34, c0 + 1, chart, {"object_position": 1, "description": f"{title}. {text}"})

    rows_px(ws, 46, (12, 38, 22, 18, 24, 12, 40))
    for c in range(1, last + 1):
        ws.write_blank(46, c, None, book.fmt(top=5))
    strip = [("Estudios en la base", "estudios en la base"), ("Estudios sin informe final", "sin informe final"),
             ("Con fecha límite", "de ellos, con fecha límite"), ("Laboratorios", "laboratorios")]
    for i, (key, label) in enumerate(strip):
        c0 = 1 + 6 * i
        book.put(ws, 47, c0, 47, c0 + 3, None, link=data.link("indicadores", key, 1), num_format="#,##0",
                 font_name=DISPLAY, font_size=18, align="left")
        book.put(ws, 48, c0, 48, c0 + 3, label, font_size=12)
    book.put(ws, 50, 1, 50, last, "Fuente: Food and Drug Administration (FDA), Postmarketing Requirements and "
             "Commitments. No es consejo clínico ni legal, ni un producto oficial de la FDA.", font_size=10)
    for i, name in enumerate(("Laboratorios", "Más antiguos", "Método", "Datos")):
        c0 = 1 + 6 * i
        fmt = book.fmt(bold=True, font_size=12, border=5, align="center", font_color=BLACK, underline=0)
        ws.merge_range(52, c0, 52, c0 + 3, "", fmt)
        ws.write_url(52, c0, f"internal:'{name}'!A1", fmt, f"Ver {name}")


DETAIL_COLUMNS = [28, 12, 340, *[110] * 6, 12, 10]


def linked_table(book: Book, ws, data: DataSheet, name: str, rows: list[list], row: int, title: str, text: str,
                 headers: list[str], formats: list[str], strong=lambda r: False) -> int:
    """Titled table inside a shadow panel; returns the first free row below it."""
    end = row + len(rows) + 4
    book.panel(ws, row, 1, end, 9)
    rows_px(ws, row, (10, 36, 44, 44, *[26] * len(rows), 10, 10, 22))
    book.put(ws, row + 1, 2, row + 1, 9, title, font_name=DISPLAY, font_size=16, right=5)
    book.put(ws, row + 2, 2, row + 2, 9, text, text_wrap=True, valign="top", right=5)
    for c, label in enumerate(headers):
        align = "left" if c == 0 else "right"
        book.put(ws, row + 3, 2 + c, row + 3, 2 + c, label, bold=True, text_wrap=True, bottom=5, align=align)
        for i, values in enumerate(rows):
            book.put(ws, row + 4 + i, 2 + c, row + 4 + i, 2 + c, None, link=data.link(name, values[0], c),
                     num_format=formats[c], bold=c == 0 or strong(values), align=align,
                     bottom=1 if i < len(rows) - 1 else 0)
    return end + 3


def companies_sheet(book: Book, ws, data: DataSheet, res: dict, tables: dict) -> None:
    header(book, ws, 9, "Laboratorios", "Estudios sin informe final en los laboratorios con al menos 15. "
           "Retrasado es el estado que asigna la FDA.")
    rows, half = tables["laboratorios"], res["concentration"]
    row = linked_table(book, ws, data, "laboratorios", rows, 6, "El retraso cambia mucho de uno a otro",
                       "No es una clasificación de calidad: cuentan los estudios que siguen abiertos, los productos "
                       "comprados a otros laboratorios y su antigüedad.",
                       ["Laboratorio", "Retrasados", "N.º retrasados", "Estudios", "Vencidos", "Productos"],
                       ["@", PCT, "#,##0", "#,##0", "#,##0", "#,##0"])
    book.panel(ws, row, 1, row + 28, 9)
    rows_px(ws, row, (10, 36, *[28] * 26, 10, 10))
    book.put(ws, row + 1, 2, row + 1, 9, "Parte de los estudios con retraso", font_name=DISPLAY, font_size=16, right=5)
    ws.insert_chart(row + 2, 2, bar_chart(book, data, "laboratorios", 1, [COBALT] * len(rows), PCT, 1.15, (980, 700)),
                    {"object_position": 1, "description": "Parte de los estudios con retraso, por laboratorio"})
    book.put(ws, row + 30, 2, row + 30, 9, f"La mitad de los retrasos se reparte entre "
             f"{half['companies_half_late']} laboratorios, y la mitad de los estudios entre "
             f"{half['companies_half_owed']}.", font_size=12)


def oldest_sheet(book: Book, ws, data: DataSheet, tables: dict) -> None:
    c1 = 7
    header(book, ws, c1, "Más antiguos", "Los 15 estudios sin informe final con la primera fecha límite más lejana.")
    rows = tables["antiguos"]
    end = 6 + len(rows) + 3
    book.panel(ws, 6, 1, end, c1)
    rows_px(ws, 6, (10, 34, *[28] * len(rows), 10, 10))
    for c, label in enumerate(("Estudio", "Producto", "Laboratorio", "Tipo", "Primera fecha límite", "Años")):
        align = "right" if c == 5 else "left"
        edge = {"right": 5} if c == 5 else {}
        book.put(ws, 7, 2 + c, 7, 2 + c, label, bold=True, bottom=5, align=align, **edge)
        for i, values in enumerate(rows):
            book.put(ws, 8 + i, 2 + c, 8 + i, 2 + c, None, link=data.link("antiguos", values[0], c), align=align,
                     num_format="0.0" if c == 5 else "@", bold=c == 1, bottom=1 if i < len(rows) - 1 else 0, **edge)


def method_sheet(book: Book, ws, data: DataSheet, res: dict, tables: dict) -> None:
    header(book, ws, 9, "Método", "Cuánto cambian los resultados con otros criterios, y qué tipos de estudio se "
           "retrasan más en igualdad de plazo.")
    row = linked_table(book, ws, data, "criterios", tables["criterios"], 6, "Otros criterios de vencimiento",
                       "Parte de los estudios sin informe final que se considera vencida. La base puede tardar un "
                       "trimestre en reflejar un informe recibido; el margen de 6 meses lo cubre.",
                       ["Criterio", "Vencidos"], ["@", PCT])
    ratio = ["@", "0.00", "0.00", "0.00"]
    names = ["Característica", "Razón de momios", "IC 95 % inf.", "IC 95 % sup."]
    row = linked_table(book, ws, data, "ajuste_antes", tables["ajuste_antes"], row, "Retraso antes de la fecha final",
                       "Regresión logística con errores agrupados por laboratorio, solo con estudios cuya primera "
                       "fecha no ha pasado. Por encima de 1, más retraso. En negrita, intervalos que no incluyen 1.",
                       names, ratio, strong=lambda r: r[2] > 1 or r[3] < 1)
    row = linked_table(book, ws, data, "ajuste_todos", tables["ajuste_todos"], row, "Retraso en todos los abiertos",
                       "El mismo modelo con todos los estudios sin informe. Pesan más los que llevan años abiertos.",
                       names, ratio, strong=lambda r: r[2] > 1 or r[3] < 1)
    linked_table(book, ws, data, "estados", tables["estados"], row, "Estado de todos los estudios",
                 "Cumplidos y liberados son solo los del último año, porque la FDA retira los anteriores.",
                 ["Estado", "Estudios", "Parte del total"], ["@", "#,##0", PCT])


def build(results: dict, path: Path) -> None:
    book = Book(path)
    summary = book.sheet("Resumen", [28] + [12, 88, 88, 88, 10, 18] * 4, CRIMSON)
    companies = book.sheet("Laboratorios", DETAIL_COLUMNS, COBALT)
    oldest = book.sheet("Más antiguos", [28, 12, 110, 340, 250, 190, 200, 80, 10], EMERALD)
    method = book.sheet("Método", DETAIL_COLUMNS, PLUM)
    data = DataSheet(book)
    tables = fill_data(data, results)
    summary_sheet(book, summary, data, results, tables)
    companies_sheet(book, companies, data, results, tables)
    oldest_sheet(book, oldest, data, tables)
    method_sheet(book, method, data, results, tables)
    book.wb.set_properties({"title": "Estudios pendientes con la FDA tras la aprobación",
                            "subject": "Datos de FDA Postmarketing Requirements and Commitments", "author": "",
                            "company": "", "created": datetime.fromisoformat(results["release"])})
    summary.activate()
    book.wb.close()
