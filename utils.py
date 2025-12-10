# utils.py
import base64
import time
import hashlib
import json
import os
import random
from dotenv import load_dotenv
import hmac

load_dotenv()

DEV_NAME = os.getenv("INVITE_DEV_NAME", "Admin") 
SECRET_CODE = os.getenv("INVITE_SECRET_KEY", "Admin321")

def generate_invite_code():
    """
    生成邀请码 (供管理员在后台使用，或者你手动生成发给朋友)
    格式: base64(开发者名|时间戳|密钥)
    """
    timestamp = int(time.time())
    salt = random.randint(1000, 9999)
    raw_str = f"{DEV_NAME}|{timestamp}|{SECRET_CODE}|{salt}"
    encoded_bytes = base64.b64encode(raw_str.encode('utf-8'))
    return encoded_bytes.decode('utf-8')

def verify_invite_code(code):
    """
    验证邀请码：
    1. 解码格式是否正确
    2. 开发者名和密钥是否匹配
    3. 时间戳是否在 5 分钟 (300秒) 内
    """
    try:
        decoded_bytes = base64.b64decode(code.encode('utf-8'))
        decoded_str = decoded_bytes.decode('utf-8')
        parts = decoded_str.split('|')
        
        if len(parts) < 3:
            return False, "邀请码格式错误"
            
        dev_name = parts[0]
        timestamp_str = parts[1]
        secret = parts[2]

        timestamp = int(timestamp_str)
        current_time = int(time.time())

        # 验证信息准确性
        if dev_name != DEV_NAME or secret != SECRET_CODE:
            return False, "邀请码无效（签名错误）"

        # 验证有效期 (5分钟 = 300秒)
        if current_time - timestamp > 300:
            return False, "邀请码已过期"
            
        return True, "验证通过"
    except Exception:
        return False, "邀请码格式错误"

def hash_password(password):
    """简单的 SHA256 加密"""
    return hashlib.sha256(password.encode()).hexdigest()

# 使用配置中的密钥，如果没有则使用默认值
TOKEN_SECRET = os.getenv("INVITE_SECRET_KEY", "MySecretKey2025")

def generate_signed_token(username, days=7):
    """
    生成一个签名 Token: username|timestamp|signature
    days: 有效期天数
    """
    timestamp = int(time.time()) + (days * 86400) # 过期时间戳
    raw_str = f"{username}|{timestamp}"
    
    # 使用 HMAC-SHA256 生成签名
    signature = hmac.new(
        TOKEN_SECRET.encode(), 
        raw_str.encode(), 
        hashlib.sha256
    ).hexdigest()
    
    return f"{raw_str}|{signature}"

def validate_token(token):
    """
    验证 Token 是否有效。
    如果有效，返回 username；否则返回 None
    """
    try:
        if not token:
            return None
            
        parts = token.split('|')
        if len(parts) != 3:
            return None
            
        username, timestamp_str, signature = parts
        timestamp = int(timestamp_str)
        
        # 1. 验证是否过期
        if int(time.time()) > timestamp:
            return None
            
        # 2. 验证签名是否被篡改
        raw_str = f"{username}|{timestamp}"
        expected_signature = hmac.new(
            TOKEN_SECRET.encode(), 
            raw_str.encode(), 
            hashlib.sha256
        ).hexdigest()
        
        if hmac.compare_digest(signature, expected_signature):
            return username
        else:
            return None
            
    except Exception:
        return None