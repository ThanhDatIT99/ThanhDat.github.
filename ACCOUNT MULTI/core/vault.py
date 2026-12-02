import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


class Vault:
    def __init__(self, password, salt):
        key = Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password.encode())
        self.cipher = AESGCM(key)

    def encrypt(self, value, purpose):
        nonce = os.urandom(12)
        return nonce + self.cipher.encrypt(nonce, value.encode(), purpose.encode())

    def decrypt(self, data, purpose):
        return self.cipher.decrypt(data[:12], data[12:], purpose.encode()).decode()
