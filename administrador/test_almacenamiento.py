"""Pruebas de la configuración de archivos multimedia en Supabase S3.

Supabase Storage solo acepta URLs prefirmadas con AWS Signature Version 4.
Con la configuración por defecto de boto3 se generaban URLs SigV2: la subida
funcionaba, pero el navegador recibía 403 al pedir la foto.
"""
from django.conf import settings
from django.core.files.storage import default_storage
from django.test import SimpleTestCase, override_settings


class AlmacenamientoSupabaseTests(SimpleTestCase):
    def test_opciones_exigen_firma_v4(self):
        opciones = settings.SUPABASE_S3_OPTIONS

        self.assertEqual(opciones['signature_version'], 's3v4')
        self.assertEqual(opciones['addressing_style'], 'path')

    def test_url_prefirmada_usa_firma_v4(self):
        opciones = dict(settings.SUPABASE_S3_OPTIONS)
        opciones.update(
            access_key='clave-de-prueba',
            secret_key='secreto-de-prueba',
            endpoint_url='https://ejemplo.supabase.co/storage/v1/s3',
        )

        with override_settings(
            STORAGES={
                'default': {
                    'BACKEND': 'storages.backends.s3.S3Storage',
                    'OPTIONS': opciones,
                },
                'staticfiles': {
                    'BACKEND': (
                        'django.contrib.staticfiles.storage.StaticFilesStorage'
                    ),
                },
            },
            MEDIA_URL=(
                'https://ejemplo.supabase.co/storage/v1/s3/media/'
            ),
        ):
            url = default_storage.url('parvulos/foto de prueba.jpg')

        self.assertIn('X-Amz-Algorithm=AWS4-HMAC-SHA256', url)
        self.assertIn('X-Amz-Signature=', url)
        self.assertNotIn('AWSAccessKeyId', url)
