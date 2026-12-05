# Nuevas acciones de auditoría para los cambios de estado de cuenta.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('administrador', '0015_estados_de_cuenta'),
    ]

    operations = [
        migrations.AlterField(
            model_name='eventoauditoria',
            name='accion',
            field=models.CharField(
                choices=[
                    ('LOGIN', 'Inicio de sesión'),
                    ('RETIRAR_QR', 'Retiro con QR'),
                    ('RETIRAR_MANUAL', 'Retiro manual'),
                    ('EDITAR_FICHA', 'Edición de ficha'),
                    ('ALTA_AUTORIZADO', 'Alta de autorizado'),
                    ('BAJA_AUTORIZADO', 'Baja de autorizado'),
                    ('QR_RECHAZADO', 'QR rechazado'),
                    ('ASISTENCIA_MASIVA', 'Asistencia masiva'),
                    ('DESHACER_ASISTENCIA', 'Deshacer asistencia masiva'),
                    ('RETIRAR_ANOTACION', 'Retirar anotación de la ficha'),
                    ('RESTAURAR_ANOTACION', 'Restaurar anotación en la ficha'),
                    ('ACUSAR_ANOTACION', 'Acuse de anotación por el titular'),
                    ('PROMOCION_PARVULOS', 'Promoción de párvulos entre salas'),
                    ('PASSWORD_RESET', 'Recuperación de contraseña completada'),
                    ('2FA_ACTIVAR', 'Activación de segundo factor'),
                    ('2FA_DESACTIVAR', 'Desactivación de segundo factor'),
                    ('2FA_FALLIDO', 'Verificación de segundo factor fallida'),
                    ('CUENTA_CONFIRMADA', 'Cuenta confirmada'),
                    ('SUSPENSION_CUENTA', 'Suspensión de cuenta'),
                    ('DESACTIVACION_CUENTA', 'Desactivación de cuenta'),
                    ('REACTIVACION_CUENTA', 'Reactivación de cuenta'),
                ],
                max_length=20,
            ),
        ),
    ]
