from odoo import Command, _, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    wb_collection_count = fields.Integer(
        string='Recolecciones', compute='_compute_wb_collection_count',
        groups='wb_helpdesk_complement.group_wb_helpdesk_readonly')

    def _compute_wb_collection_count(self):
        data = dict(self.env['helpdesk.ticket']._read_group(
            [('sale_order_id', 'in', self.ids), ('wb_process_type', '=', 'recoleccion')],
            ['sale_order_id'], ['__count']))
        for order in self:
            order.wb_collection_count = data.get(order, 0)

    def action_wb_view_collections(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('wb_helpdesk_complement.wb_helpdesk_collection_action')
        tickets = self.env['helpdesk.ticket'].search(
            [('sale_order_id', '=', self.id), ('wb_process_type', '=', 'recoleccion')])
        action['domain'] = [('sale_order_id', '=', self.id), ('wb_process_type', '=', 'recoleccion')]
        action['context'] = dict(self._wb_collection_context(), search_default_is_open=0)
        if len(tickets) == 1:
            action.update({'views': [(False, 'form')], 'view_mode': 'form', 'res_id': tickets.id})
        return action

    def action_wb_create_collection(self):
        """Abre el formulario de una recolección nueva con los datos de la SO.
        La dirección de recolección NO se propone: se captura siempre en el ticket."""
        self.ensure_one()
        if not self.env['helpdesk.team'].search_count([('wb_process_type', '=', 'recoleccion')]):
            raise UserError(_('No hay ningún equipo de Helpdesk con el proceso "Recolección". '
                              'Actívalo en Helpdesk → Configuración → Equipos → Seguimientos.'))
        context = self._wb_collection_context()
        context.update({
            'default_name': _('Recolección %s', self.name),
            'default_wb_collection_line_ids': [Command.create(vals) for vals in self._wb_collection_line_vals()],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Nueva recolección'),
            'res_model': 'helpdesk.ticket',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
            'context': context,
        }

    def _wb_collection_context(self):
        return {
            'wb_default_process_type': 'recoleccion',
            'default_sale_order_id': self.id,
            'default_partner_id': self.partner_id.id,
        }

    def _wb_collection_line_vals(self):
        """Productos físicos de la SO (sin servicios, envíos ni secciones/notas).
        Si ya hubo entregas se usa lo entregado; si no, lo vendido."""
        lines = self.order_line.filtered(
            lambda l: not l.display_type and l.product_id.type == 'consu' and not l._is_not_sellable_line())
        delivered = lines.filtered(lambda l: l.qty_delivered > 0)
        return [
            dict({'product_id': line.product_id.id,
                  'quantity': line.qty_delivered if delivered else line.product_uom_qty},
                 **self.env['wb.helpdesk.collection.line']._wb_package_vals(line.product_id))
            for line in (delivered or lines)
        ]
