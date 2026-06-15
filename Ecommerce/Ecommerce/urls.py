from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from users import views as user_views
urlpatterns = [
    path('admin/', admin.site.urls),
    path('admin-entry/', user_views.admin_entry_view, name='admin_entry'),
    path('', include('goods.urls')),
    path('user/', include('users.urls')),
    path('cart/', include('cart.urls')),
    path('orders/', include('orders.urls')),
    path('send/sms/', user_views.send_sms, name='send_sms'),
    path('yzm_img/',user_views.yzm_img)
]

# 开发环境 media 访问
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)