from django.urls import path
from . import views as users_view

urlpatterns = [
    path('register', users_view.RegisterPageView.as_view(),),
    path('api/register', users_view.RegisterView.as_view(),),
    path('login', users_view.login_view.as_view()),
    path('logout', users_view.logout_view),
    path('seller', users_view.seller_view),
    path('check_phone/', users_view.check_phone),
    path('buyer', users_view.buyer_view),
    path('change_password', users_view.ChangePasswordView.as_view()),
    path('send_change_pwd_code', users_view.SendChangePwdCodeView.as_view()),
    path('send_reset_pwd_code', users_view.SendResetPwdCodeView.as_view()),
    path('reset_password', users_view.ResetPasswordView.as_view()),
    path('address', users_view.UserAddressView.as_view()),
    path('address/add', users_view.UserAddressAddView.as_view()),
    path('address/edit', users_view.UserAddressEditView.as_view()),
    path('address/default', users_view.UserAddressDefaultView.as_view()),
    path('address/delete', users_view.UserAddressDeleteView.as_view()),
    path('mycollect/', users_view.CollectListView.as_view(), name='mycollect'),
    path('collect', users_view.GoodsCollectView.as_view(), name='collect'),
    path('collect/remove', users_view.CollectRemoveView.as_view(), name='collect_remove'),
]