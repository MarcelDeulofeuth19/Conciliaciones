"""
Tests de paridad con la macro VBA v15.
Usan fixtures sinteticas que cubren TODOS los escenarios del macro:
- Match PSE por CUS (estado: Conciliado, metodo: CUS)
- Match PSE por Key Ced+Val+Fecha (Conciliado, Ced+Val+Fecha)
- Match EFECTY por Key CVF (Conciliado, Ced+Val+Fecha)
- Match EFECTY fallback Val+Fecha (Conciliado, Val+Fecha)
- 92380 con fecha en DDMMYYYY entero
- Multiples (mismo Key en 2 internas)
- No concilia (sin match)
- Conciliacion inversa (interna -> PSE-CUS / PSE / EFECTY / 92380)

Ejecutar:
    cd backend && pytest -q tests/payment_reconciliation
"""

from datetime import datetime, timezone
import pandas as pd
import pytest

from src.application.payment_reconciliation.engine import (
    PaymentReconciliationEngine, _parse_ddmmyyyy_int, _build_key_cvf, _build_key_vf,
)
from src.domain.payment_reconciliation.entities import (
    CONCILIADO_LABEL, MULTIPLES_LABEL, NO_CONCILIA_LABEL,
)


# ============================================================
# Fixtures helpers
# ============================================================

def _interna_phone_row(*, contrato, cus, cedula, valor, fecha, tipo="PSE"):
    return {
        "pago_id": 1,
        "producto": "PHONE",
        "cus": cus,
        "referencia_pago": "REF1",
        "nro_documento": cedula,
        "contrato": contrato,
        "valor_recibido": valor,
        "tipo_pago": tipo,
        "estado_antes_pago": "",
        "fecha_recepcion": fecha,
        "ingresado_por": "",
        "fuente_recaudo": "PSE",
        "tipo_introduccion_pago": "PSE API",
    }


def _interna_tw2_row(*, contrato, cus, documento, monto, fecha, fuente_recaudo="PSE"):
    return {
        "contrato_id": contrato,
        "cus": cus,
        "id_transaccion": "tx1",
        "cliente_id": 1,
        "nombre": "Test",
        "documento": documento,
        "monto": monto,
        "fecha_pago": fecha,
        "fuente_recaudo": fuente_recaudo,
    }


def _build_engine(*, phone_rows=None, tw1_rows=None, tw2_rows=None, pse_rows=None, efecty_rows=None, n_92380_rows=None):
    df_phone = pd.DataFrame(phone_rows or [])
    df_tw1 = pd.DataFrame(tw1_rows or [])
    df_tw2 = pd.DataFrame(tw2_rows or [])
    df_pse = pd.DataFrame(pse_rows or [])
    df_efecty = pd.DataFrame(efecty_rows or [])
    df_92380 = pd.DataFrame(n_92380_rows or [])
    return PaymentReconciliationEngine(df_phone, df_tw1, df_tw2, df_pse, df_efecty, df_92380)


# ============================================================
# Tests
# ============================================================

def test_parse_ddmmyyyy_int():
    assert _parse_ddmmyyyy_int(1052026).isoformat() == "2026-05-01"
    assert _parse_ddmmyyyy_int(31122026).isoformat() == "2026-12-31"
    assert _parse_ddmmyyyy_int(20260501) is None  # YYYYMMDD no es valido


def test_pse_match_por_cus():
    fecha = datetime(2026, 5, 1, 10, 0)
    engine = _build_engine(
        phone_rows=[_interna_phone_row(contrato="PH0000001", cus="CUS123", cedula="111", valor=50000, fecha=fecha)],
        pse_rows=[{"CUS": "CUS123", "Valor": 50000, "Fecha": fecha, "Cedula": "111"}],
    )
    engine.run()

    assert engine.df_pse.loc[0, "Estado_Final"] == CONCILIADO_LABEL
    assert engine.df_pse.loc[0, "Fuente_Match"] == "PHONNE"
    assert engine.df_pse.loc[0, "Contrato_Recup"] == "PH0000001"
    assert engine.df_pse.loc[0, "Metodo_Match"] == "CUS"


