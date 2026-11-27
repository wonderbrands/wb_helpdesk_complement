from odoo import fields, models


class WbHelpdeskCollectionReason(models.Model):
    _name = 'wb.helpdesk.collection.reason'
    _description = 'Motivo de recolección'
    _order = 'sequence, name'

    name = fields.Char(string='Motivo', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ('name_uniq', 'unique (name)', 'Ya existe un motivo de recolección con ese nombre.'),
    ]
