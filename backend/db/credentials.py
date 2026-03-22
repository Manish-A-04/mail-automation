"""
backend/db/credentials.py — Secure credential storage using Fernet symmetric encryption.
Key is derived from a per-machine salt stored in app_config.
"""
from __future__ import annotations
import os
import uuid
import base64
import logging
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from sqlalchemy.orm import Session

from backend.db.crud import get_config, set_config

logger = logging.getLogger(__name__)

_SALT_KEY = "enc_salt"
_EMAIL_KEY = "imap_email"
_PASS_KEY = "imap_password"
_HOST_KEY = "imap_host"
_PORT_KEY = "imap_port"


def _get_or_create_salt(db: Session) -> bytes:
    salt_hex = get_config(db, _SALT_KEY)
    if not salt_hex:
        salt = os.urandom(16)
        set_config(db, _SALT_KEY, salt.hex())
        return salt
    return bytes.fromhex(salt_hex)


def _build_fernet(db: Session) -> Fernet:
    salt = _get_or_create_salt(db)
    # Use machine-specific secret as password
    machine_id = str(uuid.getnode()).encode()
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=100_000)
    key = base64.urlsafe_b64encode(kdf.derive(machine_id))
    return Fernet(key)


def save_credentials(db: Session, email: str, app_password: str, *,
                     imap_host: str = "imap.gmail.com", imap_port: int = 993) -> None:
    f = _build_fernet(db)
    set_config(db, _EMAIL_KEY, f.encrypt(email.encode()).decode())
    set_config(db, _PASS_KEY, f.encrypt(app_password.encode()).decode())
    set_config(db, _HOST_KEY, imap_host)
    set_config(db, _PORT_KEY, str(imap_port))
    logger.info("Credentials saved for %s", email[:4] + "****")


def load_credentials(db: Session) -> dict | None:
    """Returns {email, password, host, port} or None if not configured."""
    enc_email = get_config(db, _EMAIL_KEY)
    enc_pass = get_config(db, _PASS_KEY)
    if not enc_email or not enc_pass:
        return None
    f = _build_fernet(db)
    try:
        return {
            "email": f.decrypt(enc_email.encode()).decode(),
            "password": f.decrypt(enc_pass.encode()).decode(),
            "host": get_config(db, _HOST_KEY) or "imap.gmail.com",
            "port": int(get_config(db, _PORT_KEY) or 993),
        }
    except Exception as e:
        logger.error("Failed to decrypt credentials: %s", e)
        return None


def clear_credentials(db: Session) -> None:
    for key in [_EMAIL_KEY, _PASS_KEY, _HOST_KEY, _PORT_KEY, _SALT_KEY]:
        set_config(db, key, "")
    logger.info("Credentials cleared")
