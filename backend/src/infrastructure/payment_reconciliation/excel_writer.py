"""
Generador de Excel identico al output del macro v15:
- CONCILIACION: resumen de 3 bloques (cantidades, valores, conciliacion inversa)
- 6 hojas de datos con columnas anotadas
- Phonne / TWS 1 / TW2: hojas pivot (suma de valor por tipo)
- NO CONCILIADOS: tabla detallada con diagnostico y accion
"""

from __future__ import annotations

import io
import logging
from typing import List, Optional

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.formatting.rule import CellIsRule, FormulaRule

from src.application.payment_reconciliation.engine import (
    COLS_PHONE_TW1, COLS_TW2, COLS_PSE, COLS_EFECTY, COLS_92380,
)
from src.domain.payment_reconciliation.entities import KPIs

logger = logging.getLogger(__name__)


# Colores RGB del macro (formato hex sin '#'')
COLOR_OK_BG = "C6EFCE"
COLOR_OK_FG = "006100"
COLOR_WARN_BG = "FFE699"
COLOR_WARN_FG = "7F6000"
COLOR_BAD_BG = "F8CBAD"
COLOR_BAD_FG = "9C0006"

HEADER_FILL = PatternFill(start_color="1F3864", end_color="1F3864", fill_type="solid")
HEADER_FONT = Font(bold=True, color="FFFFFF")
BLUE_LIGHT = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
YELLOW_SOFT = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
GREEN_HEADER = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
GREEN_SOFT = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")
RED_HEADER = PatternFill(start_color="C00000", end_color="C00000", fill_type="solid")
RED_SOFT = PatternFill(start_color="F8CBAD", end_color="F8CBAD", fill_type="solid")
BLUE_HEADER = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
DIFF_FILL = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
SOFT_GRAY = PatternFill(start_color="D6E4F0", end_color="D6E4F0", fill_type="solid")
NEUTRAL_HEADER_FONT = Font(bold=True, color="FFFFFF")

MONEY_FMT = '_-[$$-es-CO] * #,##0_-;-[$$-es-CO] * #,##0_-;_-[$$-es-CO] * "-"??_-;_-@_-'
MONEY_FMT_DEC = '_-[$$-es-CO] * #,##0.00_-;-[$$-es-CO] * #,##0.00_-;_-[$$-es-CO] * "-"??_-;_-@_-'
PCT_FMT = "0.00%"
THIN = Side(style="thin", color="8EA9DB")


def _apply_state_conditional(ws, range_str: str) -> None:
    """Reglas de formato condicional para los estados Conciliado/Multiples/No concilia."""
    ws.conditional_formatting.add(
        range_str,
        FormulaRule(
            formula=[f'ISNUMBER(SEARCH("No concilia",{range_str.split(":")[0]}))'],
            fill=PatternFill(start_color=COLOR_BAD_BG, end_color=COLOR_BAD_BG, fill_type="solid"),
            font=Font(color=COLOR_BAD_FG),
        ),
    )
    ws.conditional_formatting.add(
        range_str,
        FormulaRule(
            formula=[f'ISNUMBER(SEARCH("Multiples",{range_str.split(":")[0]}))'],
            fill=PatternFill(start_color=COLOR_WARN_BG, end_color=COLOR_WARN_BG, fill_type="solid"),
            font=Font(color=COLOR_WARN_FG),
        ),
    )
    ws.conditional_formatting.add(
        range_str,
        FormulaRule(
            formula=[f'ISNUMBER(SEARCH("Conciliado",{range_str.split(":")[0]}))'],
            fill=PatternFill(start_color=COLOR_OK_BG, end_color=COLOR_OK_BG, fill_type="solid"),
            font=Font(color=COLOR_OK_FG),
        ),
    )


