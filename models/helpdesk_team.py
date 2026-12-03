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

# Grupos que, por defecto, no pueden cambiar el estatus en las mesas de cada proceso.
# Solo es la propuesta inicial: cada mesa lo cambia en "Grupos que no pueden cambiar el estatus".
PROCESS_STAGE_LOCKED_GROUPS = {
    'recoleccion': ['wb_helpdesk_complement.group_wb_collection_cx'],
}


class HelpdeskTeam(models.Model):
    _inherit = 'helpdesk.team'

    wb_process_type = fields.Selection(
        selection=[('recoleccion', 'Recolección')],
        string='Proceso de seguimiento',
        help='Activa en los tickets de este equipo el folio de seguimiento, el solicitante y los campos '
             'y etapas del proceso elegido. Al elegir un proceso se agregan sus etapas al equipo.')
    wb_stage_locked_group_ids = fields.Many2many(
        'res.groups', 'wb_helpdesk_team_stage_locked_group_rel', 'team_id', 'group_id',
        string='Grupos que no pueden cambiar el estatus',
        help='Los usuarios de estos grupos pueden crear y editar tickets de esta mesa, pero no cambiar su '
             'estatus (etapa). El Administrador de Helpdesk nunca queda restringido.')

    @api.model_create_multi
    def create(self, vals_list):
        teams = super().create(vals_list)
        teams._wb_setup_process_stages()
        teams.filtered(lambda t: not t.wb_stage_locked_group_ids)._wb_set_default_stage_locks()
        return teams

    def write(self, vals):
        res = super().write(vals)
        if vals.get('wb_process_type'):
            self._wb_setup_process_stages()
            if 'wb_stage_locked_group_ids' not in vals:
                self.filtered(lambda t: not t.wb_stage_locked_group_ids)._wb_set_default_stage_locks()
        return res

    @api.onchange('wb_process_type')
    def _onchange_wb_process_type_stage_locks(self):
        if not self.wb_stage_locked_group_ids:
            self.wb_stage_locked_group_ids = self._wb_default_stage_lock_groups(self.wb_process_type)

    def _wb_default_stage_lock_groups(self, process_type):
        groups = self.env['res.groups']
        for xmlid in PROCESS_STAGE_LOCKED_GROUPS.get(process_type, []):
            groups |= self.env.ref(xmlid, raise_if_not_found=False) or groups
        return groups

    def _wb_set_default_stage_locks(self):
        for team in self.filtered('wb_process_type'):
            groups = self._wb_default_stage_lock_groups(team.wb_process_type)
            if groups:
                team.wb_stage_locked_group_ids = groups

    def _wb_user_stage_locked(self, user=None):
        """True si `user` no puede cambiar el estatus de los tickets de esta mesa."""
        self.ensure_one()
        user = user or self.env.user
        if not self.wb_stage_locked_group_ids or user.has_group('helpdesk.group_helpdesk_manager'):
            return False
        return bool(self.sudo().wb_stage_locked_group_ids & user.groups_id)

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
