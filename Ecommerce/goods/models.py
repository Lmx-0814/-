from django.utils.functional import cached_property
from django.core.exceptions import ValidationError
from django.db import models
from users.models import User, Shop


# ======================
# 商品分类
# ======================
class Category(models.Model):
    name = models.CharField(max_length=30, verbose_name="分类名称")
    sort = models.PositiveIntegerField(default=0)
    is_show = models.BooleanField(default=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ["sort"]
        verbose_name = "商品分类"
        verbose_name_plural = "商品分类"


# ======================
# 商品（父系列 + 子商品）
# ======================
class Goods(models.Model):
    parent = models.ForeignKey(
        'self',
        null=True, blank=True,
        on_delete=models.CASCADE,
        related_name='children',
        verbose_name="系列主商品（可选）"
    )

    name = models.CharField(max_length=128, verbose_name="商品名称")
    categories = models.ManyToManyField(
        Category,
        related_name='goods_list',
        verbose_name="所属分类"
    )

    seller = models.ForeignKey(User, on_delete=models.PROTECT, limit_choices_to={"role": 2}, verbose_name="商家")
    shop = models.ForeignKey(Shop, on_delete=models.PROTECT, verbose_name="店铺")

    desc = models.CharField(max_length=255, blank=True, default="", verbose_name="简介")
    content = models.TextField(blank=True, default="", verbose_name="详情")
    cover = models.ImageField(upload_to="goods/", default="default_goods.png", verbose_name="封面")

    is_online = models.BooleanField(default=True, verbose_name="是否上架")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    def __str__(self):
        return self.name

    @property
    def first_online_sku(self):
        return self.skus.filter(is_online=True).first()

    # ✅ 新增：计算商品总销量
    @property
    def display_sales(self):
        return self.skus.aggregate(total=models.Sum('sales'))['total'] or 0

    @cached_property
    def full_name(self):
        """永远返回完整的商品名称，不做任何处理"""
        return str(self.name)

    # ✅ 2. 智能显示名称（90%的场景用这个）
    @property
    def is_available(self):
        """
        商品真正可售的判断标准：
        - 主系列：只要自身上架就算可售
        - 子商品：必须自身上架 + 至少有一个SKU上架
        """
        if not self.is_online:
            return False

        if self.parent is None:
            return True

        # 子商品必须有至少一个在线SKU
        return self.skus.filter(is_online=True).exists()
    @cached_property
    def display_name(self):
        """
        智能显示名称：
        - 主系列：显示完整名称，最多20字
        - 子系列：自动去掉父系列前缀，显示差异部分，最多12字
        """
        # 主系列直接返回自己的名称
        if not self.parent:
            name = self.full_name
            if len(name) > 20:
                return f"{name[:20]}..."
            return name

        # 子系列：先去掉父系列前缀
        name = self.full_name
        parent_name = self.parent.full_name

        # 支持多种分隔符格式，提高兼容性
        separators = [" - ", "-", "——", " | ", "|"]
        for sep in separators:
            prefix = f"{parent_name}{sep}"
            if name.startswith(prefix):
                name = name[len(prefix):].strip()
                break

        # 最多显示12字，超过截断
        if len(name) > 12:
            return f"{name[:20]}..."
        return name

    # ✅ 3. 超短名称（极小空间用，如侧边栏、面包屑）
    @cached_property
    def short_name(self):
        """
        超短名称，所有商品最多显示12字
        子系列优先显示去前缀后的部分
        """
        # 子系列优先用去前缀后的名称
        if self.parent:
            name = self.display_name
        else:
            name = self.full_name

        if len(name) > 12:
            return f"{name[:12]}..."
        return name
    # ✅ 新增：获取商品所有规格名称（用于SKU弹窗表头）
    @property
    def spec_names(self):
        return [gs.spec.name for gs in self.goods_specs.order_by('sort')]
    class Meta:
        verbose_name = "商品"
        verbose_name_plural = "商品"
        ordering = ["-created_at"]


# ======================
# 规格名称（颜色、尺码）
# ======================
class Spec(models.Model):
    goods = models.ForeignKey(Goods, on_delete=models.CASCADE, related_name="specs", verbose_name="所属商品")
    name = models.CharField(max_length=50, verbose_name="规格名称")
    sort = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.goods.name} - {self.name}"

    class Meta:
        unique_together = ('goods', 'name')
        ordering = ['sort']
        verbose_name = "规格名称"
        verbose_name_plural = "规格名称"


