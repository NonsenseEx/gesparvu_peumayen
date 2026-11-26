# Inventario de pruebas — GESPARVU Peumayén

Fecha: 26/11/2026 · Estado: **48 tests, todos OK** · Verificación: `.\scripts\verificar.ps1`

Formato solicitado: **Testing | nombre | funcion | resultado esperado | area cubierta**.
`Testing` es el módulo (archivo `tests.py`); `nombre` es el método de prueba.

---

## `administrador/tests.py` — 10 pruebas

| Testing | nombre | funcion | resultado esperado | area cubierta |
|---|---|---|---|---|
| administrador/tests.py | `DashboardAdministradorTest.test_el_resumen_de_salas_incluye_matricula_y_presentes` | Consulta el dashboard y revisa el resumen de las 10 salas del contexto. | HTTP 200; 10 salas; la sala 3 (Nivel Medio) con 1 matriculado y 1 presente. | Dashboard administrador · matrícula y asistencia |
| administrador/tests.py | `DashboardAdministradorTest.test_listado_de_parvulos_filtra_por_nivel_y_sala` | Filtra el listado de párvulos por nivel y número de sala. | HTTP 200; solo el párvulo de la sala 3; la sala 4 devuelve lista vacía. | Panel Párvulos · filtros |
| administrador/tests.py | `MenuAdministradorTest.test_las_vistas_del_menu_responden` | Recorre las vistas del menú: chat, docentes, apoderados y párvulos. | Las cuatro vistas responden HTTP 200. | Navegación del administrador |
| administrador/tests.py | `MenuAdministradorTest.test_el_chat_no_aparece_debajo_del_dashboard` | Verifica que el chat tenga vista propia y no esté incrustado en el dashboard. | HTTP 200; el HTML enlaza al chat y no contiene `id="chat-docente"`. | Navegación · chat propio |
| administrador/tests.py | `ApoderadosAdministradorTest.test_titulares_y_autorizados_aparecen_en_bloques_distintos` | Comprueba la separación de titulares y autorizados en el listado. | Contexto con un titular y un autorizado; el HTML muestra "Puede retirar" y "Autorizado por". | Panel Apoderados · relaciones |
| administrador/tests.py | `ApoderadosAdministradorTest.test_filtro_por_tipo_separa_los_bloques` | Aplica el filtro `tipo=autorizado` al listado de apoderados. | Titulares vacíos; solo el autorizado en el bloque de autorizados. | Panel Apoderados · filtro |
| administrador/tests.py | `CrearAutorizadoAdminTest.test_crea_un_apoderado_no_titular` | Envía el formulario de creación de usuario con rol apoderado y foto. | Redirección 302 a apoderados; perfil creado con `es_titular=False`. | Gestión de usuarios · alta de autorizados |
| administrador/tests.py | `PeriodoEscolarTest.test_existen_cuatro_periodos_y_2026_2_esta_activo` | Valida la siembra de períodos 2026/2027 con dos semestres cada uno. | 4 períodos; solo 2026-2 activo; etiqueta `2026 · 2° semestre`. | Multianualidad · siembra |
| administrador/tests.py | `PeriodoEscolarTest.test_no_se_puede_repetir_anio_y_semestre` | Intenta crear un período duplicado (2026, semestre 2). | Se produce `IntegrityError` por la restricción de unicidad. | Multianualidad · integridad |
| administrador/tests.py | `PeriodoEscolarTest.test_nuevos_registros_heredan_el_periodo_activo` | Crea una asistencia sin indicar período explícito. | `periodo` no nulo, activo, año 2026 y semestre 2. | Multianualidad · valor por defecto |

---

## `apoderado/tests.py` — 11 pruebas

