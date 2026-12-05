# Inventario de pruebas — GESPARVU Peumayén

Fecha: 29/11/2026 · Estado: **213 tests, todos OK** · Verificación: `.\scripts\verificar.ps1`

Formato solicitado: **Testing | nombre | funcion | resultado esperado | area cubierta**.
`Testing` es el módulo (archivo `tests.py`); `nombre` es el método de prueba.

---

## `administrador/tests.py` - 81 pruebas

| Testing | nombre | funcion | resultado esperado | area cubierta |
|---|---|---|---|---|
| administrador/tests.py | `DashboardAdministradorTest.test_el_resumen_de_salas_incluye_matricula_y_presentes` | Consulta el dashboard y revisa el resumen de las 10 salas del contexto. | HTTP 200; 10 salas; la sala 3 (Nivel Medio) con 1 matriculado y 1 presente. | Dashboard administrador · matrícula y asistencia |
| administrador/tests.py | `DashboardAdministradorTest.test_listado_de_parvulos_filtra_por_nivel_y_sala` | Filtra el listado de párvulos por nivel y número de sala. | HTTP 200; solo el párvulo de la sala 3; la sala 4 devuelve lista vacía. | Panel Párvulos · filtros |
| administrador/tests.py | `MenuAdministradorTest.test_las_vistas_del_menu_responden` | Recorre las vistas del menú: chat, docentes, apoderados y párvulos. | Las cuatro vistas responden HTTP 200. | Navegación del administrador |
| administrador/tests.py | `MenuAdministradorTest.test_el_chat_no_aparece_debajo_del_dashboard` | Verifica que el chat tenga vista propia y no esté incrustado en el dashboard. | HTTP 200; el HTML enlaza al chat y no contiene `id="chat-docente"`. | Navegación · chat propio |
| administrador/tests.py | `MenuAdministradorTest.test_el_inbox_incluye_el_aviso_global_y_no_admite_adjuntos` | Revisa el inbox de mensajería del administrador. | El HTML enlaza al aviso global, muestra el bloque "Aviso global" y no ofrece `type="file"`. | Mensajería · inbox + broadcast |
| administrador/tests.py | `ApoderadosAdministradorTest.test_titulares_y_autorizados_aparecen_en_bloques_distintos` | Comprueba la separación de titulares y autorizados en el listado. | Contexto con un titular y un autorizado; el HTML muestra "Puede retirar" y "Autorizado por". | Panel Apoderados · relaciones |
| administrador/tests.py | `ApoderadosAdministradorTest.test_filtro_por_tipo_separa_los_bloques` | Aplica el filtro `tipo=autorizado` al listado de apoderados. | Titulares vacíos; solo el autorizado en el bloque de autorizados. | Panel Apoderados · filtro |
| administrador/tests.py | `CrearAutorizadoAdminTest.test_crea_un_apoderado_no_titular` | Envía el formulario de creación de usuario con rol apoderado y foto. | Redirección 302 a apoderados; perfil creado con `es_titular=False`. | Gestión de usuarios · alta de autorizados |
| administrador/tests.py | `PeriodoEscolarTest.test_existen_cuatro_periodos_y_2026_2_esta_activo` | Valida la siembra de períodos 2026/2027 con dos semestres cada uno. | 4 períodos; solo 2026-2 activo; etiqueta `2026 · 2° semestre`. | Multianualidad · siembra |
| administrador/tests.py | `PeriodoEscolarTest.test_no_se_puede_repetir_anio_y_semestre` | Intenta crear un período duplicado (2026, semestre 2). | Se produce `IntegrityError` por la restricción de unicidad. | Multianualidad · integridad |
| administrador/tests.py | `PeriodoEscolarTest.test_nuevos_registros_heredan_el_periodo_activo` | Crea una asistencia sin indicar período explícito. | `periodo` no nulo, activo, año 2026 y semestre 2. | Multianualidad · valor por defecto |
| administrador/tests.py | `SeleccionDePeriodoTest.test_el_selector_muestra_todos_los_periodos_de_la_base` | Crea 2028-1 y consulta el dashboard. | HTTP 200; los cinco períodos en orden cronológico; 2028-1 presente en el `<select>`. | E1 · selector dinámico |
| administrador/tests.py | `SeleccionDePeriodoTest.test_el_periodo_elegido_por_get_se_guarda_en_la_sesion` | Elige 2026-1 por `?periodo=` y navega sin el parámetro. | Período actual = 2026-1 en ambas respuestas; clave en sesión; banner "Estás revisando". | E1 · GET + sesión + aviso histórico |
| administrador/tests.py | `SeleccionDePeriodoTest.test_un_periodo_inexistente_cae_al_activo_y_limpia_la_sesion` | Envía un ID de período inexistente. | HTTP 200; período activo 2026-2; sesión sin clave inválida. | E1 · fallback seguro |
| administrador/tests.py | `GestionDePeriodosTest.test_activar_periodo_deja_un_solo_activo` | Activa 2028-1 mediante `activar_periodo()`. | Un solo activo (2028-1); 2026-2 desactivado; `periodo_activo()` actualizado. | E1 · activación única |
| administrador/tests.py | `GestionDePeriodosTest.test_la_accion_del_admin_activa_un_periodo` | Ejecuta la acción "Activar período" en el changelist del admin. | HTTP 200; 2028-1 activo; exactamente un período activo. | E1 · admin de Django |
| administrador/tests.py | `GestionDePeriodosTest.test_la_validacion_rechaza_fechas_invertidas` | `full_clean()` con fin anterior al inicio. | `ValidationError` con error en `fecha_fin`. | E1 · validación de fechas |
| administrador/tests.py | `GestionDePeriodosTest.test_la_validacion_rechaza_periodos_solapados` | `full_clean()` con fechas que traslapan 2027-2. | `ValidationError` con mensaje "traslapan". | E1 · validación de solapes |
| administrador/tests.py | `DashboardPorPeriodoTest.test_el_resumen_de_salas_cambia_segun_el_periodo_elegido` | Compara el resumen de salas en 2026-1 y 2026-2. | Sala 3 con 1 presente en 2026-1 y 0 en 2026-2; KPI "Asistencia Hoy" = 100 en ambos. | E1 · filtro vs. KPI real |
| administrador/tests.py | `PanelDePeriodosTest.test_el_panel_muestra_catalogo_estado_y_acceso_al_admin` | Abre la vista propia de períodos y revisa estado y accesos. | HTTP 200; 4 períodos; activo e histórico etiquetados; enlace de alta al admin de Django. | E1 · template de períodos |
| administrador/tests.py | `PanelDePeriodosTest.test_el_panel_cuenta_los_registros_de_cada_periodo` | Crea una asistencia en el período vigente y consulta el panel. | El período vigente cuenta 1 asistencia y 0 retiros. | E1 · volumen por período |
| administrador/tests.py | `ActivacionDesdePanelTest.test_el_post_activa_el_periodo_y_desactiva_el_anterior` | Envía POST para activar 2028-1 desde el panel. | 302 al catálogo; 2028-1 activo; 2026-2 inactivo; un solo activo. | E1 · activación desde la app |
| administrador/tests.py | `ActivacionDesdePanelTest.test_un_get_no_puede_cambiar_el_periodo_activo` | Intenta activar un período con GET. | HTTP 405; el período sigue inactivo; el vigente no cambia. | E1 · activación solo por POST |
| administrador/tests.py | `EstiloDelModuloAdministradorTest.test_el_dashboard_es_una_rejilla_analitica` | Verifica el nuevo diseño del dashboard. | HTML con `admin-page-head`, KPIs, barras de ocupación y tabla de salas. | E2 · dashboard executive/analytical |
| administrador/tests.py | `EstiloDelModuloAdministradorTest.test_la_navegacion_admin_no_repite_accesos_ni_muestra_filtros_de_nivel` | Revisa el sidebar del administrador. | Menú agrupado, con Períodos y Auditoría; sin "Mi Panel", sin filtros de nivel y un solo enlace al catálogo. | E2 · navegación sin redundancias |
| administrador/tests.py | `EstiloDelModuloAdministradorTest.test_las_vistas_del_modulo_comparten_la_misma_base_visual` | Recorre listados, chat y períodos buscando la cabecera común. | Las seis vistas responden 200 y contienen `admin-page-head`. | E2 · consistencia visual del módulo |
| administrador/tests.py | `KpisDelDashboardTest.test_los_retiros_se_separan_entre_titulares_y_autorizados` | Consulta el dashboard del período activo con retiros de ambos tipos. | KPI con 2 retiros: 1 titular y 1 autorizado; 50% en la barra. | E2-A · retiros por tipo |
| administrador/tests.py | `KpisDelDashboardTest.test_la_tasa_de_asistencia_usa_parvulos_unicos` | Compara tres períodos: activo, histórico y sin registros; el histórico tiene dos bloques del mismo párvulo. | 100% con 1 presente; 0% con ausente/justificado; el histórico cuenta 1 párvulo (no 2 registros); 0% sin datos. | E2-A · tasa del período sin duplicados por bloque |
| administrador/tests.py | `KpisDelDashboardTest.test_la_informacion_importante_respeta_el_periodo` | Cuenta informaciones en el activo y en el histórico. | 2 en 2026-2 y 1 en 2026-1. | E2-A · información importante |
| administrador/tests.py | `KpisDelDashboardTest.test_los_kpis_cambian_con_el_periodo_pero_asistencia_hoy_no` | Compara los KPIs entre el activo y el histórico. | Retiros 2 vs. 1 y asistencia acumulada distinta; "Asistencia hoy" = 100 en ambos. | E2-A · multianualidad vs. fecha real |
| administrador/tests.py | `PromocionParvulosTest.test_solo_administracion_puede_promover` | Abre la promoción con docente y luego con administrador. | HTTP 403 para el docente; HTTP 200 para el admin; solo el párvulo activo de la sala 3 con destino sugerido 4. | E4-A · permisos y propuesta |
| administrador/tests.py | `PromocionParvulosTest.test_la_promocion_actualiza_sala_y_nivel_y_deja_auditoria` | Aplica el destino sugerido desde la sala 3. | 302; sala 4, nivel Nivel Medio, párvulo activo y evento `PROMOCION_PARVULOS`. | E4-A · promoción auditada |
| administrador/tests.py | `PromocionParvulosTest.test_el_administrador_puede_corregir_el_destino_sugerido` | Cambia manualmente el destino a la sala 7. | Sala 7 y nivel Transición; la propuesta automática no es obligatoria. | E4-A · corrección administrativa |
| administrador/tests.py | `PromocionParvulosTest.test_el_egreso_marca_inactivo_y_conserva_la_ultima_sala` | Aplica "Egreso" desde la sala 3. | 302; `activo=False`; la última sala asignada se conserva. | E4-A · egreso |
| administrador/tests.py | `PromocionParvulosTest.test_el_historico_no_cambia_cuando_el_parvulo_se_promueve` | Promueve al párvulo y revisa asistencia, retiro y anotación previas. | Las tres mantienen la sala 3 congelada y ninguna queda en la sala 4. | E4-A · snapshot histórico |
| administrador/tests.py | `RecuperacionDeClaveTest.test_envia_correo_y_cambia_la_clave_con_auditoria` | Solicita el enlace y confirma la clave nueva. | Correo en `locmem`; token válido; clave cambiada; evento `PASSWORD_RESET`. | Recuperación · correo y auditoría |
| administrador/tests.py | `RecuperacionDeClaveTest.test_busqueda_por_rut_tambien_envia_el_correo` | Solicita el enlace usando el RUN. | Llega 1 correo al usuario activo. | Recuperación · identificación por RUN |
| administrador/tests.py | `RecuperacionDeClaveTest.test_usuario_inactivo_no_recibe_el_correo` | Solicita el enlace para un usuario inactivo. | Ningún correo enviado. | Recuperación · cuentas inactivas |
| administrador/tests.py | `RecuperacionDeClaveTest.test_clave_debil_es_rechazada` | Intenta definir `123456` tras el token. | Formulario inválido; la clave anterior sigue vigente. | Recuperación · política de clave |
| administrador/tests.py | `RecuperacionDeClaveTest.test_throttle_evita_envios_repetidos` | Envía 7 solicitudes seguidas para el mismo correo. | Solo 5 correos; el resto responde “enviado” sin enviar. | Recuperación · throttle |
| administrador/tests.py | `SegundoFactorTest.test_usuario_sin_segundo_factor_entra_como_siempre` | Login de usuario sin TOTP. | 302 al dashboard; sin sesión pendiente. | 2FA · opt-in |
| administrador/tests.py | `SegundoFactorTest.test_login_con_segundo_factor_queda_pendiente_y_bloquea_el_panel` | Login con TOTP activo sin verificar código. | 302 a `/login/2fa/`; dashboard redirige al login; usuario no autenticado. | 2FA · challenge |
| administrador/tests.py | `SegundoFactorTest.test_codigo_totp_valido_completa_el_login` | Verifica con TOTP correcto. | Usuario autenticado; evento `LOGIN` con “segundo factor”. | 2FA · verificación TOTP |
| administrador/tests.py | `SegundoFactorTest.test_codigo_erroneo_no_autentica_y_deja_la_sesion_pendiente` | Envía códigos inválidos. | Sin autenticación; sesión pendiente; evento `2FA_FALLIDO`. | 2FA · rechazo |
| administrador/tests.py | `SegundoFactorTest.test_codigo_de_respaldo_es_de_un_solo_uso` | Usa dos veces el mismo código estático. | Primero entra; segundo falla. | 2FA · códigos de respaldo |
| administrador/tests.py | `SegundoFactorTest.test_limite_de_intentos_cierra_la_sesion_pendiente` | 5 verificaciones fallidas. | Sesión pendiente eliminada y vuelta al login. | 2FA · límite de intentos |
| administrador/tests.py | `SegundoFactorTest.test_activacion_muestra_qr_y_entrega_ocho_respaldos` | Genera QR y confirma con TOTP. | Dispositivo confirmado; 8 `StaticToken`; evento `2FA_ACTIVAR`. | 2FA · enrolamiento |
| administrador/tests.py | `SegundoFactorTest.test_desactivar_exige_contrasena_y_codigo` | Desactiva con contraseña inválida y luego válida. | Primero sigue activo; después se borra y registra `2FA_DESACTIVAR`. | 2FA · baja |
| administrador/tests.py | `SegundoFactorDesactivadoTest.test_login_no_pide_2fa_aunque_exista_dispositivo` | Inicia sesión con `HABILITAR_2FA=False` y un TOTP confirmado. | Entra directo al dashboard; sin sesión pendiente; flag manda sobre el dispositivo. | 2FA · interruptor apagado |
| administrador/tests.py | `SegundoFactorDesactivadoTest.test_verificar_2fa_redirige_al_login` | Abre `/login/2fa/` con el flag apagado. | Redirección al login, sin mostrar el challenge. | 2FA · interruptor apagado |
| administrador/tests.py | `SegundoFactorDesactivadoTest.test_seguridad_2fa_redirige_al_dashboard` | Abre `/seguridad/2fa/` autenticado con el flag apagado. | Redirección al dashboard con mensaje informativo. | 2FA · interruptor apagado |
| administrador/tests.py | `SegundoFactorDesactivadoTest.test_menu_no_muestra_seguridad_2fa` | Revisa el menú del usuario con el flag apagado. | No aparece "Seguridad (2FA)" ni la URL de la vista. | 2FA · menú oculto |
| administrador/tests.py | `AuditoriaAmigableTest.test_solo_administracion_puede_consultar_la_bitacora` | Consulta la bitácora con administración y con otros tres roles. | HTTP 200 para administración; HTTP 403 para docente, recepción y apoderado. | Auditoría · permisos |
| administrador/tests.py | `AuditoriaAmigableTest.test_el_menu_lleva_a_la_vista_propia_y_no_al_admin_crudo` | Abre el dashboard y revisa el enlace del menú lateral. | Enlaza a `administrador:auditoria`; no aparece el changelist de `EventoAuditoria`. | Auditoría · menú |
| administrador/tests.py | `AuditoriaAmigableTest.test_por_defecto_muestra_la_semana_en_curso_y_etiqueta_el_rango` | Crea eventos en la semana actual y en otra; abre sin filtros. | Semana fija en curso; solo 1 evento; etiqueta "Semana" y contenedor `audit-scroll`. | Auditoría · default semanal |
| administrador/tests.py | `AuditoriaAmigableTest.test_ver_todo_el_mes_agrupa_ambas_semanas` | Aplica `semana=todo` con eventos en dos semanas. | 2 eventos y 2 secciones agrupadas por semana. | Auditoría · vista mensual |
| administrador/tests.py | `AuditoriaAmigableTest.test_la_semana_5_de_febrero_sin_dias_no_muestra_eventos_de_marzo` | Consulta febrero 2026, semana 5, con un evento el 1 de marzo. | Semana 5 seleccionada; 0 eventos y total 0; no filtra marzo. | Auditoría · semanas fijas |
| administrador/tests.py | `AuditoriaAmigableTest.test_la_paginacion_es_de_50_y_el_todo_imprime_completo` | Crea 51 eventos y consulta página 1, página 2 y `todo=1`. | 50 filas por página; "Página 1 de 2"; impresión con 51 filas y sin paginación. | Auditoría · paginación e impresión |
| administrador/tests.py | `AuditoriaAmigableTest.test_acciones_y_detalles_largos_son_amigables_y_expandibles` | Crea un `QR_RECHAZADO` con detalle extenso. | Etiqueta "QR rechazado", color `danger`, `expandible=True`, botón "Ver más" y texto completo. | Auditoría · lenguaje claro |
| administrador/tests.py | `VerificacionDeCuentaTest.test_vencido_envia_correo_y_no_autentica_hasta_confirmar` | Inicia sesión con una cuenta vencida. | Redirección a confirmación; sin autenticación; sesión pendiente; 1 correo enviado. | Verificación semestral · gate de login |
| administrador/tests.py | `VerificacionDeCuentaTest.test_enlace_valido_confirma_ingresa_y_no_activa_2fa` | Abre el enlace de correo y revisa el resultado. | Ingresa al dashboard; sin dispositivo TOTP; `ultima_confirmacion` actualizada y evento `CUENTA_CONFIRMADA`. | Verificación · correo y 2FA opt-in |
| administrador/tests.py | `VerificacionDeCuentaTest.test_segundo_factor_y_confirmacion_se_encadenan` | Activa TOTP, verifica código y confirma por correo. | Challenge 2FA y confirmación encadenados; usuario autenticado al final. | Verificación · convivencia con 2FA |
| administrador/tests.py | `VerificacionDeCuentaTest.test_sin_correo_lo_confirma_un_administrador_y_queda_auditoria` | Confirma manualmente una cuenta sin correo y lo intenta con docente. | 302 con administración; cuenta actualizada; evento del administrador; 403 para docente. | Verificación · confirmación manual |
| administrador/tests.py | `VerificacionDeCuentaTest.test_la_confirmacion_manual_en_el_challenge_exige_administrador` | Envía `confirmar_manual` desde una sesión pendiente sin usuario administrador. | HTTP 403; sin evento de confirmación. | Verificación · permisos del challenge |
| administrador/tests.py | `VerificacionDeCuentaTest.test_los_cortes_son_31_de_julio_y_31_de_diciembre` | Consulta los cortes para tres fechas de 2026. | 31/07 y 31/12 según corresponda. | Verificación · cortes fijos |
| administrador/tests.py | `VerificacionDeCuentaTest.test_confirmar_cerca_del_corte_salta_al_siguiente_semestre` | Calcula ancla el 28/12 y vuelve a calcular el límite. | Ancla 31/12; límite 31/07 del año siguiente. | Verificación · gracia de 7 días |
| administrador/tests.py | `ImportacionUsuariosTest.test_la_plantilla_se_descarga_con_las_tres_hojas` | Descarga la plantilla y abre el libro con openpyxl. | HTTP 200; hojas Instrucciones, Usuarios, Párvulos y Autorizados; sin columna de contraseña. | Carga masiva · plantilla |
| administrador/tests.py | `ImportacionUsuariosTest.test_solo_administracion_puede_importar` | Intenta descargar la plantilla y subir un archivo con docente, recepción y apoderado. | HTTP 403 en todas las rutas y en el POST; solo administración continúa. | Carga masiva · permisos |
| administrador/tests.py | `ImportacionUsuariosTest.test_preview_no_aplica_y_confirmo_crea_todos_los_registros` | Prepara una carga con 5 usuarios, 1 párvulo y 1 autorizado; revisa y confirma. | Preview sin registros ni contraseñas en el payload; confirmación crea 7 registros, admin superusuario, docente en sala 3, titular con avisos de cuenta y foto; estado APLICADO. | Carga masiva · staging y aplicación atómica |
| administrador/tests.py | `ImportacionUsuariosTest.test_el_excel_de_resultado_entrega_contraseñas_funcionales` | Confirma la carga, autentica con una contraseña generada y descarga el resultado. | Autenticación correcta; Excel `Creados` con 7 filas, contraseñas funcionales y columnas Tipo/RUN/Nombre/Contraseña/Detalle. | Carga masiva · entrega de credenciales |
| administrador/tests.py | `ImportacionUsuariosTest.test_un_error_no_crea_staging_ni_registros` | Sube un Excel con un RUN inválido. | Mensaje "no es válido"; sin staging ni usuarios creados. | Carga masiva · validación |
| administrador/tests.py | `ImportacionUsuariosTest.test_se_rechazan_formulas_extension_y_archivo_grande` | Prueba una fórmula, extensión `.txt` y archivo mayor a 2 MB. | Mensajes de fórmula, extensión y tamaño; sin staging. | Carga masiva · seguridad del archivo |
| administrador/tests.py | `ImportacionUsuariosTest.test_un_token_no_puede_usarlo_otro_administrador` | Otro administrador intenta ver, descargar y confirmar la carga ajena. | HTTP 404 en las tres acciones; la carga sigue PENDIENTE. | Carga masiva · aislamiento por administrador |
| administrador/tests.py | `ImportacionUsuariosTest.test_repetir_la_carga_no_resetea_contraseñas_ni_duplica` | Repite el archivo y vuelve a confirmar el token original. | Segundo staging rechazado por "ya existe una cuenta"; sin duplicados; el token original sigue APLICADO con 7 creados. | Carga masiva · idempotencia |
| administrador/tests.py | `ImportacionUsuariosTest.test_fecha_vigencia_pasada_se_rechaza` | Autoriza con "Vigente hasta" anterior a hoy. | Mensaje "no puede ser una fecha pasada"; sin staging. | Carga masiva · reglas de vigencia |
| administrador/tests.py | `ImportacionUsuariosTest.test_fecha_vigencia_mas_de_un_anio_se_rechaza` | Autoriza con fecha a 400 días. | Mensaje "no puede superar 1 año"; sin staging. | Carga masiva · reglas de vigencia |
| administrador/tests.py | `ImportacionUsuariosTest.test_fecha_vigencia_vacia_se_permite` | Autoriza sin fecha de vencimiento. | Carga aceptada y aplicada (sin vencimiento). | Carga masiva · reglas de vigencia |
| administrador/tests.py | `ImportacionUsuariosTest.test_columna_es_titular_legacy_se_acepta_y_se_ignora` | Sube un Excel antiguo que todavía trae "Es titular". | Carga aceptada; el titular se deriva de "RUN apoderado titular". | Carga masiva · compatibilidad |
| administrador/tests.py | `ImportacionUsuariosTest.test_run_cruzado_entre_usuario_y_parvulo_se_rechaza` | Usa el mismo RUN en la hoja Usuarios y en Párvulos. | Mensaje "aparece como usuario y como párvulo"; sin staging. | Carga masiva · unicidad de RUN |
| administrador/tests.py | `ImportacionUsuariosTest.test_limite_de_filas_es_por_hoja_y_no_por_total` | Dos hojas con 2 filas cada una y máximo 2 por hoja. | Se acepta: el límite es por hoja, no por total. | Carga masiva · límite por hoja |
| administrador/tests.py | `ImportacionUsuariosTest.test_reimportacion_actualiza_vigencia_existente` | Reaplica una autorización ya existente con fecha nueva. | `fecha_vigencia` se actualiza sin duplicar la relación. | Carga masiva · reimportación |