def test_pse_match_por_key_cvf():
    fecha = datetime(2026, 5, 1, 10, 0)
    engine = _build_engine(
        phone_rows=[_interna_phone_row(contrato="PH0000002", cus="OTRO", cedula="222", valor=75000, fecha=fecha)],
        pse_rows=[{"CUS": "NOEXISTE", "Valor": 75000, "Fecha": fecha, "Cedula": "222"}],
    )
    engine.run()
    assert engine.df_pse.loc[0, "Estado_Final"] == CONCILIADO_LABEL
    assert engine.df_pse.loc[0, "Fuente_Match"] == "PHONNE"
    assert engine.df_pse.loc[0, "Contrato_Recup"] == "PH0000002"
    assert engine.df_pse.loc[0, "Metodo_Match"] == "Ced+Val+Fecha"


def test_pse_multiples():
    fecha = datetime(2026, 5, 1, 10, 0)
    engine = _build_engine(
        phone_rows=[_interna_phone_row(contrato="PH0000003", cus="A", cedula="333", valor=100000, fecha=fecha)],
        tw1_rows=[_interna_phone_row(contrato="TW0000003", cus="B", cedula="333", valor=100000, fecha=fecha)],
        pse_rows=[{"CUS": "NOMATCH", "Valor": 100000, "Fecha": fecha, "Cedula": "333"}],
    )
    engine.run()
    assert engine.df_pse.loc[0, "Estado_Final"] == MULTIPLES_LABEL
    assert engine.df_pse.loc[0, "Fuente_Match"] == "AMBIGUO"


def test_pse_no_concilia():
    fecha = datetime(2026, 5, 1, 10, 0)
    engine = _build_engine(
        phone_rows=[_interna_phone_row(contrato="PH9999999", cus="A", cedula="999", valor=1, fecha=fecha)],
        pse_rows=[{"CUS": "X", "Valor": 50000, "Fecha": fecha, "Cedula": "444"}],
    )
    engine.run()
    assert engine.df_pse.loc[0, "Estado_Final"] == NO_CONCILIA_LABEL


def test_efecty_match_cvf():
    fecha = datetime(2026, 5, 1, 10, 0)
    engine = _build_engine(
        phone_rows=[_interna_phone_row(contrato="PH0000004", cus="CUSEF", cedula="555", valor=80000, fecha=fecha, tipo="EFECTY")],
        efecty_rows=[{"Cedula": "555", "Valor": 80000, "Fecha": fecha}],
    )
    engine.run()
    assert engine.df_efecty.loc[0, "Estado_Final"] == CONCILIADO_LABEL
    assert engine.df_efecty.loc[0, "Fuente_Match"] == "PHONNE"
    assert engine.df_efecty.loc[0, "Metodo_Match"] == "Ced+Val+Fecha"


def test_efecty_fallback_val_fecha():
    """Cedula no coincide pero valor + fecha si -> Val+Fecha."""
    fecha = datetime(2026, 5, 1, 10, 0)
    engine = _build_engine(
        phone_rows=[_interna_phone_row(contrato="PH0000005", cus="CUSF", cedula="ORIG", valor=42000, fecha=fecha)],
        efecty_rows=[{"Cedula": "OTRA", "Valor": 42000, "Fecha": fecha}],
    )
    engine.run()
    assert engine.df_efecty.loc[0, "Estado_Final"] == CONCILIADO_LABEL
    assert engine.df_efecty.loc[0, "Metodo_Match"] == "Val+Fecha"
    assert engine.df_efecty.loc[0, "Contrato_Recup"] == "(rec V+F)"


def test_92380_fecha_ddmmyyyy_y_match():
    """92380 trae fecha en DDMMYYYY entero (1052026 = 2026-05-01)."""
    fecha = datetime(2026, 5, 1, 10, 0)
    engine = _build_engine(
        phone_rows=[_interna_phone_row(contrato="PH0000006", cus="C", cedula="666", valor=30000, fecha=fecha)],
        n_92380_rows=[{"Fecha": 1052026, "Cedula": "666", "Valor": 30000}],
    )
    engine.run()
    assert engine.df_92380.loc[0, "Estado_Final"] == CONCILIADO_LABEL
    assert engine.df_92380.loc[0, "Contrato_Recup"] == "PH0000006"


