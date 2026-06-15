import json
import time
import random
from datetime import timedelta

from django.utils import timezone

from django.conf import settings
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponseForbidden, HttpResponseRedirect
from django.utils.decorators import method_decorator
from django.views import View
import os
import uuid
from alipay import AliPay
from users.views import login_required_token, login_required_json
from goods.models import GoodsSku, GoodsSkuSpec, Goods, GoodsSpecOption
from users.models import UserAddress
from orders.models import UserOrder, UserOrderItem, OrderComment
from cart.models import Cart

# 订单状态常量
ORDER_STATUS_PENDING = 1      # 待付款
ORDER_STATUS_PAID = 2         # 待发货
ORDER_STATUS_SHIPPED = 3      # 待收货
ORDER_STATUS_COMPLETED = 4    # 已完成
ORDER_STATUS_CANCELLED = 5    # 已取消

# 订单超时时间（分钟）
ORDER_EXPIRE_MINUTES = 15


@method_decorator(login_required_json, name='post')
@method_decorator(login_required_token, name='get')
class OrderConfirmView(View):
    def get(self, request):
        user = request.user_token
        sku_id = request.GET.get("sku_id", "").strip()
        count = request.GET.get("count", "1").strip()

        if not sku_id:
            return redirect("/")
        try:
            count = int(count)
            if count <= 0:
                return redirect("/")
        except:
            return redirect("/")

        # ✅ 对齐你的模型：is_online 不是 sku_online
        try:
            sku = GoodsSku.objects.select_related("goods").get(id=sku_id, is_online=True)
        except GoodsSku.DoesNotExist:
            return redirect("/")

        if sku.stock < count:
            return redirect("/")

        addr_list = UserAddress.objects.filter(user=user).order_by("-is_default")
        addr_id = request.GET.get("addr_id", "")
        selected_addr = addr_list.filter(id=addr_id).first() if addr_id else None
        if not selected_addr:
            selected_addr = addr_list.filter(is_default=True).first()

        total_price = sku.price * count
        context = {
            "sku": sku,
            "count": count,
            "total_price": total_price,
            "addr_list": addr_list,
            "selected_addr": selected_addr,
            'user': user
        }
        return render(request, "order_confirm.html", context)

    def post(self, request):
        user = request.user_token
        address_id = request.POST.get("address_id", "").strip()
        source = request.POST.get("source", "")
        remark = request.POST.get("remark", "")

        if not address_id:
            return JsonResponse({"code": 400, "msg": "请选择收货地址"})
        try:
            addr = UserAddress.objects.get(id=address_id, user=user)
        except UserAddress.DoesNotExist:
            return JsonResponse({"code": 400, "msg": "收货地址无效"})

        # ------------------------------
        # 购物车结算
        # ------------------------------
        if source == "cart":
            sku_list = request.POST.getlist("sku_list")
            num_list = request.POST.getlist("num_list")
            if not sku_list or len(sku_list) != len(num_list):
                return JsonResponse({"code": 400, "msg": "商品参数错误"})

            with transaction.atomic():
                expire_time = timezone.now() + timedelta(minutes=ORDER_EXPIRE_MINUTES)
                order = UserOrder.objects.create(
                    user=user,
                    order_sn=generate_order_sn(),
                    total_amount=0,
                    status=ORDER_STATUS_PENDING,
                    receiver=addr.receiver,
                    phone=addr.phone,
                    province=addr.province,
                    city=addr.city,
                    district=addr.district,
                    detail=addr.detail,
                    remark=remark,
                    expire_time=expire_time
                )
                total_amount = 0
                for sid, num in zip(sku_list, num_list):
                    try:
                        num = int(num)
                        # ✅ 修复：你的模型是 is_online
                        sku = GoodsSku.objects.select_for_update().get(id=sid, is_online=True)
                    except:
                        transaction.set_rollback(True)
                        return JsonResponse({"code": 400, "msg": "商品不存在"})

                    if sku.stock < num:
                        transaction.set_rollback(True)
                        return JsonResponse({"code": 400, "msg": f"{sku.goods.name} 库存不足"})

                    subtotal = sku.price * num
                    total_amount += subtotal

                    # ✅ 对齐你的模型：获取规格文本
                    spec_texts = []
                    for sku_spec in sku.sku_specs.all():
                        spec_texts.append(sku_spec.option.value)
                    spec_text = " + ".join(spec_texts) if spec_texts else "标准规格"

                    # ✅ 商品图片（优先规格图，否则商品封面）
                    goods_img = sku.goods.cover.url

                    UserOrderItem.objects.create(
                        order=order, goods=sku.goods, sku=sku,
                        goods_name=sku.goods.name, sku_spec=spec_text,
                        goods_img=goods_img, price=sku.price, count=num, subtotal=subtotal
                    )
                    sku.stock -= num
                    sku.save()

                order.total_amount = total_amount
                order.save()
                Cart.objects.filter(user=user, sku_id__in=sku_list).delete()
                return JsonResponse({"code": 0, "msg": "下单成功", "order_id": order.id})

        # ------------------------------
        # 立即购买
        # ------------------------------
        else:
            sku_id = request.POST.get("sku_id", "")
            goods_id = request.POST.get("goods_id", "")
            option_ids = request.POST.get("option_ids", "")
            count = request.POST.get("count", "1")

            try:
                count = int(count)
                if count <= 0:
                    return JsonResponse({"code": 400, "msg": "购买数量错误"})
            except:
                return JsonResponse({"code": 400, "msg": "购买数量错误"})

            with transaction.atomic():
                # ==========================
                # 方式1：直接传 sku_id
                # ==========================
                if sku_id:
                    try:
                        sku = GoodsSku.objects.select_for_update().get(
                            id=sku_id, is_online=True, goods__is_online=True
                        )
                    except GoodsSku.DoesNotExist:
                        return JsonResponse({"code": 400, "msg": "商品不存在或已下架"})

                # ==========================
                # 方式2：通过 option_ids 匹配 SKU
                # ==========================
                else:
                    if not goods_id or not option_ids:
                        return JsonResponse({"code": 400, "msg": "参数缺失"})

                    try:
                        goods = Goods.objects.get(id=goods_id, is_online=True)
                    except Goods.DoesNotExist:
                        return JsonResponse({"code": 400, "msg": "商品不存在或已下架"})

                    # 解析 option_ids
                    if isinstance(option_ids, str):
                        option_ids = [i.strip() for i in option_ids.split(',') if i.strip()]

                    try:
                        option_ids = [int(i) for i in option_ids]
                    except:
                        return JsonResponse({"code": 400, "msg": "规格参数错误"})

                    if not option_ids:
                        return JsonResponse({"code": 400, "msg": "请选择规格"})

                    # 校验规格属于当前商品
                    options = GoodsSpecOption.objects.filter(
                        id__in=option_ids, goods_spec__goods=goods
                    )
                    if options.count() != len(option_ids):
                        return JsonResponse({"code": 400, "msg": "规格参数无效"})

                    # ✅ 最终版匹配：完全一致匹配（你的模型专用）
                    target = set(option_ids)
                    all_sku = GoodsSku.objects.filter(goods=goods, is_online=True)
                    sku = None
                    for s in all_sku:
                        sku_opt_ids = set(s.sku_specs.values_list("option_id", flat=True))
                        if sku_opt_ids == target:
                            sku = s
                            break

                    if not sku:
                        return JsonResponse({"code": 400, "msg": "该规格未配置"})

                # 库存判断
                if sku.stock < count:
                    return JsonResponse({"code": 400, "msg": "库存不足"})

                # 规格文本
                spec_texts = []
                for sku_spec in sku.sku_specs.all():
                    spec_texts.append(sku_spec.option.value)
                spec_text = " + ".join(spec_texts) if spec_texts else "标准规格"

                # 图片
                goods_img = sku.goods.cover.url

                # 创建订单
                total_amount = sku.price * count
                expire_time = timezone.now() + timedelta(minutes=ORDER_EXPIRE_MINUTES)

                order = UserOrder.objects.create(
                    user=user,
                    order_sn=generate_order_sn(),
                    total_amount=total_amount,
                    status=ORDER_STATUS_PENDING,
                    receiver=addr.receiver,
                    phone=addr.phone,
                    province=addr.province,
                    city=addr.city,
                    district=addr.district,
                    detail=addr.detail,
                    remark=remark,
                    expire_time=expire_time
                )

                UserOrderItem.objects.create(
                    order=order,
                    goods=sku.goods,
                    sku=sku,
                    goods_name=sku.goods.name,
                    sku_spec=spec_text,
                    goods_img=goods_img,
                    price=sku.price,
                    count=count,
                    subtotal=total_amount
                )

                # 扣减库存
                sku.stock -= count
                sku.save()

            return JsonResponse({
                "code": 0,
                "msg": "下单成功",
                "order_id": order.id
            })