---

## `apoderado/tests.py` — 34 pruebas

| Testing | nombre | funcion | resultado esperado | area cubierta |
|---|---|---|---|---|
| apoderado/tests.py | `FichaDelApoderadoTest.test_titular_ve_los_datos_reales_del_parvulo` | El titular consulta la ficha de su párvulo. | HTTP 200; contexto con el párvulo; HTML contiene nombre y RUN reales. | Portal apoderado · ficha |
| apoderado/tests.py | `FichaDelApoderadoTest.test_apoderado_no_relacionado_recibe_404` | Un apoderado sin relación intenta ver la ficha. | HTTP 404, sin exponer los datos. | Seguridad · acceso a ficha |
| apoderado/tests.py | `FichaDelApoderadoTest.test_tercero_autorizado_tambien_puede_ver_la_ficha` | Se asigna un tercero autorizado y este consulta la ficha. | HTTP 200 para el autorizado. | Portal apoderado · autorizado |
| apoderado/tests.py | `FichaDelApoderadoTest.test_el_titular_actualiza_la_ficha_pero_no_la_identidad` | El titular edita salud y contacto de emergencia. | Redirección 302; cambios persistidos; nombre del párvulo intacto. | Edición de ficha · límites de edición |
| apoderado/tests.py | `FichaDelApoderadoTest.test_un_apoderado_no_relacionado_no_puede_editar` | Un apoderado ajeno envía un POST malicioso de edición. | HTTP 404; el dato malicioso no se guarda. | Seguridad · edición |
| apoderado/tests.py | `GestionesDelTitularTest.test_el_titular_registra_informacion_y_el_autorizado_no_puede` | El titular registra información importante y luego prueba el acceso del autorizado. | 302 y registro con `registrado_por=titular`; autorizado recibe 403 en GET y POST; total sigue en 1. | Información importante · permisos |
| apoderado/tests.py | `GestionesDelTitularTest.test_el_titular_asigna_y_revoca_un_autorizado_registrado` | El titular asigna y después retira a un autorizado registrado. | 302 en ambas acciones; el autorizado entra y sale de `terceros_autorizados`. | Autorizados para retiro |
| apoderado/tests.py | `GestionesDelTitularTest.test_el_menu_muestra_las_gestiones_solo_al_titular` | Compara el portal del titular y del autorizado. | Titular ve información importante, autorizados e historial; autorizado no ve las dos primeras. | Portal apoderado · menú por rol |
| apoderado/tests.py | `GestionesDelTitularTest.test_el_historial_separa_retiros_del_titular_y_del_autorizado` | Crea un retiro del titular y otro del autorizado y aplica los filtros. | 2 retiros en "Todos", 1 en "Titular" y 1 en "Autorizado" con el flag correcto. | Historial de retiros · filtro |
| apoderado/tests.py | `AvisoDeRetiroTest.test_marcar_todos_como_leidos` | Envía el POST `marcar_leidos` en el historial. | Redirección 302; la notificación queda con `leido=True` y `leido_en`. | Bandeja in-app · lectura masiva |
| apoderado/tests.py | `AvisoDeRetiroTest.test_un_autorizado_solo_ve_sus_propios_retiros` | Un autorizado consulta el historial tras un retiro propio. | 1 solo retiro en el contexto, realizado por ese autorizado. | Historial · ámbito del autorizado |
| apoderado/tests.py | `FiltrosDelApoderadoTest.test_el_apoderado_siempre_ve_solo_el_periodo_activo` | Crea retiros en 2026-1 y 2026-2 y filtra por cada período. | Ambas consultas devuelven solo el retiro de 2026-2; el histórico queda oculto. | Períodos · historial del apoderado |
| apoderado/tests.py | `FiltrosDelApoderadoTest.test_el_historial_filtra_por_rango_de_fechas` | Filtra por `desde=2026-03-01&hasta=2026-03-31` y por una fecha inválida. | Solo el retiro de marzo; con fecha inválida se devuelven todos. | E1 · historial por fechas |
| apoderado/tests.py | `FiltrosDelApoderadoTest.test_el_historial_filtra_por_sala_y_parvulo` | Crea retiros en las salas 3 y 7 y filtra por sala y por párvulo. | Cada filtro devuelve únicamente el retiro correspondiente. | E1 · historial por sala y párvulo |
| apoderado/tests.py | `FiltrosDelApoderadoTest.test_los_filtros_sobreviven_al_marcar_todos_como_leidos` | Envía `marcar_leidos` con período, sala, párvulo, tipo y fechas. | 302 conservando los filtros, con el período forzado al activo; la notificación de retiro queda leída. | Períodos · persistencia de filtros |
| apoderado/tests.py | `FiltrosDelApoderadoTest.test_el_dashboard_del_apoderado_usa_siempre_el_periodo_activo` | Compara los retiros recientes del portal en 2026-1 y 2026-2. | Ambas consultas muestran 1 retiro de 2026-2, aunque se pida el histórico por GET. | Períodos · dashboard apoderado |
| apoderado/tests.py | `FiltrosDelApoderadoTest.test_la_informacion_nueva_va_al_activo_aunque_se_consulte_otro` | Publica información importante revisando 2026-1. | Registro creado en 2026-2; redirección fuerza `periodo=2026-2`. | Períodos · altas al activo |
| apoderado/tests.py | `AvisoIndividualTest.test_el_dueno_puede_marcar_un_aviso_y_volver_al_historial` | El titular envía POST a la notificación propia con `next` interno. | 302 al historial; notificación con `leido=True` y `leido_en`. | Bandeja in-app · aviso individual |
| apoderado/tests.py | `AvisoIndividualTest.test_un_apoderado_no_puede_marcar_el_aviso_de_otro` | Otro apoderado intenta marcar la notificación ajena. | HTTP 404; la notificación sigue sin leer. | Bandeja in-app · seguridad |
| apoderado/tests.py | `AvisoIndividualTest.test_un_next_externo_no_desvia_la_redireccion` | Envía `next` apuntando a un dominio externo. | 302 a la bandeja local, sin redirección abierta. | Bandeja in-app · redirección segura |
| apoderado/tests.py | `AnotacionesDelTitularTest.test_el_titular_ve_la_anotacion_y_puede_acusar_recibo` | El titular abre la ficha, acusa recibo y vuelve a consultarla. | Anotación visible; 302; estado ACUSADA, acusada por el titular con fecha y evento `ACUSAR_ANOTACION`; la ficha muestra "Acusada el". | E3-B · acuse del titular |
| apoderado/tests.py | `AnotacionesDelTitularTest.test_un_tercero_autorizado_no_ve_ni_acusa_la_anotacion` | Un tercero autorizado abre la ficha e intenta acusar. | HTTP 200 sin anotaciones ni botón; POST con HTTP 403; la anotación sigue PENDIENTE. | E3-B · permisos de acuse |
| apoderado/tests.py | `AnotacionesDelTitularTest.test_una_anotacion_retirada_no_aparece_en_el_portal` | Retira una anotación y abre la ficha como titular. | El texto retirado no aparece y el portal indica que no hay anotaciones. | E3-B · baja lógica en portal |
| apoderado/tests.py | `AnotacionesDelTitularTest.test_un_apoderado_no_relacionado_no_puede_acusar` | Un apoderado sin perfil intenta acusar una anotación ajena. | HTTP 403; la anotación permanece PENDIENTE. | E3-B · seguridad de acuse |
| apoderado/tests.py | `GestionesDelTitularTest.test_la_fecha_de_vigencia_rechaza_fechas_fuera_de_rango` | Envía fechas pasada y a 366 días. | Formulario con errores; sin autorización creada. | Autorizados · vigencia |
| apoderado/tests.py | `GestionesDelTitularTest.test_estados_vigente_vencida_revocada_y_sin_vencimiento` | Crea autorizaciones con distintos estados. | Manager `vigentes()` devuelve solo las habilitadas; estados correctos. | Autorizados · estados |
| apoderado/tests.py | `GestionesDelTitularTest.test_reactivar_autorizacion_revocada_no_duplica_la_fila` | Alta, revocación y nueva alta de la misma persona. | Una sola fila, vigente con fecha nueva; 2 altas y 1 baja auditadas. | Autorizados · reactivación |
| apoderado/tests.py | `GestionesDelTitularTest.test_administracion_revoca_y_recepcion_no_puede_gestionar` | Recepción y administración abren la vista de autorizados. | 403 para recepción; 200 y revocación para administración. | Autorizados · permisos |
| apoderado/tests.py | `AvisosParaToastTest.test_devuelve_solo_avisos_nuevos_del_titular` | El titular consulta el endpoint JSON de avisos. | HTTP 200; solo su notificación sin leer, con tipo `RETIRO_REGISTRADO`, nombre y hora; sigue sin leer. | Toasts in-app · polling del titular |
| apoderado/tests.py | `AvisosParaToastTest.test_requiere_perfil_de_apoderado` | Un usuario de recepción consulta el endpoint. | HTTP 403; sin exponer avisos ajenos. | Toasts · permisos |
| apoderado/tests.py | `BandejaDeNotificacionesTest.test_la_bandeja_es_privada_y_filtra_por_tipo_y_estado` | Crea notificaciones propias y ajenas y aplica filtros de tipo y estado. | Solo 2 propias; sin mensaje ajeno; "2 sin leer"; cada filtro devuelve las correctas. | Bandeja in-app · privacidad y filtros |
| apoderado/tests.py | `BandejaDeNotificacionesTest.test_marcar_todos_y_marcar_individual_dejan_fecha` | Marca todas con un filtro de tipo y luego una individual. | Solo la filtrada queda leída en la primera acción; la individual queda leída con `leido_en`; redirección a la bandeja. | Bandeja in-app · acuse de lectura |
| apoderado/tests.py | `BandejaDeNotificacionesTest.test_el_toast_entrega_tipo_y_destino_de_la_bandeja` | Consulta el endpoint JSON con una notificación de foto pendiente. | JSON con tipo `FOTO_PENDIENTE`, título y URL a generar QR. | Toasts in-app · enlace a la bandeja |
| apoderado/tests.py | `BandejaDeNotificacionesTest.test_alta_y_revocacion_de_autorizado_avisan_a_ambos` | El titular asigna y revoca a un autorizado con cuenta. | Titular recibe alta y revocación; autorizado recibe asignación y baja en su propia bandeja. | Bandeja in-app · autorizados |

