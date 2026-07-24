from django.urls import path

from . import views


urlpatterns = [
    path("", views.wallet_dashboard, name="wallet_dashboard"),
    path("transfer/", views.transfer_create, name="transfer_create"),
]
