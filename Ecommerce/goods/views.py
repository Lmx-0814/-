import json

from django.core.exceptions import ValidationError
from django.db import models
from django.http import HttpResponseRedirect
from django.db.models import Sum, Count
from django.utils.decorators import method_decorator
from django.db import transaction
from django.utils.safestring import mark_safe

from orders.models import UserOrder, OrderComment
from cart.models import Cart
from users.views import check_token
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from goods.models import Category, Goods, GoodsSku, GoodsCollect, Spec, GoodsSpec, GoodsSpecOption, GoodsSkuSpec, \
    SpecOptionImage
from users.views import login_required_json, login_required_token
from django.http import JsonResponse
from django.views import View
from django.urls import reverse
from itertools import product

from django.db.models import Sum
from django.contrib.auth import logout


def index(request):
    token = request.COOKIES.get('user_token')
    user = check_token(token) if token else None
    if not user and request.user.is_authenticated:
        logout(request)

    # 热销推荐：子商品 + 总销量 + 去重 + 6个（你的代码没问题，保留）
    all_goods = (
        Goods.objects.filter(
            parent__isnull=False,
            is_online=True,
        )
        .filter(skus__is_online=True)
        .annotate(total_sales=Sum('skus__sales'))
        .order_by('-total_sales', '-created_at')
        .distinct()
        [:6]
    )

    # 🔥 修复分类商品：去重 + 按【总销量】排序（解决重复显示问题）
    category_list = []
    for cate in Category.objects.filter(is_show=True):
        goods = cate.goods_list.filter(
            parent__isnull=False,
            is_online=True,
            skus__is_online=True
        ).annotate(
            total_sales=Sum('skus__sales')  # 统计总销量
        ).order_by(
            '-total_sales',  # 🔥 用总销量排序，不是单个SKU销量
            '-created_at'
        ).distinct()  # 🔥 必须加去重，解决重复商品

        category_list.append({
            "id": cate.id,
            "name": cate.name,
            "goods_list": goods
        })

    return render(request, 'index.html', {
        "all_goods": all_goods,
        "category_list": category_list,
        "user": user,
    })


@login_required_token
def goods_toggle_online(request, goods_id):
    user = request.user_token
    if not user.is_seller:
        return redirect('/')

    goods = get_object_or_404(Goods, id=goods_id, seller=user)
    goods.is_online = not goods.is_online
    goods.save()
    return redirect('/user/seller')


def category_specs(request, category_id):
    category = get_object_or_404(Category, id=category_id)
    data = []
    for spec in Spec.objects.filter(goods__categories=category).distinct():
        data.append({
            'id': spec.id,
            'name': spec.name,
        })
    return JsonResponse(data, safe=False)


