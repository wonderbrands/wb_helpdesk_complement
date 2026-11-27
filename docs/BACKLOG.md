# Backlog — wb_helpdesk_complement

## [BACKLOG] Fase 3 — Recolección ↔ Devolución en bodega

**Estado:** diseñada, sin implementar; el usuario la pospuso (2026-11-25).
**Objetivo:** que el ticket pase solo a "Recibido en bodega" (con fecha y cantidades reales) cuando almacén valide
la devolución, sin moverlo a mano.

### Cómo funciona hoy (BD wonderbrands_27octubre, revisado 2026-11-25)
- No existe un tipo "RET". Las devoluciones de cliente usan el tipo **Devolucion** (`WH/DEV/`, id 168, código
  `internal`), de *Partners/Customers* a *WH/Devoluciones* (las recientes se validan hacia *WH/Merma*). Es el
  `return_picking_type_id` de `WH/OUT`; las salidas `MLSR/OUT` tienen configurado `IN` como devolución, pero en la
  práctica también se devuelven por `WH/DEV`.
- ~90 % de las ~1,600 DEV de los últimos 90 días se crean con el asistente estándar *Devolver* desde la OUT
  (`return_id` lleno → se llega a la SO), casi todas por un mismo usuario de almacén.
- `helpdesk_stock` ya trae `helpdesk.ticket.picking_ids`, el botón inteligente "Devoluciones", `ticket_id` en el
  asistente `stock.return.picking` y avisos en el chatter al validar/cancelar (solo si el equipo tiene
  `use_product_returns`).

### Qué se construiría
1. **Liga automática:** al validar una `WH/DEV` cuya OUT pertenece a una SO con *una* recolección abierta, se liga
   sola al ticket. Si hay varias, nota + actividad a Logística para ligarla a mano.
2. **(Opcional) Botón "Crear devolución" en el ticket:** asistente estándar prellenado con la OUT de la SO y solo
   los productos/cantidades del ticket; tipo `WH/DEV` forzado (configurable por equipo). Queda en espera hasta que
   llegue el producto.
3. **Al validar la DEV:** `qty_received` por producto con lo validado (marca "Recibido con diferencias" si no
   cuadra), `wb_received_date` = fecha de validación, ticket → Recibido en bodega con nota y enlace. Recepción
   parcial con backorder: se queda en Recolectado hasta que no quede nada pendiente.
4. **Nunca bloquear al almacén:** si el ticket no puede pasar a Recibido (p. ej. sin carrier/guía), la DEV se valida
   igual; el ticket no se mueve y se deja nota + actividad al solicitante.
5. **Cancelar ticket:** ofrecer cancelar las DEV ligadas no validadas.
6. **Lista/filtros:** columna de devolución ligada; filtro "Recolectado sin devolución".
7. **Pruebas:** liga automática, caso ambiguo, parcial, diferencias, requisitos faltantes sin bloquear, cancelación.

### Decisiones pendientes
1. ¿Quién crea la DEV? A) almacén como hoy + liga automática (recomendado para arrancar); B) CX/Logística desde el
   ticket; o A + B.
2. ¿"RET" se refería a `WH/DEV/` o existirá otra operación?
3. ¿Las devoluciones de MLSR entran siempre por `WH/DEV`?
4. Para la opción B: ¿CX tiene permisos de Inventario o solo Logística?

---

## [BACKLOG] Rastreo automático de guías de recolección (carrier + guía)

**Estado:** investigado, sin implementar (2026-11-24).
**Objetivo:** que Odoo consulte solo el estatus de cada guía de recolección, lo escriba en *Updates del carrier*
y, opcionalmente, mueva el ticket de etapa, sin que CX/Logística entren a la página de cada carrier.

### Hallazgos
- **APIs directas de cada carrier:** Estafeta, Paquetexpress, DHL, FedEx, etc. no publican un portal de
  desarrolladores de autoservicio para rastreo; el acceso oficial requiere convenio/cuenta comercial con cada uno
  (p. ej. la guía de EasyPost indica que hay que registrarse directamente con Estafeta). Serían 10+ integraciones
  distintas que mantener.
