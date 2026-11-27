from django.urls import path

from .consumers import ChatGlobalConsumer, ChatPrivadoConsumer

websocket_urlpatterns = [
    path('ws/chat/privado/<int:usuario_id>/', ChatPrivadoConsumer.as_asgi()),
    path('ws/chat/global/', ChatGlobalConsumer.as_asgi()),
]