def _write_dataframe(ws, df: pd.DataFrame, *, autosize: bool = True) -> None:
    if df.empty:
        return
    cols = [c for c in df.columns if c != "_fecha_d"]
    ws.append(cols)
    for c in range(1, len(cols) + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill = BLUE_LIGHT
        cell.font = Font(bold=True)
    for _, row in df.iterrows():
        ws.append([row[c] for c in cols])
    if autosize:
        _autosize(ws)


def _autosize(ws, *, max_width: int = 40) -> None:
    for col_cells in ws.columns:
        col_letter = col_cells[0].column_letter
        width = 10
        for cell in col_cells:
            v = cell.value
            if v is None:
                continue
            length = len(str(v))
            if length > width:
                width = length
        ws.column_dimensions[col_letter].width = min(width + 2, max_width)


def _write_pivot(ws, df: pd.DataFrame, *, row_col: str, val_col: str, titulo: str) -> None:
    """Hojas Phonne / TWS 1 / TW2."""
    ws["A3"] = "Etiquetas de fila"
    ws["B3"] = titulo
    for cell in (ws["A3"], ws["B3"]):
        cell.font = Font(bold=True)
        cell.fill = BLUE_LIGHT
        cell.border = Border(bottom=Side(style="thin", color="8EA9DB"))

    if df.empty:
        ws["A4"] = "(en blanco)"
        ws["A5"] = "Total general"
        ws["A5"].font = Font(bold=True)
        return

    grouped = df.groupby(row_col)[val_col].sum().sort_index()
    r = 4
    total = 0.0
    for label, val in grouped.items():
        if pd.isna(label) or str(label).strip() == "":
            continue
        ws.cell(row=r, column=1, value=str(label))
        c = ws.cell(row=r, column=2, value=float(val))
        c.number_format = MONEY_FMT_DEC
        total += float(val)
        r += 1
    ws.cell(row=r, column=1, value="(en blanco)")
    r += 1
    ws.cell(row=r, column=1, value="Total general").font = Font(bold=True)
    tc = ws.cell(row=r, column=2, value=total)
    tc.number_format = MONEY_FMT_DEC
    tc.font = Font(bold=True)
    for cell in (ws.cell(row=r, column=1), ws.cell(row=r, column=2)):
        cell.fill = BLUE_LIGHT
        cell.border = Border(top=Side(style="thin", color="8EA9DB"))
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 22


def _write_resumen(ws, kpis: KPIs) -> None:
    ws["A1"] = "RESUMEN CONCILIACION"
    ws["A1"].font = Font(bold=True, size=14)

    # ----- Cantidades de pagos (corresponsales) -----
    ws["A3"] = "Cantidades de pagos (corresponsales)"
    ws["A3"].font = Font(bold=True, size=12, color="FFFFFF")
    ws["A3"].fill = BLUE_HEADER
    headers = ["Proveedor", "Total", "Conciliado", "Multiples", "No concilia", "% Conciliado"]
    for i, h in enumerate(headers, 1):
        c = ws.cell(row=4, column=i, value=h)
        c.font = Font(bold=True)
        c.fill = BLUE_LIGHT

    for r, p in enumerate(kpis.proveedores, start=5):
        ws.cell(row=r, column=1, value=p.proveedor)
        ws.cell(row=r, column=2, value=p.total)
        ws.cell(row=r, column=3, value=p.conciliados)
        ws.cell(row=r, column=4, value=p.multiples)
        ws.cell(row=r, column=5, value=p.no_concilia)
        c = ws.cell(row=r, column=6, value=p.pct_conciliado)
        c.number_format = PCT_FMT
    total_row = 5 + len(kpis.proveedores)
    ws.cell(row=total_row, column=1, value="TOTAL").font = Font(bold=True)
    ws.cell(row=total_row, column=2, value=sum(p.total for p in kpis.proveedores))
    ws.cell(row=total_row, column=3, value=sum(p.conciliados for p in kpis.proveedores))
    ws.cell(row=total_row, column=4, value=sum(p.multiples for p in kpis.proveedores))
    ws.cell(row=total_row, column=5, value=sum(p.no_concilia for p in kpis.proveedores))
    tot_total = sum(p.total for p in kpis.proveedores)
    tot_con = sum(p.conciliados for p in kpis.proveedores)
    c = ws.cell(row=total_row, column=6, value=(tot_con / tot_total) if tot_total else 0)
    c.number_format = PCT_FMT
    for col in range(1, 7):
        cc = ws.cell(row=total_row, column=col)
        cc.fill = YELLOW_SOFT
        cc.font = Font(bold=True)

    # ----- Valores monetarios (corresponsales) -----
    base_row = total_row + 2
    ws.cell(row=base_row, column=1, value="Valores monetarios (corresponsales)").font = Font(bold=True, size=12, color="FFFFFF")
    ws.cell(row=base_row, column=1).fill = GREEN_HEADER
    headers_v = ["Proveedor", "$ Total Recibido", "$ Conciliado", "$ Multiples", "$ No conciliado", "% $ Conciliado"]
    for i, h in enumerate(headers_v, 1):
        c = ws.cell(row=base_row + 1, column=i, value=h)
        c.font = Font(bold=True)
        c.fill = GREEN_SOFT
    for r, p in enumerate(kpis.proveedores, start=base_row + 2):
        ws.cell(row=r, column=1, value=p.proveedor)
        for col, val in enumerate([p.valor_total, p.valor_conciliado, p.valor_multiples, p.valor_no_concilia], start=2):
            c = ws.cell(row=r, column=col, value=val)
            c.number_format = MONEY_FMT
        c = ws.cell(row=r, column=6, value=(p.valor_conciliado / p.valor_total) if p.valor_total else 0)
        c.number_format = PCT_FMT

    v_total_row = base_row + 2 + len(kpis.proveedores)
    ws.cell(row=v_total_row, column=1, value="TOTAL").font = Font(bold=True)
    sum_total = sum(p.valor_total for p in kpis.proveedores)
    sum_con = sum(p.valor_conciliado for p in kpis.proveedores)
    sum_mul = sum(p.valor_multiples for p in kpis.proveedores)
    sum_no = sum(p.valor_no_concilia for p in kpis.proveedores)
    for col, val in enumerate([sum_total, sum_con, sum_mul, sum_no], start=2):
        c = ws.cell(row=v_total_row, column=col, value=val)
        c.number_format = MONEY_FMT
    c = ws.cell(row=v_total_row, column=6, value=(sum_con / sum_total) if sum_total else 0)
    c.number_format = PCT_FMT
    for col in range(1, 7):
        cc = ws.cell(row=v_total_row, column=col)
        cc.fill = YELLOW_SOFT
        cc.font = Font(bold=True)

    # ----- Conciliacion inversa -----
    inv_row = v_total_row + 2
    ws.cell(row=inv_row, column=1, value="Conciliacion inversa (bases internas -> corresponsales)").font = Font(bold=True, size=12, color="FFFFFF")
    ws.cell(row=inv_row, column=1).fill = RED_HEADER
    headers_inv = ["Base interna", "$ Total Registrado", "$ Conciliado", "$ Multiples", "$ Sin corresponsal", "% $ Conciliado"]
    for i, h in enumerate(headers_inv, 1):
        c = ws.cell(row=inv_row + 1, column=i, value=h)
        c.font = Font(bold=True)
        c.fill = RED_SOFT
    for r, i_kpi in enumerate(kpis.internas, start=inv_row + 2):
        ws.cell(row=r, column=1, value=i_kpi.base)
        for col, val in enumerate([i_kpi.valor_total, i_kpi.valor_conciliado, i_kpi.valor_multiples, i_kpi.valor_no_concilia], start=2):
            c = ws.cell(row=r, column=col, value=val)
            c.number_format = MONEY_FMT
        c = ws.cell(row=r, column=6, value=i_kpi.pct_conciliado)
        c.number_format = PCT_FMT
    total_int_row = inv_row + 2 + len(kpis.internas)
    ws.cell(row=total_int_row, column=1, value="TOTAL INTERNAS").font = Font(bold=True)
    sum_int_total = sum(i.valor_total for i in kpis.internas)
    sum_int_con = sum(i.valor_conciliado for i in kpis.internas)
    sum_int_mul = sum(i.valor_multiples for i in kpis.internas)
    sum_int_no = sum(i.valor_no_concilia for i in kpis.internas)
    for col, val in enumerate([sum_int_total, sum_int_con, sum_int_mul, sum_int_no], start=2):
        c = ws.cell(row=total_int_row, column=col, value=val)
        c.number_format = MONEY_FMT
    c = ws.cell(row=total_int_row, column=6, value=(sum_int_con / sum_int_total) if sum_int_total else 0)
    c.number_format = PCT_FMT
    for col in range(1, 7):
        cc = ws.cell(row=total_int_row, column=col)
        cc.fill = YELLOW_SOFT
        cc.font = Font(bold=True)

    # Total corresponsales (eco)
    eco_row = total_int_row + 1
    ws.cell(row=eco_row, column=1, value="Total Corresponsales").font = Font(bold=True)
    for col, val in enumerate([sum_total, sum_con, sum_mul, sum_no], start=2):
        c = ws.cell(row=eco_row, column=col, value=val)
        c.number_format = MONEY_FMT
    c = ws.cell(row=eco_row, column=6, value=(sum_con / sum_total) if sum_total else 0)
    c.number_format = PCT_FMT
    for col in range(1, 7):
        ws.cell(row=eco_row, column=col).fill = SOFT_GRAY
        ws.cell(row=eco_row, column=col).font = Font(bold=True)

    # Diferencia
    dif_row = eco_row + 1
    ws.cell(row=dif_row, column=1, value="DIFERENCIA (Internas - Corresponsales)").font = Font(bold=True)
    for col, (vi, vc) in enumerate([
        (sum_int_total, sum_total),
        (sum_int_con, sum_con),
        (sum_int_mul, sum_mul),
        (sum_int_no, sum_no),
    ], start=2):
        c = ws.cell(row=dif_row, column=col, value=vi - vc)
        c.number_format = MONEY_FMT
    for col in range(1, 7):
        ws.cell(row=dif_row, column=col).fill = DIFF_FILL
        ws.cell(row=dif_row, column=col).font = Font(bold=True, color="9C0006")

    _autosize(ws)


def _write_no_conciliados(ws, kpis: KPIs) -> None:
    headers = ["Origen", "Fila", "CUS", "Cedula", "Valor", "Fecha", "Fuente Recaudo", "Diagnostico", "Accion Recomendada"]
    for i, h in enumerate(headers, 1):
        c = ws.cell(row=1, column=i, value=h)
        c.font = NEUTRAL_HEADER_FONT
        c.fill = HEADER_FILL

    for r, it in enumerate(kpis.no_conciliados, start=2):
        ws.cell(row=r, column=1, value=it.origen)
        ws.cell(row=r, column=2, value=it.fila)
        ws.cell(row=r, column=3, value=it.cus or "")
        ws.cell(row=r, column=4, value=it.cedula or "")
        c = ws.cell(row=r, column=5, value=it.valor)
        c.number_format = MONEY_FMT
        ws.cell(row=r, column=6, value=it.fecha)
        ws.cell(row=r, column=7, value=it.fuente_recaudo)
        ws.cell(row=r, column=8, value=it.diagnostico)
        ws.cell(row=r, column=9, value=it.accion)

    # Bloque resumen al final
    last = len(kpis.no_conciliados) + 1
    rr = last + 2
    ws.cell(row=rr, column=1, value="RESUMEN").font = Font(bold=True, size=12)
    for i, h in enumerate(["Tipo de caso", "Pagos", "Valor"], 1):
        c = ws.cell(row=rr + 1, column=i, value=h)
        c.fill = HEADER_FILL
        c.font = NEUTRAL_HEADER_FONT

    grupos = {"corresponsal_sin_contrato": [], "interno_sin_puntored": [], "ambiguos": [], "otros": []}
    for it in kpis.no_conciliados:
        if "Multiples" in it.diagnostico:
            grupos["ambiguos"].append(it)
        elif "PUNTORED" in (it.fuente_recaudo or "").upper():
            grupos["interno_sin_puntored"].append(it)
        elif "corresponsal" in it.origen:
            grupos["corresponsal_sin_contrato"].append(it)
        else:
            grupos["otros"].append(it)

    rows = [
        ("PSE/EFECTY/92380 sin contrato interno", grupos["corresponsal_sin_contrato"]),
        ("Interno sin PuntoRed", grupos["interno_sin_puntored"]),
        ("Ambiguos 92380 (revision manual)", grupos["ambiguos"]),
        ("Interno sin otro corresponsal", grupos["otros"]),
    ]
    for offset, (label, items) in enumerate(rows, start=2):
        ws.cell(row=rr + offset, column=1, value=label)
        ws.cell(row=rr + offset, column=2, value=len(items))
        c = ws.cell(row=rr + offset, column=3, value=sum(i.valor for i in items))
        c.number_format = MONEY_FMT

    total_offset = rr + len(rows) + 2
    ws.cell(row=total_offset, column=1, value="TOTAL").font = Font(bold=True)
    ws.cell(row=total_offset, column=2, value=len(kpis.no_conciliados))
    c = ws.cell(row=total_offset, column=3, value=sum(i.valor for i in kpis.no_conciliados))
    c.number_format = MONEY_FMT
    for col in range(1, 4):
        ws.cell(row=total_offset, column=col).fill = YELLOW_SOFT
        ws.cell(row=total_offset, column=col).font = Font(bold=True)

    _autosize(ws)


# ============================================================
# API publica
# ============================================================

def build_workbook(
    *,
    df_phone: pd.DataFrame,
    df_tw1: pd.DataFrame,
    df_tw2: pd.DataFrame,
    df_pse: pd.DataFrame,
    df_efecty: pd.DataFrame,
    df_92380: pd.DataFrame,
    kpis: KPIs,
) -> bytes:
    """Genera el workbook completo y devuelve los bytes."""
    wb = Workbook()
    # Sheet 0: CONCILIACION (lo crea openpyxl por defecto)
    ws_res = wb.active
    ws_res.title = "CONCILIACION"
    _write_resumen(ws_res, kpis)

    # Bases internas (incluyen las columnas anotadas)
    ws_ph = wb.create_sheet("Pagos phone  BO (97)")
    _write_dataframe(ws_ph, df_phone)
    if not df_phone.empty and COLS_PHONE_TW1.estado in df_phone.columns:
        col_idx = list(df_phone.columns).index(COLS_PHONE_TW1.estado) + 1
        col_letter = get_column_letter(col_idx)
        _apply_state_conditional(ws_ph, f"{col_letter}2:{col_letter}{len(df_phone)+1}")

    ws_t1 = wb.create_sheet("Pagos twist  1")
    _write_dataframe(ws_t1, df_tw1)
    if not df_tw1.empty and COLS_PHONE_TW1.estado in df_tw1.columns:
        col_idx = list(df_tw1.columns).index(COLS_PHONE_TW1.estado) + 1
        col_letter = get_column_letter(col_idx)
        _apply_state_conditional(ws_t1, f"{col_letter}2:{col_letter}{len(df_tw1)+1}")

    ws_t2 = wb.create_sheet("Pagos Twist 2  BO (5)")
    _write_dataframe(ws_t2, df_tw2)
    if not df_tw2.empty and COLS_TW2.estado in df_tw2.columns:
        col_idx = list(df_tw2.columns).index(COLS_TW2.estado) + 1
        col_letter = get_column_letter(col_idx)
        _apply_state_conditional(ws_t2, f"{col_letter}2:{col_letter}{len(df_tw2)+1}")

    # Corresponsales con columnas anotadas
    ws_pse = wb.create_sheet("PSE")
    _write_dataframe(ws_pse, df_pse)
    if not df_pse.empty and "Estado_Final" in df_pse.columns:
        col_idx = list(df_pse.columns).index("Estado_Final") + 1
        col_letter = get_column_letter(col_idx)
        _apply_state_conditional(ws_pse, f"{col_letter}2:{col_letter}{len(df_pse)+1}")

    ws_ef = wb.create_sheet("EFECTY")
    _write_dataframe(ws_ef, df_efecty)
    if not df_efecty.empty and "Estado_Final" in df_efecty.columns:
        col_idx = list(df_efecty.columns).index("Estado_Final") + 1
        col_letter = get_column_letter(col_idx)
        _apply_state_conditional(ws_ef, f"{col_letter}2:{col_letter}{len(df_efecty)+1}")

    ws_9 = wb.create_sheet("92380")
    _write_dataframe(ws_9, df_92380)
    if not df_92380.empty and "Estado_Final" in df_92380.columns:
        col_idx = list(df_92380.columns).index("Estado_Final") + 1
        col_letter = get_column_letter(col_idx)
        _apply_state_conditional(ws_9, f"{col_letter}2:{col_letter}{len(df_92380)+1}")

    # Pivots
    _write_pivot(wb.create_sheet("Phonne"), df_phone,
                 row_col=COLS_PHONE_TW1.tipo, val_col=COLS_PHONE_TW1.valor, titulo="Suma de VALOR RECIBIDO")
    _write_pivot(wb.create_sheet("TWS 1"), df_tw1,
                 row_col=COLS_PHONE_TW1.tipo, val_col=COLS_PHONE_TW1.valor, titulo="Suma de VALOR RECIBIDO")
    _write_pivot(wb.create_sheet("TW2"), df_tw2,
                 row_col=COLS_TW2.tipo, val_col=COLS_TW2.valor, titulo="Suma de Monto")

    # NO CONCILIADOS
    _write_no_conciliados(wb.create_sheet("NO CONCILIADOS"), kpis)

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out.read()
