from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install', 'wb_helpdesk_complement')
class TestCollection(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.team = cls.env['helpdesk.team'].create({'name': 'Logística (test)', 'wb_process_type': 'recoleccion'})
        cls.other_team = cls.env['helpdesk.team'].create({'name': 'Soporte (test)'})
        cls.carrier = cls.env['carriers.list'].create({'name': 'Carrier Test', 'code': 'CTEST'})
        cls.product = cls.env['product.product'].create(
            {'name': 'Silla test', 'default_code': 'SKU-TEST-1', 'weight': 7.5})
        cls.Stage = cls.env['helpdesk.stage']
        cls.incidence = cls.env.ref('wb_helpdesk_complement.collection_incidence_customer_absent')
        cls.today = fields.Date.context_today(cls.env.user)

    def _stage(self, code):
        return self.Stage.search([('wb_stage_code', '=', code), ('team_ids', 'in', self.team.id)])

    def _ticket(self, guide='GUIA-001', **vals):
        values = {'name': 'Recolección test', 'team_id': self.team.id}
        if guide:
            values['wb_attempt_ids'] = [(0, 0, {'carrier_id': self.carrier.id, 'tracking_number': guide})]
        values.update(vals)
        return self.env['helpdesk.ticket'].create(values)

    def _add_attempt(self, ticket, guide, **vals):
        return self.env['wb.helpdesk.collection.attempt'].create(dict(
            {'ticket_id': ticket.id, 'carrier_id': self.carrier.id, 'tracking_number': guide}, **vals))

    def test_team_gets_process_stages(self):
        # Helpdesk además liga sus etapas nativas a todo equipo nuevo; esas no se tocan.
        codes = self.Stage.search([('team_ids', 'in', self.team.id), ('wb_stage_code', '!=', False)]).mapped('wb_stage_code')
        self.assertEqual(set(codes), {
            'recoleccion_pendiente', 'recoleccion_recolectado', 'recoleccion_recibido',
            'recoleccion_incidencia', 'recoleccion_cancelado'})
        self.assertTrue(self._stage('recoleccion_recibido').fold)
        self.assertTrue(self._stage('recoleccion_cancelado').fold)
        # Un segundo equipo reutiliza las mismas etapas en lugar de duplicarlas
        team2 = self.env['helpdesk.team'].create({'name': 'Logística 2 (test)', 'wb_process_type': 'recoleccion'})
        self.assertEqual(self.Stage.search_count([('wb_stage_code', '=', 'recoleccion_pendiente')]), 1)
        self.assertIn(team2, self._stage('recoleccion_pendiente').team_ids)

    def test_initial_stage_even_with_existing_stages(self):
        # Una etapa previa del equipo con menor secuencia no debe ganarle a "Pendiente"
        self.Stage.create({'name': 'Nuevo', 'sequence': 0, 'team_ids': [(4, self.team.id)]})
        ticket = self._ticket()
        self.assertEqual(ticket.stage_id.wb_stage_code, 'recoleccion_pendiente')

    def test_folio_and_requester(self):
        t1, t2 = self._ticket(), self._ticket(guide='GUIA-002')
        self.assertTrue(t1.wb_folio.startswith('SEG/'))
        self.assertNotEqual(t1.wb_folio, t2.wb_folio)
        self.assertEqual(t1.wb_requester_id, self.env.user)
        self.assertIn(t1.wb_folio, t1.display_name)
        # El folio se puede buscar desde el name_search (p. ej. al ligar tickets)
        self.assertIn(t1, self.env['helpdesk.ticket'].search([('display_name', 'ilike', t1.wb_folio)]))

    def test_no_folio_without_process_then_on_team_change(self):
        ticket = self.env['helpdesk.ticket'].create({'name': 'Duda', 'team_id': self.other_team.id})
        self.assertFalse(ticket.wb_folio)
        ticket.team_id = self.team
        self.assertTrue(ticket.wb_folio)

    def test_received_date_and_differences(self):
        ticket = self._ticket(wb_collection_line_ids=[(0, 0, {'product_id': self.product.id, 'quantity': 2})])
        self.assertEqual(ticket.wb_product_summary, 'SKU-TEST-1 x 2')
        self.assertFalse(ticket.wb_received_date)
        ticket.wb_collection_line_ids.qty_received = 1
        ticket.stage_id = self._stage('recoleccion_recibido')
        self.assertTrue(ticket.wb_received_date)
        self.assertTrue(ticket.wb_has_difference)
        ticket.wb_collection_line_ids.qty_received = 2
        self.assertFalse(ticket.wb_has_difference)

    def test_incidence_requires_incidence_on_attempt(self):
        ticket = self._ticket()
        with self.assertRaises(ValidationError):
            ticket.stage_id = self._stage('recoleccion_incidencia')
        attempt = ticket.wb_attempt_ids
        attempt.write({'incidence_type_id': self.incidence.id, 'incidence_note': 'Nadie abrió'})
        ticket.stage_id = self._stage('recoleccion_incidencia')
        self.assertEqual(attempt.state, 'incidence')
        # No se puede quitar la incidencia mientras el intento esté en Incidencia
        with self.assertRaises(ValidationError):
            attempt.incidence_type_id = False

    def test_guide_optional_until_collected(self):
        ticket = self._ticket(guide=False)
        self.assertEqual(ticket.wb_stage_code, 'recoleccion_pendiente')
        self.assertFalse(ticket.wb_attempt_ids)
        with self.assertRaises(ValidationError):
            ticket.stage_id = self._stage('recoleccion_recolectado')
        self._add_attempt(ticket, 'GUIA-777')
        ticket.stage_id = self._stage('recoleccion_recolectado')
        self.assertEqual(ticket.wb_stage_code, 'recoleccion_recolectado')
        self.assertEqual(ticket.wb_attempt_ids.state, 'collected')
        self.assertEqual(ticket.wb_tracking_number, 'GUIA-777')

    def test_new_attempt_keeps_history(self):
        ticket = self._ticket(guide='GUIA-A')
        first = ticket.wb_attempt_ids
        first.write({'incidence_type_id': self.incidence.id, 'cost': 150})
        ticket.stage_id = self._stage('recoleccion_incidencia')
        second = self._add_attempt(ticket, ' GUIA-B ', cost=120, scheduled_date=self.today)
        # El anterior queda cancelado como histórico y el ticket regresa a Pendiente
        self.assertEqual(first.state, 'cancelled')
        self.assertEqual(second.state, 'scheduled')
        self.assertEqual(second.attempt_number, 2)
        self.assertEqual(second.tracking_number, 'GUIA-B')
        self.assertEqual(ticket.wb_stage_code, 'recoleccion_pendiente')
        # Resumen en el ticket = último intento; el costo es solo el del envío activo (los cancelados no suman)
        self.assertEqual(ticket.wb_tracking_number, 'GUIA-B')
        self.assertEqual(ticket.wb_scheduled_date, self.today)
        self.assertEqual(ticket.wb_attempt_count, 2)
        self.assertEqual(ticket.wb_collection_cost, 120)
        # Para reemplazar el intento 2 hay que capturar antes su incidencia
        with self.assertRaises(ValidationError):
            self._add_attempt(ticket, 'GUIA-C')
        # Cancelar el ticket cancela el intento vigente (sin exigir incidencia)
        ticket.stage_id = self._stage('recoleccion_cancelado')
        self.assertEqual(second.state, 'cancelled')
        self.assertEqual(ticket.wb_collection_cost, 0)

    def test_duplicate_attempt(self):
        ticket = self._ticket(guide='GUIA-DUPL')
        first = ticket.wb_attempt_ids
        first.write({'cost': 200, 'scheduled_date': self.today})
        # Sin incidencia en el vigente no se puede reemplazar
        with self.assertRaises(ValidationError):
            first.action_wb_duplicate()
        first.incidence_type_id = self.incidence
        first.action_wb_duplicate()
        second = ticket.wb_attempt_ids - first
        self.assertEqual(second.attempt_number, 2)
        self.assertEqual((second.carrier_id, second.tracking_number, second.cost, second.scheduled_date),
                         (self.carrier, 'GUIA-DUPL', 200, self.today))
        self.assertEqual(second.state, 'scheduled')
        self.assertFalse(second.incidence_type_id)
        self.assertEqual(first.state, 'cancelled')
        self.assertEqual(ticket.wb_collection_cost, 200)

    def test_package_data_from_product(self):
        product = self.env['product.product'].create({
            'name': 'Cama test', 'default_code': 'SKU-CAMA', 'weight': 40, 'packages_number': 2,
            'packing_weight': 45.5, 'packing_length': 200, 'packing_width': 100, 'packing_height': 30})
        ticket = self._ticket()
        with Form(ticket) as form:
            self._fill_address(form)
            with form.wb_collection_line_ids.new() as line:
                line.product_id = product
                self.assertEqual(line.package_weight, 45.5)
                self.assertEqual((line.package_length, line.package_width, line.package_height), (200, 100, 30))
                self.assertEqual(line.packages_number, 2)
                line.quantity = 2
        self.assertEqual(ticket.wb_total_weight, 91)
        # Alta por código: mismo llenado; sin peso de empaque se usa el peso del producto
        line = self.env['wb.helpdesk.collection.line'].create(
            {'ticket_id': ticket.id, 'product_id': self.product.id, 'quantity': 1})
        self.assertEqual(line.package_weight, 7.5)
        self.assertEqual(line.packages_number, 1)

    def test_attempt_changes_logged_in_chatter(self):
        ticket = self._ticket(guide='GUIA-LOG')
        attempt = ticket.wb_attempt_ids
        line = self.env['wb.helpdesk.collection.line'].create(
            {'ticket_id': ticket.id, 'product_id': self.product.id, 'quantity': 1})
        attempt.write({'tracking_number': 'GUIA-LOG-2', 'cost': 99.5})
        line.qty_received = 1
        bodies = ' '.join(ticket.message_ids.mapped('body'))
        self.assertIn('Intento 1', bodies)
        self.assertIn('GUIA-LOG → GUIA-LOG-2', bodies)
        self.assertIn('producto SKU-TEST-1', bodies)
        self.assertIn('Cantidad recibida: 0 → 1', bodies)
        # La dirección se registra con el seguimiento nativo (Odoo no registra cambios de un registro
        # creado en la misma transacción, por eso se confirma primero la creación)
        self.env.flush_all()
        self.env.cr.precommit.run()
        ticket.wb_pickup_city = 'Tlalpan'
        self.env.flush_all()
        self.env.cr.precommit.run()  # el seguimiento nativo se escribe al confirmar la transacción
        ticket.invalidate_recordset(['message_ids'])
        self.assertIn('wb_pickup_city', ticket.message_ids.tracking_value_ids.field_id.mapped('name'))

    def test_collection_deadline(self):
        params = self.env['ir.config_parameter'].sudo()
        params.set_param('wb_helpdesk_complement.collection_deadline_days', 5)
        ticket = self._ticket()
        self.assertEqual(ticket.wb_collection_deadline, self.today + timedelta(days=5))
        # Cambiar los días después no recalcula los tickets existentes
        params.set_param('wb_helpdesk_complement.collection_deadline_days', 9)
        ticket.wb_pickup_city = 'Tlalpan'
        self.assertEqual(ticket.wb_collection_deadline, self.today + timedelta(days=5))
        self.assertEqual(self._ticket(guide='GUIA-9').wb_collection_deadline, self.today + timedelta(days=9))
        # Sin proceso no hay fecha; al pasar a un equipo de recolección se calcula
        other = self.env['helpdesk.ticket'].create({'name': 'Duda', 'team_id': self.other_team.id})
        self.assertFalse(other.wb_collection_deadline)
        other.team_id = self.team
        self.assertEqual(other.wb_collection_deadline, self.today + timedelta(days=9))

    def test_deadline_alerts(self):
        self.env['ir.config_parameter'].sudo().set_param('wb_helpdesk_complement.deadline_alert_days', 2)
        notify = self.env['res.users'].create({'name': 'Alertas', 'login': 'wb_alerts_test'})
        self.env.company.wb_deadline_alert_user_ids = notify
        ticket = self._ticket(wb_requester_id=self.env.user.id)
        self.assertEqual(ticket.wb_deadline_alert_state, 'none')  # 8 días por defecto
        ticket.wb_collection_deadline = self.today + timedelta(days=2)
        self.assertEqual(ticket.wb_deadline_alert_state, 'soon')
        Ticket = self.env['helpdesk.ticket']
        self.assertIn(ticket, Ticket.search([('wb_deadline_alert_state', '=', 'soon')]))
        self.assertNotIn(ticket, Ticket.search([('wb_deadline_alert_state', '=', 'overdue')]))

        def alert_messages():
            return ticket.message_ids.filtered(lambda m: 'fecha límite' in (m.body or '') and m.message_type == 'comment')

        activity_type = self.env.ref('wb_helpdesk_complement.mail_activity_type_deadline_review')
        Ticket._cron_wb_deadline_alerts()
        self.assertEqual(len(alert_messages()), 1)
        self.assertIn(notify.partner_id, alert_messages().partner_ids)
        self.assertEqual(len(ticket.activity_ids.filtered(lambda a: a.activity_type_id == activity_type)), 1)
        Ticket._cron_wb_deadline_alerts()  # no repite
        self.assertEqual(len(alert_messages()), 1)

        # Sigue en alerta aunque ya se haya recolectado: aplica hasta recibir en bodega
        ticket.stage_id = self._stage('recoleccion_recolectado')
        ticket.wb_collection_deadline = self.today - timedelta(days=1)
        self.assertEqual(ticket.wb_deadline_alert_state, 'overdue')
        self.assertIn(ticket, Ticket.search([('wb_deadline_alert_state', '=', 'overdue')]))
        Ticket._cron_wb_deadline_alerts()
        self.assertEqual(len(alert_messages()), 2)
        self.assertEqual(len(ticket.activity_ids.filtered(lambda a: a.activity_type_id == activity_type)), 1)
        # Recibido en bodega (cerrado): sin alerta
        ticket.stage_id = self._stage('recoleccion_recibido')
        self.assertEqual(ticket.wb_deadline_alert_state, 'none')

    def test_zip_validation(self):
        with self.assertRaises(ValidationError):
            self._ticket(wb_pickup_zip='4000')
        self.assertEqual(self._ticket(guide='GUIA-ZIP', wb_pickup_zip='04000').wb_pickup_zip, '04000')

    def _fill_address(self, form):
        form.wb_pickup_name = 'Cliente Recolección'
        form.wb_pickup_phone = '5511112222'
        form.wb_pickup_street = 'Av. Siempre Viva'
        form.wb_pickup_street_number = '742'
        form.wb_pickup_colony = 'Centro'
        form.wb_pickup_city = 'Coyoacán'
        form.wb_pickup_zip = '04000'
        form.wb_pickup_state_id = self.env['res.country.state'].search([('country_id.code', '=', 'MX')], limit=1)
        form.wb_pickup_between_streets = 'Calle A y Calle B'
        form.wb_pickup_references = 'Frente al parque'
        form.wb_pickup_facade = 'Casa azul, portón negro'

    def _sale_order(self):
        customer = self.env['res.partner'].create({
            'name': 'Cliente SO', 'phone': '5511112222', 'street': 'Av. Siempre Viva 742', 'zip': '04000'})
        service = self.env['product.product'].create({'name': 'Instalación', 'type': 'service'})
        return self.env['sale.order'].create({
            'partner_id': customer.id,
            'channel': 'Mercado Libre Mexico',
            'order_line': [
                (0, 0, {'product_id': self.product.id, 'product_uom_qty': 3}),
                (0, 0, {'product_id': service.id, 'product_uom_qty': 1}),
                (0, 0, {'display_type': 'line_note', 'name': 'Nota'}),
            ],
        })

    def test_marketplace_from_so_and_no_address_prefill(self):
        so = self._sale_order()
        with Form(self.env['helpdesk.ticket'].with_context(wb_default_process_type='recoleccion')) as form:
            form.name = 'Recolección con SO'
            form.sale_order_id = so
            self.assertEqual(form.partner_id, so.partner_id)
            self.assertEqual(form.wb_marketplace, 'Mercado Libre Mexico')
            # La dirección NO se propone desde la SO
            self.assertFalse(form.wb_pickup_name)
            self.assertFalse(form.wb_pickup_phone)
            self.assertFalse(form.wb_pickup_zip)
            self._fill_address(form)
        ticket = form.record
        self.assertEqual(ticket.wb_marketplace, 'Mercado Libre Mexico')
        # Sin SO el marketplace se puede capturar a mano y no se borra
        manual = self._ticket(wb_marketplace='Venta directa')
        self.assertEqual(manual.wb_marketplace, 'Venta directa')

    def test_carrier_updates_log(self):
        ticket = self._ticket()
        ticket.wb_carrier_update_new = 'Recolección programada para mañana'
        ticket.action_wb_add_carrier_update()
        ticket.wb_carrier_update_new = '   '
        ticket.action_wb_add_carrier_update()  # vacío: no agrega nada
        ticket._wb_append_carrier_update('En tránsito a CEDIS', author='Rastreo automático')
        lines = ticket.wb_carrier_updates.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn('Rastreo automático: En tránsito a CEDIS', lines[0])  # lo más reciente arriba
        self.assertIn('Recolección programada para mañana', lines[1])
        self.assertFalse(ticket.wb_carrier_update_new)

    def test_duplicate_tracking_warning(self):
        self._ticket(guide='GUIA-DUP')
        with Form(self.env['helpdesk.ticket'].with_context(wb_default_process_type='recoleccion')) as form:
            self.assertEqual(form.team_id, self.team)
            form.name = 'Otra'
            with form.wb_attempt_ids.new() as attempt:
                attempt.carrier_id = self.carrier
                # El onchange avisa (warning) pero no bloquea
                attempt.tracking_number = ' GUIA-DUP '
                self.assertEqual(attempt.tracking_number, 'GUIA-DUP')
            self._fill_address(form)
        self.assertEqual(form.record.wb_tracking_number, 'GUIA-DUP')
        self.assertEqual(form.record.wb_attempt_ids.attempt_number, 1)

    def test_address_required_in_form(self):
        form = Form(self.env['helpdesk.ticket'].with_context(wb_default_process_type='recoleccion'))
        form.name = 'Sin dirección'
        with self.assertRaises(AssertionError):  # Form valida los campos obligatorios de la vista
            form.save()
        self._fill_address(form)
        form.wb_pickup_phone2 = False      # opcionales
        form.wb_pickup_street_number2 = False
        self.assertTrue(form.save().wb_folio)

    def test_create_collection_from_sale_order(self):
        so = self._sale_order()
        so.action_confirm()
        self.assertEqual(so.wb_collection_count, 0)
        action = so.action_wb_create_collection()
        with Form(self.env['helpdesk.ticket'].with_context(**action['context'])) as form:
            self.assertEqual(form.team_id, self.team)
            self.assertEqual(form.sale_order_id, so)
            self.assertEqual(form.partner_id, so.partner_id)
            self.assertEqual(form.wb_marketplace, 'Mercado Libre Mexico')
            self.assertEqual(form.wb_requester_id, self.env.user)
            self.assertIn(so.name, form.name)
            self.assertFalse(form.wb_pickup_name)  # dirección: siempre a mano
            self._fill_address(form)
        ticket = form.record
        # Solo productos físicos (sin servicio ni nota), con lo vendido porque aún no hay entregas
        self.assertEqual(len(ticket.wb_collection_line_ids), 1)
        self.assertEqual(ticket.wb_collection_line_ids.product_id, self.product)
        self.assertEqual(ticket.wb_collection_line_ids.quantity, 3)
        self.assertEqual(ticket.wb_collection_line_ids.package_weight, 7.5)  # del peso del producto
        self.assertEqual(ticket.wb_total_weight, 22.5)
        # Botón inteligente
        so.invalidate_recordset(['wb_collection_count'])
        self.assertEqual(so.wb_collection_count, 1)
        view_action = so.action_wb_view_collections()
        self.assertEqual(view_action['res_id'], ticket.id)

    def test_create_collection_without_team_fails(self):
        self.team.wb_process_type = False
        self.env['helpdesk.team'].search([('wb_process_type', '=', 'recoleccion')]).wb_process_type = False
        so = self._sale_order()
        with self.assertRaises(UserError):
            so.action_wb_create_collection()