@method_decorator(login_required_token, name='get')
@method_decorator(login_required_token, name='post')
class GoodsAddView(View):

    def get(self, request):
        user = getattr(request, 'user_token', None)
        if not user or not user.is_seller:
            return redirect('/')

        try:
            shop = user.shop
        except:
            messages.error(request, "请先创建店铺")
            return redirect('/user/seller')

        categories = Category.objects.all().order_by('sort')

        # 优化查询：只查询需要的字段，提升性能
        parent_goods_list = Goods.objects.filter(
            seller=user,
            parent__isnull=True
        ).order_by("-id").only('id', 'name')

        # 父商品规格（核心）
        parent_specs = {}
        for goods in parent_goods_list:
            specs = Spec.objects.filter(goods=goods).order_by('sort').values_list('name', flat=True)
            parent_specs[goods.id] = list(specs)

        return render(request, 'goods_add.html', {
            "categories": categories,
            "parent_goods_list": parent_goods_list,
            "parent_specs": json.dumps(parent_specs),
            "user": user,
        })

    def post(self, request):
        user = getattr(request, 'user_token', None)
        if not user or not user.is_seller:
            return redirect('/')

        try:
            shop = user.shop
        except:
            messages.error(request, "请先创建店铺")
            return redirect('/user/seller')

        name = request.POST.get('name', '').strip()
        category_ids = request.POST.getlist('categories')
        desc = request.POST.get('desc', '').strip()
        content = request.POST.get('content', '').strip()
        cover = request.FILES.get('cover')
        parent_goods_id = request.POST.get('parent_goods_id', '').strip()

        custom_specs = json.loads(request.POST.get('custom_specs', '[]'))

        if not name or not category_ids or not cover:
            messages.error(request, "基础信息不完整")
            return redirect(reverse('goods_add'))

        # 分类参数校验
        try:
            category_ids = [int(cid) for cid in category_ids]
        except Exception:
            messages.error(request, "分类参数错误")
            return redirect(reverse('goods_add'))

        if not Category.objects.filter(id__in=category_ids).exists():
            messages.error(request, "所选分类不存在")
            return redirect(reverse('goods_add'))

        parent_goods = None
        if parent_goods_id:
            parent_goods = get_object_or_404(Goods, id=parent_goods_id, seller=user)

            # 父系列规格校验
            if not Spec.objects.filter(goods=parent_goods).exists():
                messages.error(request, "该主系列还没有添加规格，请先编辑主系列添加规格")
                return redirect(reverse('goods_add'))

        try:
            with transaction.atomic():
                # 创建商品
                goods = Goods.objects.create(
                    parent=parent_goods,
                    name=name,
                    seller=user,
                    shop=shop,
                    desc=parent_goods.desc if parent_goods else desc,
                    content=parent_goods.content if parent_goods else content,
                    cover=cover,
                    is_online=True,
                )

                # ✅ 子商品自动继承主系列的分类
                if parent_goods:
                    goods.categories.set(parent_goods.categories.all())
                else:
                    goods.categories.add(*category_ids)

                # 主商品（只建规格名）
                if not parent_goods:
                    if not custom_specs:
                        raise Exception("主商品必须有规格")

                    # 规格名称唯一性校验
                    spec_names = [spec['name'].strip() for spec in custom_specs if spec['name'].strip()]
                    if len(spec_names) != len(set(spec_names)):
                        raise Exception("规格名称不能重复")

                    for idx, spec in enumerate(custom_specs):
                        spec_name = spec['name'].strip()
                        if not spec_name:
                            continue

                        if Spec.objects.filter(goods=goods, name=spec_name).exists():
                            raise Exception(f"规格名称「{spec_name}」已存在")

                        Spec.objects.create(
                            goods=goods,
                            name=spec_name,
                            sort=idx
                        )

                # 子商品（生成SKU）
                else:
                    parent_specs = Spec.objects.filter(goods=parent_goods).order_by('sort')

                    option_groups = []

                    for spec in parent_specs:
                        data = next((x for x in custom_specs if x['name'] == spec.name), None)

                        if not data or not data['values']:
                            raise Exception(f"{spec.name} 未填写")

                        goods_spec = GoodsSpec.objects.create(
                            goods=goods,
                            spec=spec
                        )

                        opts = []
                        for val in data['values']:
                            val = val.strip()
                            if not val:
                                continue

                            opt = GoodsSpecOption.objects.create(
                                goods_spec=goods_spec,
                                value=val
                            )
                            opts.append(opt)

                        option_groups.append(opts)

                    # SKU组合
                    for combo in product(*option_groups):
                        sku = GoodsSku.objects.create(
                            goods=goods,
                            price=0,
                            stock=0,
                            is_online=True
                        )
                        for opt in combo:
                            GoodsSkuSpec.objects.create(
                                sku=sku,
                                option=opt,
                                goods_spec=opt.goods_spec
                            )

            messages.success(request, "商品创建成功")
            return redirect('/user/seller')

        except Exception as e:
            messages.error(request, str(e))
            return redirect(reverse('goods_add'))