| Testing | nombre | funcion | resultado esperado | area cubierta |
|---|---|---|---|---|
| apoderado/tests.py | `FichaDelApoderadoTest.test_titular_ve_los_datos_reales_del_parvulo` | El titular consulta la ficha de su párvulo. | HTTP 200; contexto con el párvulo; HTML contiene nombre y RUN reales. | Portal apoderado · ficha |
| apoderado/tests.py | `FichaDelApoderadoTest.test_apoderado_no_relacionado_recibe_404` | Un apoderado sin relación intenta ver la ficha. | HTTP 404, sin exponer los datos. | Seguridad · acceso a ficha |
| apoderado/tests.py | `FichaDelApoderadoTest.test_tercero_autorizado_tambien_puede_ver_la_ficha` | Se asigna un tercero autorizado y este consulta la ficha. | HTTP 200 para el autorizado. | Portal apoderado · autorizado |
| apoderado/tests.py | `FichaDelApoderadoTest.test_el_titular_actualiza_la_ficha_pero_no_la_identidad` | El titular edita salud y contacto de emergencia. | Redirección 302; cambios persistidos; nombre del párvulo intacto. | Edición de ficha · límites de edición |
| apoderado/tests.py | `FichaDelApoderadoTest.test_un_apoderado_no_relacionado_no_puede_editar` | Un apoderado ajeno envía un POST malicioso de edición. | HTTP 404; el dato malicioso no se guarda. | Seguridad · edición |
| apoderado/tests.py | `GestionesDelTitularTest.test_el_titular_registra_informacion_y_el_autorizado_no_puede` | El titular registra información importante y luego prueba el acceso del autorizado. | 302 y registro con `registrado_por=titular`; autorizado recibe 403 en GET y POST; total sigue en 1. | Información importante · permisos |
| apoderado/tests.py | `GestionesDelTitularTest.test_el_titular_asigna_y_quita_un_autorizado_registrado` | El titular asigna y después retira a un autorizado registrado. | 302 en ambas acciones; el autorizado entra y sale de `terceros_autorizados`. | Autorizados para retiro |
| apoderado/tests.py | `GestionesDelTitularTest.test_el_menu_muestra_las_gestiones_solo_al_titular` | Compara el portal del titular y del autorizado. | Titular ve información importante, autorizados e historial; autorizado no ve las dos primeras. | Portal apoderado · menú por rol |
| apoderado/tests.py | `GestionesDelTitularTest.test_el_historial_separa_retiros_del_titular_y_del_autorizado` | Crea un retiro del titular y otro del autorizado y aplica los filtros. | 2 retiros en "Todos", 1 en "Titular" y 1 en "Autorizado" con el flag correcto. | Historial de retiros · filtro |
| apoderado/tests.py | `AvisoDeRetiroTest.test_marcar_todos_como_leidos` | Envía el POST `marcar_leidos` en el historial. | Redirección 302; el aviso queda con `leido=True`. | Notificaciones in-app |
| apoderado/tests.py | `AvisoDeRetiroTest.test_un_autorizado_solo_ve_sus_propios_retiros` | Un autorizado consulta el historial tras un retiro propio. | 1 solo retiro en el contexto, realizado por ese autorizado. | Historial · ámbito del autorizado |

---

## `docente/tests.py` — 14 pruebas

