from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from cart.models import Cart
from goods.models import Goods, GoodsSkuSpec, SpecOptionImage, GoodsSpec
from goods.models import GoodsSku
from django.conf import settings
from django.db.models import Sum, Q, Prefetch
from itsdangerous import URLSafeTimedSerializer
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_http_methods
from functools import wraps
import random
import json
import logging
import re
from goods.models import GoodsCollect
from orders.models import UserOrder,UserOrderItem
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
from django.views import View
from django.shortcuts import render, redirect, get_object_or_404
from django.db import transaction
from django.http import JsonResponse
from users.models import User, Shop,UserAddress
import uuid
from django.core.cache import cache
from django.utils.decorators import method_decorator

from users.serializers import RegisterSerializer, ChangePasswordSerializer, ResetPasswordSerializer, \
    SendChangePwdCodeSerializer, SendResetPwdCodeSerializer

logger = logging.getLogger('user')
PHONE_PATTERN = re.compile(r'^1[3-9]\d{9}$')

RESPONSE_SUCCESS = 0
RESPONSE_ERROR = 1
RESPONSE_UNAUTHORIZED = 401
RESPONSE_NOT_FOUND = 404
RESPONSE_BAD_REQUEST = 400
RESPONSE_SERVER_ERROR = 500


def success_response(msg='操作成功', data=None):
    response = {'code': RESPONSE_SUCCESS, 'msg': msg}
    if data is not None:
        response['data'] = data
    return JsonResponse(response)


def error_response(msg='操作失败', code=RESPONSE_ERROR):
    return JsonResponse({'code': code, 'msg': msg})


# ==============================================
# Token 验证装饰器
# ==============================================
def create_token(user):
    serializer = URLSafeTimedSerializer(settings.SECRET_KEY)
    return serializer.dumps({'user_id': user.id}, salt='login_cookie')


def check_token(token, max_age=7 * 24 * 3600):
    """解密 Cookie（自动校验过期时间）"""
    serializer = URLSafeTimedSerializer(settings.SECRET_KEY)
    try:
        data = serializer.loads(token, salt='login_cookie', max_age=max_age)
        return User.objects.get(id=data['user_id'])
    except:
        return False


def login_required_token(view_func):
    """
    装饰器：验证用户是否登录（基于 user_token cookie）
    未登录或 token 无效则重定向到登录页
    验证通过后将 user 对象添加到 request 参数中
    """

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        token = request.COOKIES.get('user_token')
        if not token:
            return redirect('/user/login')

        user = check_token(token)
        if not user:
            return redirect('/user/login')

        request.user_token = user
        return view_func(request, *args, **kwargs)

    return wrapper


def login_required_json(view_func):
    """
    装饰器：验证用户是否登录（基于 user_token cookie）
    用于 AJAX/JSON 请求，未登录或 token 无效则返回 JSON 错误
    验证通过后将 user 对象添加到 request 参数中
    """

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        token = request.COOKIES.get('user_token')
        if not token:
            return error_response('请先登录', RESPONSE_UNAUTHORIZED)

        user = check_token(token)
        if not user:
            return error_response('登录已过期', RESPONSE_UNAUTHORIZED)

        request.user_token = user
        return view_func(request, *args, **kwargs)

    return wrapper

