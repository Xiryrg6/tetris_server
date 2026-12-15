import hashlib
import os

# Хэширование пароля
def get_password_hash(password: str) -> str:
    salt = "tetris_super_secret_salt_2026" 
    encoded_pass = (password + salt).encode('utf-8')
    return hashlib.sha256(encoded_pass).hexdigest()

# Проверка пароля
def verify_password(plain_password: str, hashed_password: str) -> bool:
    return get_password_hash(plain_password) == hashed_password
