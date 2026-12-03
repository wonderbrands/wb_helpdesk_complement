# wb_helpdesk_complement — Seguimientos sobre Helpdesk

Complemento de Helpdesk (Odoo 18 Enterprise) para llevar dentro de Odoo los seguimientos que hoy viven en
Google Sheets. Cada **equipo de Helpdesk** elige un **Proceso de seguimiento** y sus tickets obtienen los
campos, etapas y vistas de ese proceso.

## Cómo se activa
Helpdesk → Configuración → Equipos → (equipo) → sección **Seguimientos** → *Proceso de seguimiento*.
Al guardar, el equipo recibe las etapas del proceso (se crean una sola vez y se comparten entre equipos).

## Común a todos los procesos
| Campo | Técnico | Notas |
|---|---|---|
| Folio de seguimiento | `wb_folio` | Secuencia `SEG/<año>/00001`, automática y única. Se busca desde cualquier buscador de tickets. |
| Solicitante | `wb_requester_id` (`res.users`) | Por defecto el usuario que crea el ticket. `user_id` sigue siendo "Asignado a". |
| Fecha y hora de solicitud | `create_date` | Nativo. |

## Proceso: Recolección (Logística / CX)
Orden del formulario: datos de la recolección → productos → dirección → envíos / intentos.
- **Datos:** SO (`sale_order_id`, nativo), Marketplace (de `sale.order.channel`, editable si no hay SO),
  **Fecha límite de recolección** (calculada: creación del ticket + los días configurados en ese momento; es también
  la fecha límite de reembolso), Motivo (catálogo), Fecha de recepción en bodega (se llena sola) y Costo de recolección (solo el envío activo; los
  cancelados no suman).
- **Productos a recolectar:** producto/SKU, cantidad solicitada y recibida, **paquetes por pieza, peso y medidas del
  empaque** (se llenan solos desde el producto: campos `packages_number` y `packing_*` de `WB_data_product`; si no hay
  peso de empaque se usa el peso nativo; editables) y peso total.
- **Dirección de recolección:** captura libre en el ticket (`wb_pickup_*`). Nunca se propone desde la SO.
  Obligatoria en el formulario, salvo Teléfono alterno y Número interior. CP validado a 5 dígitos.
- **Envíos / intentos** (`wb.helpdesk.collection.attempt`): carrier, guía (aviso si está duplicada), costo, fecha
  programada, nº de intento automático, incidencia (catálogo + detalle) y estatus (Programado / Recolectado /
  Incidencia / Cancelado).
  - Botón <i>Duplicar</i> por renglón: crea un intento nuevo con el mismo carrier, guía, costo y fecha programada.
  - Al agregar un envío nuevo, el anterior queda **Cancelado** como histórico (debe tener su incidencia) y el ticket
    regresa a Pendiente si estaba en Incidencia.
  - El estatus del último envío sigue a la etapa del ticket. Carrier, guía y fecha programada del ticket son un
    resumen del último envío (para lista, kanban y búsqueda).
- **Chatter:** todos los campos del ticket tienen seguimiento; altas, cambios y bajas de envíos y productos se
  registran como nota en el ticket.
- **Alertas de fecha límite:** tarjeta del kanban y renglón de la lista en **amarillo** cuando faltan N días o menos
  y en **rojo** cuando ya se superó, mientras el ticket siga abierto (hasta Recibido en bodega o Cancelado). Un cron
  diario (7:00 hora CDMX aprox.) publica un mensaje mencionando a los usuarios configurados y crea la actividad
  *Revisar fecha límite de recolección*; avisa una vez al entrar en amarillo y una vez al pasar a rojo. Filtros
  "Fecha límite por vencer" / "Fecha límite vencida".
- **Desde la SO:** botón **Crear recolección** (SO confirmada, usuarios de Helpdesk) que abre el ticket con equipo,
  SO, cliente, Marketplace, solicitante y productos físicos de la SO (lo entregado si ya hubo entregas; si no, lo
  vendido). Botón inteligente **Recolecciones (N)** para ir de la SO a sus tickets.
