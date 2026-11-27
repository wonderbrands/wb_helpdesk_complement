from odoo import SUPERUSER_ID, api

STATE_BY_STAGE = {
    'recoleccion_recolectado': 'collected',
    'recoleccion_recibido': 'collected',
    'recoleccion_incidencia': 'incidence',
    'recoleccion_cancelado': 'cancelled',
}


def _column_exists(cr, table, column):
    cr.execute("SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = %s",
               (table, column))
    return bool(cr.fetchone())


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {'wb_no_child_track': True})
    Ticket = env['helpdesk.ticket'].with_context(active_test=False)

    if _column_exists(cr, 'helpdesk_ticket', 'wb_legacy_tracking_number'):
        cr.execute("""
            SELECT id, wb_legacy_carrier_id, wb_legacy_tracking_number, wb_legacy_scheduled_date,
                   wb_legacy_incidence_reason
              FROM helpdesk_ticket
             WHERE wb_legacy_carrier_id IS NOT NULL
                OR COALESCE(wb_legacy_tracking_number, '') != ''
                OR COALESCE(wb_legacy_incidence_reason, '') != ''
        """)
        rows = cr.fetchall()
        other = env.ref('wb_helpdesk_complement.collection_incidence_other', raise_if_not_found=False)
        fallback_carrier = env['carriers.list'].search([], limit=1)
        Attempt = env['wb.helpdesk.collection.attempt']
        for ticket_id, carrier_id, number, scheduled, incidence in rows:
            ticket = Ticket.browse(ticket_id)
            state = STATE_BY_STAGE.get(ticket.stage_id.wb_stage_code, 'scheduled')
            vals = {
                'ticket_id': ticket_id,
                'attempt_number': 1,
                'carrier_id': carrier_id or fallback_carrier.id,
                'tracking_number': number or 'SIN-GUIA',
                'scheduled_date': scheduled,
                'incidence_note': incidence,
                'state': state,
            }
            if incidence or state == 'incidence':
                vals['incidence_type_id'] = other.id if other else False
            # Sin las reglas de "nuevo intento" (cancelar anteriores, mover etapa).
            Attempt.with_context(wb_skip_attempt_rules=True).create(vals)
        for column in ('wb_legacy_carrier_id', 'wb_legacy_tracking_number', 'wb_legacy_scheduled_date',
                       'wb_legacy_incidence_reason'):
            cr.execute(f'ALTER TABLE helpdesk_ticket DROP COLUMN IF EXISTS "{column}"')

    # La fecha límite de recolección es un campo calculado: Odoo la llena al crear la columna.
    from odoo.addons.wb_helpdesk_complement import _wb_default_alert_users
    _wb_default_alert_users(env)
