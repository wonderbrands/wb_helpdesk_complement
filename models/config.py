"""Parámetros globales del módulo (Ajustes → Seguimientos)."""
from datetime import timedelta

from odoo import fields

PARAM_DEADLINE_DAYS = 'wb_helpdesk_complement.collection_deadline_days'
PARAM_ALERT_DAYS = 'wb_helpdesk_complement.deadline_alert_days'

DEFAULTS = {
    PARAM_DEADLINE_DAYS: 8,
    PARAM_ALERT_DAYS: 2,
}


def get_days(env, key):
    value = env['ir.config_parameter'].sudo().get_param(key)
    try:
        return max(int(value), 0)
    except (TypeError, ValueError):
        return DEFAULTS[key]


def alert_state(date_value, today, alert_days):
    """'overdue' si la fecha ya pasó, 'soon' si faltan `alert_days` días o menos (incluye hoy), 'none' si no."""
    if not date_value:
        return 'none'
    if today > date_value:
        return 'overdue'
    if today >= date_value - timedelta(days=alert_days):
        return 'soon'
    return 'none'


def today(record):
    return fields.Date.context_today(record)