# ======================
# 商品规格（绑定）
# ======================
class GoodsSpec(models.Model):
    goods = models.ForeignKey(Goods, on_delete=models.CASCADE, related_name='goods_specs', verbose_name="商品")
    spec = models.ForeignKey(Spec, on_delete=models.CASCADE, verbose_name="规格")
    sort = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.goods.name} - {self.spec.name}"

    class Meta:
        unique_together = ('goods', 'spec')
        ordering = ['sort']
        verbose_name = "商品规格"
        verbose_name_plural = "商品规格"


# ======================
# 规格值（白色、42码）
# ======================
class GoodsSpecOption(models.Model):
    goods_spec = models.ForeignKey(GoodsSpec, on_delete=models.CASCADE, related_name='options', verbose_name="商品规格")
    value = models.CharField(max_length=50, verbose_name="值")
    sort = models.PositiveIntegerField(default=0)

    # ✅ 就改这里！！！
    def __str__(self):
        # 显示：商品名称 | 规格名称 | 规格值
        goods_name = self.goods_spec.goods.name
        spec_name = self.goods_spec.spec.name
        return f"{goods_name} | {spec_name} | {self.value}"

    class Meta:
        unique_together = ('goods_spec', 'value')
        ordering = ['sort']
        verbose_name = "规格值"
        verbose_name_plural = "规格值"

# ======================
# ✅ 规格值图片（你要的！一个规格多张图）
# ======================
class SpecOptionImage(models.Model):
    option = models.ForeignKey(GoodsSpecOption, on_delete=models.CASCADE, related_name="images", verbose_name="规格值")
    image = models.ImageField(upload_to="spec_option/", verbose_name="图片")
    is_default = models.BooleanField(default=False, verbose_name="默认主图")

    def __str__(self):
        return f"{self.option.value} - 图片"

    class Meta:
        verbose_name = "规格值图片"
        verbose_name_plural = "规格值图片"


# ======================
# SKU（价格、库存）
# ======================
class GoodsSku(models.Model):
    goods = models.ForeignKey(Goods, on_delete=models.CASCADE, related_name="skus", verbose_name="所属商品")
    price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="价格")
    stock = models.IntegerField(default=0, verbose_name="库存")
    sales = models.IntegerField(default=0, verbose_name="销量")
    is_online = models.BooleanField(default=True, verbose_name="启用")

    options = models.ManyToManyField(
        GoodsSpecOption,
        through="GoodsSkuSpec",
        related_name="skus",
        verbose_name="SKU规格值",
        blank=True
    )

    def __str__(self):
        return f"{self.goods.name} - {self.price}"

    class Meta:
        verbose_name = "SKU"
        verbose_name_plural = "SKU"


# ======================
# SKU 绑定 规格值
# ======================
class GoodsSkuSpec(models.Model):
    sku = models.ForeignKey(
        GoodsSku,
        on_delete=models.CASCADE,
        related_name="sku_specs",
        verbose_name="SKU"
    )

    goods_spec = models.ForeignKey(
        GoodsSpec,
        on_delete=models.CASCADE,
        verbose_name="商品规格"
    )

    option = models.ForeignKey(
        GoodsSpecOption,
        on_delete=models.CASCADE,
        verbose_name="规格值"
    )

    def clean(self):
        super().clean()
        if self.option_id and self.goods_spec_id:
            if self.option.goods_spec_id != self.goods_spec_id:
                raise ValidationError("规格值不属于当前商品规格")
        if self.sku_id and self.goods_spec_id:
            if self.sku.goods_id != self.goods_spec.goods_id:
                raise ValidationError("SKU 和商品规格不属于同一个商品")
        if self.sku_id and self.option_id:
            if self.sku.goods_id != self.option.goods_spec.goods_id:
                raise ValidationError("SKU 和规格值不属于同一个商品")

    def save(self, *args, **kwargs):
        if self.option_id:
            self.goods_spec = self.option.goods_spec
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        try:
            return f"{self.sku} | {self.goods_spec.spec.name}：{self.option.value}"
        except Exception:
            return f"{self.sku} | {self.option.value}"

    class Meta:
        # ✅ 这个约束必须保留！一个SKU的一个规格只能有一个值！
        unique_together = ('sku', 'goods_spec')
        verbose_name = "SKU规格绑定"
        verbose_name_plural = "SKU规格绑定"

# ======================
# 收藏
# ======================
class GoodsCollect(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="用户")
    goods = models.ForeignKey(Goods, on_delete=models.CASCADE, verbose_name="商品")
    create_time = models.DateTimeField(auto_now_add=True, verbose_name="时间")

    class Meta:
        unique_together = ("user", "goods")
        verbose_name = "商品收藏"
        verbose_name_plural = "商品收藏"