def login_required_drf(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        token = request.COOKIES.get('user_token')
        if not token:
            return Response({'code': 401, 'msg': '请先登录'}, status=status.HTTP_401_UNAUTHORIZED)
        user = check_token(token)
        if not user:
            return Response({'code': 401, 'msg': '登录已过期'}, status=status.HTTP_401_UNAUTHORIZED)
        request.user_token = user
        return view_func(request, *args, **kwargs)
    return wrapper

def check_phone(request):
    phone = request.GET.get('phone', '')
    exists = User.objects.filter(phone=phone).exists()
    return JsonResponse({'exists': exists})

class RegisterPageView(View):
    def get(self, request):
        token = request.COOKIES.get("user_token")
        user = check_token(token) if token else None
        return render(request, 'register.html', {"user": user})


class RegisterView(APIView):
    def post(self, request):
        serializer = RegisterSerializer(data=request.data, context={'request': request})

        if not serializer.is_valid():
            errors = {}
            for field, msgs in serializer.errors.items():
                errors[field] = msgs[0] if isinstance(msgs, list) else msgs
            return Response({
                'code': 400,
                'msg': errors
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            serializer.save()

            logger.info(f"用户 {serializer.validated_data['phone']} 注册成功")

            return Response({
                'code': 0,
                'msg': '注册成功',
                'data': {
                    'redirect': '/user/login'
                }
            })

        except Exception as e:
            logger.error(f"注册失败: {str(e)}")
            return Response({
                'code': 500,
                'msg': '注册失败，请稍后重试'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
import time

def send_sms(request):
    phone = request.GET.get('phone')

    if not phone or not PHONE_PATTERN.match(phone):
        return error_response('手机号格式错误', RESPONSE_BAD_REQUEST)

    cache_key = f'sms_{phone}'
    ip_key = f'sms_ip_{request.META.get("REMOTE_ADDR", "")}'

    cache_data = cache.get(cache_key)

    if cache_data:
        expire_time = cache_data.get("expire_time")
        now = int(time.time())

        if expire_time > now:
            remaining = expire_time - now
            return error_response(f'验证码已发送，请{remaining}秒后再试', RESPONSE_BAD_REQUEST)

    ip_send_count = cache.get(ip_key, 0)
    if ip_send_count >= 10:
        return error_response('今日发送次数已达上限，请明天再试', RESPONSE_BAD_REQUEST)

    code = ''.join([str(random.randint(0, 9)) for _ in range(6)])
    print(f"短信发送给 {phone}：{code}")

    cache.set(cache_key, code, 600)
    cache.set(ip_key, ip_send_count + 1, timeout=24 * 3600)

    logger.info(f"向手机号 {phone} 发送注册验证码")
    return success_response('发送成功')


def random_color():
    """生成随机颜色"""
    return random.randint(0, 255), random.randint(0, 255), random.randint(0, 255)


@require_http_methods(["GET"])
def yzm_img(request):
    """生成验证码图片"""
    img_obj = Image.new('RGB', (350, 38), random_color())
    img_draw = ImageDraw.Draw(img_obj)

    try:
        img_font = ImageFont.truetype('static/fonts/CASTELAR.TTF', size=25)
    except:
        img_font = ImageFont.load_default()

    code = ''
    for i in range(4):
        random_low = chr(random.randint(97, 122))
        random_high = chr(random.randint(65, 90))
        random_num = str(random.randint(0, 9))
        random_char = random.choice([random_low, random_high, random_num])
        img_draw.text((80 + 40 * i, 3), random_char, random_color(), img_font)
        code += random_char

    for _ in range(6):
        x1 = random.randint(0, 300)
        y1 = random.randint(0, 30)
        x2 = random.randint(0, 350)
        y2 = random.randint(0, 38)
        img_draw.line([(x1, y1), (x2, y2)])

    request.session['code'] = code.upper()
    bytes_img = BytesIO()
    img_obj.save(bytes_img, 'png')
    return HttpResponse(bytes_img.getvalue(), content_type='image/png')


class login_view(View):
    def get(self, request):
        token = request.COOKIES.get('user_token')
        user = check_token(token) if token else None
        return render(request, "login.html",{"user": user})

    def post(self, request):
        phone = request.POST.get('phone')
        password = request.POST.get('password')
        yzm_img_input = request.POST.get('img_yzm', '').upper()
        session_code = request.session.get('code', '').upper()

        if not session_code or session_code != yzm_img_input:
            return error_response('验证码错误', 301)

        if not phone or not password:
            return error_response('请填写手机号和密码', RESPONSE_BAD_REQUEST)

        try:
            user_obj = User.objects.get(phone=phone)
        except User.DoesNotExist:
            return error_response('手机号未注册', 10000)

        if not user_obj.check_password(password):
            return error_response('密码错误', 10001)

        token = create_token(user_obj)

        request.session.pop('code', None)

        data = {
            'login_url': '/',
            "code": RESPONSE_SUCCESS,
            "msg": "登录成功",
            "role": user_obj.role
        }

        response = JsonResponse(data)
        response.set_cookie(
            "user_token",
            token,
            max_age=7 * 24 * 3600,
            httponly=True
        )

        logger.info(f"用户 {phone} 登录成功")
        return response


def logout_view(request):
    from django.contrib.auth import logout
    logout(request)
    res = redirect('/')
    res.delete_cookie('user_token')
    return res


@login_required_token
def seller_view(request):
    user = request.user_token

    if user.role != 2:
        return redirect('/user/buyer')

    # 基础查询：预加载所有关联数据，避免N+1查询
    goods_list = Goods.objects.filter(
        seller=user
    ).prefetch_related(
        Prefetch('skus', queryset=GoodsSku.objects.order_by('id')),
        # ✅ 关键修复：强制按goods_spec.sort排序，确保所有SKU的规格顺序完全一致
        Prefetch('skus__sku_specs',
                 queryset=GoodsSkuSpec.objects.select_related('option', 'goods_spec__spec')
                 .order_by('goods_spec__sort')),
        Prefetch('skus__sku_specs__option__images', queryset=SpecOptionImage.objects.order_by('-is_default')),
        # ✅ 商品的规格也按sort排序，确保表头顺序正确
        Prefetch('goods_specs', queryset=GoodsSpec.objects.select_related('spec').order_by('sort'))
    ).order_by('-created_at')
    keyword = request.GET.get('keyword', '')
    status = request.GET.get('status', '')
    stock_status = request.GET.get('stock_status', '')

    # 1. 关键词搜索（主系列+子商品都参与）
    if keyword:
        goods_list = goods_list.filter(name__icontains=keyword)

    # ✅ 2. 商品状态筛选（完全重写，逻辑100%准确）
    if status == 'online':
        # 已上架：主系列自身上架 OR 子商品自身上架且有在线SKU
        goods_list = goods_list.filter(
            Q(is_online=True, parent__isnull=True) |
            Q(is_online=True, parent__isnull=False, skus__is_online=True)
        ).distinct()

    elif status == 'offline':
        # 已下架：主系列自身下架 OR 子商品自身下架 OR 子商品上架但无在线SKU
        goods_list = goods_list.exclude(
            Q(is_online=True, parent__isnull=True) |
            Q(is_online=True, parent__isnull=False, skus__is_online=True)
        ).distinct()

    # ✅ 3. 库存状态筛选（完全重写，只针对已上架的子商品）
    if stock_status == 'low':
        # 库存预警：已上架子商品 + 至少有一个在线SKU库存在1-10之间
        goods_list = goods_list.filter(
            is_online=True,
            parent__isnull=False,
            skus__is_online=True,
            skus__stock__lte=10,
            skus__stock__gt=0
        ).distinct()

    elif stock_status == 'empty':
        # 库存为0：已上架子商品 + 所有在线SKU库存都为0
        # 先找出所有有在线SKU且库存>0的子商品，然后取反
        has_stock_goods_ids = Goods.objects.filter(
            seller=user,
            is_online=True,
            parent__isnull=False,
            skus__is_online=True,
            skus__stock__gt=0
        ).values_list('id', flat=True).distinct()

        goods_list = goods_list.filter(
            is_online=True,
            parent__isnull=False,
            skus__is_online=True
        ).exclude(
            id__in=has_stock_goods_ids
        ).distinct()

    # ✅ 统计数据（和筛选逻辑保持完全一致）
    # 已上架商品数：仅统计真正可售的子商品
    online_goods_count = Goods.objects.filter(
        seller=user,
        is_online=True,
        parent__isnull=False,
        skus__is_online=True
    ).distinct().count()

    # 库存预警数：已上架子商品中，有在线SKU库存≤10且>0的数量
    low_stock_count = GoodsSku.objects.filter(
        goods__seller=user,
        goods__is_online=True,
        goods__parent__isnull=False,
        is_online=True,
        stock__lte=10,
        stock__gt=0
    ).count()

    # 累计销量：所有在线SKU的总销量
    total_sales = GoodsSku.objects.filter(
        goods__seller=user,
        goods__parent__isnull=False,
        is_online=True
    ).aggregate(total=Sum('sales'))['total'] or 0

    return render(request, 'seller_center.html', {
        'user': user,
        'goods_list': goods_list,
        'online_goods_count': online_goods_count,
        'low_stock_count': low_stock_count,
        'total_sales': total_sales,
        'keyword': keyword,
        'status': status,
        'stock_status': stock_status,
    })

# ==========================
# 买家中心（完全不用改！）
# ==========================
@login_required_token
def buyer_view(request):
    user = request.user_token

    if user.role != 1:
        return redirect('/user/seller')

    order_count = UserOrder.objects.filter(user=user).count()
    wait_pay_count = UserOrder.objects.filter(user=user, status=1).count()
    wait_send_count = UserOrder.objects.filter(user=user, status=2).count()
    wait_receive_count = UserOrder.objects.filter(user=user, status=3).count()
    completed_count = UserOrder.objects.filter(user=user, status=4).count()

    wait_comment_count = UserOrder.objects.filter(
        user=user, status=4, items__is_commented=False
    ).distinct().count()

    context = {
        'user': user,
        'address_count': UserAddress.objects.filter(user=user).count(),
        'order_count': order_count,
        'wait_pay_count': wait_pay_count,
        'wait_send_count': wait_send_count,
        'wait_receive_count': wait_receive_count,
        'completed_count': completed_count,
        'wait_comment_count': wait_comment_count,
        'coupon_count': 5,
        'favorite_count': GoodsCollect.objects.filter(user=user).count(),
        'cart_count': Cart.objects.filter(user=user).count(),
        'recent_orders': UserOrder.objects.filter(user=user).order_by('-create_time')[:3]
    }
    return render(request, 'buyer_center.html', context)

def admin_entry_view(request):
    """
    Admin 后台入口：检测是否为超级管理员
    - 是：直接跳转到 /admin/
    - 否：显示无权限页面
    """
    token = request.COOKIES.get('user_token')
    user = check_token(token)

    if user and user.is_superuser:
        return redirect('/admin/')

    return render(request, 'admin_no_permission.html',{'user':user})


class ChangePasswordView(APIView):
    def post(self, request):
        token = request.COOKIES.get('user_token')
        if not token:
            return Response({'code': 401, 'msg': '请先登录'}, status=status.HTTP_401_UNAUTHORIZED)
        user = check_token(token)
        if not user:
            return Response({'code': 401, 'msg': '登录已过期'}, status=status.HTTP_401_UNAUTHORIZED)

        serializer = ChangePasswordSerializer(data=request.data)
        if not serializer.is_valid():
            errors = {}
            for field, msgs in serializer.errors.items():
                errors[field] = msgs[0] if isinstance(msgs, list) else msgs
            return Response({'code': 400, 'msg': errors}, status=status.HTTP_400_BAD_REQUEST)

        phone_mid = serializer.validated_data['phone_mid']
        code_input = serializer.validated_data['code']
        new_password = serializer.validated_data['new_password']

        user_phone = user.phone
        if not user_phone or not PHONE_PATTERN.match(user_phone):
            return Response({'code': 400, 'msg': '用户手机号异常'}, status=status.HTTP_400_BAD_REQUEST)

        expected_phone = f"{user_phone[:3]}{phone_mid}{user_phone[-4:]}"
        if expected_phone != user_phone:
            return Response({'code': 400, 'msg': '请填写正确的手机号'}, status=status.HTTP_400_BAD_REQUEST)

        cache_key = f'change_pwd_{user_phone}'
        session_code = cache.get(cache_key)
        if not session_code:
            return Response({'code': 400, 'msg': '验证码已过期，请重新获取'}, status=status.HTTP_400_BAD_REQUEST)
        if session_code != code_input:
            return Response({'code': 400, 'msg': '验证码错误'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user.set_password(new_password)
            user.save()
            cache.delete(cache_key)
            logger.info(f"用户 {user_phone} 成功修改密码")
            return Response({'code': 0, 'msg': '修改成功'})
        except Exception as e:
            logger.error(f"用户 {user_phone} 修改密码失败: {str(e)}")
            return Response({'code': 500, 'msg': '修改失败，请稍后重试'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)



class SendChangePwdCodeView(APIView):
    def post(self, request):
        token = request.COOKIES.get('user_token')
        if not token:
            return Response({'code': 401, 'msg': '请先登录'}, status=status.HTTP_401_UNAUTHORIZED)
        user = check_token(token)
        if not user:
            return Response({'code': 401, 'msg': '登录已过期'}, status=status.HTTP_401_UNAUTHORIZED)

        serializer = SendChangePwdCodeSerializer(data=request.data)
        if not serializer.is_valid():
            errors = {}
            for field, msgs in serializer.errors.items():
                errors[field] = msgs[0] if isinstance(msgs, list) else msgs
            return Response({'code': 400, 'msg': errors}, status=status.HTTP_400_BAD_REQUEST)

        phone_mid = serializer.validated_data['phone_mid']

        user_phone = user.phone
        if not user_phone or not PHONE_PATTERN.match(user_phone):
            return Response({'code': 400, 'msg': '用户手机号异常'}, status=status.HTTP_400_BAD_REQUEST)

        expected_phone = f"{user_phone[:3]}{phone_mid}{user_phone[-4:]}"
        if expected_phone != user_phone:
            return Response({'code': 400, 'msg': '请填写正确的手机号'}, status=status.HTTP_400_BAD_REQUEST)

        cache_key = f'change_pwd_{user_phone}'
        if cache.get(cache_key):
            remaining_time = cache.ttl(cache_key)
            return Response({'code': 400, 'msg': f'验证码已发送，请{remaining_time}秒后再试'}, status=status.HTTP_400_BAD_REQUEST)

        ip_key = f'change_pwd_ip_{request.META.get("REMOTE_ADDR", "")}'
        ip_send_count = cache.get(ip_key, 0)
        if ip_send_count >= 10:
            return Response({'code': 400, 'msg': '今日发送次数已达上限，请明天再试'}, status=status.HTTP_400_BAD_REQUEST)

        code = ''.join([str(random.randint(0, 9)) for _ in range(4)])
        cache.set(cache_key, code, timeout=300)
        cache.set(ip_key, ip_send_count + 1, timeout=24 * 3600)

        print(f"修改密码验证码发送给 {user_phone}：{code}")
        logger.info(f"向用户 {user_phone} 发送修改密码验证码")
        return Response({'code': 0, 'msg': '验证码已发送'})


class SendResetPwdCodeView(APIView):
    def post(self, request):
        serializer = SendResetPwdCodeSerializer(data=request.data)
        if not serializer.is_valid():
            errors = {}
            for field, msgs in serializer.errors.items():
                errors[field] = msgs[0] if isinstance(msgs, list) else msgs
            return Response({'code': 400, 'msg': errors}, status=status.HTTP_400_BAD_REQUEST)

        phone = serializer.validated_data['phone']

        cache_key = f'reset_pwd_{phone}'
        if cache.get(cache_key):
            remaining_time = cache.ttl(cache_key)
            return Response({'code': 400, 'msg': f'验证码已发送，请{remaining_time}秒后再试'}, status=status.HTTP_400_BAD_REQUEST)

        ip_key = f'reset_pwd_ip_{request.META.get("REMOTE_ADDR", "")}'
        ip_send_count = cache.get(ip_key, 0)
        if ip_send_count >= 10:
            return Response({'code': 400, 'msg': '今日发送次数已达上限，请明天再试'}, status=status.HTTP_400_BAD_REQUEST)

        code = ''.join([str(random.randint(0, 9)) for _ in range(6)])
        cache.set(cache_key, code, timeout=300)
        cache.set(ip_key, ip_send_count + 1, timeout=24 * 3600)

        print(f"找回密码验证码发送给 {phone}：{code}")
        logger.info(f"向手机号 {phone} 发送找回密码验证码")
        return Response({'code': 0, 'msg': '验证码已发送'})


class ResetPasswordView(APIView):
    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        if not serializer.is_valid():
            errors = {}
            for field, msgs in serializer.errors.items():
                errors[field] = msgs[0] if isinstance(msgs, list) else msgs
            return Response({'code': 400, 'msg': errors}, status=status.HTTP_400_BAD_REQUEST)

        phone = serializer.validated_data['phone']
        code_input = serializer.validated_data['code']
        new_password = serializer.validated_data['new_password']

        try:
            user = User.objects.get(phone=phone)
        except User.DoesNotExist:
            return Response({'code': 400, 'msg': '该手机号未注册'}, status=status.HTTP_400_BAD_REQUEST)

        cache_key = f'reset_pwd_{phone}'
        session_code = cache.get(cache_key)
        if not session_code:
            return Response({'code': 400, 'msg': '验证码已过期，请重新获取'}, status=status.HTTP_400_BAD_REQUEST)
        if session_code != code_input:
            return Response({'code': 400, 'msg': '验证码错误'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user.set_password(new_password)
            user.save()
            cache.delete(cache_key)
            logger.info(f"用户 {phone} 成功重置密码")
            return Response({'code': 0, 'msg': '密码重置成功'})
        except Exception as e:
            logger.error(f"用户 {phone} 重置密码失败: {str(e)}")
            return Response({'code': 500, 'msg': '重置失败，请稍后重试'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@method_decorator(login_required_token, name='get')
class UserAddressView(View):
    """收货地址管理"""

    def get(self, request):
        user = request.user_token
        addr_list = UserAddress.objects.filter(user=user).order_by('-is_default', '-create_time')
        return render(request, 'user_address.html', {
            'addr_list': addr_list,
            'user':user
        })


@method_decorator(login_required_json, name='post')
class UserAddressAddView(View):
    """新增地址"""

    @transaction.atomic
    def post(self, request):
        user = request.user_token

        receiver = request.POST.get('receiver', '').strip()
        phone = request.POST.get('phone', '').strip()
        province = request.POST.get('province', '').strip()
        city = request.POST.get('city', '').strip()
        district = request.POST.get('district', '').strip()
        detail = request.POST.get('detail', '').strip()
        is_default = bool(request.POST.get('is_default'))

        if not all([receiver, phone, province, city, district, detail]):
            return error_response('请填写完整信息', RESPONSE_BAD_REQUEST)

        if not PHONE_PATTERN.match(phone):
            return error_response('手机号格式错误', RESPONSE_BAD_REQUEST)

        if is_default:
            UserAddress.objects.filter(user=user, is_default=True).update(is_default=False)

        UserAddress.objects.create(
            user=user,
            receiver=receiver,
            phone=phone,
            province=province,
            city=city,
            district=district,
            detail=detail,
            is_default=is_default
        )
        return success_response('添加成功')


@method_decorator(login_required_json, name='post')
class UserAddressEditView(View):
    """编辑地址"""

    @transaction.atomic
    def post(self, request):
        user = request.user_token

        addr_id = request.POST.get('addr_id')
        receiver = request.POST.get('receiver', '').strip()
        phone = request.POST.get('phone', '').strip()
        province = request.POST.get('province', '').strip()
        city = request.POST.get('city', '').strip()
        district = request.POST.get('district', '').strip()
        detail = request.POST.get('detail', '').strip()
        is_default = bool(request.POST.get('is_default'))

        try:
            addr = UserAddress.objects.get(id=addr_id, user=user)
        except UserAddress.DoesNotExist:
            return error_response('地址不存在', RESPONSE_NOT_FOUND)

        if is_default:
            UserAddress.objects.filter(user=user, is_default=True).update(is_default=False)

        addr.receiver = receiver
        addr.phone = phone
        addr.province = province
        addr.city = city
        addr.district = district
        addr.detail = detail
        addr.is_default = is_default
        addr.save()

        return success_response('修改成功')


@method_decorator(login_required_json, name='post')
class UserAddressDefaultView(View):
    """设为默认"""

    def post(self, request):
        user = request.user_token
        addr_id = request.POST.get('addr_id')

        if not addr_id:
            return error_response('参数错误', RESPONSE_BAD_REQUEST)

        try:
            with transaction.atomic():
                UserAddress.objects.filter(user=user, is_default=True).update(is_default=False)
                addr = UserAddress.objects.get(id=addr_id, user=user)
                addr.is_default = True
                addr.save()
                return success_response('默认地址设置成功')
        except Exception:
            return error_response('操作失败', RESPONSE_BAD_REQUEST)


@method_decorator(login_required_json, name='post')
class UserAddressDeleteView(View):
    """删除地址"""

    def post(self, request):
        user = request.user_token
        addr_id = request.POST.get('addr_id')

        if not addr_id:
            return error_response('参数错误', RESPONSE_BAD_REQUEST)

        try:
            addr = UserAddress.objects.get(id=addr_id, user=user)
            addr.delete()
            return success_response('删除成功')
        except UserAddress.DoesNotExist:
            return error_response('地址不存在', RESPONSE_NOT_FOUND)


# ======================
# 收藏模块（完美版）
# ======================

@method_decorator(login_required_token, name='get')
class CollectListView(View):
    def get(self, request):
        user = request.user_token
        collects = GoodsCollect.objects.filter(user=user).select_related('goods').order_by('-create_time')
        return render(request, 'mycollect.html', {
            'collect_list': collects,
            'user':user

        })


@method_decorator(login_required_json, name='post')
class GoodsCollectView(View):
    def post(self, request):
        user = request.user_token
        goods_id = request.POST.get('goods_id')

        if not goods_id:
            return error_response('参数错误', RESPONSE_BAD_REQUEST)

        goods = get_object_or_404(Goods, id=goods_id)
        collect = GoodsCollect.objects.filter(user=user, goods=goods)

        if collect.exists():
            collect.delete()
            return JsonResponse({"code": 0, "type": "cancel", "msg": "取消收藏成功"})
        else:
            GoodsCollect.objects.create(user=user, goods=goods)
            return JsonResponse({"code": 0, "type": "add", "msg": "⭐收藏成功"})


@method_decorator(login_required_json, name='post')
class CollectRemoveView(View):
    def post(self, request):
        user = request.user_token

        # 支持 JSON 和表单两种格式
        if request.content_type == 'application/json':
            data = json.loads(request.body)
            goods_id = data.get('goods_id')
        else:
            goods_id = request.POST.get('goods_id')

        if not goods_id:
            return error_response('参数错误', RESPONSE_BAD_REQUEST)

        try:
            goods = Goods.objects.get(id=goods_id)
        except Goods.DoesNotExist:
            return error_response('商品不存在', RESPONSE_NOT_FOUND)

        GoodsCollect.objects.filter(user=user, goods=goods).delete()
        return success_response('移除成功')
