"""
定时取消超时订单的管理命令
用法：python manage.py cancel_expired_orders
"""
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from datetime import timedelta
from orders.models import UserOrder


class Command(BaseCommand):
    help = '取消所有超时未付款的订单并恢复库存'

    def handle(self, *args, **options):
        now = timezone.now()
        
        # 查询所有超时未付款订单
        expired_orders = UserOrder.objects.filter(
            status=1,  # 待付款
            expire_time__lt=now,
            expire_time__isnull=False
        )
        
        cancelled_count = 0
        
        with transaction.atomic():
            for order in expired_orders:
                # 取消订单
                order.status = 5  # 已取消
                order.cancel_time = now
                order.save()
                
                # 恢复库存
                for item in order.items.all():
                    if item.sku:
                        item.sku.stock += item.count
                        item.sku.save()
                
                cancelled_count += 1
                self.stdout.write(
                    self.style.SUCCESS(f'✓ 订单 {order.order_sn} 已取消，库存已恢复')
                )
        
        if cancelled_count == 0:
            self.stdout.write(self.style.WARNING('暂无超时订单'))
        else:
            self.stdout.write(
                self.style.SUCCESS(f'\n✓ 成功取消 {cancelled_count} 个超时订单')
            )
