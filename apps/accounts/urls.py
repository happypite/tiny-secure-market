from django.urls import path

from . import views


urlpatterns = [
    path("signup/", views.signup, name="signup"),
    path("me/", views.profile, name="profile"),
    path("users/<uuid:public_id>/", views.public_profile, name="public_profile"),
]