---

## `docente/tests.py` — 42 pruebas

| Testing | nombre | funcion | resultado esperado | area cubierta |
|---|---|---|---|---|
| docente/tests.py | `RegistroDeNovedadesTest.test_guarda_la_novedad_con_categoria_otro` | Registra una novedad con categoría "otro". | Redirección 302; novedad persistida con párvulo, docente, categoría y observaciones correctas. | Novedades pedagógicas |
| docente/tests.py | `RegistroDeNovedadesTest.test_el_docente_puede_registrar_en_cualquiera_de_las_10_salas` | Registra una novedad para un párvulo de la sala 7. | Redirección 302; la novedad queda asociada a ese párvulo. | Novedades · salas 1-10 |
| docente/tests.py | `RegistroDeNovedadesTest.test_rechaza_una_categoria_inexistente` | Envía una categoría fuera de las opciones válidas. | Redirección 302 y ninguna novedad creada. | Validación de novedades |
| docente/tests.py | `AsistenciaPorSalaTest.test_el_docente_puede_elegir_la_sala_y_marcar_asistencia` | Marca presentes enviando párvulos de dos salas distintas. | 302; solo se crea la asistencia del párvulo de la sala elegida y su estado pasa a PRESENTE. | Asistencia por sala |
| docente/tests.py | `AsistenciaPorSalaTest.test_la_sala_no_seleccionada_no_se_ve_afectada` | Consulta el marcaje de la sala 2. | HTTP 200; las filas contienen únicamente al párvulo de la sala 2. | Asistencia · aislamiento por sala |
| docente/tests.py | `AsistenciaPorSalaTest.test_la_sala_asignada_solo_preselecciona_y_no_restringe` | Asigna la sala 1 al docente y abre "Mi sala" sin parámetro y con `?sala=2`. | Sin parámetro preselecciona la sala 1; con `?sala=2` muestra la sala 2; el docente puede cambiar libremente. | E4-A · preselección sin restricción |
| docente/tests.py | `AsistenciaPorSalaTest.test_los_parvulos_egresados_no_aparecen_en_el_marcaje` | Marca un párvulo como inactivo y abre su sala. | HTTP 200; el marcaje no incluye al párvulo egresado. | E4-A · baja lógica en marcaje |
| docente/tests.py | `EstructuraDelMenuDocenteTest.test_las_10_salas_estan_ordenadas_por_nivel` | Revisa el listado de salas de "Mi sala de clases". | Salas 1 a 10 en orden; 2 Sala Cuna, 4 Nivel Medio y 4 Transición. | Menú docente · 10 salas |
| docente/tests.py | `EstructuraDelMenuDocenteTest.test_filtrar_por_nivel_muestra_solo_las_salas_correspondientes` | Filtra "Mi sala" por Nivel Medio. | Las 10 tarjetas siguen en el contexto (4 de Nivel Medio) para poder cambiar de sala; el filtro oculta en el navegador; no hay selector redundante ni botón "Filtrar". | Mi sala · filtro visual por nivel |
| docente/tests.py | `EstructuraDelMenuDocenteTest.test_el_nivel_se_deriva_de_la_sala_elegida` | Selecciona la sala 5 y comprueba el nivel calculado. | Nivel Medio y sala 5 en el contexto. | Nivel derivado · `Usuario.Salas.nivel_de` |
| docente/tests.py | `EstructuraDelMenuDocenteTest.test_las_vistas_del_nuevo_menu_responden` | Recorre chat, mi sala y perfil. | Las tres vistas responden HTTP 200. | Navegación docente |
| docente/tests.py | `EstructuraDelMenuDocenteTest.test_el_dashboard_enlaza_el_chat_privado_y_no_el_canal_compartido` | Abre "Mi sala" y busca el acceso al chat. | HTTP 200; enlaza al chat y no aparece `id="chat-docente"`. | Mensajería · chat privado |
| docente/tests.py | `ObservacionPersonalTest.test_registra_y_muestra_la_observacion_en_la_ficha` | Guarda una observación con gravedad, hora y sugerencia y abre la ficha. | 302; objeto persistido; la ficha muestra el historial, la descripción y la sugerencia. | Observaciones personales |
| docente/tests.py | `ObservacionPersonalTest.test_la_ficha_del_docente_ofrece_el_boton_de_observacion` | Busca el enlace de registro de observación en la ficha. | El HTML contiene la URL `registrar_observacion`. | Ficha compartida · UI |
| docente/tests.py | `ObservacionPersonalTest.test_el_formulario_exige_descripcion_y_gravedad` | Valida el formulario con descripción y gravedad vacías. | Formulario inválido con errores en `gravedad` y `descripcion`. | Validación de observaciones |
| docente/tests.py | `ObservacionPersonalTest.test_la_ficha_muestra_la_informacion_del_apoderado` | Crea información importante y abre la ficha docente. | HTTP 200; se muestran el asunto y la descripción enviados por el titular. | Información importante en ficha |
| docente/tests.py | `PerfilDocenteTest.test_actualiza_nombres_y_contacto` | Actualiza nombres, correo y teléfono sin cambiar credenciales. | 302; datos actualizados; RUN y rol intactos; contraseña original vigente. | Perfil docente |
| docente/tests.py | `PerfilDocenteTest.test_rechaza_contrasenas_que_no_coinciden` | Valida un formulario con contraseñas distintas. | Formulario inválido con error en `password2`. | Validación de perfil |
| docente/tests.py | `PeriodosDocenteTest.test_la_ficha_solo_muestra_la_informacion_del_periodo_activo` | Crea registros en 2026-1 y 2026-2 y abre la ficha forzando 2026-1. | El contexto sigue en 2026-2; solo aparece la información del período activo. | Período · acceso docente |
| docente/tests.py | `PeriodosDocenteTest.test_el_docente_no_tiene_selector_de_periodos` | Abre "Mi sala" como docente. | No hay `periodoSelector`; la lista de períodos está vacía; actual y seleccionado son 2026-2. | Período · menú docente |
| docente/tests.py | `PeriodosDocenteTest.test_las_novedades_y_observaciones_nuevas_van_al_periodo_activo` | Registra novedad y observación forzando 2026-1. | Ambos registros quedan en 2026-2. | Período · altas al activo |
| docente/tests.py | `PeriodosDocenteTest.test_la_asistencia_marcada_ignora_el_periodo_del_get` | Crea asistencias en 2026-1 y 2026-2 y abre "Mi sala" con `?periodo=2026-1`. | El párvulo aparece con el estado del período activo, sin mezclar el histórico. | Período · asistencia docente |
| docente/tests.py | `PeriodosDocenteTest.test_el_marcaje_nuevo_se_guarda_en_el_periodo_activo` | Marca asistencia enviando `periodo=2026-1`. | Asistencia creada en 2026-2; la URL no conserva el histórico. | Período · altas al activo |
| docente/tests.py | `PeriodosDocenteTest.test_el_docente_no_puede_forzar_el_periodo_por_sesion` | Guarda 2026-1 en la sesión y abre "Mi sala". | Se fuerza 2026-2 y se limpia la sesión. | Período · sesión |
| docente/tests.py | `AsistenciaMasivaYDeshacerTest.test_el_marcaje_crea_un_lote_con_snapshot_y_auditoria` | Marca asistencia masiva de una sala en una fecha elegida. | 302; lote con sala, fecha, período activo, creador y 2 cambios sin registro previo; evento `ASISTENCIA_MASIVA`. | E3-A · lote y auditoría |
| docente/tests.py | `AsistenciaMasivaYDeshacerTest.test_deshacer_restaura_la_asistencia_y_el_estado_previos` | Tiene una asistencia previa, marca el lote y lo deshace. | Restaura estado, hora y docente anteriores; borra la asistencia nueva; estados de párvulos vueltos atrás; lote deshecho con evento `DESHACER_ASISTENCIA`. | E3-A · deshacer atómico |
| docente/tests.py | `AsistenciaMasivaYDeshacerTest.test_un_docente_no_puede_deshacer_el_lote_de_otro` | Otro docente intenta deshacer un lote ajeno. | HTTP 403; el lote sigue vigente. | E3-A · permisos de deshacer |
| docente/tests.py | `AsistenciaMasivaYDeshacerTest.test_una_fecha_futura_cae_a_hoy_y_advierte` | Envía una fecha futura en el marcaje. | 302; se guarda con la fecha real de hoy; aviso visible al volver. | E3-A · validación de fecha |
| docente/tests.py | `AsistenciaMasivaYDeshacerTest.test_una_fecha_valida_del_periodo_se_respeta` | Marca asistencia con la fecha de inicio del período activo. | Asistencia y lote con esa fecha; período activo. | E3-A · fecha dentro del período |
| docente/tests.py | `AsistenciaMasivaYDeshacerTest.test_la_fecha_elegida_viaja_en_las_tarjetas_de_salas` | Abre "Mi sala" con una fecha elegida. | Contexto con esa fecha y las 10 tarjetas de sala conservan `fecha=`. | E3-A · filtros y navegación |
| docente/tests.py | `AnotacionesDeLaFichaTest.test_una_anotacion_nueva_queda_pendiente_de_acuse` | Crea una anotación directamente en el modelo. | Estado PENDIENTE y visible en `objects.visibles()`. | E3-B · estado inicial |
| docente/tests.py | `AnotacionesDeLaFichaTest.test_retirar_oculta_la_anotacion_y_deja_auditoria` | Retira una anotación con motivo y abre la ficha. | 302; estado RETIRADA con usuario, fecha y motivo; sale de `visibles()`; la ficha oculta el texto y muestra la auditoría; evento `RETIRAR_ANOTACION`. | E3-B · baja lógica auditable |
| docente/tests.py | `AnotacionesDeLaFichaTest.test_retirar_sin_motivo_no_cambia_la_anotacion` | Intenta retirar con un motivo en blanco. | 302; anotación sigue PENDIENTE; sin evento de auditoría. | E3-B · validación del motivo |
| docente/tests.py | `AnotacionesDeLaFichaTest.test_restaurar_devuelve_la_anotacion_a_la_ficha` | Retira y restaura una anotación. | 302; vuelve a PENDIENTE sin datos de retiro; visible en la ficha; evento `RESTAURAR_ANOTACION`. | E3-B · restauración |
| docente/tests.py | `AnotacionesDeLaFichaTest.test_el_administrador_tambien_puede_retirar_anotaciones` | El administrador retira una anotación desde la ficha. | 302; `retirada_por` es el administrador. | E3-B · permisos admin |
| docente/tests.py | `BloquesHorariosYModalTest.test_los_bloques_son_cinco_matutinos_y_cuatro_vespertinos` | Revisa la siembra de bloques horarios. | 5 matutinos (08–09 a 12–13) y 4 vespertinos (14–15 a 17–18), 9 etiquetas en orden. | Bloques · catálogo |
| docente/tests.py | `BloquesHorariosYModalTest.test_la_asignacion_por_hora_respeta_los_intervalos` | Resuelve el bloque para varias horas, incluidos los bordes. | 07:30→08–09; 09:30→09–10; 13:42→12–13 con aviso; 15:10→15–16; 18:30→17–18; la nota incluye la hora exacta. | Bloques · hora real y nota 13–14 |
| docente/tests.py | `BloquesHorariosYModalTest.test_el_modal_se_abre_con_los_bloques_agrupados` | Abre una sala con `modal=1`. | HTML con `id="modalSala"`, optgroups Matutino y Vespertino, botón "Guardar asistencia" y sin "Actualizar asistencia". | Mi sala · popup de sala |
| docente/tests.py | `BloquesHorariosYModalTest.test_el_boton_cambia_a_actualizar_solo_en_el_bloque_registrado` | Registra asistencia en un bloque y consulta dos bloques distintos. | "Actualizar asistencia" solo en el bloque con registro; "Guardar asistencia" en el otro. | Mi sala · botón dinámico |
| docente/tests.py | `BloquesHorariosYModalTest.test_cada_bloque_guarda_su_propia_asistencia` | Marca asistencia por la mañana y por la tarde en la misma fecha. | 4 registros (2 párvulos × 2 bloques); estados independientes; docente responsable asignado. | Bloques · unicidad por párvulo/fecha/bloque |
| docente/tests.py | `BloquesHorariosYModalTest.test_deshacer_solo_afecta_el_bloque_del_lote` | Marca dos bloques y deshace el segundo. | 302; el bloque matutino queda intacto; el vespertino se borra; estados recalculados; la URL conserva `bloque=`. | E3-A · deshacer por bloque |
| docente/tests.py | `BloquesHorariosYModalTest.test_un_bloque_futuro_se_corrige_al_ultimo_disponible` | Pide un bloque vespertino simulando que solo hay dos disponibles. | Aviso visible; se carga el último bloque permitido en vez del futuro. | Bloques · validación de bloque futuro |

