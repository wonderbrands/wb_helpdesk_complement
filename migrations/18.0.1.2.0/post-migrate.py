"""1.1 → 1.2: la "fecha próxima de reembolso" se unificó con la fecha límite de recolección.
Se borran el cron, la actividad y los parámetros del reembolso y se renombra la alerta."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    old_type = env.ref('wb_helpdesk_complement.mail_activity_type_refund_review', raise_if_not_found=False)
    new_type = env.ref('wb_helpdesk_complement.mail_activity_type_deadline_review', raise_if_not_found=False)
    if old_type and new_type:
        env['mail.activity'].search([('activity_type_id', '=', old_type.id)]).activity_type_id = new_type
    for xmlid in ('wb_helpdesk_complement.ir_cron_refund_alerts',
                  'wb_helpdesk_complement.mail_activity_type_refund_review',
                  'wb_helpdesk_complement.param_refund_days'):
        record = env.ref(xmlid, raise_if_not_found=False)
        if record:
            record.unlink()
    params = env['ir.config_parameter'].sudo()
    old_alert_days = env.ref('wb_helpdesk_complement.param_refund_alert_days', raise_if_not_found=False)
    if old_alert_days:
        params.set_param('wb_helpdesk_complement.deadline_alert_days', old_alert_days.value)
        old_alert_days.unlink()
    # Usuarios a notificar: se conservan los que ya estaban configurados para el reembolso.
    cr.execute("SELECT to_regclass('wb_refund_alert_user_rel')")
    if cr.fetchone()[0]:
        cr.execute("""
            INSERT INTO wb_deadline_alert_user_rel (company_id, user_id)
            SELECT company_id, user_id FROM wb_refund_alert_user_rel
            ON CONFLICT DO NOTHING
        """)
        cr.execute("DROP TABLE wb_refund_alert_user_rel")
    # Alerta ya enviada: se conserva con el nombre nuevo; la fecha de reembolso desaparece.
    cr.execute("SELECT 1 FROM information_schema.columns WHERE table_name = 'helpdesk_ticket' "
               "AND column_name = 'wb_refund_alert_sent'")
    if cr.fetchone():
        cr.execute("UPDATE helpdesk_ticket SET wb_deadline_alert_sent = wb_refund_alert_sent "
                   "WHERE wb_deadline_alert_sent IS NULL")
    cr.execute("ALTER TABLE helpdesk_ticket DROP COLUMN IF EXISTS wb_refund_alert_sent, "
               "DROP COLUMN IF EXISTS wb_refund_date")
    from odoo.addons.wb_helpdesk_complement import _wb_default_alert_users
    _wb_default_alert_users(env)