@login_required_json
def cancel_expired_orders_view(request):
    import logging
    logger = logging.getLogger(__name__)

    if request.method != 'POST':
        return JsonResponse({'code': 400, 'msg': '请求方式错误'})

    now = timezone.now()
    expired_orders = UserOrder.objects.filter(
        status=ORDER_STATUS_PENDING,
        expire_time__lt=now,
        expire_time__isnull=False
    )

    cancelled_count = 0

    with transaction.atomic():
        for order in expired_orders:
            order.status = ORDER_STATUS_CANCELLED
            order.cancel_time = now
            order.save()

            for item in order.items.all():
                if item.sku:
                    item.sku.stock += item.count
                    item.sku.save()

            cancelled_count += 1
            logger.info(f'超时订单已取消：{order.order_sn}')

    return JsonResponse({
        'code': 0,
        'msg': f'已取消 {cancelled_count} 个超时订单'
    })


@login_required_json
def check_order_timeout_view(request):
    order_id = request.GET.get('order_id')

    if not order_id:
        return JsonResponse({'code': 400, 'msg': '参数错误'})

    try:
        order = UserOrder.objects.get(id=order_id, user=request.user_token)
    except UserOrder.DoesNotExist:
        return JsonResponse({'code': 404, 'msg': '订单不存在'})

    if order.status != 1:
        return JsonResponse({
            'code': 0,
            'timeout': False,
            'status': order.status,
            'msg': '订单状态已变更'
        })

    now = timezone.now()

    if order.expire_time and order.expire_time < now:
        return JsonResponse({
            'code': 0,
            'timeout': True,
            'status': 5,
            'msg': '订单已超时取消'
        })

    remaining = (order.expire_time - now).total_seconds()

    return JsonResponse({
        'code': 0,
        'timeout': False,
        'remaining_seconds': int(remaining),
        'expire_time': order.expire_time.strftime('%Y-%m-%d %H:%M:%S')
    })


