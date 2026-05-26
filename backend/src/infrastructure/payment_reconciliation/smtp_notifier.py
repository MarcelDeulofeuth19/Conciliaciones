"""
Notificador SMTP — envia el resumen del run con el Excel adjunto.

Si SMTP_HOST no esta configurado, hace no-op y registra warning (no rompe la corrida).

Hardening:
- ssl.create_default_context() para validar cert del servidor SMTP en starttls() y SMTP_SSL().
- html.escape() en todos los valores dinámicos que entran al HTML del cuerpo.
"""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
from email.message import EmailMessage
from typing import Iterable, Optional

from src.infrastructure.database import settings

logger = logging.getLogger(__name__)


def _ssl_context() -> ssl.SSLContext:
    """Context con verificación de cert + hostname matching."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def send_run_summary(
    *,
    to: Iterable[str],
    subject: str,
    body_html: str,
    excel_bytes: Optional[bytes] = None,
    excel_filename: Optional[str] = None,
) -> bool:
    """Devuelve True si se envio, False si SMTP no esta configurado.
    Lanza excepcion si el envio falla con SMTP configurado."""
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

    ctx = _ssl_context()

    if settings.SMTP_USE_TLS:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=30) as s:
            s.starttls(context=ctx)
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
    else:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=30, context=ctx) as s:
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
    logger.info("Notificacion enviada a %d destinatarios", len(list(to)))
    return True


def _h(v) -> str:
    """html.escape robusto que tolera None/int/float."""
    if v is None:
        return ""
    return html.escape(str(v), quote=True)


def _fmt_money(v) -> str:
    """Formato monetario robusto. Si no es número, devuelve escapado."""
    try:
        return f"${float(v):,.0f}"
    except (TypeError, ValueError):
        return _h(v)


def _fmt_int(v) -> str:
    try:
        return f"{int(v):,}"
    except (TypeError, ValueError):
        return _h(v)


def _fmt_pct(v) -> str:
    try:
        return f"{float(v) * 100:.2f}%"
    except (TypeError, ValueError):
        return _h(v)


def build_summary_html(*, kpis_dict: dict, fecha_inicio, fecha_fin, run_id: int) -> str:
    proveedores = kpis_dict.get("proveedores", []) or []
    internas = kpis_dict.get("internas", []) or []

    rows_prov = "".join(
        f"<tr>"
        f"<td>{_h(p.get('proveedor'))}</td>"
        f"<td>{_fmt_int(p.get('total'))}</td>"
        f"<td>{_fmt_int(p.get('conciliados'))}</td>"
        f"<td>{_fmt_int(p.get('multiples'))}</td>"
        f"<td>{_fmt_int(p.get('no_concilia'))}</td>"
        f"<td>{_fmt_pct(p.get('pct_conciliado'))}</td>"
        f"<td>{_fmt_money(p.get('valor_total'))}</td>"
        f"<td>{_fmt_money(p.get('valor_conciliado'))}</td>"
        f"</tr>"
        for p in proveedores
    )
    rows_int = "".join(
        f"<tr>"
        f"<td>{_h(i.get('base'))}</td>"
        f"<td>{_fmt_money(i.get('valor_total'))}</td>"
        f"<td>{_fmt_money(i.get('valor_conciliado'))}</td>"
        f"<td>{_fmt_money(i.get('valor_multiples'))}</td>"
        f"<td>{_fmt_money(i.get('valor_no_concilia'))}</td>"
        f"<td>{_fmt_pct(i.get('pct_conciliado'))}</td>"
        f"</tr>"
        for i in internas
    )
    return f"""
    <!doctype html>
    <html>
    <body style="font-family: -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif; color:#1f2937;">
      <h2 style="color:#1e3a8a;">Conciliacion de Pagos · Run #{_h(run_id)}</h2>
      <p>Periodo: <b>{_h(fecha_inicio)}</b> a <b>{_h(fecha_fin)}</b></p>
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
      <p style="font-size:11px;color:#6b7280;">Central de Conciliaciones &middot; Alocredit</p>
    </body>
    </html>
    """