- **Scraper:** descartado. Las páginas de rastreo cambian sin aviso, usan captchas y suelen prohibirlo en sus términos.
- **Agregadores de rastreo (recomendado):** una sola API REST + webhooks para muchos carriers.
  - AfterShip: confirma Estafeta, Paquetexpress, 99minutos y J&T Express MX (esta última pide cuenta activa de J&T).
  - TrackingMore: confirma Estafeta y Paquetexpress.
  - 17TRACK: dice cubrir 3,000+ carriers; planes anuales prepagados por volumen, sin plan gratuito de API
    (un comparativo de la competencia menciona ~119 USD/año el plan base y lotes de 40 guías por petición).
  - No se confirmó cobertura de iMile, Tres Guerras, Almex, Sendex, Yaltec, Rapiboy, etc. → validar en la prueba.
- **No rastreables por esta vía:** Colecta MELI / Amazon / Walmart / Coppel (las gestiona el marketplace),
  Logística interna, Pick Up, Saldos.

### Plan propuesto
1. **Prueba de cobertura (sin código):** cuenta de prueba en AfterShip y TrackingMore (y cotizar 17TRACK);
   cargar 15–20 guías reales de recolección de los carriers más usados y comparar cobertura, latencia y si
   reconocen guías de *recolección* (no solo de envío). Decidir proveedor y plan según volumen mensual.
2. **Configuración en Odoo:**
   - Parámetros del proveedor (API key) en Ajustes, guardados en `ir.config_parameter` (solo admin).
   - Campo `wb_tracking_slug` en `carriers.list` (código del carrier en el agregador); vacío = no se rastrea.
   - Tabla de mapeo de estatus del agregador → etapa de recolección (p. ej. *PickedUp / InTransit* → Recolectado,
     *Exception / FailedAttempt* → Incidencia). Configurable, apagado por defecto.
3. **Sincronización:**
   - Cron (cada 2–4 h) sobre tickets de recolección abiertos con carrier rastreable y guía: registrar la guía en el
     agregador la primera vez y consultar eventos después. Alternativa/mejora: webhook del agregador → controlador
     Odoo con token.
   - Cada evento nuevo se agrega con `_wb_append_carrier_update(texto, author='Rastreo automático')`; se guarda el
     último evento procesado (`wb_tracking_last_event`, `wb_tracking_status`, `wb_tracking_checked_at`) para no duplicar.
   - Si el mapeo está activo, mover de etapa (respetando las validaciones existentes) y dejar nota en el chatter.
   - Errores de API → log + actividad a Logística si una guía lleva N días sin eventos.
4. **Pruebas:** respuestas del agregador simuladas (mock de `requests`), sin llamadas reales en tests.
5. **Despliegue:** BD de QA con API key de prueba → producción con el plan contratado.

### Decisiones pendientes del negocio
- Proveedor y presupuesto (costo anual según volumen de guías).
- Si el rastreo debe mover etapas solo o únicamente informar.
- Frecuencia de consulta aceptable.

### Fuentes
- AfterShip – Estafeta API: https://www.aftership.com/carriers/estafeta/api
- AfterShip – Paquetexpress API: https://www.aftership.com/carriers/paquetexpress/api
- AfterShip – 99minutos API: https://www.aftership.com/carriers/99minutos/api
- AfterShip – J&T Express MX: https://www.aftership.com/integrations/carriers/jt-express-mx
- AfterShip – Supported couriers: https://www.aftership.com/docs/tracking/2025-01/others/supported-couriers
- TrackingMore – Estafeta tracking API: https://www.trackingmore.com/estafeta-tracking-api
- TrackingMore – Paquetexpress tracking API: https://www.trackingmore.com/es/paquet-tracking-api
- 17TRACK en AWS Marketplace: https://aws.amazon.com/marketplace/pp/prodview-gpxvp76sqpzrc
- Track123 vs 17TRACK (comparativo de competidor): https://www.track123.com/blog/track123-vs-17track
- EasyPost – Estafeta Guide: https://docs.easypost.com/carriers/estafeta-guide
