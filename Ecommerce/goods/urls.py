from django.urls import path
from . import views as goods_view
from .spec_views import SpecManageView, GoodsSpecOptionManageView,GoodsSpecPreviewView

urlpatterns = [
    path('', goods_view.index, name='index'),
    path('goods/toggle/<int:goods_id>', goods_view.goods_toggle_online),
    path('goods/add', goods_view.GoodsAddView.as_view(), name='goods_add'),
    path('goods/add_sku/<int:goods_id>', goods_view.AddSkuView.as_view(), name='add_sku'),
    path('goods/sku_update/<int:sku_id>', goods_view.SkuUpdateView.as_view()),
    path('goods/sku_toggle/<int:sku_id>', goods_view.SkuToggle.as_view()),
    path('goods/detail/<int:goods_id>', goods_view.goods_detail),
    path('goods/collect', goods_view.GoodsCollectView.as_view()),
    path('goods/edit/<int:goods_id>/', goods_view.GoodsEditView.as_view()),
    path('goods/category-specs/<int:category_id>/', goods_view.category_specs, name='category_specs'),
    path('goods/spec/preview/', GoodsSpecPreviewView.as_view(), name='goods_spec_preview'),
    path('goods/get_sku_price/', goods_view.GetSkuPriceView.as_view(), name='get_sku_price'),
    # 卖家规格管理
    path('specs/', SpecManageView.as_view(), name='spec_manage'),
    path('specs/options/', GoodsSpecOptionManageView.as_view(), name='spec_option_manage'),
]
