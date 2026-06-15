import re
from rest_framework import serializers
from django.core.cache import cache
from .models import User, Shop
import uuid

PHONE_PATTERN = re.compile(r'^1[3-9]\d{9}$')


class RegisterSerializer(serializers.Serializer):
    password = serializers.CharField(min_length=6)
    nickname = serializers.CharField(max_length=30)
    phone = serializers.CharField()
    role = serializers.IntegerField(default=1)
    shop_name = serializers.CharField(required=False, allow_blank=True)
    sms_code = serializers.CharField()

    def validate_password(self, value):
        if len(value) < 6 or len(value) > 16:
            raise serializers.ValidationError('密码长度需要6-16位')
        if ' ' in value:
            raise serializers.ValidationError('密码不能包含空格')
        return value

    def validate_phone(self, value):
        if not PHONE_PATTERN.match(value):
            raise serializers.ValidationError('手机号格式错误')
        if User.objects.filter(phone=value).exists():
            raise serializers.ValidationError('该手机号已被注册')
        return value

    def validate(self, attrs):
        phone = attrs.get('phone')
        sms_code = attrs.get('sms_code')
        cache_code = cache.get(f'sms_{phone}')
        if not cache_code or cache_code != sms_code:
            raise serializers.ValidationError('验证码错误或已过期')
        return attrs

    def create(self, validated_data):
        phone = validated_data['phone']
        password = validated_data['password']
        nickname = validated_data['nickname']
        role = validated_data.get('role', 1)
        shop_name = validated_data.get('shop_name', '')

        user = User.objects.create_user(
            username=str(uuid.uuid4()),
            password=password,
            nickname=nickname,
            phone=phone,
            role=role,
            avatar=self.context['request'].FILES.get("avatar")
        )

        if role == 2 and shop_name:
            if len(shop_name) > 50:
                raise serializers.ValidationError('店铺名称过长')
            Shop.objects.create(seller=user, name=shop_name)

        cache.delete(f'sms_{phone}')
        return user


class ChangePasswordSerializer(serializers.Serializer):
    phone_mid = serializers.CharField()
    code = serializers.CharField()
    new_password = serializers.CharField()

    def validate_phone_mid(self, value):
        if len(value) != 4:
            raise serializers.ValidationError('请填写正确的手机号中间4位')
        return value

    def validate_new_password(self, value):
        if len(value) < 6 or len(value) > 16:
            raise serializers.ValidationError('密码长度需要6-16位')
        if ' ' in value:
            raise serializers.ValidationError('密码不能包含空格')
        return value


class ResetPasswordSerializer(serializers.Serializer):
    phone = serializers.CharField()
    code = serializers.CharField()
    new_password = serializers.CharField()

    def validate_phone(self, value):
        if not PHONE_PATTERN.match(value):
            raise serializers.ValidationError('手机号格式错误')
        if not User.objects.filter(phone=value).exists():
            raise serializers.ValidationError('该手机号未注册')
        return value

    def validate_new_password(self, value):
        if len(value) < 6 or len(value) > 16:
            raise serializers.ValidationError('密码长度需要6-16位')
        if ' ' in value:
            raise serializers.ValidationError('密码不能包含空格')
        return value


class SendChangePwdCodeSerializer(serializers.Serializer):
    phone_mid = serializers.CharField()

    def validate_phone_mid(self, value):
        if len(value) != 4:
            raise serializers.ValidationError('请填写正确的手机号中间4位')
        return value


class SendResetPwdCodeSerializer(serializers.Serializer):
    phone = serializers.CharField()

    def validate_phone(self, value):
        if not PHONE_PATTERN.match(value):
            raise serializers.ValidationError('手机号格式错误')
        if not User.objects.filter(phone=value).exists():
            raise serializers.ValidationError('该手机号未注册')
        return value
