from django.db import models

from django.db import models
from users.models import User
from goods.models import Goods, GoodsSku

class Cart(models.Model):
    """
    购物车
    企业级电商标准设计
    """
    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="用户")
    goods = models.ForeignKey(Goods, on_delete=models.CASCADE, verbose_name="商品")
    sku = models.ForeignKey(GoodsSku, on_delete=models.CASCADE, verbose_name="规格SKU")
    count = models.PositiveIntegerField(default=1, verbose_name="数量")
    selected = models.BooleanField(default=True, verbose_name="是否选中")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="加入时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")
    selected_options_text = models.CharField(max_length=255, blank=True, default="")
    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "sku",'selected_options_text'],
                name="uniq_user_sku_cart"
            )
        ]
        verbose_name = "购物车"
        verbose_name_plural = "购物车"
    # 小计金额
    @property
    def amount(self):
        try:
            return round(self.sku.price * self.count, 2)
        except:
            return 0.00
