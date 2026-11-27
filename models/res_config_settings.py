from odoo import fields, models

from .config import PARAM_ALERT_DAYS, PARAM_DEADLINE_DAYS


class ResCompany(models.Model):
    _inherit = 'res.company'

    wb_deadline_alert_user_ids = fields.Many2many(
        'res.users', 'wb_deadline_alert_user_rel', 'company_id', 'user_id',
        string='Notificar fecha límite de recolección', domain=[('share', '=', False)])


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    wb_collection_deadline_days = fields.Integer(
        string='Días para recolectar', config_parameter=PARAM_DEADLINE_DAYS, default=8,
        help='Fecha límite de recolección (y de reembolso) = fecha de creación del ticket + estos días naturales.')
    wb_deadline_alert_days = fields.Integer(
        string='Avisar con anticipación (días)', config_parameter=PARAM_ALERT_DAYS, default=2,
        help='Cuántos días antes de la fecha límite se pinta la tarjeta en amarillo y se avisa en el chatter.')
    wb_deadline_alert_user_ids = fields.Many2many(
        related='company_id.wb_deadline_alert_user_ids', readonly=False)
