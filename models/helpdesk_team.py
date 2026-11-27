from odoo import Command, api, fields, models

# Etapas de cada proceso de seguimiento: (código, nombre, secuencia, plegada/cerrada).
# La primera de cada lista es la etapa inicial de los tickets nuevos.
# Para sumar un proceso: agregar su valor a `wb_process_type` (selection_add en otro módulo
# o aquí mismo) y su lista de etapas en este diccionario.
PROCESS_STAGES = {
    'recoleccion': [
        ('recoleccion_pendiente', 'Pendiente', 1, False),
        ('recoleccion_recolectado', 'Recolectado', 2, False),
        ('recoleccion_recibido', 'Recibido en bodega', 3, True),
        ('recoleccion_incidencia', 'Incidencia', 4, False),
        ('recoleccion_cancelado', 'Cancelado', 5, True),
    ],
}

STAGE_PENDING = 'recoleccion_pendiente'
STAGE_COLLECTED = 'recoleccion_recolectado'
STAGE_RECEIVED = 'recoleccion_recibido'
STAGE_INCIDENCE = 'recoleccion_incidencia'
STAGE_CANCELLED = 'recoleccion_cancelado'
# Carrier y guía son opcionales al crear; se exigen para avanzar a estas etapas.
STAGES_REQUIRE_GUIDE = ('recoleccion_recolectado', 'recoleccion_recibido')


class HelpdeskTeam(models.Model):
    _inherit = 'helpdesk.team'

    wb_process_type = fields.Selection(
        selection=[('recoleccion', 'Recolección')],
        string='Proceso de seguimiento',
        help='Activa en los tickets de este equipo el folio de seguimiento, el solicitante y los campos '
             'y etapas del proceso elegido. Al elegir un proceso se agregan sus etapas al equipo.')

    @api.model_create_multi
    def create(self, vals_list):
        teams = super().create(vals_list)
        teams._wb_setup_process_stages()
        return teams

    def write(self, vals):
        res = super().write(vals)
        if vals.get('wb_process_type'):
            self._wb_setup_process_stages()
        return res

    def _wb_setup_process_stages(self):
        """Liga al equipo las etapas de su proceso, creándolas si no existen.

        Las etapas se comparten entre equipos (igual que las nativas de Helpdesk) y se reconocen
        por `wb_stage_code`, así que renombrarlas no rompe nada. No se tocan las etapas que el
        equipo ya tuviera.
        """
        Stage = self.env['helpdesk.stage'].sudo()
        for team in self.filtered('wb_process_type'):
            for code, name, sequence, fold in PROCESS_STAGES.get(team.wb_process_type, []):
                stage = Stage.search([('wb_stage_code', '=', code)], limit=1)
                if not stage:
                    Stage.create({
                        'name': name,
                        'sequence': sequence,
                        'fold': fold,
                        'wb_stage_code': code,
                        'team_ids': [Command.link(team.id)],
                    })
                elif team not in stage.team_ids:
                    stage.team_ids = [Command.link(team.id)]

    def _determine_stage(self):
        """En equipos con proceso, los tickets nuevos arrancan en la etapa inicial del proceso
        aunque el equipo tenga otras etapas con menor secuencia."""
        result = super()._determine_stage()
        for team in self.filtered('wb_process_type'):
            stages = PROCESS_STAGES.get(team.wb_process_type)
            if not stages:
                continue
            initial = self.env['helpdesk.stage'].search(
                [('team_ids', 'in', team.id), ('wb_stage_code', '=', stages[0][0])], limit=1)
            if initial:
                result[team.id] = initial
        return result
