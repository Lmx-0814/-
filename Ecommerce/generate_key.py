from Crypto.PublicKey import RSA

# 生成 2048 位 RSA 密钥
key = RSA.generate(2048)

# ========================
# 1. 生成 私钥（你自己用）
# ========================
# private_key = key.exportKey()
# with open("app_private_key.pem", "wb") as f:
#     f.write(private_key)

# ========================
# 2. 生成 公钥（传给支付宝）
# ========================
# public_key = key.publickey().exportKey()
with open("alipay_public_key.pem", "wb") as f:
    f.write('123'.encode('utf-8'))

print("✅ 密钥生成成功！")
print("📄 私钥：app_private_key.pem")
print("📄 公钥：app_public_key.pem")