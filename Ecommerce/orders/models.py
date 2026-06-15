from django.db import models
from goods.models import Goods, GoodsSku
from users.models import User
from django.utils import timezone
from datetime import timedelta

class UserOrder(models.Model):
    """用户主订单"""
    ORDER_STATUS_CHOICES = (
        (1, '待付款'),
        (2, '待发货'),
        (3, '待收货'),
        (4, '已完成'),
        (5, '已取消'),
    )

    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="下单用户")
    order_sn = models.CharField(max_length=32, unique=True, verbose_name="订单编号")
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="订单总金额")
    status = models.SmallIntegerField(choices=ORDER_STATUS_CHOICES, default=1, verbose_name="订单状态")

    # 收货地址冗余存储
    receiver = models.CharField(max_length=20, verbose_name="收货人")
    phone = models.CharField(max_length=11, verbose_name="联系电话")
    province = models.CharField(max_length=20, verbose_name="省份")
    city = models.CharField(max_length=20, verbose_name="城市")
    district = models.CharField(max_length=20, verbose_name="区县")
    detail = models.CharField(max_length=255, verbose_name="详细地址")
    remark = models.CharField(max_length=255, verbose_name="订单备注", default="", blank=True)
    create_time = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    pay_time = models.DateTimeField(null=True, blank=True, verbose_name="付款时间")
    send_time = models.DateTimeField(null=True, blank=True, verbose_name="发货时间")
    finish_time = models.DateTimeField(null=True, blank=True, verbose_name="完成时间")
    cancel_time = models.DateTimeField(null=True, blank=True, verbose_name="取消时间")

    # 订单超时时间（15 分钟后）
    expire_time = models.DateTimeField(null=True, blank=True, verbose_name="超时时间")

    class Meta:
        db_table = 'user_order'
        verbose_name = '用户订单'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']

    def __str__(self):
        return self.order_sn


class UserOrderItem(models.Model):
    """订单商品项（单个SKU）"""
    order = models.ForeignKey(UserOrder, on_delete=models.CASCADE, related_name="items", verbose_name="所属订单")
    goods = models.ForeignKey(Goods, on_delete=models.CASCADE, verbose_name="商品")
    sku = models.ForeignKey(GoodsSku, on_delete=models.CASCADE, verbose_name="商品规格")

    goods_name = models.CharField(max_length=128, verbose_name="商品名称")
    sku_spec = models.CharField(max_length=64, verbose_name="规格文案")
    goods_img = models.CharField(max_length=255, verbose_name="商品图片")
    price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="下单单价")
    count = models.PositiveIntegerField(default=1, verbose_name="购买数量")
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="小计金额")

    # ========== 新增评价专用字段 ==========
    is_commented = models.BooleanField(default=False, verbose_name="是否已首评")
    # 关联首评记录
    first_comment = models.ForeignKey(
        "OrderComment",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="item_first_comment",
        verbose_name="首评记录"
    )
    # 是否已追评
    is_append_comment = models.BooleanField(default=False, verbose_name="是否已追评")

    class Meta:
        db_table = 'user_order_item'
        verbose_name = '订单商品项'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.goods_name

    # ========== 业务判断方法 ==========
    def has_first_comment(self):
        """是否存在首评"""
        return self.first_comment is not None

    def has_append_comment(self):
        """是否已追评"""
        return self.is_append_comment

    @property
    def can_first_comment(self):
        """是否可以进行首评"""
        order = self.order
        if order.status != 4:
            return False
        if not order.finish_time:
            return False
        if self.has_first_comment():
            return False
        # 15天内可评价
        return timezone.now() <= order.finish_time + timedelta(days=15)

    @property
    def can_append_comment(self):
        """是否可以追评"""
        if not self.has_first_comment():
            return False
        if self.is_append_comment:
            return False
        # 首评后120天内可追评
        return timezone.now() <= self.first_comment.create_time + timedelta(days=120)
    @property
    def comment_status(self):
        """
        状态返回：
        none     → 未首评
        first    → 已首评、未追评
        appended → 已首评+已追评
        """
        if self.is_append_comment:
            return "appended"
        if self.has_first_comment():
            return "first"
        return "none"


# ==============================================
# ✅ 新增：订单商品评价模型（完美适配你的项目）


class OrderComment(models.Model):
    """商品评价 - 每条记录代表一次评价（首评或追评）"""
    SCORE_CHOICES = (
        (1, '1星'),
        (2, '2星'),
        (3, '3星'),
        (4, '4星'),
        (5, '5星'),
    )
    COMMENT_TYPE = (
        (1, "首评"),
        (2, "追评"),
    )

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        verbose_name="用户"
    )
    order = models.ForeignKey(
        UserOrder,
        on_delete=models.CASCADE,
        verbose_name="订单"
    )
    order_item = models.ForeignKey(
        UserOrderItem,
        on_delete=models.CASCADE,
        verbose_name="订单项",
        related_name='comments'
    )
    goods = models.ForeignKey(
        Goods,
        on_delete=models.CASCADE,
        verbose_name="商品"
    )
    sku = models.ForeignKey(
        GoodsSku,
        on_delete=models.CASCADE,
        verbose_name="商品规格",
        null=True, blank=True
    )

    comment_type = models.SmallIntegerField(
        choices=COMMENT_TYPE,
        default=1,
        verbose_name="评价类型"
    )
    score = models.SmallIntegerField(
        choices=SCORE_CHOICES,
        verbose_name="评分"
    )
    content = models.CharField(
        max_length=500,
        verbose_name="评价内容"
    )
    images = models.TextField(
        default="",
        blank=True,
        verbose_name="评价图片"
    )
    create_time = models.DateTimeField(
        auto_now_add=True,
        verbose_name="评价时间"
    )

    class Meta:
        db_table = 'order_comment'
        verbose_name = '商品评价'
        verbose_name_plural = verbose_name
        ordering = ['-create_time']
        unique_together = ('order_item', 'comment_type')

    def __str__(self):
        type_label = '首评' if self.comment_type == 1 else '追评'
        return f"{self.user.nickname} - {self.order_item.goods_name} [{type_label}]"