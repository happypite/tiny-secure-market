from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from apps.accounts.views import LimitedLoginView, admin_login


urlpatterns = [
    path("admin/login/", admin_login, name="admin_login"),
    path("admin/", admin.site.urls),
    path("accounts/login/", LimitedLoginView.as_view(), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/", include("apps.accounts.urls")),
    path("messages/", include("apps.messaging.urls")),
    path("moderation/", include("apps.moderation.urls")),
    path("wallet/", include("apps.wallets.urls")),
    path("", include("apps.products.urls")),
]
