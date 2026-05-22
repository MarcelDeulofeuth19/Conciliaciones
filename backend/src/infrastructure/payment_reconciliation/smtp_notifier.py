"""
Notificador SMTP — envia el resumen del run con el Excel adjunto.

Si SMTP_HOST no esta configurado, hace no-op y registra warning (no rompe la corrida).
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from typing import Iterable, Optional

from src.infrastructure.database import settings

logger = logging.getLogger(__name__)


def send_run_summary(
    *,
    to: Iterable[str],
    subject: str,
    body_html: str,
    excel_bytes: Optional[bytes] = None,
    excel_filename: Optional[str] = None,
) -> bool:
    """
    Devuelve True si se envio, False si SMTP no esta configurado.
    Lanza excepcion si el envio falla con SMTP configurado.
    """
    if not settings.SMTP_HOST or not settings.SMTP_FROM:
        logger.warning("SMTP no configurado, salteando notificacion")
        return False

    msg = EmailMessage()
    msg["From"] = settings.SMTP_FROM
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg.set_content("Tu cliente no soporta HTML. Por favor abre el correo en una vista web.")
    msg.add_alternative(body_html, subtype="html")

    if excel_bytes and excel_filename:
        msg.add_attachment(
            excel_bytes,
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=excel_filename,
        )

    if settings.SMTP_USE_TLS:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=30) as s:
            s.starttls()
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
    else:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=30) as s:
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
    logger.info("Notificacion enviada a %s", list(to))
    return True


def build_summary_html(*, kpis_dict: dict, fecha_inicio, fecha_fin, run_id: int) -> str:
    proveedores = kpis_dict.get("proveedores", [])
    internas = kpis_dict.get("internas", [])
    rows_prov = "".join(
        f"<tr><td>{p['proveedor']}</td>"
        f"<td>{p['total']:,}</td>"
        f"<td>{p['conciliados']:,}</td>"
        f"<td>{p['multiples']:,}</td>"
        f"<td>{p['no_concilia']:,}</td>"
        f"<td>{p['pct_conciliado'] * 100:.2f}%</td>"
        f"<td>${p['valor_total']:,.0f}</td>"
        f"<td>${p['valor_conciliado']:,.0f}</td></tr>"
        for p in proveedores
    )
    rows_int = "".join(
        f"<tr><td>{i['base']}</td>"
        f"<td>${i['valor_total']:,.0f}</td>"
        f"<td>${i['valor_conciliado']:,.0f}</td>"
        f"<td>${i['valor_multiples']:,.0f}</td>"
        f"<td>${i['valor_no_concilia']:,.0f}</td>"
        f"<td>{i['pct_conciliado'] * 100:.2f}%</td></tr>"
        for i in internas
    )
    return f"""
    <!doctype html>
    <html>
    <body style="font-family: -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif; color:#1f2937;">
      <h2 style="color:#1e3a8a;">Conciliacion de Pagos · Run #{run_id}</h2>
      <p>Periodo: <b>{fecha_inicio}</b> a <b>{fecha_fin}</b></p>
      <h3>Corresponsales</h3>
      <table border="1" cellpadding="6" style="border-collapse:collapse;font-size:13px;">
        <thead style="background:#f3f4f6;">
          <tr><th>Proveedor</th><th>Total</th><th>Conciliado</th><th>Multiples</th>
              <th>No concilia</th><th>% Conc.</th><th>$ Total</th><th>$ Conciliado</th></tr>
        </thead>
        <tbody>{rows_prov}</tbody>
      </table>
      <h3>Bases internas</h3>
      <table border="1" cellpadding="6" style="border-collapse:collapse;font-size:13px;">
        <thead style="background:#f3f4f6;">
          <tr><th>Base</th><th>$ Total</th><th>$ Conciliado</th><th>$ Multiples</th>
              <th>$ Sin Corresp.</th><th>% $ Conc.</th></tr>
        </thead>
        <tbody>{rows_int}</tbody>
      </table>
      <p>Encuentra el detalle adjunto y mas KPIs en el portal.</p>
      <p style="font-size:11px;color:#6b7280;">Central de Conciliaciones · Alocredit</p>
    </body>
    </html>
    """