# 定时任务：取消超时订单
def cancel_expired_orders():
    now = timezone.now()

    expired_orders = UserOrder.objects.filter(
        status=1,
        expire_time__lt=now,
        expire_time__isnull=False
    )

    cancelled_count = 0

    with transaction.atomic():
        for order in expired_orders:
            order.status = 5
            order.cancel_time = now
            order.save()

            # 恢复库存（完全适配你最新 SKU 结构）
            for item in order.items.all():
                if item.sku:
                    item.sku.stock += item.count
                    item.sku.save()

            cancelled_count += 1

    print(f'已取消 {cancelled_count} 个超时订单')
    return cancelled_count


# 生成订单号
def generate_order_sn():
    return f"{int(time.time())}{random.randint(1000, 9999)}"


# 确认收货
@method_decorator(login_required_json, name='post')
class OrderReceiveView(View):
    def post(self, request):
        user = request.user_token
        data = json.loads(request.body)
        order_id = data.get('order_id', '')

        # ✅ 修复 1：错误写法 order_id.DoesNotExist
        try:
            order = UserOrder.objects.get(id=order_id, user=user)
        except UserOrder.DoesNotExist:
            return JsonResponse({"code": 404, "msg": "订单不存在"})

        if order.status != 3:
            return JsonResponse({"code": 400, "msg": "无法确认收货"})

        order.status = 4
        order.finish_time = timezone.now()  # ✅ 修复 2：必须加完成时间，评价逻辑依赖
        order.save()

        return JsonResponse({"code": 0, "msg": "确认收货成功"})


