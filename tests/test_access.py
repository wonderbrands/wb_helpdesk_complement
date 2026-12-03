from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'wb_helpdesk_complement')
class TestAccess(TransactionCase):
    """Solo lectura y Recolección - Customer Experience."""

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
        cls.cx_group = cls.env.ref('wb_helpdesk_complement.group_wb_collection_cx')
        cls.readonly_user = new_test_user(
            cls.env, login='wb_ro', groups='base.group_user,wb_helpdesk_complement.group_wb_helpdesk_readonly')
        cls.cx_user = new_test_user(
            cls.env, login='wb_cx',
            groups='base.group_user,sales_team.group_sale_salesman_all_leads,'
                   'wb_helpdesk_complement.group_wb_collection_cx')
        cls.logistics_user = new_test_user(cls.env, login='wb_log', groups='base.group_user,helpdesk.group_helpdesk_user')
        cls.manager_cx = new_test_user(
            cls.env, login='wb_mgr',
            groups='base.group_user,helpdesk.group_helpdesk_manager,wb_helpdesk_complement.group_wb_collection_cx')
        # CX es miembro de la mesa de recolecciones: el ticket nuevo cae en ella
        cls.team.member_ids = [(4, cls.cx_user.id)]

    def _stage(self, code, team=None):
        return self.Stage.search([('wb_stage_code', '=', code), ('team_ids', 'in', (team or self.team).id)])

    def _ticket(self, **vals):
        values = {
            'name': 'Recolección test', 'team_id': self.team.id,
            'wb_attempt_ids': [(0, 0, {'carrier_id': self.carrier.id, 'tracking_number': 'GUIA-001'})],
        }
        values.update(vals)
        return self.env['helpdesk.ticket'].create(values)

    def _fill_address(self, form):
        form.wb_pickup_name = 'Juan Pérez'
        form.wb_pickup_phone = '5512345678'
        form.wb_pickup_street = 'Av. Siempre Viva'
        form.wb_pickup_street_number = '742'
        form.wb_pickup_colony = 'Centro'
        form.wb_pickup_city = 'Coyoacán'
        form.wb_pickup_zip = '04000'
        form.wb_pickup_state_id = self.env['res.country.state'].search([('country_id.code', '=', 'MX')], limit=1)
        form.wb_pickup_between_streets = 'Calle A y Calle B'
        form.wb_pickup_references = 'Frente al parque'
        form.wb_pickup_facade = 'Casa azul, portón negro'

    # ------------------------------------------------------------------
    # Grupos
    # ------------------------------------------------------------------
    def test_groups_hierarchy(self):
        readonly = self.env.ref('wb_helpdesk_complement.group_wb_helpdesk_readonly')
        user_group = self.env.ref('helpdesk.group_helpdesk_user')
        self.assertIn(readonly, user_group.trans_implied_ids)
        self.assertIn(user_group, self.cx_group.trans_implied_ids)
        # Solo lectura / Usuario / Administrador quedan en una sola lista en el usuario
        apps = self.env['res.groups'].get_groups_by_application()
        helpdesk = next(a for a in apps if a[0] == readonly.category_id)
        self.assertEqual(helpdesk[1], 'selection')
        self.assertTrue(self.readonly_user.has_group('wb_helpdesk_complement.group_wb_helpdesk_readonly'))
        self.assertFalse(self.readonly_user.has_group('helpdesk.group_helpdesk_user'))

    def test_team_default_stage_locks(self):
        self.assertEqual(self.team.wb_stage_locked_group_ids, self.cx_group)
        self.assertFalse(self.other_team.wb_stage_locked_group_ids)
        # Se puede quitar en la mesa y ya no se vuelve a poner solo
        self.team.wb_stage_locked_group_ids = False
        self.team.name = 'Logística renombrada'
        self.assertFalse(self.team.wb_stage_locked_group_ids)

    # ------------------------------------------------------------------
    # Solo lectura
    # ------------------------------------------------------------------
    def test_readonly_user(self):
        ticket = self._ticket()
        as_ro = ticket.with_user(self.readonly_user)
        self.assertEqual(as_ro.wb_folio, ticket.wb_folio)
        self.assertEqual(as_ro.wb_attempt_ids.tracking_number, 'GUIA-001')
        self.assertEqual(as_ro.team_id.name, self.team.name)
        with self.assertRaises(AccessError):
            as_ro.write({'wb_pickup_city': 'Toluca'})
        with self.assertRaises(AccessError):
            as_ro.stage_id = self._stage('recoleccion_cancelado')
        with self.assertRaises(AccessError):
            self.env['helpdesk.ticket'].with_user(self.readonly_user).create(
                {'name': 'No debe', 'team_id': self.team.id})
        with self.assertRaises(AccessError):
            as_ro.wb_attempt_ids.cost = 10
        # Sí puede comentar en el chatter
        message = as_ro.message_post(body='Comentario de solo lectura', message_type='comment',
                                     subtype_xmlid='mail.mt_note')
        self.assertEqual(message.author_id, self.readonly_user.partner_id)
        # Lo mismo que usa el chatter para mostrar "Enviar mensaje / Registrar nota"
        self.assertEqual(as_ro._get_mail_message_access(as_ro.ids, 'create'), 'read')

    # ------------------------------------------------------------------
    # Recolección - Customer Experience
    # ------------------------------------------------------------------
    def test_cx_creates_from_sale_order_and_cannot_move_stage(self):
        customer = self.env['res.partner'].create({'name': 'Cliente SO'})
        so = self.env['sale.order'].create({
            'partner_id': customer.id,
            'order_line': [(0, 0, {'product_id': self.product.id, 'product_uom_qty': 2})],
        })
        so.action_confirm()
        action = so.with_user(self.cx_user).action_wb_create_collection()
        Ticket = self.env['helpdesk.ticket'].with_user(self.cx_user).with_context(**action['context'])
        with Form(Ticket) as form:
            self._fill_address(form)
            self.assertEqual(form.team_id, self.team)
        ticket = form.record
        self.assertEqual(ticket.stage_id.wb_stage_code, 'recoleccion_pendiente')
        self.assertEqual(ticket.wb_requester_id, self.cx_user)
        self.assertTrue(ticket.wb_stage_locked)
        # Edita todo lo demás
        ticket.write({'wb_pickup_city': 'Toluca'})
        ticket.wb_collection_line_ids.quantity = 1
        self.env['wb.helpdesk.collection.attempt'].with_user(self.cx_user).create(
            {'ticket_id': ticket.id, 'carrier_id': self.carrier.id, 'tracking_number': 'GUIA-CX', 'cost': 99})
        self.assertEqual(ticket.wb_collection_cost, 99)
        # Pero no el estatus
        with self.assertRaises(UserError):
            ticket.stage_id = self._stage('recoleccion_recolectado')
        with self.assertRaises(UserError):
            ticket.write({'stage_id': self._stage('recoleccion_cancelado').id})
        self.assertEqual(ticket.stage_id.wb_stage_code, 'recoleccion_pendiente')
        # Escribir la misma etapa no es un cambio
        ticket.write({'stage_id': ticket.stage_id.id})

    def test_cx_new_attempt_returns_from_incidence(self):
        ticket = self._ticket()
        ticket.wb_attempt_ids.incidence_type_id = self.incidence
        ticket.stage_id = self._stage('recoleccion_incidencia')
        self.env['wb.helpdesk.collection.attempt'].with_user(self.cx_user).create(
            {'ticket_id': ticket.id, 'carrier_id': self.carrier.id, 'tracking_number': 'GUIA-002'})
        self.assertEqual(ticket.stage_id.wb_stage_code, 'recoleccion_pendiente')

    def test_cx_can_move_stage_in_other_team(self):
        ticket = self.env['helpdesk.ticket'].create({'name': 'Soporte', 'team_id': self.other_team.id})
        target = self.Stage.search([('team_ids', 'in', self.other_team.id), ('id', '!=', ticket.stage_id.id)], limit=1)
        as_cx = ticket.with_user(self.cx_user)
        self.assertFalse(as_cx.wb_stage_locked)
        as_cx.stage_id = target
        self.assertEqual(ticket.stage_id, target)
        # Si después se configura la restricción en esa mesa, ya no puede
        self.other_team.wb_stage_locked_group_ids = self.cx_group
        with self.assertRaises(UserError):
            as_cx.stage_id = self.Stage.search(
                [('team_ids', 'in', self.other_team.id), ('id', '!=', target.id)], limit=1)

    def test_logistics_and_manager_can_move_stage(self):
        ticket = self._ticket()
        as_log = ticket.with_user(self.logistics_user)
        self.assertFalse(as_log.wb_stage_locked)
        as_log.stage_id = self._stage('recoleccion_recolectado')
        self.assertEqual(ticket.stage_id.wb_stage_code, 'recoleccion_recolectado')
        # El Administrador de Helpdesk nunca queda restringido, aunque esté en el grupo de CX
        as_mgr = ticket.with_user(self.manager_cx)
        self.assertFalse(as_mgr.wb_stage_locked)
        as_mgr.stage_id = self._stage('recoleccion_recibido')
        self.assertEqual(ticket.stage_id.wb_stage_code, 'recoleccion_recibido')
