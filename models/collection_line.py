from odoo import _, api, fields, models


class WbHelpdeskCollectionLine(models.Model):
    _name = 'wb.helpdesk.collection.line'
    _inherit = ['wb.helpdesk.ticket.child.tracking']
    _description = 'Producto a recolectar'
    _order = 'ticket_id, sequence, id'

    _wb_tracked_fields = ('product_id', 'quantity', 'qty_received', 'packages_number', 'package_weight',
                          'package_length', 'package_width', 'package_height', 'note')

    sequence = fields.Integer(default=10)
    ticket_id = fields.Many2one('helpdesk.ticket', string='Ticket', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='ticket_id.company_id', store=True)
    product_id = fields.Many2one('product.product', string='Producto', required=True)
    default_code = fields.Char(related='product_id.default_code', string='SKU')
    quantity = fields.Float(string='Cantidad solicitada', default=1.0, required=True, digits='Product Unit of Measure')
    qty_received = fields.Float(string='Cantidad recibida', digits='Product Unit of Measure')
    # Peso y medidas del empaque de una pieza; se llenan solos desde el producto (Datos del producto →
    # medidas de empaque) y se pueden corregir si lo recolectado viene distinto.
    packages_number = fields.Integer(
        string='Paquetes por pieza', default=1,
        help='En cuántas cajas/paquetes viene cada pieza (del producto: "Paquetes que componen el SKU").')
    package_weight = fields.Float(
        string='Peso del empaque (kg)', digits='Stock Weight',
        help='Peso del empaque de una pieza (del producto: "Peso empaque").')
    package_length = fields.Float(string='Largo (cm)', digits=(16, 1))
    package_width = fields.Float(string='Ancho (cm)', digits=(16, 1))
    package_height = fields.Float(string='Alto (cm)', digits=(16, 1))
    total_weight = fields.Float(
        string='Peso total (kg)', compute='_compute_total_weight', store=True, digits='Stock Weight',
        help='Peso del empaque × cantidad solicitada.')
    note = fields.Char(string='Observaciones')

    _sql_constraints = [
        ('quantity_positive', 'CHECK (quantity > 0)', 'La cantidad solicitada debe ser mayor a cero.'),
        ('qty_received_positive', 'CHECK (qty_received >= 0)', 'La cantidad recibida no puede ser negativa.'),
        ('package_positive',
         'CHECK (package_weight >= 0 AND package_length >= 0 AND package_width >= 0 AND package_height >= 0 '
         'AND packages_number >= 0)',
         'El peso y las medidas del empaque no pueden ser negativos.'),
    ]

    def _wb_track_label(self):
        self.ensure_one()
        return _('producto %s', self.product_id.default_code or self.product_id.name or '')

    @api.depends('package_weight', 'quantity')
    def _compute_total_weight(self):
        for line in self:
            line.total_weight = line.package_weight * line.quantity

    @api.model
    def _wb_package_vals(self, product):
        """Empaque desde el producto (campos de WB_data_product); si no hay peso de empaque, el peso nativo."""
        return {
            'packages_number': product.packages_number or 1,
            'package_weight': product.packing_weight or product.weight,
            'package_length': product.packing_length,
            'package_width': product.packing_width,
            'package_height': product.packing_height,
        }

    @api.onchange('product_id')
    def _onchange_product_id_package(self):
        if self.product_id:
            self.update(self._wb_package_vals(self.product_id))

    @api.model_create_multi
    def create(self, vals_list):
        # Altas sin pasar por el formulario (p. ej. desde la SO o por código): mismo llenado automático.
        for vals in vals_list:
            if vals.get('product_id'):
                package_vals = self._wb_package_vals(self.env['product.product'].browse(vals['product_id']))
                for key, value in package_vals.items():
                    vals.setdefault(key, value)
        return super().create(vals_list)