- **Updates del carrier (OCULTO en la vista por ahora, se retomará con el rastreo):** bitácora de solo lectura
  (`wb_carrier_updates`). La futura integración de rastreo usará `_wb_append_carrier_update(texto, author=...)`.
- **Etapas:** Pendiente → Recolectado → Recibido en bodega (cerrada), más Incidencia (exige incidencia en el envío
  vigente) y Cancelado (cerrada). Recolectado / Recibido exigen un envío vigente. Se reconocen por
  `helpdesk.stage.wb_stage_code`, así que se pueden renombrar.
- En tickets de recolección se ocultan las pestañas Descripción e Información adicional.
- **Menú:** Helpdesk → Seguimientos → Recolecciones (lista con las columnas del Sheet, kanban, pivot, gráfica).
- **Configuración** (Helpdesk → Configuración): *Ajustes de seguimientos* (días para recolectar [8], días de
  anticipación de la alerta [2], usuarios a notificar [admin por defecto]), *Motivos de
  recolección* e *Incidencias de recolección*.

## Permisos
En el usuario, sección **Helpdesk**: *(vacío)* / **Solo lectura** / Usuario / Administrador.
- **Solo lectura**: ve todas las mesas (respetando las privadas, igual que Usuario), tickets, productos,
  envíos, catálogos y reportes; puede comentar en el chatter (mensajes y notas). No crea, edita, borra ni
  mueve tickets. Ve el smart button de recolecciones en la SO, pero no "Crear recolección".

Sección **Seguimientos**: **Recolección - Customer Experience** (incluye Usuario de Helpdesk).
- Crea recolecciones (desde la SO o a mano) y edita todos sus campos, envíos incluidos, pero **no cambia
  el estatus** en las mesas que lo tengan configurado.
- La restricción es por mesa: *Equipo → Seguimientos → Grupos que no pueden cambiar el estatus*. Las mesas
  con proceso *Recolección* traen ese grupo por defecto (al instalar y al crear la mesa); se puede quitar o
  agregar en cualquier mesa.
- Se valida en el servidor (barra de estatus, arrastre en kanban, edición masiva) y la barra aparece de
  solo lectura. El Administrador de Helpdesk nunca queda restringido. Los movimientos automáticos (p. ej.
  Incidencia → Pendiente al agregar un envío) sí aplican.

## Agregar un proceso nuevo
1. Agregar el valor a `helpdesk.team.wb_process_type` y sus etapas en `PROCESS_STAGES` (`models/helpdesk_team.py`).
2. Campos en `helpdesk.ticket` con prefijo `wb_`, visibles con `invisible="wb_process_type != '<proceso>'"`.
3. Acción + menú bajo *Seguimientos* con `context="{'wb_default_process_type': '<proceso>'}"`.

## Requisitos
- Depende de `helpdesk_stock` (trae `helpdesk_sale`), `WB_data_sale_order` (modelo `carriers.list`) y
  `WB_data_product` (medidas de empaque del producto).
- Para ver/elegir la SO en el ticket el usuario necesita lectura sobre Ventas.

## Pruebas
```
PYTHONPATH=<raíz> .venv/bin/python3 setup/odoo -c odoo.conf -d <bd_desechable> \
  -i wb_helpdesk_complement --test-tags /wb_helpdesk_complement --stop-after-init
```

## Roadmap
- Fase 2: SLA, actividades automáticas, alertas de recolecciones sin movimiento.
- Backlog: Fase 3, ligar la devolución (`WH/DEV`) al ticket y pasar a "Recibido en bodega" al validarla. Diseño en
  [`docs/BACKLOG.md`](docs/BACKLOG.md).
- Fase 4: reportes por carrier, motivo y tiempos.
- Backlog: rastreo automático de guías vía agregador (AfterShip / TrackingMore / 17TRACK). Plan y fuentes en
  [`docs/BACKLOG.md`](docs/BACKLOG.md).
