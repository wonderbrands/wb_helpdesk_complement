from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


ATTEMPT_STATES = [
    ('scheduled', 'Programado'),
    ('collected', 'Recolectado'),
    ('incidence', 'Incidencia'),
    ('cancelled', 'Cancelado'),
]


class WbHelpdeskCollectionAttempt(models.Model):
    """Un envío / intento de recolección (carrier + guía).

    Un ticket puede tener varios: al agregar uno nuevo, los anteriores que seguían abiertos
    quedan como Cancelados (histórico). El último intento es el "vigente" y su estatus se
    sincroniza con la etapa del ticket.
    """
    _name = 'wb.helpdesk.collection.attempt'
    _inherit = ['wb.helpdesk.ticket.child.tracking']
    _description = 'Intento de recolección'
    _order = 'ticket_id, attempt_number, id'
    _rec_name = 'tracking_number'

    _wb_tracked_fields = ('carrier_id', 'tracking_number', 'cost', 'scheduled_date',
                          'incidence_type_id', 'incidence_note', 'state')

    ticket_id = fields.Many2one('helpdesk.ticket', string='Ticket', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='ticket_id.company_id', store=True)
    currency_id = fields.Many2one(related='company_id.currency_id', string='Moneda')
    attempt_number = fields.Integer(string='Intento', readonly=True, copy=False)
    carrier_id = fields.Many2one('carriers.list', string='Carrier', required=True)
    tracking_number = fields.Char(string='Número de guía', required=True, index=True, copy=False)
    cost = fields.Monetary(string='Costo de recolección', currency_field='currency_id')
    scheduled_date = fields.Date(string='Fecha programada')
    incidence_type_id = fields.Many2one('wb.helpdesk.collection.incidence', string='Incidencia')
    incidence_note = fields.Text(string='Detalle de la incidencia')
    state = fields.Selection(ATTEMPT_STATES, string='Estatus', default='scheduled', required=True, readonly=True)

    _sql_constraints = [
        ('cost_positive', 'CHECK (cost >= 0)', 'El costo de recolección no puede ser negativo.'),
    ]

    def _wb_track_label(self):
        self.ensure_one()
        return _('Intento %s', self.attempt_number or '')

    @api.depends('attempt_number', 'tracking_number')
    def _compute_display_name(self):
        for attempt in self:
            attempt.display_name = '%s · %s' % (_('Intento %s', attempt.attempt_number or ''), attempt.tracking_number or '')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('tracking_number'):
                vals['tracking_number'] = vals['tracking_number'].strip()
        # El número se asigna antes de crear para que el chatter lo muestre.
        next_numbers = {}
        for vals in vals_list:
            ticket_id = vals.get('ticket_id')
            if ticket_id and not vals.get('attempt_number'):
                if ticket_id not in next_numbers:
                    last = self.search([('ticket_id', '=', ticket_id)], order='attempt_number desc', limit=1)
                    next_numbers[ticket_id] = last.attempt_number + 1
                vals['attempt_number'] = next_numbers[ticket_id]
                next_numbers[ticket_id] += 1
        attempts = super().create(vals_list)
        if not self.env.context.get('wb_skip_attempt_rules'):
            for ticket in attempts.ticket_id:
                ticket._wb_after_new_attempt()
        return attempts

    def write(self, vals):
        if vals.get('tracking_number'):
            vals['tracking_number'] = vals['tracking_number'].strip()
        return super().write(vals)

    def action_wb_duplicate(self):
        """Duplica el envío como un intento nuevo (mismo carrier, guía, costo y fecha programada).
        Aplican las reglas de un envío nuevo: el vigente anterior queda Cancelado y debe tener su incidencia."""
        self.ensure_one()
        self.create({
            'ticket_id': self.ticket_id.id,
            'carrier_id': self.carrier_id.id,
            'tracking_number': self.tracking_number,
            'cost': self.cost,
            'scheduled_date': self.scheduled_date,
        })
        return True

    @api.onchange('tracking_number')
    def _onchange_tracking_number(self):
        number = (self.tracking_number or '').strip()
        if not number:
            return
        if number != self.tracking_number:
            self.tracking_number = number
        duplicate = self.search([('tracking_number', '=ilike', number), ('id', '!=', self._origin.id)], limit=1)
        if duplicate:
            return {'warning': {
                'title': _('Guía duplicada'),
                'message': _('La guía %(guide)s ya está registrada en el ticket %(ticket)s (intento %(attempt)s).',
                             guide=number, ticket=duplicate.ticket_id.wb_folio or duplicate.ticket_id.display_name,
                             attempt=duplicate.attempt_number),
            }}

    @api.constrains('state', 'incidence_type_id', 'attempt_number')
    def _check_incidence_type(self):
        for ticket in self.ticket_id:
            last = ticket._wb_last_attempt()
            for attempt in ticket.wb_attempt_ids:
                needs_incidence = attempt.state == 'incidence' or (attempt.state == 'cancelled' and attempt != last)
                if needs_incidence and not attempt.incidence_type_id:
                    raise ValidationError(_(
                        'Captura la incidencia del intento %(attempt)s (guía %(guide)s) del ticket %(ticket)s: '
                        'es obligatoria cuando el intento tuvo una incidencia o se reemplazó por otro.',
                        attempt=attempt.attempt_number, guide=attempt.tracking_number,
                        ticket=ticket.wb_folio or ticket.display_name))
