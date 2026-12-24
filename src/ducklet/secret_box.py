"""The API key encrypted at rest.

The AI service settings live in `.ducklet/ai.json`, so the key is stored as AES-GCM ciphertext
("enc:v2:<base64 nonce+ciphertext>") and the 32-byte key that opens it sits next to it in `secret.key`
(owner read/write only; Windows has no such mode, there the folder decides). A copied or shared settings file then carries no usable key.
"""

from __future__ import annotations

import base64
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .files import private_dir

PREFIX = "enc:v2:"
TAG = b"ducklet-settings"


class SecretBox:
    def __init__(self, data_dir: Path | str) -> None:
        path = Path(data_dir) / "secret.key"
        if not path.exists():
            private_dir(path.parent)
            tmp = path.with_name(f"secret.{os.getpid()}.{os.urandom(4).hex()}.tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as out:
                out.write(AESGCM.generate_key(bit_length=256))
            try:
                os.link(tmp, path)  # whole file or nothing; if another process got there first, use its key
                os.unlink(tmp)
            except FileExistsError:
                os.unlink(tmp)
            except OSError:  # a file system without hard links: put the whole file in place instead
                os.replace(tmp, path)
        os.chmod(path, 0o600)  # also for a key file that was left readable by others
        key = path.read_bytes()
        if len(key) != 32:
            raise ValueError(
                "The file that opens your saved key (secret.key) is damaged. Delete it and paste the key again."
            )
        self._aes = AESGCM(key)

    def seal(self, text: str) -> str:
        if not text or text.startswith(PREFIX):
            return text
        nonce = os.urandom(12)
        return PREFIX + base64.b64encode(nonce + self._aes.encrypt(nonce, text.encode(), TAG)).decode()

    def open(self, value: str) -> str:
        if not value or not value.startswith(PREFIX):
            if value.startswith("enc:"):
                raise ValueError("This key was saved in a way this version cannot open. Paste it again.")
            return value  # a plain value; sealed on the next save
        raw = base64.b64decode(value[len(PREFIX) :])
        return self._aes.decrypt(raw[:12], raw[12:], TAG).decode()
