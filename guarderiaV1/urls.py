"""
URL configuration for guaderiaV1 project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.views.static import serve

urlpatterns = [
    path('admin/', admin.site.urls), # El admin nativo de Django
    
    # Incluimos administrador en la raíz para que '' cargue el login() y 'dashboard/' el panel
    path('', include('administrador.urls')), 
    
    path('apoderado/', include('apoderado.urls')),
    path('docente/', include('docente.urls')),
    path('recepcion/', include('recepcion.urls')),
    path('reportes/', include('reportes.urls')),
]

# Archivos subidos (fotos/firmas). En desarrollo los sirve Django; en producción
# solo si se usa almacenamiento local (MEDIA_ROOT). Con Supabase Storage (S3)
# MEDIA_URL apunta al bucket y este bloque no aplica.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif getattr(settings, 'MEDIA_ROOT', None):
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]