| Testing | nombre | funcion | resultado esperado | area cubierta |
|---|---|---|---|---|
| docente/tests.py | `RegistroDeNovedadesTest.test_guarda_la_novedad_con_categoria_otro` | Registra una novedad con categoría "otro". | Redirección 302; novedad persistida con párvulo, docente, categoría y observaciones correctas. | Novedades pedagógicas |
| docente/tests.py | `RegistroDeNovedadesTest.test_el_docente_puede_registrar_en_cualquiera_de_las_10_salas` | Registra una novedad para un párvulo de la sala 7. | Redirección 302; la novedad queda asociada a ese párvulo. | Novedades · salas 1-10 |
| docente/tests.py | `RegistroDeNovedadesTest.test_rechaza_una_categoria_inexistente` | Envía una categoría fuera de las opciones válidas. | Redirección 302 y ninguna novedad creada. | Validación de novedades |
| docente/tests.py | `AsistenciaPorSalaTest.test_el_docente_puede_elegir_la_sala_y_marcar_asistencia` | Marca presentes enviando párvulos de dos salas distintas. | 302; solo se crea la asistencia del párvulo de la sala elegida y su estado pasa a PRESENTE. | Asistencia por sala |
| docente/tests.py | `AsistenciaPorSalaTest.test_la_sala_no_seleccionada_no_se_ve_afectada` | Consulta el marcaje de la sala 2. | HTTP 200; las filas contienen únicamente al párvulo de la sala 2. | Asistencia · aislamiento por sala |
| docente/tests.py | `EstructuraDelMenuDocenteTest.test_las_10_salas_estan_ordenadas_por_nivel` | Revisa el listado de salas de "Mi sala de clases". | Salas 1 a 10 en orden; 2 Sala Cuna, 4 Nivel Medio y 4 Transición. | Menú docente · 10 salas |
| docente/tests.py | `EstructuraDelMenuDocenteTest.test_el_nivel_se_deriva_de_la_sala_elegida` | Selecciona la sala 5 y comprueba el nivel calculado. | Nivel Medio y sala 5 en el contexto. | Nivel derivado · `Usuario.Salas.nivel_de` |
| docente/tests.py | `EstructuraDelMenuDocenteTest.test_las_vistas_del_nuevo_menu_responden` | Recorre chat, mi sala y perfil. | Las tres vistas responden HTTP 200. | Navegación docente |
| docente/tests.py | `ObservacionPersonalTest.test_registra_y_muestra_la_observacion_en_la_ficha` | Guarda una observación con gravedad, hora y sugerencia y abre la ficha. | 302; objeto persistido; la ficha muestra el historial, la descripción y la sugerencia. | Observaciones personales |
| docente/tests.py | `ObservacionPersonalTest.test_la_ficha_del_docente_ofrece_el_boton_de_observacion` | Busca el enlace de registro de observación en la ficha. | El HTML contiene la URL `registrar_observacion`. | Ficha compartida · UI |
| docente/tests.py | `ObservacionPersonalTest.test_el_formulario_exige_descripcion_y_gravedad` | Valida el formulario con descripción y gravedad vacías. | Formulario inválido con errores en `gravedad` y `descripcion`. | Validación de observaciones |
| docente/tests.py | `ObservacionPersonalTest.test_la_ficha_muestra_la_informacion_del_apoderado` | Crea información importante y abre la ficha docente. | HTTP 200; se muestran el asunto y la descripción enviados por el titular. | Información importante en ficha |
| docente/tests.py | `PerfilDocenteTest.test_actualiza_nombres_y_contacto` | Actualiza nombres, correo y teléfono sin cambiar credenciales. | 302; datos actualizados; RUN y rol intactos; contraseña original vigente. | Perfil docente |
| docente/tests.py | `PerfilDocenteTest.test_rechaza_contrasenas_que_no_coinciden` | Valida un formulario con contraseñas distintas. | Formulario inválido con error en `password2`. | Validación de perfil |

---

## `notificaciones/tests.py` — 0 pruebas

| Testing | nombre | funcion | resultado esperado | area cubierta |
|---|---|---|---|---|
| notificaciones/tests.py | — | Archivo sin casos de prueba; el chat se cubre indirectamente en `administrador/tests.py` y `docente/tests.py`. | N/A (sin ejecución). | Chat / WebSocket · pendiente de cobertura directa |

---

## `recepcion/tests.py` — 13 pruebas