---

## `notificaciones/tests.py` — 24 pruebas

| Testing | nombre | funcion | resultado esperado | area cubierta |
|---|---|---|---|---|
| notificaciones/tests.py | `ChatPrivadoViewTest.test_el_docente_ve_su_propia_conversacion_aislada` | Abre el chat con usuario docente. | HTTP 200; sala `privado_<id>`; sin input de archivo. | Chat aislado · vista docente |
| notificaciones/tests.py | `ChatPrivadoViewTest.test_el_docente_no_puede_abrir_la_conversacion_de_otro_por_get` | Envía `?con=` de otro usuario siendo docente. | HTTP 200; se muestra únicamente su propia sala. | Aislamiento · parámetro ignorado |
| notificaciones/tests.py | `ChatPrivadoViewTest.test_un_apoderado_no_puede_entrar_al_chat` | Un apoderado abre la URL del chat docente. | HTTP 403; ningún mensaje creado. | Permisos · roles |
| notificaciones/tests.py | `ChatPrivadoViewTest.test_el_inbox_del_admin_lista_solo_personal_operativo` | Abre el inbox del administrador. | HTTP 200; solo docentes y recepcionistas activos. | Inbox admin · listado |
| notificaciones/tests.py | `ChatPrivadoViewTest.test_el_admin_abre_una_conversacion_y_ve_solo_sus_mensajes` | Selecciona una conversación por `?con=`. | Contexto con el mensaje de esa sala y HTML con su contenido. | Inbox admin · historial |
| notificaciones/tests.py | `ChatPrivadoViewTest.test_el_estado_del_inbox_devuelve_json_para_polling` | Consulta el endpoint de estado. | JSON con último mensaje y hora de la conversación. | Inbox admin · polling |
| notificaciones/tests.py | `ChatPrivadoViewTest.test_un_docente_no_puede_consultar_el_estado_del_inbox` | Un docente consulta el endpoint del inbox. | HTTP 403. | Permisos · polling |
| notificaciones/tests.py | `AvisoGlobalViewTest.test_el_admin_publica_un_aviso_global_en_el_periodo_activo` | Publica un aviso como administrador. | 302; mensaje `GLOBAL`, sala `global`, sin destinatario, período activo. | Broadcast · alta |
| notificaciones/tests.py | `AvisoGlobalViewTest.test_un_aviso_vacio_no_se_guarda` | Envía un mensaje solo con espacios. | 302; ningún mensaje creado. | Validación · texto |
| notificaciones/tests.py | `AvisoGlobalViewTest.test_un_aviso_no_acepta_imagenes_ni_adjuntos` | Envía el aviso con una clave `imagen`. | 302; ningún mensaje creado. | Validación · sin adjuntos |
| notificaciones/tests.py | `AvisoGlobalViewTest.test_un_docente_no_puede_publicar_un_aviso_global` | Un docente hace POST al broadcast. | HTTP 403; ningún mensaje creado. | Permisos · broadcast |
| notificaciones/tests.py | `AvisoGlobalViewTest.test_un_get_no_publica_el_aviso` | Intenta publicar mediante GET. | HTTP 405; ningún mensaje creado. | Validación · método |
| notificaciones/tests.py | `LimpiezaDiariaTest.test_los_mensajes_de_otro_dia_se_borran_al_entrar_al_chat` | Crea mensajes de ayer y de hoy y abre el chat. | El viejo se elimina; el de hoy permanece. | Borrado diario · acceso |
| notificaciones/tests.py | `LimpiezaDiariaTest.test_el_comando_borra_solo_los_mensajes_anteriores` | Ejecuta `limpiar_chat_diario`. | Solo se borran los mensajes de jornadas anteriores. | Borrado diario · comando |
| notificaciones/tests.py | `MensajeriaPorPeriodoTest.test_el_historial_del_docente_es_siempre_del_periodo_activo` | Crea mensajes en dos períodos y abre el chat forzando el histórico. | El contexto contiene solo el mensaje del período activo. | Período · chat docente |
| notificaciones/tests.py | `MensajeriaPorPeriodoTest.test_el_aviso_nuevo_va_al_activo_aunque_se_consulte_otro_periodo` | Publica un aviso con `?periodo` histórico. | El mensaje queda en el período activo. | E1 · altas al activo |
| notificaciones/tests.py | `ChatPrivadoWebSocketTest.test_el_docente_recibe_historial_y_envia_texto_a_su_sala` | Conecta al socket privado, recibe historial y envía texto. | Historial marcado; eco propio; mensaje guardado en su sala y período activo. | WebSocket · chat privado |
| notificaciones/tests.py | `ChatPrivadoWebSocketTest.test_un_docente_no_puede_conectarse_a_otra_sala` | Un docente intenta abrir la sala de otro. | Conexión rechazada. | WebSocket · aislamiento |
| notificaciones/tests.py | `ChatPrivadoWebSocketTest.test_el_admin_puede_abrir_y_escribir_en_cualquier_conversacion` | El admin entra a la sala de un docente y escribe. | Recibe su propio mensaje; autor y destinatario correctos. | WebSocket · admin |
| notificaciones/tests.py | `ChatPrivadoWebSocketTest.test_las_imagenes_y_adjuntos_se_rechazan` | Envía `imagen`, `archivo` y `mensaje` con `adjunto`. | Sin mensajes en el socket ni en la BD. | WebSocket · sin imágenes |
| notificaciones/tests.py | `ChatPrivadoWebSocketTest.test_las_altas_van_al_activo_aunque_el_socket_consulte_otro_periodo` | Conecta con `?periodo` histórico y envía texto. | El mensaje se guarda en el período activo. | WebSocket · altas al activo |
| notificaciones/tests.py | `ChatGlobalWebSocketTest.test_el_aviso_llega_a_docente_y_recepcion` | Conectan admin, docente y recepción; el admin emite. | Los tres reciben el aviso `GLOBAL`; se guarda en sala `global`. | WebSocket · broadcast |
| notificaciones/tests.py | `ChatGlobalWebSocketTest.test_un_apoderado_no_puede_conectarse_al_canal_global` | Un apoderado intenta conectarse al canal global. | Conexión rechazada. | WebSocket · permisos |
| notificaciones/tests.py | `ChatGlobalWebSocketTest.test_un_docente_no_puede_enviar_un_aviso_global` | Un docente envía texto al canal global. | Sin mensaje en el socket ni en la BD. | WebSocket · permisos |

