"""1.0 → 1.1: carrier, guía, fecha programada y motivo de incidencia pasan del ticket a los
intentos de recolección. Se respaldan las columnas viejas para que el post-migrate cree el
"Intento 1" (los campos del ticket ahora se calculan desde los intentos)."""

LEGACY = {
    'wb_carrier_id': 'wb_legacy_carrier_id',
    'wb_tracking_number': 'wb_legacy_tracking_number',
    'wb_scheduled_date': 'wb_legacy_scheduled_date',
    'wb_incidence_reason': 'wb_legacy_incidence_reason',
}


def _column_exists(cr, table, column):
    cr.execute("SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = %s",
               (table, column))
    return bool(cr.fetchone())


def migrate(cr, version):
    for old, new in LEGACY.items():
        if _column_exists(cr, 'helpdesk_ticket', old) and not _column_exists(cr, 'helpdesk_ticket', new):
            cr.execute(f'ALTER TABLE helpdesk_ticket RENAME COLUMN "{old}" TO "{new}"')
