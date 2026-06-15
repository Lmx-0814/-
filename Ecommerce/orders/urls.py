from django.urls import path
from orders import views as orders_views

urlpatterns = [
    # 订单确认页（立即购买/结算共用）
    path('confirm', orders_views.OrderConfirmView.as_view(), name="order_confirm"),
    path("pay/<int:order_id>/", orders_views.order_pay,),
    path("success", orders_views.orders_success_view),
    # 买家订单管理
    path('list', orders_views.order_list_view, name="order_list"),
    path('detail/<int:order_id>/', orders_views.order_detail_view, name="order_detail"),
    path('cancel', orders_views.order_cancel_view, name="order_cancel"),
    path('receive', orders_views.OrderReceiveView.as_view(), name="order_receive"),
    path('delete', orders_views.OrderDeleteView.as_view(), name="order_delete"),
    # 超时订单处理
    path('comment/item/<int:item_id>/', orders_views.OrderCommentView.as_view()),
    path('append/comment/<int:item_id>/', orders_views.AppendCommentView.as_view(), name='append_comment'),
    path('cancel-expired', orders_views.cancel_expired_orders_view, name="cancel_expired_orders"),
    path('check-timeout', orders_views.check_order_timeout_view, name="check_order_timeout"),
]