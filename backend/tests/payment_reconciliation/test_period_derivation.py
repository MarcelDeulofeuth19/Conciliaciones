"""Test de derivacion automatica del periodo desde los 3 archivos corresponsales."""

from datetime import datetime, timedelta
import pandas as pd
import pytest

from src.infrastructure.payment_reconciliation.period import (
    derive_period, PeriodDerivationError,
)


def test_derive_period_basico_3_archivos():
    """Periodo derivado debe cubrir desde el min al max + 1 dia (para queries con <)."""
    df_pse = pd.DataFrame({
        "CUS": ["A"], "Valor": [100], "Fecha": [datetime(2026, 5, 1, 10, 30)], "Cedula": ["111"],
    })
    df_efecty = pd.DataFrame({
        "Cedula": ["222"], "Valor": [200], "Fecha": [datetime(2026, 5, 15, 14, 0)],
    })
    df_92380 = pd.DataFrame({
        "Cedula": ["333"], "Valor": [300], "Fecha": [31052026],  # DDMMYYYY entero = 31 mayo 2026
    })
    fi, ff = derive_period(df_pse=df_pse, df_efecty=df_efecty, df_92380=df_92380)
    assert fi == datetime(2026, 5, 1, 0, 0, 0)
    # fin = 31 mayo + 1 dia = 1 junio 00:00
    assert ff == datetime(2026, 6, 1, 0, 0, 0)


def test_derive_period_un_solo_dia():
    df_pse = pd.DataFrame({
        "CUS": ["A"], "Valor": [100], "Fecha": [datetime(2026, 5, 1, 8, 0)], "Cedula": ["111"],
    })
    df_efecty = pd.DataFrame({"Cedula": [], "Valor": [], "Fecha": []})
    df_92380 = pd.DataFrame({"Cedula": [], "Valor": [], "Fecha": []})
    fi, ff = derive_period(df_pse=df_pse, df_efecty=df_efecty, df_92380=df_92380)
    assert fi == datetime(2026, 5, 1, 0, 0, 0)
    assert ff == datetime(2026, 5, 2, 0, 0, 0)


def test_derive_period_sin_fechas_validas():
    """Si ningun archivo tiene fechas legibles, lanzar PeriodDerivationError."""
    df_pse = pd.DataFrame({"CUS": [], "Valor": [], "Fecha": []})
    df_efecty = pd.DataFrame({"Cedula": [], "Valor": [], "Fecha": []})
    df_92380 = pd.DataFrame({"Cedula": [], "Valor": [], "Fecha": []})
    with pytest.raises(PeriodDerivationError):
        derive_period(df_pse=df_pse, df_efecty=df_efecty, df_92380=df_92380)


def test_derive_period_92380_ddmmyyyy_entero():
    """92380 debe parsear DDMMYYYY entero correctamente."""
    df_pse = pd.DataFrame({"CUS": [], "Valor": [], "Fecha": []})
    df_efecty = pd.DataFrame({"Cedula": [], "Valor": [], "Fecha": []})
    df_92380 = pd.DataFrame({
        "Cedula": ["1", "2"], "Valor": [100, 200],
        "Fecha": [1052026, 31052026],  # 1 mayo y 31 mayo 2026
    })
    fi, ff = derive_period(df_pse=df_pse, df_efecty=df_efecty, df_92380=df_92380)
    assert fi == datetime(2026, 5, 1, 0, 0, 0)
    assert ff == datetime(2026, 6, 1, 0, 0, 0)