---

## `recepcion/tests.py` — 29 pruebas

| Testing | nombre | funcion | resultado esperado | area cubierta |
|---|---|---|---|---|
| recepcion/tests.py | `AsistenciaYRetiroTest.test_un_parvulo_egresado_no_genera_ingreso` | Marca un párvulo como egresado y envía su RUN. | 302; no se crea ninguna asistencia. | E4-A · egreso sin altas nuevas |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_marca_asistencia_y_no_duplica_el_mismo_dia` | Registra la entrada por RUN dos veces el mismo día. | 302; una sola asistencia PRESENTE con hora; párvulo en estado PRESENTE. | Asistencia en recepción |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_validar_qr_exige_rol_de_recepcion` | Un apoderado intenta validar un QR. | HTTP 403. | Permisos · validación QR |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_registra_retiro_con_hash_e_invalida_el_qr` | Confirma un retiro con firma canvas y reintenta con el mismo QR. | 200; retiro con SHA-256 correcto; estado RETIRADO; token nulo; segundo intento 410 y un solo retiro. | Retiro QR · un solo uso |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_exige_firma_para_confirmar` | Envía la confirmación sin firma. | HTTP 400; ningún retiro creado. | Validación de firma |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_dashboard_muestra_movimientos_del_dia` | Crea una entrada y una salida y abre el dashboard. | HTTP 200; movimientos del día incluyen ENTRADA y SALIDA. | Dashboard de recepción |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_el_historial_diario_muestra_quien_confirmo_la_asistencia` | Crea una asistencia confirmada por una docente y abre el historial diario. | HTTP 200; columna "Confirmada por" con el nombre completo de la docente. | Asistencia · firma del docente |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_retiro_de_autorizado_crea_aviso_sin_leer_para_el_titular` | Un autorizado retira al párvulo. | HTTP 200; `AvisoRetiro` para el titular y 2 notificaciones `RETIRO_REGISTRADO` sin leer: titular y autorizado. | Bandeja in-app · retiros |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_qr_vencido_no_valida_ni_confirma` | Vence el token y prueba validación y confirmación. | HTTP 410 en ambas; ningún retiro creado. | Vigencia del QR |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_formato_de_firma_no_permitido_se_rechaza` | Envía una firma con MIME `image/gif`. | HTTP 400 con mensaje "no permitido"; ningún retiro creado. | Validación de firma · MIME |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_firma_de_imagen_corrupta_se_rechaza` | Envía bytes que no forman una imagen. | HTTP 400 con mensaje "imagen válida"; ningún retiro creado. | Validación de firma · Pillow |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_firma_demasiado_grande_se_rechaza` | Fija `FIRMA_MAX_BYTES=10` y envía una firma válida. | HTTP 400 con mensaje "grande"; ningún retiro creado. | Límites de firma |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_verificar_integridad_firma_detecta_modificacion` | Verifica el hash de la firma original y luego altera el archivo. | `True` para la firma original; `False` al releer el archivo modificado. | Integridad SHA-256 |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_retiro_genera_evento_de_auditoria_y_periodo` | Confirma un retiro enviando `REMOTE_ADDR` y revisa auditoría y período. | Evento `RETIRAR_QR` con usuario, párvulo e IP; retiro y aviso con el período activo 2026-2. | Auditoría · multianualidad |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_rol_apoderado_no_puede_confirmar_retiro` | Un apoderado intenta confirmar un retiro. | HTTP 403; ningún retiro creado. | Permisos · confirmación de retiro |
| recepcion/tests.py | `PeriodosRecepcionTest.test_recepcion_no_ve_el_selector_de_periodos` | Abre el panel de recepción con usuario de ese rol. | HTTP 200; sin `periodoSelector` ni semestres pasados o futuros. | Períodos · acceso restringido |
| recepcion/tests.py | `PeriodosRecepcionTest.test_recepcion_ignora_el_periodo_del_get_y_sesion` | Crea un ingreso hoy en 2026-1 y fuerza ese período por GET y por sesión. | Movimiento y listado vacíos; la sesión queda limpia; el histórico no se filtra en recepción. | Períodos · GET y sesión ignorados |
| recepcion/tests.py | `PeriodosRecepcionTest.test_el_marcaje_nuevo_se_guarda_en_el_periodo_activo` | Marca ingreso por RUN revisando 2026-1. | Asistencia creada en 2026-2; redirección conserva 2026-2. | Períodos · altas al activo |
| recepcion/tests.py | `ChatDeRecepcionTest.test_el_dashboard_enlaza_el_chat_y_no_incrusta_el_canal_viejo` | Abre el panel de recepción. | HTTP 200; enlaza al chat y no aparece `id="chat-docente"`. | Mensajería · acceso recepción |
| recepcion/tests.py | `ChatDeRecepcionTest.test_la_recepcion_ve_su_conversacion_aislada` | Abre el chat con usuario de recepción. | HTTP 200; sala `privado_<id>`; sin input de archivo. | Chat aislado · vista recepción |
| recepcion/tests.py | `ListaYComprobanteDeRetirosTest.test_la_lista_separa_los_retiros_de_hoy_por_periodo` | Con administración, crea retiros hoy en dos períodos y uno de ayer; consulta cada período. | Cada consulta muestra solo los retiros de hoy de su período; total, titulares y firma verificada correctos. | E3-C · lista de retiros por período |
| recepcion/tests.py | `ListaYComprobanteDeRetirosTest.test_la_lista_filtra_por_sala_y_cuenta_autorizados` | Crea retiros en las salas 3 y 7, uno por autorizado. | El filtro por sala devuelve solo el retiro de esa sala; el total separa 1 titular y 1 autorizado; enlaza al comprobante. | E3-C · filtro por sala y tipos |
| recepcion/tests.py | `ListaYComprobanteDeRetirosTest.test_el_comprobante_es_imprimible_y_muestra_la_firma_verificada` | Abre el comprobante de un retiro con firma válida. | HTTP 200; datos del párvulo y apoderado; "Firma verificada"; `@media print` y `window.print()`. | E3-C · comprobante web |
| recepcion/tests.py | `ListaYComprobanteDeRetirosTest.test_roles_no_autorizados_no_ven_la_lista_ni_el_comprobante` | Docente y apoderado intentan abrir lista y comprobante; luego entra el admin. | HTTP 403 para ambos roles no autorizados; HTTP 200 para administración. | E3-C · permisos |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_el_ingreso_entre_13_y_14_se_asigna_al_ultimo_matutino` | Registra un ingreso por QR/RUT a las 13:42. | 302; bloque 12:00–13:00; `hora_ingreso` real 13:42; nota automática con la hora exacta en `justificacion`. | QR · bloque y nota fuera de horario |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_el_dashboard_no_duplica_al_mismo_parvulo_por_bloque` | Crea dos bloques del mismo párvulo en el día y abre el dashboard. | Una sola ENTRADA en los últimos movimientos, con la hora más reciente (15:20). | Recepción · movimientos sin duplicados |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_autorizacion_vencida_bloquea_el_retiro_con_qr` | Tercero con autorización vencida intenta retirar. | 403 con “vencida”; sin retiro; QR no consumido; evento `QR_RECHAZADO`. | Autorizados · vencimiento en retiro |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_autorizacion_revocada_no_aparece_en_la_validacion_del_qr` | Tercero revocado escanea su QR y confirma retiro. | Validación sin párvulos; confirmación 403 con “revocada”. | Autorizados · revocación en retiro |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_dashboard_incluye_toast_al_confirmar_retiro` | Abre el dashboard de recepción con ese rol. | HTTP 200; el JavaScript llama a `mostrarToast` con "Retiro confirmado". | Toasts in-app · confirmación local |

---

## `reportes/tests.py` — 14 pruebas

| Testing | nombre | funcion | resultado esperado | area cubierta |
|---|---|---|---|---|
| reportes/tests.py | `ReportesYExportacionTest.test_el_admin_ve_el_modulo_y_el_acceso_en_el_menu` | Abre el módulo con usuario administrador. | HTTP 200; cabecera ejecutiva, enlace de exportación y entrada en el menú. | E2-B · acceso admin |
| reportes/tests.py | `ReportesYExportacionTest.test_un_docente_no_puede_abrir_reportes` | Un docente abre el módulo. | HTTP 403. | E2-B · permisos |
| reportes/tests.py | `ReportesYExportacionTest.test_un_apoderado_no_puede_descargar_el_excel` | Un apoderado intenta descargar el Excel. | HTTP 403. | E2-B · permisos de exportación |
| reportes/tests.py | `ReportesYExportacionTest.test_los_filtros_reducen_la_vista_previa` | Filtra por período/sala y luego por rango de fechas. | Histórico sala 3: 1 asistencia, 1 retiro, 1 observación; sala 7 vacía; rango de hoy coherente. | E2-B · filtros |
| reportes/tests.py | `ReportesYExportacionTest.test_una_fecha_invalida_se_ignora` | Envía `desde=no-es-una-fecha`. | La fecha se ignora y se cuentan las 2 asistencias del activo. | E2-B · validación de fechas |
| reportes/tests.py | `ReportesYExportacionTest.test_la_descarga_es_un_xlsx_con_tres_hojas` | Descarga el reporte y abre el libro con openpyxl. | MIME `.xlsx`, `Content-Disposition` con `gesparvu_reporte_2026_s2.xlsx` y hojas Asistencia/Retiros/Observaciones. | E2-B · exportación |
| reportes/tests.py | `ReportesYExportacionTest.test_el_excel_solo_incluye_el_periodo_elegido` | Compara los libros del activo y del histórico. | Filas y etiquetas de período correctas en cada hoja. | E2-B · multianualidad del Excel |
| reportes/tests.py | `ReportesYExportacionTest.test_el_excel_respeta_la_sala_y_el_rango_de_fechas` | Exporta activo, sala 3 y rango de hoy. | Una fila por hoja; tipo "Titular" y gravedad "Alta" correctas. | E2-B · Excel filtrado |
| reportes/tests.py | `ReportesYExportacionTest.test_la_ficha_imprimible_muestra_los_datos_y_el_periodo` | Abre la ficha imprimible del párvulo en el activo. | HTTP 200; datos, novedades, observaciones e información del período; `@media print` y `window.print()`; sin datos del histórico. | E2-C · impresión |
| reportes/tests.py | `ReportesYExportacionTest.test_un_docente_no_puede_imprimir_la_ficha` | Un docente abre la ficha imprimible. | HTTP 403. | E2-C · permisos |
| reportes/tests.py | `ReportesYExportacionTest.test_una_ficha_inexistente_devuelve_404` | Pide una ficha con ID inexistente. | HTTP 404. | E2-C · manejo de errores |
| reportes/tests.py | `ReportesYExportacionTest.test_el_listado_de_parvulos_ofrece_la_ficha_imprimible` | Abre el listado administrativo de párvulos. | Enlaza a la ficha imprimible conservando `?periodo=`. | E2-C · navegación |
| reportes/tests.py | `ReportesYExportacionTest.test_el_excel_y_la_ficha_excluyen_anotaciones_retiradas` | Retira una anotación, acusa otra y exporta el Excel y la ficha imprimible. | El Excel y la ficha omiten la anotación retirada; muestran estado "Acusada por el titular", quién y cuándo; el resumen cuenta solo 1 observación. | E3-B · reportes con baja lógica y acuse |
| reportes/tests.py | `ReportesYExportacionTest.test_el_excel_detalla_el_bloque_y_el_tipo_de_horario` | Descarga el Excel y revisa las columnas nuevas de asistencia. | Columnas "Bloque" y "Tipo de horario"; la fila del párvulo muestra 08:00 - 09:00 y "Matutino". | E2-B · Excel por bloque horario |

---

## Resumen y cómo ejecutar

| Módulo | Pruebas |
|---|---:|
| administrador/tests.py | 100 |
| apoderado/tests.py | 34 |
| docente/tests.py | 42 |
| notificaciones/tests.py | 24 |
| recepcion/tests.py | 29 |
| reportes/tests.py | 14 |
| **Total** | **243** |

```powershell
# Los cuatro pasos de rigor en una sola ejecución
.\scripts\verificar.ps1

# Suite completa solamente
.venv\Scripts\python.exe manage.py test

# Un módulo en particular
.venv\Scripts\python.exe manage.py test recepcion
```

Última ejecución (04/12/2026): `Ran 243 tests ... OK`; `System check identified no issues (0 silenced)`; `No changes detected`; `Templates OK (55 compilados)`. Gate `scripts/verificar.ps1` completo.