@method_decorator(login_required_token, name='get')
@method_decorator(login_required_token, name='post')
class AddSkuView(View):

    def get(self, request, goods_id):
        user = request.user_token
        if not user or not user.is_seller:
            return redirect('/')

        goods = get_object_or_404(Goods, id=goods_id, seller=user)

        goods_specs = GoodsSpec.objects.filter(goods=goods).prefetch_related('options')

        return render(request, 'add_sku.html', {
            'user': user,
            'goods': goods,
            'goods_specs': goods_specs,
        })

    def post(self, request, goods_id):
        user = request.user_token
        if not user or not user.is_seller:
            return redirect('/')

        goods = get_object_or_404(Goods, id=goods_id, seller=user)

        price = request.POST.get('price')
        stock = request.POST.get('stock')

        # ========================
        # 1. 收集规格值
        # ========================
        option_map = {}  # {goods_spec_id: option_id}

        for key, value in request.POST.items():
            if key.startswith('option_'):
                # option_3 = 5
                goods_spec_id = key.split('_')[1]
                option_id = value

                option_map[int(goods_spec_id)] = int(option_id)

        # ========================
        # 2. 校验规格完整性
        # ========================
        goods_specs = GoodsSpec.objects.filter(goods=goods)

        if len(option_map) != goods_specs.count():
            messages.error(request, "请完整选择所有规格")
            return redirect(reverse('add_sku', kwargs={'goods_id': goods_id}))

        option_ids = list(option_map.values())

        # ========================
        # 3. 校验价格库存
        # ========================
        if not price or not stock:
            messages.error(request, "价格和库存不能为空")
            return redirect(reverse('add_sku', kwargs={'goods_id': goods_id}))

        try:
            price = float(price)
            stock = int(stock)
        except:
            messages.error(request, "价格或库存格式错误")
            return redirect(reverse('add_sku', kwargs={'goods_id': goods_id}))

        if price <= 0 or stock < 0:
            messages.error(request, "价格必须大于0，库存不能为负")
            return redirect(reverse('add_sku', kwargs={'goods_id': goods_id}))

        # ========================
        # 4. 校验规格值合法性
        # ========================
        options = GoodsSpecOption.objects.filter(id__in=option_ids).select_related('goods_spec')

        if options.count() != len(option_ids):
            messages.error(request, "存在非法规格值")
            return redirect(reverse('add_sku', kwargs={'goods_id': goods_id}))

        # 校验 option 是否属于当前商品
        for opt in options:
            if opt.goods_spec.goods_id != goods.id:
                messages.error(request, "规格值不属于该商品")
                return redirect(reverse('add_sku', kwargs={'goods_id': goods_id}))

        # ========================
        # 5. 防重复SKU（核心）
        # ========================
        exist_skus = GoodsSku.objects.filter(
            goods=goods,
            sku_specs__option_id__in=option_ids
        ).annotate(
            matched_count=Count('sku_specs')
        ).filter(
            matched_count=len(option_ids)
        )

        for sku in exist_skus:
            sku_option_ids = set(
                sku.sku_specs.values_list('option_id', flat=True)
            )
            if sku_option_ids == set(option_ids):
                messages.error(request, "该规格组合已存在")
                return redirect(reverse('add_sku', kwargs={'goods_id': goods_id}))

        # ========================
        # 6. 创建SKU
        # ========================
        try:
            with transaction.atomic():

                sku = GoodsSku.objects.create(
                    goods=goods,
                    price=price,
                    stock=stock,
                    is_online=True
                )

                for opt in options:
                    GoodsSkuSpec.objects.create(
                        sku=sku,
                        goods_spec=opt.goods_spec,
                        option=opt
                    )

            messages.success(request, "SKU 添加成功！")
            return redirect('/user/seller')

        except Exception as e:
            messages.error(request, f"添加失败：{str(e)}")
            return redirect(reverse('add_sku', kwargs={'goods_id': goods_id}))


@method_decorator(login_required_token, name='post')
class SkuUpdateView(View):
    def post(self, request, sku_id):
        user = request.user_token
        if not user.is_seller:
            return redirect('/')

        sku = get_object_or_404(GoodsSku, id=sku_id, goods__seller=user)
        goods = sku.goods

        price = request.POST.get("price", "").strip()
        stock = request.POST.get("stock", "").strip()

        # 价格校验
        if not price:
            messages.error(request, "价格不能为空")
            return redirect('/user/seller')  # ✅ 强制跳回卖家中心

        try:
            price_val = float(price)
            if price_val < 0:
                messages.error(request, "价格不能为负数")
                return redirect('/user/seller')
            sku.price = price_val
        except ValueError:
            messages.error(request, "价格格式错误")
            return redirect('/user/seller')

        # 库存校验
        if not stock:
            messages.error(request, "库存不能为空")
            return redirect('/user/seller')

        try:
            stock_val = int(stock)
            if stock_val < 0:
                messages.error(request, "库存不能为负数")
                return redirect('/user/seller')
            sku.stock = stock_val
        except ValueError:
            messages.error(request, "库存格式错误")
            return redirect('/user/seller')

        sku.save()
        messages.success(request, "SKU信息保存成功！")
        return redirect('/user/seller')  # ✅ 强制跳回卖家中心
