from django.urls import path

from . import views


urlpatterns = [
    path("", views.product_list, name="product_list"),
    path("products/mine/", views.my_products, name="product_my_list"),
    path("products/new/", views.product_create, name="product_create"),
    path("products/images/<uuid:public_id>/", views.product_image, name="product_image"),
    path("products/<uuid:public_id>/", views.product_detail, name="product_detail"),
    path("products/<uuid:public_id>/edit/", views.product_update, name="product_update"),
    path("products/<uuid:public_id>/sold/", views.product_sold_confirm, name="product_sold_confirm"),
    path("products/<uuid:public_id>/sold/confirm/", views.product_mark_sold, name="product_mark_sold"),
    path("products/<uuid:public_id>/delete/", views.product_delete_confirm, name="product_delete_confirm"),
    path("products/<uuid:public_id>/delete/confirm/", views.product_delete, name="product_delete"),
]
