import json
import logging

from django.db.models import  Prefetch
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.http import require_http_methods

from users.models import UserAddress
from .models import Cart
from goods.models import Goods, GoodsSku, GoodsSpecOption, GoodsSkuSpec
from users.views import login_required_token, login_required_json, check_token
from django.db.models import Count
logger = logging.getLogger(__name__)

from django.db.models import Sum  # 顶部加这句


def base_context(request):
    token = request.COOKIES.get('user_token')
    user = check_token(token) if token else None
    cart_selected_count = 0
    if hasattr(request, 'user_token'):
        cart_selected_count = Cart.objects.filter(
            user=user,
        ).count()
    return {
        'cart_selected_count': cart_selected_count
        , 'user': user
    }


import json
from django.views import View
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.db.models import Count

from goods.models import Goods, GoodsSku
from cart.models import Cart   # 按你的实际 app 名改



@method_decorator(login_required_json, name='post')
class CartAddView(View):
    def post(self, request):
        user = request.user_token
        try:
            data = json.loads(request.body.decode("utf-8"))
        except Exception:
            return JsonResponse({
                "code": 400,
                "msg": "请求数据格式错误"
            })

        goods_id = data.get("goods_id")
        count = data.get("count", 1)
        option_ids = data.get("option_ids", [])

        if not goods_id:
            return JsonResponse({
                "code": 400,
                "msg": "缺少商品ID"
            })

        try:
            count = int(count)
        except Exception:
            return JsonResponse({
                "code": 400,
                "msg": "购买数量错误"
            })

        if count <= 0:
            return JsonResponse({
                "code": 400,
                "msg": "购买数量必须大于0"
            })

        try:
            goods = Goods.objects.get(id=goods_id)
        except Goods.DoesNotExist:
            return JsonResponse({
                "code": 404,
                "msg": "商品不存在"
            })

        if not goods.is_online:
            return JsonResponse({
                "code": 400,
                "msg": "商品已下架"
            })

        # 统一把 option_ids 转成 int 列表
        if option_ids is None:
            option_ids = []

        if isinstance(option_ids, str):
            option_ids = [i.strip() for i in option_ids.split(',') if i.strip()]
        elif not isinstance(option_ids, list):
            return JsonResponse({
                "code": 400,
                "msg": "规格参数格式错误"
            })

        try:
            option_ids = [int(i) for i in option_ids]
        except Exception:
            return JsonResponse({
                "code": 400,
                "msg": "规格参数错误"
            })

        option_ids = list(set(option_ids))

        # ==========================
        # 一、无规格商品
        # ==========================
        from django.db.models import Count
        sku = None
        if not option_ids:
            sku_qs = GoodsSku.objects.filter(
                goods=goods,
                is_online=True
            ).annotate(
                option_count=Count("sku_specs", distinct=True)
            ).filter(
                option_count=0
            )

            sku = sku_qs.first()

            if not sku:
                return JsonResponse({
                    "code": 400,
                    "msg": "该商品没有可用SKU"
                })

        # 二、有规格商品
        else:
            options = GoodsSpecOption.objects.select_related(
                "goods_spec",
                "goods_spec__goods",
            ).filter(
                id__in=option_ids,
                goods_spec__goods=goods
            )

            if options.count() != len(option_ids):
                return JsonResponse({
                    "code": 400,
                    "msg": "规格参数不属于当前商品"
                })

            # ✅ 现在可以安全使用完全相等匹配了！
            target_option_ids = set(option_ids)
            all_sku = GoodsSku.objects.filter(goods=goods, is_online=True)

            match_sku = None
            for s in all_sku:
                sku_opt_ids = set(s.sku_specs.values_list("option_id", flat=True))
                if sku_opt_ids == target_option_ids:
                    match_sku = s
                    break

            if not match_sku:
                return JsonResponse({
                    "code": 400,
                    "msg": "该规格未配置，请联系商家"
                })
            sku = match_sku

        if not sku.is_online:
            return JsonResponse({
                "code": 400,
                "msg": "该规格已下架"
            })

        if sku.stock < count:
            return JsonResponse({
                "code": 400,
                "msg": "库存不足"
            })

        # ==========================
        # 拼接规格文本
        # ==========================
        option_texts = []
        if option_ids:
            selected_options = GoodsSpecOption.objects.filter(id__in=option_ids)
            for opt in selected_options:
                option_texts.append(f"{opt.goods_spec.spec.name}：{opt.value}")
        selected_options_text = " / ".join(option_texts) if option_texts else "标准规格"

        # ==========================
        # 加入购物车
        # ==========================
        with transaction.atomic():
            sku = GoodsSku.objects.select_for_update().get(id=sku.id)

            if sku.stock < count:
                return JsonResponse({
                    "code": 400,
                    "msg": "库存不足"
                })

            cart_item = Cart.objects.select_for_update().filter(
                user=user,
                sku=sku,
                selected_options_text=selected_options_text
            ).first()

            if cart_item:
                new_count = cart_item.count + count
                if new_count > sku.stock:
                    return JsonResponse({
                        "code": 400,
                        "msg": "购物车数量已超过库存"
                    })

                cart_item.count = new_count
                cart_item.selected = True
                cart_item.save(update_fields=["count", "selected"])

                total_count = Cart.objects.filter(user=user).aggregate(
                    total=Count('count')
                )['total'] or 0

                return JsonResponse({
                    "code": 0,
                    "msg": "购物车数量已更新",
                    "is_new": False,
                    "sku_id": sku.id,
                    "goods_id": sku.goods_id,
                    "cart_count": total_count,
                    "price": str(sku.price),
                    "stock": sku.stock,
                    "specs": get_sku_specs(sku),
                })

            # 新建
            cart_item = Cart.objects.create(
                user=user,
                goods=sku.goods,
                sku=sku,
                count=count,
                selected=True,
                selected_options_text=selected_options_text
            )

        total_count = Cart.objects.filter(user=user).aggregate(
            total=Count('count')
        )['total'] or 0

        return JsonResponse({
            "code": 0,
            "msg": "加入购物车成功",
            "is_new": True,
            "sku_id": sku.id,
            "goods_id": sku.goods_id,
            "cart_count": total_count,
            "price": str(sku.price),
            "stock": sku.stock,
            "specs": get_sku_specs(sku),
        })

