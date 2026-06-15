from django.contrib import admin
from .models import *

# 你原来的内联
class GoodsSpecOptionInline(admin.TabularInline):
    model = GoodsSpecOption
    extra = 1

class GoodsSpecInline(admin.TabularInline):
    model = GoodsSpec
    extra = 1
    show_change_link = True

class ChildGoodsInline(admin.TabularInline):
    model = Goods
    fk_name = 'parent'
    extra = 0
    verbose_name = "系列品"
    verbose_name_plural = "系列品"

# 你原来的 GoodsAdmin
@admin.register(Goods)
class GoodsAdmin(admin.ModelAdmin):
    list_display = ["name", "parent", "is_online"]
    inlines = [ChildGoodsInline, GoodsSpecInline]
    search_fields = ["name"]
    list_filter = ["is_online", "parent"]

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('parent')

# 你原来的 GoodsSpecAdmin
@admin.register(GoodsSpec)
class GoodsSpecAdmin(admin.ModelAdmin):
    list_display = ["goods_name", "spec_name", "sort"]
    inlines = [GoodsSpecOptionInline]

    def goods_name(self, obj):
        return obj.goods.name
    goods_name.short_description = "商品名称"

    def spec_name(self, obj):
        return obj.spec.name
    spec_name.short_description = "规格名称"

# 你原来的 GoodsSpecOptionAdmin
@admin.register(GoodsSpecOption)
class GoodsSpecOptionAdmin(admin.ModelAdmin):
    list_display = ["goods_name", "spec_name", "value", "sort"]

    def goods_name(self, obj):
        return obj.goods_spec.goods.name
    goods_name.short_description = "商品"

    def spec_name(self, obj):
        return obj.goods_spec.spec.name
    spec_name.short_description = "规格"

# ==============================================
# SKU 规格绑定内联
# ==============================================
class GoodsSkuSpecInline(admin.TabularInline):
    model = GoodsSkuSpec
    extra = 1
    fields = ['option']
    readonly_fields = ['goods_spec']

# ==============================================
# SKU 后台配置
# ==============================================
@admin.register(GoodsSku)
class GoodsSkuAdmin(admin.ModelAdmin):
    list_display = ["goods", "get_specs", "price", "stock", "is_online"]
    inlines = [GoodsSkuSpecInline]
    search_fields = ["goods__name"]
    list_filter = ["is_online"]

    def get_specs(self, obj):
        specs = []
        for s in obj.sku_specs.all():
            specs.append(s.option.value)
        return " | ".join(specs) if specs else "无规格"
    get_specs.short_description = "规格组合"

# 单独注册规格绑定模型
@admin.register(GoodsSkuSpec)
class GoodsSkuSpecAdmin(admin.ModelAdmin):
    list_display = ['sku', 'goods_spec', 'option']

# 剩下你原来的注册（删掉了重复的GoodsSku注册！）
admin.site.register(Category)
admin.site.register(GoodsCollect)
admin.site.register(SpecOptionImage)
admin.site.register(Spec)