# 订单列表页
@login_required_token
def order_list_view(request):
    user = request.user_token
    status = request.GET.get('status', 'all')

    # 🔥 优化：预加载评价数据，避免报错
    orders = UserOrder.objects.filter(user=user).prefetch_related(
        'items__goods',
        'items__first_comment'  # 加载评价，防止空指针
    ).order_by('-create_time')

    if status == 'comment':
        orders = orders.filter(
            status=4,
            items__is_commented=False
        ).distinct()

    elif status != 'all':
        try:
            status_int = int(status)
            orders = orders.filter(status=status_int)
        except:
            pass

    status_count = {
        'all': UserOrder.objects.filter(user=user).count(),
        '1': UserOrder.objects.filter(user=user, status=1).count(),
        '2': UserOrder.objects.filter(user=user, status=2).count(),
        '3': UserOrder.objects.filter(user=user, status=3).count(),
        '4': UserOrder.objects.filter(user=user, status=4).count(),
        '5': UserOrder.objects.filter(user=user, status=5).count(),
        'comment': UserOrder.objects.filter(
            user=user, status=4, items__is_commented=False
        ).distinct().count(),
    }

    return render(request, 'order_list.html', {
        'user': user,
        'orders': orders,
        'current_status': status,
        'status_count': status_count,
    })
@login_required_token
def order_detail_view(request, order_id):
    user = request.user_token
    order = get_object_or_404(UserOrder, id=order_id, user=user)
    order_items = UserOrderItem.objects.filter(order=order).select_related('goods', 'sku')

    context = {
        'user': user,
        'order': order,
        'order_items': order_items,
    }
    return render(request, 'order_detail.html', context)


# ==========================
# 取消订单（修复库存）
# ==========================
@login_required_json
def order_cancel_view(request):
    user = request.user_token

    if request.method != 'POST':
        return JsonResponse({'code': 400, 'msg': '请求方式错误'})

    try:
        body = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'code': 400, 'msg': 'JSON 格式错误'})

    order_id = body.get('order_id')
    if not order_id:
        return JsonResponse({'code': 400, 'msg': '参数错误'})

    try:
        order = UserOrder.objects.get(id=order_id, user=user)
    except UserOrder.DoesNotExist:
        return JsonResponse({'code': 404, 'msg': '订单不存在'})

    if order.status != ORDER_STATUS_PENDING:
        return JsonResponse({'code': 400, 'msg': '该订单状态无法取消'})

    with transaction.atomic():
        order.status = ORDER_STATUS_CANCELLED
        order.cancel_time = timezone.now()
        order.save()

        # ✅ 恢复库存（适配新结构）
        for item in order.items.all():
            if item.sku:
                item.sku.stock += item.count
                item.sku.save()

    return JsonResponse({'code': 0, 'msg': '订单已取消'})


# ==========================
# 支付成功回调
# ==========================
@login_required_token
def orders_success_view(request):
    user = request.user_token
    out_trade_no = request.GET.get("out_trade_no")
    total_amount = request.GET.get("total_amount")

    if not out_trade_no:
        return HttpResponseForbidden("非法访问")

    order = get_object_or_404(UserOrder, order_sn=out_trade_no, user=user)

    if str(order.total_amount) != str(total_amount):
        return HttpResponseForbidden("订单金额异常")

    if order.status == 1:
        order.status = 2
        order.pay_time = timezone.now()
        order.save()

    return redirect("/orders/list")


# ==========================
# 支付宝支付
# ==========================
@login_required_token
def order_pay(request, order_id):
    user = request.user_token
    order = get_object_or_404(UserOrder, id=order_id, user=user, status=1)

    app_private_key = open(os.path.join("keys", "app_private_key.pem")).read()
    alipay_public_key = open(os.path.join("keys", "alipay_public_key.pem")).read()

    alipay = AliPay(
        appid=settings.ALIPAY_APP_ID,
        app_notify_url=None,
        app_private_key_string=app_private_key,
        alipay_public_key_string=alipay_public_key,
        sign_type="RSA2",
        debug=True,
    )

    order_string = alipay.api_alipay_trade_page_pay(
        out_trade_no=order.order_sn,
        total_amount=str(order.total_amount),
        subject=f"订单{order.order_sn}",
        return_url="http://127.0.0.1:8000/orders/success",
        notify_url=None
    )

    pay_url = "https://openapi-sandbox.dl.alipaydev.com/gateway.do?" + order_string
    return HttpResponseRedirect(pay_url)


# ==========================
# 删除订单
# ==========================
@method_decorator(login_required_json, name="post")
class OrderDeleteView(View):
    def post(self, request):
        user = request.user_token
        data = json.loads(request.body)
        order_id = data.get("order_id")

        if not order_id:
            return JsonResponse({"code": 400, "msg": "参数缺失"})

        try:
            order = UserOrder.objects.get(id=order_id, user=user, status__in=[4, 5])
        except UserOrder.DoesNotExist:
            return JsonResponse({"code": 400, "msg": "订单不存在或不可删除"})

        order.delete()
        return JsonResponse({"code": 0, "msg": "删除成功"})