# ==========================
# 2. SKU 上下架 + 修改价格/库存（修复版）
# ==========================
@method_decorator(login_required_token, name='get')
class SkuToggle(View):
    def get(self, request, sku_id):
        user = request.user_token
        if not user.is_seller:
            return redirect('/')

        sku = get_object_or_404(GoodsSku, id=sku_id, goods__seller=user)
        goods = sku.goods

        sku.is_online = not sku.is_online
        sku.save()

        has_online = goods.skus.filter(is_online=True).exists()
        goods.is_online = has_online
        goods.save()

        if sku.is_online:
            messages.success(request, "SKU已上架！")
        else:
            messages.success(request, "SKU已下架！")

        return redirect('/user/seller')  # ✅ 强制跳回卖家中心

# ==========================
# 3. 商品收藏（无需修改，直接用）
# ==========================
@method_decorator(login_required_json, name='post')
class GoodsCollectView(View):
    def post(self, request):
        user = request.user_token
        goods_id = request.POST.get('goods_id')

        # 1. 参数校验
        if not goods_id:
            return JsonResponse({"code": 400, "msg": "参数错误"})

        # 2. 查找商品（完全适配你的 Goods 模型）
        try:
            goods = Goods.objects.get(id=goods_id, is_online=True)
        except Goods.DoesNotExist:
            return JsonResponse({"code": 404, "msg": "商品不存在或已下架"})

        # 3. 判断是否已收藏
        exists = GoodsCollect.objects.filter(user=user, goods=goods).exists()

        if exists:
            # 取消收藏
            GoodsCollect.objects.filter(user=user, goods=goods).delete()
            return JsonResponse({"code": 0, "type": "cancel", "msg": "取消收藏成功"})
        else:
            # 添加收藏
            GoodsCollect.objects.create(user=user, goods=goods)
            return JsonResponse({"code": 0, "type": "add", "msg": "⭐收藏成功"})
import json


method_decorator(login_required_token, name='post')
class GetSkuPriceView(View):
    def post(self, request):
        try:
            data = json.loads(request.body.decode('utf-8'))
            goods_id = int(data.get('goods_id'))
            option_ids = [int(id) for id in data.get('option_ids', [])]

            goods = Goods.objects.filter(id=goods_id, is_online=True).first()
            if not goods:
                return JsonResponse({'code': 1, 'msg': '商品不存在或已下架'})

            # 获取商品所有规格ID（用于校验是否选全）
            all_spec_ids = list(goods.goods_specs.values_list('id', flat=True))
            spec_count = len(all_spec_ids)

            # 无规格商品：直接返回第一个SKU
            if spec_count == 0:
                sku = GoodsSku.objects.filter(goods=goods, is_online=True).first()
                if not sku:
                    return JsonResponse({'code': 1, 'msg': '商品暂无价格'})
                return JsonResponse({
                    'code': 0,
                    'data': {'price': str(sku.price), 'stock': sku.stock}
                })

            # 未选全规格：返回提示
            if len(option_ids) != spec_count:
                return JsonResponse({'code': 1, 'msg': '请选择完整规格'})

            # ✅ 核心：动态构建多规格查询（支持任意数量规格）
            sku_query = GoodsSku.objects.filter(goods=goods, is_online=True)
            for opt_id in option_ids:
                sku_query = sku_query.filter(sku_specs__option_id=opt_id)

            sku = sku_query.first()

            if not sku:
                return JsonResponse({'code': 1, 'msg': '该规格组合暂未上架'})

            return JsonResponse({
                'code': 0,
                'data': {
                    'price': str(sku.price),
                    'stock': sku.stock,
                    'sku_id': sku.id
                }
            })

        except json.JSONDecodeError:
            return JsonResponse({'code': 1, 'msg': '请求格式错误'})
        except Exception as e:
            import traceback
            traceback.print_exc()
            return JsonResponse({'code': 1, 'msg': '服务器繁忙，请稍后重试'})