def test_conciliacion_inversa_interna_a_pse_cus():
    fecha = datetime(2026, 5, 1, 10, 0)
    engine = _build_engine(
        phone_rows=[_interna_phone_row(contrato="PH0000007", cus="INV1", cedula="777", valor=20000, fecha=fecha)],
        pse_rows=[{"CUS": "INV1", "Valor": 20000, "Fecha": fecha, "Cedula": "777"}],
    )
    engine.run()
    # La interna phone debe quedar conciliada por PSE-CUS
    assert engine.df_phone.loc[0, "Conciliacion"] == CONCILIADO_LABEL
    assert engine.df_phone.loc[0, "Proveedor"] == "PSE-CUS"
    assert engine.df_phone.loc[0, "Metodo"] == "CUS"


def test_conciliacion_inversa_interna_sin_corresponsal():
    fecha = datetime(2026, 5, 1, 10, 0)
    engine = _build_engine(
        phone_rows=[_interna_phone_row(contrato="PH0000008", cus="ONLY", cedula="888", valor=10000, fecha=fecha)],
    )
    engine.run()
    assert engine.df_phone.loc[0, "Conciliacion"] == NO_CONCILIA_LABEL
    assert engine.df_phone.loc[0, "Proveedor"] == "SIN MATCH"


def test_kpis_y_no_conciliados_compactos():
    fecha = datetime(2026, 5, 1, 10, 0)
    engine = _build_engine(
        phone_rows=[
            _interna_phone_row(contrato="PH1", cus="A", cedula="100", valor=1000, fecha=fecha),
            _interna_phone_row(contrato="PH2", cus="B", cedula="200", valor=2000, fecha=fecha),
        ],
        pse_rows=[
            {"CUS": "A", "Valor": 1000, "Fecha": fecha, "Cedula": "100"},     # match CUS
            {"CUS": "X", "Valor": 99999, "Fecha": fecha, "Cedula": "ZZZ"},   # no concilia
        ],
    )
    engine.run()
    kpis = engine.kpis(datetime(2026, 5, 1), datetime(2026, 5, 2))
    pse = next(p for p in kpis.proveedores if p.proveedor == "PSE")
    assert pse.total == 2
    assert pse.conciliados == 1
    assert pse.no_concilia == 1
    # Debe haber items no conciliados (el PSE sin match + la interna PH2 sin PSE)
    assert any("PSE" in n.origen for n in kpis.no_conciliados)
    assert any("phone" in n.origen for n in kpis.no_conciliados)


def test_inversa_prioridad_secuencial_macro():
    """
    Caso clave de paridad con macro VBA:
    Si una transaccion interna tiene Key match en PSE Y en EFECTY (ambos count=1),
    el macro devuelve 'PSE' (no 'AMBIGUO'), porque evalua IFs en orden.
    """
    fecha = datetime(2026, 5, 1, 10, 0)
    engine = _build_engine(
        phone_rows=[_interna_phone_row(contrato="PH7000001", cus="ONLY_PH", cedula="700", valor=33000, fecha=fecha)],
        pse_rows=[{"CUS": "DIFFCUS", "Valor": 33000, "Fecha": fecha, "Cedula": "700"}],     # match key
        efecty_rows=[{"Cedula": "700", "Valor": 33000, "Fecha": fecha}],                   # match key tambien
    )
    engine.run()
    # En el macro: PSE gana por el orden secuencial de IF anidados.
    assert engine.df_phone.loc[0, "Proveedor"] == "PSE"
    assert engine.df_phone.loc[0, "Conciliacion"] == CONCILIADO_LABEL


def test_key_builders_consistencia():
    """Las keys deben ser identicas independientemente de tipo numerico/string."""
    fecha = datetime(2026, 5, 1).date()
    assert _build_key_cvf("123", 50000, fecha) == "123|50000|2026-05-01"
    assert _build_key_cvf("123", 50000.0, fecha) == "123|50000|2026-05-01"  # sin decimales en enteros
    assert _build_key_vf(50000, fecha) == "50000|2026-05-01"
