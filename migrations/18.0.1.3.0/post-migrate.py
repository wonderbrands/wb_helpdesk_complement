"""1.2 → 1.3: el costo de recolección ya no suma los envíos cancelados; se recalcula."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Ticket = env['helpdesk.ticket'].with_context(active_test=False)
    tickets = Ticket.search([('wb_attempt_count', '>', 0)])
    env.add_to_compute(Ticket._fields['wb_collection_cost'], tickets)
    tickets.flush_recordset()