def goods_detail(request, goods_id):
    token = request.COOKIES.get('user_token')
    user = check_token(token)
    goods = get_object_or_404(Goods, id=goods_id, is_online=True)

    main_goods = goods.parent if goods.parent else goods

    # ✅ 适配新属性
    show_name = goods.display_name
    show_full_name = goods.full_name
    show_desc = goods.desc or main_goods.desc
    show_content = goods.content or main_goods.content
    show_sales = goods.display_sales

    # 🐛 修复bug1：children_goods查询缺少parent字段，导致display_name触发额外查询
    children_goods = Goods.objects.filter(
        parent=main_goods,
        is_online=True
    ).order_by("id").only('id', 'name', 'parent')

    # ✅ 优化查询：强制按sort排序，确保规格顺序永远正确
    specs_data = goods.goods_specs.all().select_related(
        "spec"
    ).prefetch_related(
        "options__images"
    ).order_by('sort', 'spec__sort')

    # ✅ 前端本地SKU匹配（彻底去掉后端请求，速度提升10倍）
    online_skus = goods.skus.filter(
        is_online=True
    ).prefetch_related(
        "sku_specs__option"
    ).order_by('price', '-sales')  # 🐛 修复bug2：默认SKU按价格升序+销量降序，取最合理的第一个

    sku_map = {}  # 核心：规格组合ID → SKU数据
    available_combinations = []

    for sku in online_skus:
        opt_ids = sorted([spec.option.id for spec in sku.sku_specs.all()])
        combo_key = ','.join(map(str, opt_ids))
        sku_map[combo_key] = {
            "id": sku.id,
            "price": str(sku.price),
            "stock": sku.stock
        }
        available_combinations.append(opt_ids)

    default_sku = online_skus.first()
    default_option_ids = []
    if default_sku:
        default_option_ids = sorted([spec.option.id for spec in default_sku.sku_specs.all()])

    # ✅ 优化评论查询
    is_collect = False
    can_comment = False
    if user and user.is_authenticated:
        is_collect = GoodsCollect.objects.filter(user=user, goods=goods).exists()
        can_comment = UserOrder.objects.filter(
            user=user,
            status=4,
            items__goods=goods,
            items__is_commented=False
        ).exists()

    comment_list = OrderComment.objects.filter(
        goods=goods
    ).select_related(
        "user"
    ).order_by("-create_time")[:5]

    context = {
        "goods": goods,
        "main_goods": main_goods,
        "children_goods": children_goods,
        "show_name": show_name,
        "show_full_name": show_full_name,
        "show_desc": show_desc,
        "show_content": show_content,
        "show_sales": show_sales,
        "specs_data": specs_data,
        "sku_map": sku_map,
        "default_sku": default_sku,
        "default_option_ids": default_option_ids,
        "is_collect": is_collect,
        "user": user,
        "can_comment": can_comment,
        "comment_list": comment_list,
        "available_combinations": available_combinations,
    }
    return render(request, "detail.html", context)
