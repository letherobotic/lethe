"""Ed25519 key management and RFC 8785 signing helpers."""

import base64
import hashlib
from pathlib import Path

import rfc8785
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from lethe.core.errors import PassportError


def canonical_bytes(value: object) -> bytes:
    """Serialize JSON-compatible data using RFC 8785 JSON Canonicalization."""
    try:
        return rfc8785.dumps(value)
    except (TypeError, ValueError) as exc:
        raise PassportError(f"Cannot canonicalize passport payload: {exc}") from exc


def public_key_id(public_key: Ed25519PublicKey) -> str:
    raw = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return hashlib.sha256(raw).hexdigest()


def generate_keypair(private_path: Path, public_path: Path, password: bytes) -> str:
    if len(password) < 12:
        raise PassportError("Private-key passphrase must contain at least 12 characters")
    private_path.parent.mkdir(parents=True, exist_ok=True)
    public_path.parent.mkdir(parents=True, exist_ok=True)
    if private_path.exists() or public_path.exists():
        raise PassportError("Refusing to overwrite an existing key file")
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    private_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.BestAvailableEncryption(password),
    )
    public_bytes = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    private_path.write_bytes(private_bytes)
    try:
        private_path.chmod(0o600)
    except OSError:
        pass
    public_path.write_bytes(public_bytes)
    return public_key_id(public_key)


def load_private_key(path: Path, password: bytes | None = None) -> Ed25519PrivateKey:
    try:
        key = serialization.load_pem_private_key(path.read_bytes(), password=password)
    except TypeError as exc:
        # Preserve compatibility with legacy unencrypted PEM keys. New key generation
        # always encrypts private keys; callers should migrate old keys deliberately.
        if password is not None:
            try:
                key = serialization.load_pem_private_key(path.read_bytes(), password=None)
            except (OSError, ValueError, TypeError):
                raise PassportError("Private key is encrypted; check the supplied password") from exc
        else:
            raise PassportError("Private key is encrypted; provide its password") from exc
    except (OSError, ValueError) as exc:
        raise PassportError("Cannot load private key: check the password and PEM file") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise PassportError("Private key must be Ed25519")
    return key


def load_public_key(path: Path) -> Ed25519PublicKey:
    try:
        key = serialization.load_pem_public_key(path.read_bytes())
    except (OSError, ValueError, TypeError) as exc:
        raise PassportError(f"Cannot load public key: {path}") from exc
    if not isinstance(key, Ed25519PublicKey):
        raise PassportError("Public key must be Ed25519")
    return key


def sign_payload(payload: dict, private_key: Ed25519PrivateKey) -> str:
    signature = private_key.sign(canonical_bytes(payload))
    return base64.b64encode(signature).decode("ascii")


def verify_payload(payload: dict, signature: str, public_key: Ed25519PublicKey) -> bool:
    try:
        raw_signature = base64.b64decode(signature, validate=True)
        public_key.verify(raw_signature, canonical_bytes(payload))
    except (InvalidSignature, ValueError, TypeError, PassportError):
        return False
    return True
