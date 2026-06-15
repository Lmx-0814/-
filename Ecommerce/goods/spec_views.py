"""
卖家规格管理视图
严格适配用户最新重构商品模型：
Spec → GoodsSpec → GoodsSpecOption → GoodsSku → GoodsSkuSpec
废弃旧 SpecOption
"""
from django.db import transaction
from goods.models import (
    GoodsSkuSpec
)

import json
from django.views import View
from django.http import JsonResponse
from django.utils.decorators import method_decorator
from users.views import login_required_json
from goods.models import Goods, GoodsSpec, GoodsSpecOption, Spec


# =========================
# 【核心接口】
# 获取当前商品 已添加的所有规格 + 规格值
# 前端实时展示用
# =========================
@method_decorator(login_required_json, name='dispatch')
class GoodsSpecPreviewView(View):
    def get(self, request):
        goods_id = request.GET.get('goods_id')
        if not goods_id:
            return JsonResponse({"code":400,"msg":"缺少商品ID"})

        try:
            goods = Goods.objects.get(id=goods_id, seller=request.user_token)
        except Goods.DoesNotExist:
            return JsonResponse({"code":403,"msg":"无权限"})

        # 获取该商品 所有规格
        goods_specs = GoodsSpec.objects.filter(goods=goods).select_related('spec')

        data = []
        for gs in goods_specs:
            spec = gs.spec
            options = GoodsSpecOption.objects.filter(goods_spec=gs)

            data.append({
                "spec_id": spec.id,
                "spec_name": spec.name,
                "options": [
                    {"id": opt.id, "value": opt.value}
                    for opt in options
                ]
            })

        return JsonResponse({"code":0,"data":data})
@method_decorator(login_required_json, name='dispatch')
class SpecManageView(View):
    """
    卖家规格管理
    GET  : 获取卖家自己 + 平台公共规格名
    POST : 新建卖家自定义规格名
    DELETE: 删除规格名
    """

    def get(self, request):
        user = request.user_token
        # 1. 卖家自己创建的规格名
        seller_specs = Spec.objects.filter(seller=user).order_by('sort', 'id')
        # 2. 平台公共规格名（所有卖家可用）
        public_specs = Spec.objects.filter(seller__isnull=True).order_by('sort', 'id')

        data = []
        # 组装卖家规格
        for s in seller_specs:
            data.append({
                "id": s.id,
                "name": s.name,
                "is_seller_custom": True
            })
        # 组装公共规格
        for s in public_specs:
            data.append({
                "id": s.id,
                "name": s.name,
                "is_seller_custom": False
            })

        return JsonResponse({"code": 0, "data": data})

    @transaction.atomic
    def post(self, request):
        """新建卖家自定义规格名称"""
        user = request.user_token
        try:
            body = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({"code": 400, "msg": "JSON格式错误"})

        name = body.get("name", "").strip()
        if not name:
            return JsonResponse({"code": 400, "msg": "规格名称不能为空"})

        # 同卖家不能重名
        if Spec.objects.filter(seller=user, name=name).exists():
            return JsonResponse({"code": 400, "msg": "该规格名称已存在"})

        # 创建卖家私有规格
        spec = Spec.objects.create(
            seller=user,
            name=name
        )

        return JsonResponse({
            "code": 0,
            "msg": "规格创建成功",
            "data": {"id": spec.id, "name": spec.name}
        })

    def delete(self, request):
        """删除规格名（校验是否被商品使用）"""
        user = request.user_token
        try:
            body = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({"code": 400, "msg": "JSON格式错误"})

        spec_id = body.get("id")
        if not spec_id:
            return JsonResponse({"code": 400, "msg": "参数缺失"})

        # 只能删自己的自定义规格
        spec = Spec.objects.filter(id=spec_id, seller=user).first()
        if not spec:
            return JsonResponse({"code": 404, "msg": "规格不存在或无权删除"})

        # 校验：是否已有商品在使用该规格
        if GoodsSpec.objects.filter(spec=spec).exists():
            return JsonResponse({"code": 400, "msg": "已有商品正在使用该规格，无法删除"})

        spec.delete()
        return JsonResponse({"code": 0, "msg": "规格已删除"})


@method_decorator(login_required_json, name='dispatch')
class GoodsSpecOptionManageView(View):
    """
    商品规格值管理
    对应模型：GoodsSpec / GoodsSpecOption
    POST   : 给商品规格添加规格值
    DELETE : 删除商品规格值（校验是否被SKU使用）
    """

    def post(self, request):
        """添加商品规格值"""
        user = request.user_token
        try:
            body = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({"code": 400, "msg": "JSON格式错误"})

        goods_spec_id = body.get("goods_spec_id")
        value = body.get("value", "").strip()

        if not goods_spec_id or not value:
            return JsonResponse({"code": 400, "msg": "参数不完整"})

        # 权限校验：只能操作自己商品的规格
        goods_spec = GoodsSpec.objects.select_related("goods").filter(
            id=goods_spec_id,
            goods__seller=user
        ).first()
        if not goods_spec:
            return JsonResponse({"code": 404, "msg": "商品规格不存在或无权操作"})

        # 同规格下值不能重复
        if GoodsSpecOption.objects.filter(goods_spec=goods_spec, value=value).exists():
            return JsonResponse({"code": 400, "msg": "该规格值已存在"})

        opt = GoodsSpecOption.objects.create(
            goods_spec=goods_spec,
            value=value
        )

        return JsonResponse({
            "code": 0,
            "msg": "添加成功",
            "data": {"id": opt.id, "value": opt.value}
        })

    def delete(self, request):
        """删除商品规格值，被SKU占用则禁止删除"""
        user = request.user_token
        try:
            body = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({"code": 400, "msg": "JSON格式错误"})

        option_id = body.get("id")
        if not option_id:
            return JsonResponse({"code": 400, "msg": "参数缺失"})

        # 权限校验：自己商品的规格值
        opt = GoodsSpecOption.objects.select_related("goods_spec__goods").filter(
            id=option_id,
            goods_spec__goods__seller=user
        ).first()
        if not opt:
            return JsonResponse({"code": 404, "msg": "规格值不存在或无权删除"})

        # 关键校验：是否已被SKU关联使用
        if GoodsSkuSpec.objects.filter(option=opt).exists():
            return JsonResponse({"code": 400, "msg": "该规格值已被SKU使用，无法删除"})

        opt.delete()
        return JsonResponse({"code": 0, "msg": "删除成功"})