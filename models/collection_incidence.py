from odoo import fields, models


class WbHelpdeskCollectionIncidence(models.Model):
    _name = 'wb.helpdesk.collection.incidence'
    _description = 'Tipo de incidencia de recolección'
    _order = 'sequence, id'

    name = fields.Char(string='Incidencia', required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ('name_uniq', 'unique (name)', 'Ya existe una incidencia con ese nombre.'),
    ]
