from django.urls import path

from . import views


urlpatterns = [
    path("blocks/", views.block_list, name="block_list"),
    path("reports/", views.report_list, name="report_list"),
    path("block/<uuid:public_id>/", views.block_user, name="block_user"),
    path("unblock/<uuid:public_id>/", views.unblock_user, name="unblock_user"),
    path("moderator/users/<uuid:public_id>/block/", views.moderator_block_user, name="moderator_block_user"),
    path("moderator/users/<uuid:public_id>/activate/", views.moderator_activate_user, name="moderator_activate_user"),
    path("report/user/<uuid:public_id>/", views.report_user, name="report_user"),
    path("report/product/<uuid:public_id>/", views.report_product, name="report_product"),
    path("report/message/<uuid:public_id>/", views.report_message, name="report_message"),
]
