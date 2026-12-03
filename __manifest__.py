{
    'name': 'Helpdesk · Seguimientos (reemplazo de Google Sheets)',
    'summary': 'Procesos de seguimiento sobre Helpdesk (folio, solicitante, campos y etapas por proceso). '
               'Primer proceso: Recolecciones de Logística.',
    'description': 'Complemento de Helpdesk para llevar dentro de Odoo los seguimientos que hoy viven en Google Sheets. '
                   'Cada equipo de Helpdesk elige un "Proceso de seguimiento" y obtiene sus campos, etapas y vistas. '
                   'Ver README.md.',
    'version': '18.0.1.4.0',
    'category': 'Services/Helpdesk',
    'author': 'Wonderbrands',
    'website': 'https://www.wonderbrands.co',
    'license': 'LGPL-3',
    'depends': [
        'helpdesk_stock',       # trae helpdesk_sale (sale_order_id) y las devoluciones (picking_ids)
        'WB_data_sale_order',   # modelo carriers.list
        'WB_data_product',      # peso y medidas del empaque del producto (packing_*)
    ],
    'data': [
        'security/wb_helpdesk_security.xml',
        'security/ir.model.access.csv',
        'data/ir_sequence_data.xml',
        'data/collection_reason_data.xml',
        'data/collection_incidence_data.xml',
        'data/config_data.xml',
        'views/helpdesk_team_views.xml',
        'views/helpdesk_stage_views.xml',
        'views/helpdesk_ticket_views.xml',
        'views/collection_reason_views.xml',
        'views/collection_incidence_views.xml',
        'views/res_config_settings_views.xml',
        'views/sale_order_views.xml',
        'views/menus.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'application': False,
    'installable': True,
}
