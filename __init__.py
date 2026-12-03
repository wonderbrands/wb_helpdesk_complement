from . import models


def _wb_default_alert_users(env):
    """Mientras no se configure otra cosa, las alertas de fecha límite le llegan al administrador."""
    admin = env.ref('base.user_admin', raise_if_not_found=False)
    if admin:
        env['res.company'].search([('wb_deadline_alert_user_ids', '=', False)]).wb_deadline_alert_user_ids = admin


def _wb_default_stage_locks(env):
    """Las mesas que ya tienen proceso arrancan con sus grupos restringidos por defecto
    (p. ej. Recolección - Customer Experience en recolecciones)."""
    env['helpdesk.team'].search([
        ('wb_process_type', '!=', False), ('wb_stage_locked_group_ids', '=', False),
    ])._wb_set_default_stage_locks()


def post_init_hook(env):
    _wb_default_alert_users(env)
    _wb_default_stage_locks(env)