| Testing | nombre | funcion | resultado esperado | area cubierta |
|---|---|---|---|---|
| recepcion/tests.py | `AsistenciaYRetiroTest.test_marca_asistencia_y_no_duplica_el_mismo_dia` | Registra la entrada por RUN dos veces el mismo día. | 302; una sola asistencia PRESENTE con hora; párvulo en estado PRESENTE. | Asistencia en recepción |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_validar_qr_exige_rol_de_recepcion` | Un apoderado intenta validar un QR. | HTTP 403. | Permisos · validación QR |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_registra_retiro_con_hash_e_invalida_el_qr` | Confirma un retiro con firma canvas y reintenta con el mismo QR. | 200; retiro con SHA-256 correcto; estado RETIRADO; token nulo; segundo intento 410 y un solo retiro. | Retiro QR · un solo uso |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_exige_firma_para_confirmar` | Envía la confirmación sin firma. | HTTP 400; ningún retiro creado. | Validación de firma |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_dashboard_muestra_movimientos_del_dia` | Crea una entrada y una salida y abre el dashboard. | HTTP 200; movimientos del día incluyen ENTRADA y SALIDA. | Dashboard de recepción |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_retiro_de_autorizado_crea_aviso_sin_leer_para_el_titular` | Un autorizado retira al párvulo. | HTTP 200; `AvisoRetiro` para el titular con `leido=False`. | Avisos in-app |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_qr_vencido_no_valida_ni_confirma` | Vence el token y prueba validación y confirmación. | HTTP 410 en ambas; ningún retiro creado. | Vigencia del QR |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_formato_de_firma_no_permitido_se_rechaza` | Envía una firma con MIME `image/gif`. | HTTP 400 con mensaje "no permitido"; ningún retiro creado. | Validación de firma · MIME |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_firma_de_imagen_corrupta_se_rechaza` | Envía bytes que no forman una imagen. | HTTP 400 con mensaje "imagen válida"; ningún retiro creado. | Validación de firma · Pillow |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_firma_demasiado_grande_se_rechaza` | Fija `FIRMA_MAX_BYTES=10` y envía una firma válida. | HTTP 400 con mensaje "grande"; ningún retiro creado. | Límites de firma |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_verificar_integridad_firma_detecta_modificacion` | Verifica el hash de la firma original y luego altera el archivo. | `True` para la firma original; `False` al releer el archivo modificado. | Integridad SHA-256 |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_retiro_genera_evento_de_auditoria_y_periodo` | Confirma un retiro enviando `REMOTE_ADDR` y revisa auditoría y período. | Evento `RETIRAR_QR` con usuario, párvulo e IP; retiro y aviso con el período activo 2026-2. | Auditoría · multianualidad |
| recepcion/tests.py | `AsistenciaYRetiroTest.test_rol_apoderado_no_puede_confirmar_retiro` | Un apoderado intenta confirmar un retiro. | HTTP 403; ningún retiro creado. | Permisos · confirmación de retiro |

---

## `reportes/tests.py` — 0 pruebas

| Testing | nombre | funcion | resultado esperado | area cubierta |
|---|---|---|---|---|
| reportes/tests.py | — | Archivo sin casos de prueba; la app `reportes` está reservada para KPIs y exportación (E2). | N/A (sin ejecución). | Reportes · pendiente de implementación |

---

## Resumen y cómo ejecutar

| Módulo | Pruebas |
|---|---:|
| administrador/tests.py | 10 |
| apoderado/tests.py | 11 |
| docente/tests.py | 14 |
| notificaciones/tests.py | 0 |
| recepcion/tests.py | 13 |
| reportes/tests.py | 0 |
| **Total** | **48** |

```powershell
# Los cuatro pasos de rigor en una sola ejecución
.\scripts\verificar.ps1

# Suite completa solamente
.venv\Scripts\python.exe manage.py test

# Un módulo en particular
.venv\Scripts\python.exe manage.py test recepcion
```

Última ejecución: `Ran 48 tests ... OK`; `System check identified no issues`; `No changes detected`; `Templates OK (37 compilados)`.