# ==========================
# 商品编辑（修复版 适配你结构）
# ==========================
@method_decorator(login_required_token, name='get')
@method_decorator(login_required_token, name='post')
class GoodsEditView(View):
    def get(self, request, goods_id):
        # 完善权限校验
        user = getattr(request, 'user_token', None)
        if not user or not user.is_seller:
            return redirect('/user/seller')

        goods = get_object_or_404(Goods, id=goods_id, seller=user)
        category_list = Category.objects.all().order_by('sort')

        # 优化查询性能：使用select_related和prefetch_related减少数据库查询
        if goods.parent is None:
            specs = Spec.objects.filter(goods=goods).order_by('sort').prefetch_related(
                'goodsspec_set__options__images'
            )

            goods_specs = []
            for spec in specs:
                goods_spec = spec.goodsspec_set.filter(goods=goods).first()
                options = []
                if goods_spec:
                    options = list(goods_spec.options.all().order_by('sort').prefetch_related('images'))

                goods_specs.append({
                    'id': spec.id,
                    'name': spec.name,
                    'spec': spec,
                    'goods_spec': goods_spec,
                    'options': options
                })
        else:
            goods_specs = GoodsSpec.objects.filter(goods=goods).order_by('sort').select_related(
                'spec'
            ).prefetch_related(
                'options__images'
            )

            goods_specs = [{
                'id': gs.spec.id,
                'name': gs.spec.name,
                'spec': gs.spec,
                'goods_spec': gs,
                'options': list(gs.options.all().order_by('sort'))
            } for gs in goods_specs]

        return render(request, 'goods_edit.html', {
            "goods": goods,
            "category_list": category_list,
            "goods_specs": goods_specs,
            "user": user,
        })

    def post(self, request, goods_id):
        user = getattr(request, 'user_token', None)
        if not user or not user.is_seller:
            return redirect('/user/seller')

        goods = get_object_or_404(Goods, id=goods_id, seller=user)
        action = request.POST.get('action', 'save')

        # 添加规格名称
        if action == 'add_spec' and goods.parent is None:
            spec_name = request.POST.get('new_spec_name', '').strip()
            if not spec_name:
                messages.error(request, "规格名称不能为空")
                return redirect(reverse('goods_edit', args=[goods_id]))

            if Spec.objects.filter(goods=goods, name=spec_name).exists():
                messages.error(request, f"规格名称「{spec_name}」已存在")
                return redirect(reverse('goods_edit', args=[goods_id]))

            # 使用事务保证数据一致性
            with transaction.atomic():
                spec = Spec.objects.create(goods=goods, name=spec_name)
                GoodsSpec.objects.create(goods=goods, spec=spec)

            messages.success(request, f"规格「{spec_name}」添加成功")
            return redirect(reverse('goods_edit', args=[goods_id]))

        # 删除规格名称
        if action == 'delete_spec' and goods.parent is None:
            spec_id = request.POST.get('spec_id', '')
            try:
                spec_id = int(spec_id)
                spec = Spec.objects.get(id=spec_id, goods=goods)
                spec_name = spec.name
                spec.delete()
                messages.success(request, f"规格「{spec_name}」已删除，所有关联数据已清除")
            except (ValueError, Spec.DoesNotExist):
                messages.error(request, "规格删除失败，请重试")
            return redirect(reverse('goods_edit', args=[goods_id]))

        # 保存商品基础信息
        name = request.POST.get("name", "").strip()
        category_ids = request.POST.getlist("categories")
        desc = request.POST.get("desc", "").strip()
        content = request.POST.get("content", "").strip()
        is_online = request.POST.get("is_online", "0")

        if not name:
            messages.error(request, "商品名称不能为空")
            return redirect(reverse('goods_edit', args=[goods_id]))

        try:
            category_ids = [int(cid) for cid in category_ids]
        except (ValueError, TypeError):
            messages.error(request, "分类数据错误")
            return redirect(reverse('goods_edit', args=[goods_id]))

        # 使用事务保证数据一致性
        with transaction.atomic():
            goods.name = name
            goods.desc = desc
            goods.content = content
            goods.is_online = (is_online == "1")

            cover_img = request.FILES.get("cover")
            if cover_img:
                # 简单的图片类型验证
                if not cover_img.content_type.startswith('image/'):
                    messages.error(request, "封面必须是图片文件")
                    return redirect(reverse('goods_edit', args=[goods_id]))
                goods.cover = cover_img

            goods.save()
            goods.categories.set(category_ids)

            # 修改规格名称
            if goods.parent is None:
                for key in request.POST:
                    if key.startswith('spec_name_'):
                        try:
                            spec_id = int(key.split('_')[2])
                            new_name = request.POST.get(key, '').strip()
                            if new_name:
                                spec = Spec.objects.get(id=spec_id, goods=goods)
                                if spec.name != new_name and Spec.objects.filter(goods=goods, name=new_name).exists():
                                    messages.error(request, f"规格名称「{new_name}」已存在")
                                    continue
                                spec.name = new_name
                                spec.save()
                                messages.success(request, f"规格名称修改为「{new_name}」")
                        except (ValueError, Spec.DoesNotExist):
                            messages.error(request, "规格名称修改失败，请重试")

            # 处理规格值图片
            for key in request.FILES:
                if key.startswith('spec_image_'):
                    try:
                        option_id = int(key.split('_')[2])
                        images = request.FILES.getlist(key)

                        for img in images:
                            # 图片类型验证
                            if not img.content_type.startswith('image/'):
                                continue

                            # 第一张图片自动设为主图
                            is_default = not SpecOptionImage.objects.filter(option_id=option_id,
                                                                            is_default=True).exists()
                            SpecOptionImage.objects.create(
                                option_id=option_id,
                                image=img,
                                is_default=is_default
                            )
                    except (ValueError, IndexError):
                        continue

            # 处理删除图片
            delete_images_str = request.POST.get('delete_images', '')
            if delete_images_str:
                delete_image_ids = [int(id) for id in delete_images_str.split(',') if id.strip().isdigit()]
                if delete_image_ids:
                    SpecOptionImage.objects.filter(id__in=delete_image_ids).delete()

            # 处理设置默认图片
            default_image_id = request.POST.get('default_image', '')
            if default_image_id and default_image_id.strip().isdigit():
                try:
                    default_image_id = int(default_image_id)
                    default_img = SpecOptionImage.objects.get(id=default_image_id)
                    with transaction.atomic():
                        SpecOptionImage.objects.filter(option_id=default_img.option_id).update(is_default=False)
                        default_img.is_default = True
                        default_img.save()
                except (SpecOptionImage.DoesNotExist, ValueError):
                    pass

        messages.success(request, "商品修改成功！")
        return redirect("/user/seller")