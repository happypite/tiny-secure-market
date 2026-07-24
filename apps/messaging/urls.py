from django.urls import path

from . import views


urlpatterns = [
    path("", views.conversation_list, name="conversation_list"),
    path("start/<uuid:product_public_id>/", views.start_conversation, name="start_conversation"),
    path("<uuid:public_id>/", views.conversation_detail, name="conversation_detail"),
]
