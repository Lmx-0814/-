import uuid
from django.db import models
from django.contrib.auth.models import AbstractUser

class User(AbstractUser):
    ROLE_CHOICES = (
        (1, '买家'),
        (2, '卖家'),
    )
    # UUID 作为唯一账号
    username = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="用户账号")
    nickname = models.CharField(max_length=30, verbose_name="昵称")
    password = models.CharField(max_length=128, verbose_name="密码")

    # 角色：注册时选定，不可修改
    role = models.SmallIntegerField(
        default=1,choices=ROLE_CHOICES, verbose_name="角色")

    phone = models.CharField(max_length=11, unique=True, verbose_name="手机号")
    avatar = models.ImageField(upload_to="avatar/%Y%m%d/",default='default.png', blank=True, null=True, verbose_name="头像")
    create_time = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "用户"
        verbose_name_plural = "用户"

    def __str__(self):
        return str(self.nickname)

    @property
    def is_buyer(self):
        return self.role == 1

    @property
    def is_seller(self):
        return self.role == 2


# 卖家专属：店铺
class Shop(models.Model):
    seller = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="shop",
        limit_choices_to={"role": 2}
    )
    name = models.CharField(max_length=50, verbose_name="店铺名称")
    cover = models.ImageField(upload_to="shop/%Y%m%d/",default='default_shop.png', blank=True, null=True, verbose_name="店铺封面")
    intro = models.CharField(max_length=200, blank=True, verbose_name="店铺简介")
    is_open = models.BooleanField(default=True, verbose_name="是否营业")
    create_time = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "店铺"
        verbose_name_plural = "店铺"

    def __str__(self):
        return self.name


# 收货地址（买家用）
class UserAddress(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="addresses")
    receiver = models.CharField(max_length=20, verbose_name="收货人")
    phone = models.CharField(max_length=11, verbose_name="联系电话")
    province = models.CharField(max_length=20, verbose_name="省")
    city = models.CharField(max_length=20, verbose_name="市")
    district = models.CharField(max_length=20, verbose_name="区")
    detail = models.CharField(max_length=100, verbose_name="详细地址")
    is_default = models.BooleanField(default=False)
    create_time = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "收货地址"
        verbose_name_plural = "收货地址"