# ==========================
# 评价（已修复）
# ==========================
@method_decorator(login_required_json, name='post')
@method_decorator(login_required_token, name='get')
class OrderCommentView(View):
    def get(self, request, item_id):
        user = request.user_token
        item = get_object_or_404(UserOrderItem, id=item_id, order__user=user)
        return render(request, 'order_comment.html', {'item': item, 'user': user})

    def post(self, request, item_id):
        user = request.user_token
        score = request.POST.get('score', 5)
        content = request.POST.get('content', '').strip()
        images = request.FILES.getlist('images')

        if not content:
            return JsonResponse({"code": 400, "msg": "请填写评价内容"})

        item = get_object_or_404(UserOrderItem, id=item_id, order__user=user)
        order = item.order

        # 1. 判断是否已经评价
        if item.is_commented or item.first_comment:
            return JsonResponse({"code": 400, "msg": "已评价"})

        # 2. 判断是否超时
        now = timezone.now()
        if not order.finish_time or now > order.finish_time + timedelta(days=15):
            return JsonResponse({"code": 400, "msg": "评价已超时（15天）"})

        # 3. 上传图片
        img_list = []
        save_dir = os.path.join(settings.MEDIA_ROOT, "comment")
        os.makedirs(save_dir, exist_ok=True)

        for img in images:
            if not img.content_type.startswith('image/'):
                continue
            ext = img.name.split('.')[-1].lower()
            filename = f"comment_{uuid.uuid4().hex[:16]}.{ext}"
            path = os.path.join(save_dir, filename)
            with open(path, 'wb+') as f:
                for chunk in img.chunks():
                    f.write(chunk)
            img_list.append(f"comment/{filename}")

        # 4. ✅ 创建评价（首评）
        comment_obj = OrderComment.objects.create(
            user=user,
            order=order,
            order_item=item,
            goods=item.goods,
            sku=item.sku,
            comment_type=1,
            score=score,
            content=content,
            images=','.join(img_list),
        )

        # ==============================================
        # ✅ 🔥 这里是你漏掉的关键代码！必须加上！
        # ==============================================
        item.first_comment = comment_obj  # 绑定首评
        item.is_commented = True  # 标记已评价
        item.save()

        return JsonResponse({"code": 0, "msg": "评价成功"})


# ==========================
# 追评（已修复）
# ==========================
@method_decorator(login_required_token, name="get")
@method_decorator(login_required_json, name="post")
class AppendCommentView(View):
    def get(self, request, item_id):
        user = request.user_token
        item = get_object_or_404(UserOrderItem, id=item_id, order__user=user)
        return render(request, 'comment_append.html', {'item': item, 'user': user})

    def post(self, request, item_id):
        user = request.user_token
        content = request.POST.get('content', '').strip()
        images = request.FILES.getlist('images')

        if not content:
            return JsonResponse({"code": 400, "msg": "追评内容不能为空"})

        item = get_object_or_404(UserOrderItem, id=item_id, order__user=user)

        if not item.is_commented:
            return JsonResponse({"code": 400, "msg": "请先评价"})
        if item.is_append_comment:
            return JsonResponse({"code": 400, "msg": "已追评"})

        # 超时判断
        first = item.first_comment
        now = timezone.now()
        if now > first.create_time + timedelta(days=120):
            return JsonResponse({"code": 400, "msg": "追评已超时（120天）"})

        # 上传图片
        img_list = []
        save_dir = os.path.join(settings.MEDIA_ROOT, "comment")
        os.makedirs(save_dir, exist_ok=True)

        for img in images:
            if not img.content_type.startswith('image/'):
                continue
            ext = img.name.split('.')[-1].lower()
            filename = f"append_{uuid.uuid4().hex[:16]}.{ext}"
            path = os.path.join(save_dir, filename)
            with open(path, 'wb+') as f:
                for chunk in img.chunks():
                    f.write(chunk)
            img_list.append(f"comment/{filename}")

        OrderComment.objects.create(
            user=user,
            order=item.order,
            order_item=item,
            goods=item.goods,
            sku=item.sku,
            comment_type=2,
            score=5,
            content=content,
            images=','.join(img_list),
        )

        item.is_append_comment = True
        item.save()

        return JsonResponse({"code": 0, "msg": "追评成功"})