@method_decorator(login_required_json, name='post')
class CartDeleteBatchView(View):
    def post(self, request):
        data = json.loads(request.body)
        ids = data.get("cart_ids", [])

        if not ids:
            return JsonResponse({"code": 400, "msg": "没有选择商品"})

        Cart.objects.filter(
            user=request.user_token,
            id__in=ids
        ).delete()

        return JsonResponse({"code": 0, "msg": "删除成功"})
def get_sku_specs(sku):
    """
    返回当前 SKU 对应的规格信息（包含规格值图片）
    """
    specs = []
    for item in sku.sku_specs.select_related(
        "goods_spec",
        "goods_spec__spec",
        "option"
    ).all():
        # 获取规格值的图片（优先取默认图，没有则取第一张）
        option_image = item.option.images.filter(is_default=True).first()
        if not option_image:
            option_image = item.option.images.first()
        
        spec_info = {
            "spec_id": item.goods_spec_id,
            "spec_name": item.goods_spec.spec.name,
            "option_id": item.option_id,
            "option_value": item.option.value,
            "option_image": option_image.image.url if option_image else None,
        }
        specs.append(spec_info)
    return specs
# ------------------------------
# 2. 购物车列表
# ------------------------------
@method_decorator(login_required_token, name='get')
class CartListView(View):
    def get(self, request):
        user = request.user_token

        cart_items = Cart.objects.filter(
            user=user,
            sku__isnull=False,
            sku__is_online=True,
            goods__is_online=True
        ).select_related("goods", "sku").prefetch_related(
            "sku__sku_specs",
            "sku__sku_specs__option",
            "sku__sku_specs__option__goods_spec",
            "sku__sku_specs__option__goods_spec__spec",
            "sku__sku_specs__option__images"
        ).order_by("-id")

        total_amount = 0
        total_selected = 0

        for item in cart_items:

            # ======================
            # ✅ 规格文本
            # ======================
            specs = []
            for sku_spec in item.sku.sku_specs.all():
                spec_name = sku_spec.option.goods_spec.spec.name
                option_val = sku_spec.option.value
                specs.append(f"{spec_name}：{option_val}")

            item.show_specs = " / ".join(specs) if specs else "标准规格"

            # ======================
            # 🔥 图片逻辑（完全按你模型）
            # ======================
            item.show_image = None

            # 👉 1. 优先：颜色规格
            for sku_spec in item.sku.sku_specs.all():
                spec_name = sku_spec.option.goods_spec.spec.name

                if spec_name == "颜色":
                    option = sku_spec.option

                    img = option.images.filter(is_default=True).first()
                    if not img:
                        img = option.images.first()

                    if img:
                        item.show_image = img.image
                        break

            # 👉 2. 没有颜色 → 找任意规格图
            if not item.show_image:
                for sku_spec in item.sku.sku_specs.all():
                    option = sku_spec.option

                    img = option.images.filter(is_default=True).first()
                    if not img:
                        img = option.images.first()

                    if img:
                        item.show_image = img.image
                        break

            # 👉 3. 最后兜底
            if not item.show_image:
                item.show_image = item.goods.cover

            # ======================
            # 统计
            # ======================
            if item.selected:
                total_amount += item.sku.price * item.count
                total_selected += 1

        cart_selected_count = cart_items.filter(selected=True).count()

        return render(request, "cart.html", {
            "cart_items": cart_items,
            "total_amount": round(total_amount, 2),
            "total_selected": total_selected,
            "cart_selected_count": cart_selected_count,
            "user": user
        })
