from django import template

from cart.models import Cart

register = template.Library()


@register.simple_tag
def cart_selected(user):
    if not user:
        return 0
    return Cart.objects.filter(user=user,).count()
@register.filter
def phone_mask(value):
    """
    手机号脱敏过滤器：
    15912342817 => 159****2817
    """
    if not value or len(str(value)) != 11:
        return value
    value = str(value)
    return f"{value[:3]}****{value[-4:]}"


@register.filter
def sales_label(value):
    """
    销量显示过滤器：
    100~199 => 100+人购买
    200~299 => 200+人购买
    300~399 => 300+人购买
    小于100 => 原数字 + 人购买
    """
    try:
        value = int(value)
    except (TypeError, ValueError):
        return "0人购买"

    if value < 100:
        return f"{value}人购买"
    else:
        base = (value // 100) * 100
        return f"{base}+人购买"
# 在custom_filters.py中添加
@register.filter
def get_spec_by_name(sku_specs, spec_name):
    """根据规格名称查找对应的SKU规格值，解决列错位问题"""
    # 关键修复：强制转成可迭代的列表
    sku_specs = list(sku_specs.all())

    for spec in sku_specs:
        try:
            if spec.goods_spec.spec.name == spec_name:
                return spec
        except:
            continue
    return None
@register.filter
def saled_label(value):
    """
    销量显示过滤器：
    100~199 => 100+人购买
    200~299 => 200+人购买
    300~399 => 300+人购买
    小于100 => 原数字 + 人购买
    """
    try:
        value = int(value)
    except (TypeError, ValueError):
        return "0人购买"

    if value < 100:
        return f"{value}件"
    else:
        base = (value // 100) * 100
        return f"{base}+件"
@register.filter
def split_images(value):
    if not value:
        return []
    return value.split(',')