from django.urls import path
from . import views as carts_view

urlpatterns = [
    path('', carts_view.CartListView.as_view(), name='cart'),
    path('add', carts_view.CartAddView.as_view(), name='cart_add'),
    path('update', carts_view.CartUpdateView.as_view(), name='cart_update'),
    path('delete-batch', carts_view.CartDeleteBatchView.as_view(), name='cart_delete_batch'),
    path('delete', carts_view.CartDeleteView.as_view(), name='cart_delete'),
    path("confirm", carts_view.cart_confirm_view, name="cart_confirm"),
    path('select-all', carts_view.CartSelectAllView.as_view(), name='cart_select_all'),
    path('update-selected',carts_view.cart_update_selected),
    path('select-batch', carts_view.CartSelectBatch.as_view(), name='cart_select_batch'),
    path("select", carts_view.CartSelectView.as_view(), name="cart_select_batch"),
    ]