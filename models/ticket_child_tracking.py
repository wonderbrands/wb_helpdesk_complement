from markupsafe import Markup, escape

from odoo import api, fields, models


class WbTicketChildTracking(models.AbstractModel):
    """Registra en el chatter del ticket los cambios de sus renglones (intentos, productos).

    Odoo solo registra los campos del propio ticket; esto cubre las tablas hijas.
    Cada modelo define `_wb_tracked_fields` y `_wb_track_label()`.
    """
    _name = 'wb.helpdesk.ticket.child.tracking'
    _description = 'Seguimiento en chatter de renglones de ticket'

    _wb_tracked_fields = ()

    def _wb_track_label(self):
        self.ensure_one()
        return self.display_name

    def _wb_format_value(self, fname, value=None):
        self.ensure_one()
        field = self._fields[fname]
        if value is None:
            value = self[fname]
        if field.type == 'many2one':
            return value.display_name if value else '—'
        if field.type == 'selection':
            return dict(field._description_selection(self.env)).get(value, '—') if value else '—'
        if field.type == 'date':
            return value.strftime('%d/%m/%Y') if value else '—'
        if field.type == 'monetary':
            return '$%s' % '{:,.2f}'.format(value or 0.0)
        if field.type in ('float', 'integer'):
            return '%g' % (value or 0)
        return value or '—'

    def _wb_tracking_disabled(self):
        return self.env.context.get('wb_no_child_track')

    def _wb_log(self, ticket, body):
        if ticket:
            ticket._message_log(body=body)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if not self._wb_tracking_disabled():
            for record in records:
                details = Markup('').join(
                    Markup('<li>%s: %s</li>') % (record._fields[f].string, record._wb_format_value(f))
                    for f in record._wb_tracked_fields if record[f])
                record._wb_log(record.ticket_id, Markup('<b>Se agregó %s</b><ul>%s</ul>') % (
                    record._wb_track_label(), details))
        return records

    def write(self, vals):
        tracked = [f for f in self._wb_tracked_fields if f in vals]
        if not tracked or self._wb_tracking_disabled():
            return super().write(vals)
        before = {rec.id: {f: rec._wb_format_value(f) for f in tracked} for rec in self}
        res = super().write(vals)
        for record in self:
            changes = []
            for f in tracked:
                new = record._wb_format_value(f)
                if new != before[record.id][f]:
                    changes.append(Markup('<li>%s: %s → %s</li>') % (
                        record._fields[f].string, before[record.id][f], new))
            if changes:
                record._wb_log(record.ticket_id, Markup('<b>%s</b><ul>%s</ul>') % (
                    record._wb_track_label(), Markup('').join(changes)))
        return res

    def unlink(self):
        if not self._wb_tracking_disabled():
            for record in self:
                record._wb_log(record.ticket_id, Markup('<b>Se eliminó %s</b>') % escape(record._wb_track_label()))
        return super().unlink()