# ------------------------------
# 3. 更新购物车
# ------------------------------
@method_decorator(login_required_json, name='post')
class CartUpdateView(View):
    def post(self, request):
        user = request.user_token
        data = json.loads(request.body)
        cart_id = data.get("cart_id")
        count = data.get("count")
        selected = data.get("selected")

        try:
            cart = Cart.objects.get(id=cart_id, user=user)
        except Cart.DoesNotExist:
            return JsonResponse({"code": 404, "msg": "购物车商品不存在"})

        if count is not None:
            count = int(count)
            if count < 1:
                return JsonResponse({"code": 400, "msg": "数量不能小于 1"})
            if count > cart.sku.stock:
                return JsonResponse({"code": 400, "msg": "库存不足"})
            cart.count = count

        if selected is not None:
            cart.selected = bool(selected)

        cart.save()
        return JsonResponse({"code": 0, "msg": "更新成功"})

# ------------------------------
# 4. 删除购物车
# ------------------------------
@method_decorator(login_required_json, name='post')
class CartDeleteView(View):
    def post(self, request):
        user = request.user_token
        data = json.loads(request.body)
        cart_id = data.get("cart_id")

        try:
            cart = Cart.objects.get(id=cart_id, user=user)
            cart.delete()
            return JsonResponse({"code": 0, "msg": "删除成功"})
        except Cart.DoesNotExist:
            return JsonResponse({"code": 404, "msg": "删除失败"})

# ------------------------------
# 5. 全选/取消全选
# ------------------------------
@method_decorator(login_required_json, name='post')
class CartSelectAllView(View):
    def post(self, request):
        user = request.user_token
        data = json.loads(request.body)
        selected = data.get("selected", True)
        Cart.objects.filter(user=user).update(selected=selected)
        return JsonResponse({"code": 0, "msg": "操作成功"})

# ------------------------------
# 6. 确认订单页（修复版）
# ------------------------------
@login_required_token
def cart_confirm_view(request):
    user = request.user_token
    cart_ids = request.GET.get("cart_ids", "")

    if not cart_ids:
        return redirect("/cart/")

    cart_id_list = [int(i) for i in cart_ids.split(",")]
    cart_items = Cart.objects.filter(id__in=cart_id_list, user=user, selected=True)

    if not cart_items.exists():
        return redirect("/cart/")

    # ✅ 修复：价格计算更健壮
    total_amount = 0
    for item in cart_items:
        total_amount += float(item.sku.price) * int(item.count)
    total_amount = round(total_amount, 2)

    addr_list = UserAddress.objects.filter(user=user).order_by("-is_default")
    addr_id = request.GET.get("addr_id")
    selected_addr = None

    if addr_id:
        selected_addr = addr_list.filter(id=addr_id).first()
    if not selected_addr:
        selected_addr = addr_list.filter(is_default=True).first()

    return render(request, "order_confirm.html", {
        "cart_items": cart_items,
        "total_price": total_amount,
        "addr_list": addr_list,
        "selected_addr": selected_addr,
        'user': user,
    })
# 购物车更新选中状态
@require_http_methods(["POST"])
def cart_update_selected(request):
    """单个商品勾选/取消勾选"""
    data = json.loads(request.body)
    cart_id = data.get("cart_id")
    selected = data.get("selected")

    try:
        cart = Cart.objects.get(id=cart_id, user=request.user)
        cart.selected = selected  # 核心：把前端状态写进数据库
        cart.save()
        return JsonResponse({"code": 0, "msg": "ok"})
    except Cart.DoesNotExist:
        return JsonResponse({"code": 1, "msg": "购物车记录不存在"})


@method_decorator(login_required_json, name='post')
class CartSelectBatch(View):
    def post(self,request):
        user=request.user_token
        data = json.loads(request.body)
        cart_ids = data.get("cart_ids", [])
        selected = data.get("selected")

        Cart.objects.filter(id__in=cart_ids, user=user).update(selected=selected)
        return JsonResponse({"code": 0, "msg": "ok"})

@method_decorator(login_required_json, name='post')
class CartSelectView(View):
    def post(self, request):
        user = request.user_token
        data = json.loads(request.body)
        cart_id = data.get("cart_id")
        selected = data.get("selected")

        Cart.objects.filter(id=cart_id, user=user).update(selected=selected)
        return JsonResponse({"code": 0, "msg": "ok"})