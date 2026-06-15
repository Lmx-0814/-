@echo off
cd /d D:\django_project\Ecommerce
D:\django_project\book_admin\Scripts\python.exe manage.py cancel_expired_orders
echo %date% %time% >> cancel_orders_log.txt
