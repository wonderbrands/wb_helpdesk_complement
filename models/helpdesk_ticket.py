import re
from datetime import timedelta

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.osv import expression

from . import config
from .helpdesk_team import (STAGE_CANCELLED, STAGE_COLLECTED, STAGE_INCIDENCE, STAGE_PENDING, STAGE_RECEIVED,
                            STAGES_REQUIRE_GUIDE)

ALERT_STATES = [('none', 'Sin alerta'), ('soon', 'Próxima'), ('overdue', 'Vencida')]

FOLIO_SEQUENCE_CODE = 'wb_helpdesk_complement.folio'


class HelpdeskTicket(models.Model):
    _inherit = 'helpdesk.ticket'

    # ------------------------------------------------------------------
    # Comunes a todos los procesos de seguimiento
    # ------------------------------------------------------------------
    wb_process_type = fields.Selection(
        related='team_id.wb_process_type', store=True, string='Proceso de seguimiento')
    wb_stage_code = fields.Char(related='stage_id.wb_stage_code', string='Código de etapa')
    wb_folio = fields.Char(
        string='Folio de seguimiento', readonly=True, copy=False, index=True,
        help='Folio interno secuencial. Se asigna solo al crear el ticket en un equipo con proceso de seguimiento.')
    # No se usa `user_id`: en Helpdesk ese campo es "Asignado a".
    wb_requester_id = fields.Many2one(
        'res.users', string='Solicitante', tracking=True,
        domain=[('share', '=', False)],
        default=lambda self: self.env.user if not self.env.user.share else False)

    # ------------------------------------------------------------------
    # Proceso: Recolección
    # ------------------------------------------------------------------
    # Envíos / intentos de recolección. Carrier, guía y fecha programada del ticket son un resumen
    # del último intento (para lista, kanban y búsqueda); se capturan en los intentos.
    wb_attempt_ids = fields.One2many(
        'wb.helpdesk.collection.attempt', 'ticket_id', string='Envíos / intentos de recolección', copy=False)
    wb_attempt_count = fields.Integer(
        string='Intentos', compute='_compute_wb_attempt_summary', store=True)
    wb_carrier_id = fields.Many2one(
        'carriers.list', string='Carrier', compute='_compute_wb_attempt_summary', store=True,
        help='Carrier del último intento de recolección.')
    wb_tracking_number = fields.Char(
        string='Número de guía', compute='_compute_wb_attempt_summary', store=True, index=True,
        help='Guía del último intento de recolección.')
    wb_scheduled_date = fields.Date(
        string='Fecha programada de recolección', compute='_compute_wb_attempt_summary', store=True,
        help='Fecha programada del último intento de recolección.')
    wb_currency_id = fields.Many2one(related='company_id.currency_id', string='Moneda')
    wb_collection_cost = fields.Monetary(
        string='Costo de recolección', compute='_compute_wb_attempt_summary', store=True,
        currency_field='wb_currency_id',
        help='Costo del envío activo. Los envíos cancelados no suman.')
    # También es la fecha límite de reembolso: si para entonces no se recibió en bodega, se alerta.
    wb_collection_deadline = fields.Date(
        string='Fecha límite de recolección', compute='_compute_wb_collection_deadline', store=True, copy=False,
        help='Fecha de creación del ticket + los días configurados en Ajustes de seguimientos al momento de crearlo. '
             'Cambiar los días después no recalcula los tickets existentes.')
    wb_deadline_alert_state = fields.Selection(
        ALERT_STATES, string='Alerta de fecha límite', compute='_compute_wb_deadline_alert_state',
        search='_search_wb_deadline_alert_state')
    wb_deadline_alert_sent = fields.Selection(
        [('soon', 'Próxima'), ('overdue', 'Vencida')], string='Última alerta de fecha límite enviada',
        copy=False, readonly=True)
    wb_stage_locked = fields.Boolean(
        compute='_compute_wb_stage_locked',
        help='El usuario actual no puede cambiar el estatus en la mesa de este ticket.')
    wb_collection_reason_id = fields.Many2one(
        'wb.helpdesk.collection.reason', string='Motivo de recolección', tracking=True)
    wb_marketplace = fields.Char(
        string='Marketplace', compute='_compute_wb_marketplace', store=True, readonly=False, tracking=True,
        help='Se toma del Marketplace de la SO; se puede capturar a mano si no hay SO.')
    # Dirección de recolección: captura libre en el ticket (no es un contacto).
    wb_pickup_name = fields.Char(string='Nombre del cliente', tracking=True)
    wb_pickup_phone = fields.Char(string='Teléfono', tracking=True)
    wb_pickup_phone2 = fields.Char(string='Teléfono alterno', tracking=True)
    wb_pickup_street = fields.Char(string='Calle', tracking=True)
    wb_pickup_street_number = fields.Char(string='Número exterior', tracking=True)
    wb_pickup_street_number2 = fields.Char(string='Número interior', tracking=True)
    wb_pickup_colony = fields.Char(string='Colonia', tracking=True)
    wb_pickup_city = fields.Char(string='Alcaldía o municipio', tracking=True)
    # Texto (no número) para conservar ceros a la izquierda; se valida que sean 5 dígitos.
    wb_pickup_zip = fields.Char(string='Código Postal', tracking=True)
    wb_pickup_state_id = fields.Many2one(
        'res.country.state', string='Estado', domain="[('country_id.code', '=', 'MX')]", tracking=True)
    wb_pickup_between_streets = fields.Char(string='Entre calles', tracking=True)
    wb_pickup_references = fields.Text(string='Referencias', tracking=True)
    wb_pickup_facade = fields.Text(string='Fachada', tracking=True,
                                   help='Descripción de la fachada (color, portón, etc.).')
    # Bitácora de updates del carrier (manual hoy; la integración de rastreo escribirá aquí).
    wb_carrier_updates = fields.Text(string='Updates del carrier', copy=False, readonly=True)
    wb_carrier_update_new = fields.Char(string='Nuevo update', copy=False)
    wb_received_date = fields.Datetime(
        string='Fecha de recepción en bodega', tracking=True, copy=False,
        help='Se llena sola cuando el ticket pasa a "Recibido en bodega".')
    wb_collection_line_ids = fields.One2many(
        'wb.helpdesk.collection.line', 'ticket_id', string='Productos a recolectar', copy=True)
    wb_product_summary = fields.Char(
        string='Productos / SKU', compute='_compute_wb_collection_totals', store=True)
    wb_qty_requested = fields.Float(
        string='Piezas solicitadas', compute='_compute_wb_collection_totals', store=True)
    wb_qty_received = fields.Float(
        string='Piezas recibidas', compute='_compute_wb_collection_totals', store=True)
    wb_total_weight = fields.Float(
        string='Peso total (kg)', compute='_compute_wb_collection_totals', store=True, digits='Stock Weight')
    wb_has_difference = fields.Boolean(
        string='Recibido con diferencias', compute='_compute_wb_collection_totals', store=True,
        help='Ya se recibió en bodega y lo recibido no coincide con lo solicitado.')

    _sql_constraints = [
        ('wb_folio_uniq', 'unique (wb_folio)', 'El folio de seguimiento debe ser único.'),
    ]

    # ------------------------------------------------------------------
    # Computes / onchanges / constraints
    # ------------------------------------------------------------------
    @api.depends('sale_order_id')
    def _compute_wb_marketplace(self):
        for ticket in self:
            ticket.wb_marketplace = ticket.sale_order_id.channel or ticket.wb_marketplace

    @api.depends('wb_collection_line_ids.product_id', 'wb_collection_line_ids.quantity',
                 'wb_collection_line_ids.qty_received', 'wb_collection_line_ids.total_weight',
                 'wb_received_date')
    def _compute_wb_collection_totals(self):
        for ticket in self:
            lines = ticket.wb_collection_line_ids
            ticket.wb_product_summary = ', '.join(
                '%s x %g' % (line.product_id.default_code or line.product_id.name, line.quantity)
                for line in lines if line.product_id
            ) or False
            ticket.wb_qty_requested = sum(lines.mapped('quantity'))
            ticket.wb_qty_received = sum(lines.mapped('qty_received'))
            ticket.wb_total_weight = sum(lines.mapped('total_weight'))
            ticket.wb_has_difference = bool(
                ticket.wb_received_date
                and any(line.qty_received != line.quantity for line in lines))

    @api.onchange('sale_order_id')
    def _onchange_wb_sale_order_id(self):
        # CX suele capturar primero la SO: el cliente se llena solo.
        # La dirección de recolección no se propone desde la SO: se captura siempre a mano.
        if self.wb_process_type and self.sale_order_id and not self.partner_id:
            self.partner_id = self.sale_order_id.partner_id

    def action_wb_add_carrier_update(self):
        for ticket in self:
            text = (ticket.wb_carrier_update_new or '').strip()
            if text:
                ticket._wb_append_carrier_update(text)
            ticket.wb_carrier_update_new = False
        return True

    def _wb_append_carrier_update(self, text, author=None):
        """Agrega una línea fechada al inicio de la bitácora del carrier (lo más reciente arriba).
        Lo usa el botón "Agregar" y lo usará la integración de rastreo (author='Rastreo automático')."""
        self.ensure_one()
        stamp = fields.Datetime.context_timestamp(self, fields.Datetime.now()).strftime('%d/%m/%Y %H:%M')
        line = '%s · %s: %s' % (stamp, author or self.env.user.name, text)
        self.wb_carrier_updates = '%s\n%s' % (line, self.wb_carrier_updates) if self.wb_carrier_updates else line

    @api.depends('wb_attempt_ids.attempt_number', 'wb_attempt_ids.carrier_id', 'wb_attempt_ids.tracking_number',
                 'wb_attempt_ids.scheduled_date', 'wb_attempt_ids.cost', 'wb_attempt_ids.state')
    def _compute_wb_attempt_summary(self):
        for ticket in self:
            last = ticket._wb_last_attempt()
            ticket.wb_attempt_count = len(ticket.wb_attempt_ids)
            ticket.wb_carrier_id = last.carrier_id
            ticket.wb_tracking_number = last.tracking_number
            ticket.wb_scheduled_date = last.scheduled_date
            ticket.wb_collection_cost = sum(
                ticket.wb_attempt_ids.filtered(lambda a: a.state != 'cancelled').mapped('cost'))

    def _wb_last_attempt(self):
        """Intento vigente: el de mayor número."""
        self.ensure_one()
        return self.wb_attempt_ids.sorted(lambda a: (a.attempt_number, a._origin.id or 0))[-1:]

    @api.depends('create_date', 'wb_process_type')
    def _compute_wb_collection_deadline(self):
        # Se fija una sola vez (con los días vigentes al crear el ticket o al pasarlo a un equipo de recolección).
        days = config.get_days(self.env, config.PARAM_DEADLINE_DAYS)
        for ticket in self:
            if ticket.wb_collection_deadline or ticket.wb_process_type != 'recoleccion':
                continue
            base = fields.Date.context_today(ticket, ticket.create_date or fields.Datetime.now())
            ticket.wb_collection_deadline = base + timedelta(days=days)

    @api.depends('wb_process_type', 'wb_collection_deadline', 'stage_id')
    def _compute_wb_deadline_alert_state(self):
        # Aplica mientras el ticket siga abierto (hasta Recibido en bodega o Cancelado).
        today = config.today(self)
        alert_days = config.get_days(self.env, config.PARAM_ALERT_DAYS)
        for ticket in self:
            open_collection = ticket.wb_process_type == 'recoleccion' and not ticket.stage_id.fold
            ticket.wb_deadline_alert_state = config.alert_state(
                ticket.wb_collection_deadline, today, alert_days) if open_collection else 'none'

    def _search_wb_deadline_alert_state(self, operator, value):
        if operator not in ('=', 'in') or not value:
            raise UserError(_('Búsqueda no soportada en la alerta de fecha límite.'))
        values = [value] if isinstance(value, str) else list(value)
        today = config.today(self)
        limit = today + timedelta(days=config.get_days(self.env, config.PARAM_ALERT_DAYS))
        base = [('wb_process_type', '=', 'recoleccion'), ('stage_id.fold', '=', False)]
        domains = []
        if 'overdue' in values:
            domains.append(base + [('wb_collection_deadline', '<', today)])
        if 'soon' in values:
            domains.append(base + [('wb_collection_deadline', '>=', today), ('wb_collection_deadline', '<=', limit)])
        if not domains:
            raise UserError(_('Búsqueda no soportada en la alerta de fecha límite.'))
        return expression.OR(domains)

    @api.constrains('wb_pickup_zip')
    def _check_wb_pickup_zip(self):
        for ticket in self:
            if ticket.wb_pickup_zip and not re.fullmatch(r'\d{5}', ticket.wb_pickup_zip):
                raise ValidationError(_('El código postal de recolección debe tener 5 dígitos (p. ej. 04000).'))

    @api.constrains('stage_id')
    def _check_wb_stage_requirements(self):
        for ticket in self:
            code = ticket.stage_id.wb_stage_code
            if code not in STAGES_REQUIRE_GUIDE and code != STAGE_INCIDENCE:
                continue
            last = ticket._wb_last_attempt()
            if code in STAGES_REQUIRE_GUIDE and (not last or last.state == 'cancelled'):
                raise ValidationError(_(
                    'Para pasar el ticket %(ticket)s a "%(stage)s" agrega primero un envío con Carrier y Número de '
                    'guía en "Envíos / intentos de recolección".',
                    ticket=ticket.wb_folio or ticket.display_name, stage=ticket.stage_id.name))
            if code == STAGE_INCIDENCE and not last.incidence_type_id:
                raise ValidationError(_(
                    'Para pasar el ticket %s a "Incidencia" captura la incidencia en el envío vigente '
                    '(sección "Envíos / intentos de recolección").',
                    ticket.wb_folio or ticket.display_name))

    def _wb_sync_attempt_state(self):
        """El estatus del intento vigente sigue a la etapa del ticket."""
        for ticket in self:
            last = ticket._wb_last_attempt()
            code = ticket.stage_id.wb_stage_code
            if not last or not code:
                continue
            new_state = {
                STAGE_COLLECTED: 'collected',
                STAGE_RECEIVED: 'collected',
                STAGE_INCIDENCE: 'incidence',
                STAGE_CANCELLED: 'cancelled' if last.state != 'collected' else False,
                STAGE_PENDING: 'scheduled' if last.state in ('incidence', 'collected') else False,
            }.get(code)
            if new_state and new_state != last.state:
                last.state = new_state

    def _wb_after_new_attempt(self):
        """Al agregar un intento: los anteriores abiertos pasan a Cancelado (histórico)
        y, si el ticket estaba en Incidencia, regresa a Pendiente."""
        for ticket in self:
            last = ticket._wb_last_attempt()
            previous = ticket.wb_attempt_ids - last
            previous.filtered(lambda a: a.state in ('scheduled', 'incidence')).state = 'cancelled'
            if ticket.stage_id.wb_stage_code == STAGE_INCIDENCE:
                pending = self.env['helpdesk.stage'].search(
                    [('wb_stage_code', '=', STAGE_PENDING), ('team_ids', 'in', ticket.team_id.id)], limit=1)
                if pending:
                    # Movimiento del sistema: aplica aunque el usuario no pueda cambiar el estatus.
                    ticket.sudo().stage_id = pending

    # ------------------------------------------------------------------
    # Alertas de fecha límite de recolección / reembolso (cron diario)
    # ------------------------------------------------------------------
    @api.model
    def _cron_wb_deadline_alerts(self):
        tickets = self.search([('wb_deadline_alert_state', 'in', ['soon', 'overdue'])])
        for ticket in tickets:
            state = ticket.wb_deadline_alert_state
            if state == 'overdue' and ticket.wb_deadline_alert_sent != 'overdue':
                ticket._wb_send_deadline_alert('overdue')
            elif state == 'soon' and not ticket.wb_deadline_alert_sent:
                ticket._wb_send_deadline_alert('soon')

    def _wb_send_deadline_alert(self, state):
        self.ensure_one()
        users = (self.company_id or self.env.company).wb_deadline_alert_user_ids
        date_str = self.wb_collection_deadline.strftime('%d/%m/%Y')
        if state == 'overdue':
            body = Markup(_('<b>⚠️ Se superó la fecha límite de recolección / reembolso</b> (%s) '
                            'y el producto aún no se recibe en bodega.')) % date_str
        else:
            body = Markup(_('<b>⏰ La fecha límite de recolección / reembolso está por llegar:</b> %s.')) % date_str
        self.message_post(
            body=body, partner_ids=users.partner_id.ids,
            message_type='comment', subtype_xmlid='mail.mt_comment')
        activity_type = self.env.ref('wb_helpdesk_complement.mail_activity_type_deadline_review',
                                     raise_if_not_found=False)
        if activity_type and not self.activity_ids.filtered(lambda a: a.activity_type_id == activity_type):
            responsible = self.wb_requester_id or self.user_id or users[:1] or self.env.user
            self.activity_schedule(
                activity_type_id=activity_type.id, date_deadline=self.wb_collection_deadline,
                summary=_('Revisar fecha límite de recolección'), user_id=responsible.id)
        self.wb_deadline_alert_sent = state

    # ------------------------------------------------------------------
    # Permisos: grupos que no pueden cambiar el estatus por mesa
    # ------------------------------------------------------------------
    @api.depends('team_id')
    @api.depends_context('uid')
    def _compute_wb_stage_locked(self):
        for ticket in self:
            ticket.wb_stage_locked = bool(ticket.team_id) and ticket.team_id._wb_user_stage_locked()

    def _wb_check_stage_change_allowed(self, vals):
        """Bloquea el cambio de etapa a los grupos restringidos en la mesa del ticket.
        Los movimientos que hace el sistema (p. ej. Incidencia → Pendiente al agregar un envío)
        corren con sudo y no pasan por aquí."""
        if self.env.su:
            return
        new_stage = vals['stage_id']
        new_team = self.env['helpdesk.team'].browse(vals['team_id']) if vals.get('team_id') else None
        for ticket in self:
            if ticket.stage_id.id == new_stage:
                continue
            for team in (ticket.team_id | (new_team or ticket.team_id)):
                if team._wb_user_stage_locked():
                    raise UserError(_('No tienes permiso para cambiar el estatus de los tickets de la mesa "%s".',
                                      team.name))

    @api.model
    def _get_mail_message_access(self, res_ids, operation, model_name=None):
        # "Solo lectura" puede comentar en el chatter de los tickets aunque no pueda editarlos.
        if (operation == 'create' and (not model_name or model_name == self._name)
                and self.env.user.has_group('wb_helpdesk_complement.group_wb_helpdesk_readonly')):
            return 'read'
        return super()._get_mail_message_access(res_ids, operation, model_name=model_name)

    # ------------------------------------------------------------------
    # ORM
    # ------------------------------------------------------------------
    @api.model
    def default_get(self, fields_list):
        # Las acciones de cada proceso (p. ej. menú Recolecciones) mandan `wb_default_process_type`
        # para que el ticket nuevo caiga en un equipo de ese proceso.
        process = self.env.context.get('wb_default_process_type')
        if process and not self.env.context.get('default_team_id'):
            Team = self.env['helpdesk.team']
            team = (Team.search([('wb_process_type', '=', process), ('member_ids', 'in', self.env.uid)], limit=1)
                    or Team.search([('wb_process_type', '=', process)], limit=1))
            if team:
                self = self.with_context(default_team_id=team.id)
        return super().default_get(fields_list)

    @api.model_create_multi
    def create(self, vals_list):
        # Los renglones que vienen con el ticket nuevo no se anuncian uno por uno en el chatter.
        tickets = super(HelpdeskTicket, self.with_context(wb_no_child_track=True)).create(vals_list)
        tickets = tickets.with_env(self.env)
        tickets._wb_assign_folio()
        tickets._wb_set_received_date()
        tickets._wb_sync_attempt_state()
        return tickets

    def write(self, vals):
        if vals.get('stage_id'):
            self._wb_check_stage_change_allowed(vals)
        res = super().write(vals)
        if 'team_id' in vals:
            self._wb_assign_folio()
        if 'stage_id' in vals:
            self._wb_set_received_date()
            self._wb_sync_attempt_state()
        return res

    def _wb_assign_folio(self):
        sequence = self.env['ir.sequence'].sudo()
        for ticket in self.filtered(lambda t: t.wb_process_type and not t.wb_folio):
            ticket.wb_folio = sequence.next_by_code(FOLIO_SEQUENCE_CODE)

    def _wb_set_received_date(self):
        to_stamp = self.filtered(lambda t: t.stage_id.wb_stage_code == STAGE_RECEIVED and not t.wb_received_date)
        if to_stamp:
            to_stamp.wb_received_date = fields.Datetime.now()

    @api.depends('wb_folio')
    def _compute_display_name(self):
        super()._compute_display_name()
        for ticket in self.filtered('wb_folio'):
            ticket.display_name = '%s - %s' % (ticket.wb_folio, ticket.display_name)

    @api.model
    def _search_display_name(self, operator, value):
        domain = super()._search_display_name(operator, value)
        if value and operator in ('ilike', '=ilike', 'like', '=like', '='):
            domain = ['|', ('wb_folio', operator, value)] + list(domain)
        return domain
