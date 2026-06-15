import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Ecommerce.settings')
django.setup()

from goods.models import Goods, GoodsSku, GoodsSpec, GoodsSpecOption, GoodsSkuSpec
from django.db.models import Count

# 测试查询逻辑
goods = Goods.objects.first()
if goods:
    print(f"商品：{goods.name}")
    print(f"SKU 数量：{goods.skus.count()}")
    
    # 查询该商品的所有规格
    specs = goods.goods_specs.select_related('spec').prefetch_related('options')
    print(f"\n规格列表:")
    for spec in specs:
        print(f"  - {spec.spec.name}: {[opt.value for opt in spec.options.all()]}")
    
    # 测试 SKU 匹配逻辑
    if goods.skus.count() > 0:
        sku = goods.skus.first()
        print(f"\n第一个 SKU: ID={sku.id}")
        print(f"  规格值：{[s.option.value for s in sku.sku_specs.all()]}")
        
        # 测试查询
        option_ids = [s.option_id for s in sku.sku_specs.all()]
        print(f"  option_ids: {option_ids}")
        
        # 模拟购物车查询逻辑
        sku_qs = GoodsSku.objects.filter(goods=goods, is_online=True)
        for option_id in option_ids:
            sku_qs = sku_qs.filter(sku_specs__option_id=option_id)
        
        matched_sku = sku_qs.annotate(
            option_count=Count("sku_specs", distinct=True)
        ).filter(
            option_count=len(option_ids)
        ).distinct().first()
        
        if matched_sku:
            print(f"  ✅ 匹配成功：SKU ID={matched_sku.id}")
        else:
            print(f"  ❌ 匹配失败")
else:
    print("没有找到商品")
