from odoo import fields, models


class HelpdeskStage(models.Model):
    _inherit = 'helpdesk.stage'

    wb_stage_code = fields.Char(
        string='Código de etapa (seguimiento)', index=True, copy=False,
        help='Identificador técnico que usa wb_helpdesk_complement para reconocer la etapa '
             '(etapa inicial, recepción en bodega, incidencia...). No lo cambies.')
