"""
Queries SQL para generar las 3 bases internas (PHONE, TWIST 1.0, TW 2.0).
Mantenidas verbatim del script original /opt/Api_informes_automaticos/run_pagos_consolidado.py.

NO modificar la logica de estas consultas sin coordinacion con el equipo de Informes.
"""

# ============================================================
# MySQL alocreditprod — PHONE + TWIST 1.0
# El split se hace en pandas filtrando producto == 'PHONE' o 'TWIST'.
# ============================================================
SQL_PHONE_TW1 = """
WITH contratos_unificados AS (
    SELECT c.id AS contrato_id, a.customer_id, 'PHONE' AS origen
    FROM alocreditprod.contract c
    JOIN alocreditprod.application a ON a.id = c.application_id
    UNION ALL
    SELECT tc.id AS contrato_id, ta.customer_id, 'TWIST' AS origen
    FROM alocreditprod.twist_contract tc
    JOIN alocreditprod.twist_application ta ON ta.id = tc.twist_application_id
)

-- EFECTY
SELECT
    ec.id AS pago_id,
    IFNULL(pit.origin, 'PHONE') AS producto,
    '' AS cus,
    ec.id_transaction AS referencia_pago,
    cust.dni AS nro_documento,
    CASE WHEN IFNULL(pit.origin,'PHONE') = 'PHONE'
         THEN CONCAT('PH', LPAD(ec.id_reference, 7, '0'))
         ELSE CONCAT('TW', LPAD(ec.id_reference, 7, '0'))
    END AS contrato,
    ec.amount AS valor_recibido,
    IFNULL(pict.name, 'Desconocido') AS tipo_pago,
    COALESCE(cs.name, cstw.name, '') AS estado_antes_pago,
    ec.created_at AS fecha_recepcion,
    CONCAT(IFNULL(sa.firstName,''), ' ', IFNULL(sa.lastName,'')) AS ingresado_por,
    pa.name AS fuente_recaudo,
    paytyp.name AS tipo_introduccion_pago
FROM alocreditprod.efecty_payment_confirmation ec
LEFT JOIN alocreditprod.payment_in_type pit ON pit.payment_efecty_id = ec.id
JOIN contratos_unificados cu
       ON cu.contrato_id = ec.id_reference
      AND cu.origen = IFNULL(pit.origin, 'PHONE')
JOIN alocreditprod.customer cust ON cust.id = cu.customer_id
LEFT JOIN alocreditprod.payment_accounts pa ON pa.id = ec.payment_accounts_id
LEFT JOIN alocreditprod.payment_types paytyp ON paytyp.id = ec.payment_types_id
LEFT JOIN alocreditprod.payment_incoming_types pict ON pict.id = pit.payment_type_id
LEFT JOIN alocreditprod.contracts_status cs ON cs.id = pit.contract_status_id
LEFT JOIN alocreditprod.twist_contract_status cstw ON cstw.id = pit.contract_status_id
LEFT JOIN alocreditprod.`user` sa ON sa.id = pit.salesman_id
WHERE ec.active = 1
  AND ec.created_at >= :fecha_inicio
  AND ec.created_at < :fecha_fin

UNION ALL

-- PAYVALIDA
SELECT
    pv.id AS pago_id,
    IFNULL(pitpv.origin, 'PHONE') AS producto,
    '' AS cus,
    pv.pv_po_id AS referencia_pago,
    cust.dni AS nro_documento,
    CASE WHEN IFNULL(pitpv.origin,'PHONE') = 'PHONE'
         THEN CONCAT('PH', LPAD(pvo.contract_id, 7, '0'))
         ELSE CONCAT('TW', LPAD(pvo.contract_id, 7, '0'))
    END AS contrato,
    pv.amount AS valor_recibido,
    IFNULL(pictpv.name, 'Desconocido') AS tipo_pago,
    COALESCE(cspv.name, cspvtw.name, '') AS estado_antes_pago,
    pv.created_at AS fecha_recepcion,
    CONCAT(IFNULL(sap.firstName,''), ' ', IFNULL(sap.lastName,'')) AS ingresado_por,
    'PayValida' AS fuente_recaudo,
    'PayValida API' AS tipo_introduccion_pago
FROM alocreditprod.payvalida_payment_confirmation_order pv
JOIN alocreditprod.payvalida_order pvo ON pvo.order_id = pv.po_id
LEFT JOIN alocreditprod.payment_in_type pitpv ON pitpv.payment_efecty_id = pvo.id
JOIN contratos_unificados cu
       ON cu.contrato_id = pvo.contract_id
      AND cu.origen = IFNULL(pitpv.origin, 'PHONE')
JOIN alocreditprod.customer cust ON cust.id = cu.customer_id
LEFT JOIN alocreditprod.payment_incoming_types pictpv ON pictpv.id = pitpv.payment_type_id
LEFT JOIN alocreditprod.contracts_status cspv ON cspv.id = pitpv.contract_status_id
LEFT JOIN alocreditprod.twist_contract_status cspvtw ON cspvtw.id = pitpv.contract_status_id
LEFT JOIN alocreditprod.`user` sap ON sap.id = pitpv.salesman_id
WHERE pv.created_at >= :fecha_inicio
  AND pv.created_at < :fecha_fin

UNION ALL

-- PSE
SELECT DISTINCT
    ppc.id AS pago_id,
    IFNULL(pitpse.origin, 'PHONE') AS producto,
    ppc.id_pse AS cus,
    ppc.id_transaction AS referencia_pago,
    cust.dni AS nro_documento,
    CASE WHEN IFNULL(pitpse.origin,'PHONE') = 'PHONE'
         THEN CONCAT('PH', LPAD(ppc.id_reference, 7, '0'))
         ELSE CONCAT('TW', LPAD(ppc.id_reference, 7, '0'))
    END AS contrato,
    ppc.amount AS valor_recibido,
    IFNULL(pictpse.name, 'Desconocido') AS tipo_pago,
    COALESCE(cspse.name, cspsetw.name, '') AS estado_antes_pago,
    ppc.created_at AS fecha_recepcion,
    CONCAT(IFNULL(sapse.firstName,''), ' ', IFNULL(sapse.lastName,'')) AS ingresado_por,
    'PSE' AS fuente_recaudo,
    'PSE API' AS tipo_introduccion_pago
FROM alocreditprod.pse_payment_confirmation ppc
LEFT JOIN alocreditprod.payment_in_type pitpse ON pitpse.payment_pse_id = ppc.id
JOIN contratos_unificados cu
       ON cu.contrato_id = ppc.id_reference
      AND cu.origen = IFNULL(pitpse.origin, 'PHONE')
JOIN alocreditprod.customer cust ON cust.id = cu.customer_id
LEFT JOIN alocreditprod.payment_incoming_types pictpse ON pictpse.id = pitpse.payment_type_id
LEFT JOIN alocreditprod.contracts_status cspse ON cspse.id = pitpse.contract_status_id
LEFT JOIN alocreditprod.twist_contract_status cspsetw ON cspsetw.id = pitpse.contract_status_id
LEFT JOIN alocreditprod.`user` sapse ON sapse.id = pitpse.salesman_id
WHERE ppc.active = 1
  AND ppc.id_reference IS NOT NULL
  AND ppc.created_at >= :fecha_inicio
  AND ppc.created_at < :fecha_fin

UNION ALL

-- BANCOLOMBIA
SELECT
    pbc.id AS pago_id,
    IFNULL(pitb.origin, 'PHONE') AS producto,
    '' AS cus,
    pbc.id_transaction AS referencia_pago,
    cust.dni AS nro_documento,
    CASE WHEN IFNULL(pitb.origin,'PHONE') = 'PHONE'
         THEN CONCAT('PH', LPAD(pbc.contract_id, 7, '0'))
         ELSE CONCAT('TW', LPAD(pbc.contract_id, 7, '0'))
    END AS contrato,
    pbc.amount AS valor_recibido,
    IFNULL(pictb.name, 'Desconocido') AS tipo_pago,
    COALESCE(csb.name, csbtw.name, '') AS estado_antes_pago,
    pbc.created_at AS fecha_recepcion,
    CONCAT(IFNULL(sab.firstName,''), ' ', IFNULL(sab.lastName,'')) AS ingresado_por,
    'Bancolombia' AS fuente_recaudo,
    'Bancolombia CB API' AS tipo_introduccion_pago
FROM alocreditprod.payment_bancocolombia_confirmation pbc
LEFT JOIN alocreditprod.payment_in_type pitb ON pitb.payment_bancocolombia_id = pbc.id
JOIN contratos_unificados cu
       ON cu.contrato_id = pbc.contract_id
      AND cu.origen = IFNULL(pitb.origin, 'PHONE')
JOIN alocreditprod.customer cust ON cust.id = cu.customer_id
LEFT JOIN alocreditprod.payment_incoming_types pictb ON pictb.id = pitb.payment_type_id
LEFT JOIN alocreditprod.contracts_status csb ON csb.id = pitb.contract_status_id
LEFT JOIN alocreditprod.twist_contract_status csbtw ON csbtw.id = pitb.contract_status_id
LEFT JOIN alocreditprod.`user` sab ON sab.id = pitb.salesman_id
WHERE pbc.active = 1
  AND pbc.contract_id IS NOT NULL
  AND pbc.created_at >= :fecha_inicio
  AND pbc.created_at < :fecha_fin

UNION ALL

-- PUNTO RED
SELECT
    pr.id AS pago_id,
    IFNULL(pitpr.origin, 'PHONE') AS producto,
    '' AS cus,
    pr.id_transaction AS referencia_pago,
    cust.dni AS nro_documento,
    CASE WHEN IFNULL(pitpr.origin,'PHONE') = 'PHONE'
         THEN CONCAT('PH', LPAD(pr.id_reference, 7, '0'))
         ELSE CONCAT('TW', LPAD(pr.id_reference, 7, '0'))
    END AS contrato,
    pr.amount AS valor_recibido,
    IFNULL(pictpr.name, 'Desconocido') AS tipo_pago,
    COALESCE(cspr.name, csprtw.name, '') AS estado_antes_pago,
    pr.created_at AS fecha_recepcion,
    CONCAT(IFNULL(sapr.firstName,''), ' ', IFNULL(sapr.lastName,'')) AS ingresado_por,
    'PuntoRed' AS fuente_recaudo,
    'PuntoRed API' AS tipo_introduccion_pago
FROM alocreditprod.puntored_payment_confirmation pr
LEFT JOIN alocreditprod.payment_in_type pitpr ON pitpr.payment_punto_red_id = pr.id
JOIN contratos_unificados cu
       ON cu.contrato_id = pr.id_reference
      AND cu.origen = IFNULL(pitpr.origin, 'PHONE')
JOIN alocreditprod.customer cust ON cust.id = cu.customer_id
LEFT JOIN alocreditprod.payment_incoming_types pictpr ON pictpr.id = pitpr.payment_type_id
LEFT JOIN alocreditprod.contracts_status cspr ON cspr.id = pitpr.contract_status_id
LEFT JOIN alocreditprod.twist_contract_status csprtw ON csprtw.id = pitpr.contract_status_id
LEFT JOIN alocreditprod.`user` sapr ON sapr.id = pitpr.salesman_id
WHERE pr.active = 1
  AND pr.id_reference IS NOT NULL
  AND pr.created_at >= :fecha_inicio
  AND pr.created_at < :fecha_fin
"""


# ============================================================
# Postgres PDS — TW 2.0
# ============================================================
SQL_TW20 = """
SELECT
    '2TW-' || cl.external_id   AS contrato_id,
    cl.external_id             AS cus,
    p.transaction_id           AS id_transaccion,
    cli.id                     AS cliente_id,
    cli.full_name              AS nombre,
    cli.identification_number  AS documento,
    p.amount                   AS monto,
    (p.payment_date AT TIME ZONE 'UTC' AT TIME ZONE 'America/Bogota') AS fecha_pago,
    CASE
        WHEN p.gateway = 'PAYTY'    THEN 'PSE'
        WHEN p.gateway = 'DEVELOOP' THEN p.extra_data::json->>'channel'
        WHEN p.gateway = 'MANUAL'   THEN 'Manual'
        ELSE p.gateway
    END                        AS fuente_recaudo
FROM payments p
LEFT JOIN credit_lines cl ON cl.id = p.line_id
LEFT JOIN clients cli     ON cli.id = cl.client_id
WHERE p.status = 'PROCESSED'
  AND (p.payment_date AT TIME ZONE 'UTC' AT TIME ZONE 'America/Bogota')::date
      BETWEEN :desde AND :hasta
ORDER BY p.payment_date DESC
"""
