from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


_LOCK = threading.Lock()


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def r2_store_config() -> dict[str, str] | None:
    """Armazenamento em Cloudflare R2 para hospedagens sem disco persistente.

    O refresh token do Mercado Livre é de uso único: em containers efêmeros
    (Cloudflare Containers) o arquivo local some no reinício e o token antigo
    da variável de ambiente já não renova. O R2 mantém o token rotacionado.
    """
    bucket = _clean(os.getenv("ML_TOKEN_STORE_R2_BUCKET"))
    if not bucket:
        return None
    config = {
        "bucket": bucket,
        "key": _clean(os.getenv("ML_TOKEN_STORE_R2_KEY")) or "projetoia/mercadolivre_tokens.enc",
        "endpoint": _clean(os.getenv("R2_ENDPOINT")) or "",
        "access_key": _clean(os.getenv("R2_ACCESS_KEY_ID")) or "",
        "secret_key": _clean(os.getenv("R2_SECRET_ACCESS_KEY")) or "",
    }
    if not (config["endpoint"] and config["access_key"] and config["secret_key"]):
        return None
    return config


def _r2_client(config: dict[str, str]):
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=config["endpoint"].rstrip("/"),
        aws_access_key_id=config["access_key"],
        aws_secret_access_key=config["secret_key"],
        region_name="auto",
        config=Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 2}),
    )


def _read_bytes_unlocked() -> bytes | None:
    config = r2_store_config()
    if config:
        client = _r2_client(config)
        try:
            response = client.get_object(Bucket=config["bucket"], Key=config["key"])
        except client.exceptions.NoSuchKey:
            return None
        except Exception as exc:  # botocore.ClientError e falhas de rede
            code = getattr(exc, "response", {}).get("Error", {}).get("Code") if hasattr(exc, "response") else None
            if code in {"NoSuchKey", "404"}:
                return None
            raise OSError(f"Falha ao ler tokens do R2: {code or type(exc).__name__}") from exc
        return response["Body"].read()
    path = token_store_path()
    if not path or not path.exists():
        return None
    return path.read_bytes()


def _write_bytes_unlocked(encrypted: bytes) -> None:
    config = r2_store_config()
    if config:
        _r2_client(config).put_object(
            Bucket=config["bucket"], Key=config["key"], Body=encrypted,
            ContentType="application/octet-stream",
        )
        return
    path = token_store_path()
    assert path is not None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(encrypted)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def token_store_path() -> Path | None:
    raw = _clean(os.getenv("ML_TOKEN_STORE_PATH"))
    return Path(raw).expanduser() if raw else None


def token_store_key() -> str | None:
    return _clean(os.getenv("ML_TOKEN_ENCRYPTION_KEY"))


def persistent_token_store_configured() -> bool:
    return bool((r2_store_config() or token_store_path()) and token_store_key())


def _fernet() -> Fernet:
    key = token_store_key()
    if not key:
        raise RuntimeError(
            "ML_TOKEN_ENCRYPTION_KEY não configurado para o armazenamento persistente do Mercado Livre."
        )
    try:
        return Fernet(key.encode("utf-8"))
    except Exception as exc:
        raise RuntimeError(
            "ML_TOKEN_ENCRYPTION_KEY inválido. Use uma chave Fernet URL-safe base64."
        ) from exc


def _read_payload_unlocked() -> dict[str, Any]:
    try:
        encrypted = _read_bytes_unlocked()
        if not encrypted:
            return {}
        raw = _fernet().decrypt(encrypted)
        payload = json.loads(raw.decode("utf-8"))
    except InvalidToken as exc:
        raise RuntimeError(
            "Não foi possível descriptografar o armazenamento de tokens do Mercado Livre. "
            "Confira ML_TOKEN_ENCRYPTION_KEY."
        ) from exc
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            "Não foi possível ler o armazenamento persistente de tokens do Mercado Livre."
        ) from exc

    return payload if isinstance(payload, dict) else {}


def load_tokens() -> dict[str, str]:
    if not persistent_token_store_configured():
        return {}

    with _LOCK:
        payload = _read_payload_unlocked()

    result: dict[str, str] = {}
    for key in ("access_token", "refresh_token"):
        value = _clean(payload.get(key))
        if value:
            result[key] = value
    return result


def save_tokens(
    *,
    access_token: str | None = None,
    refresh_token: str | None = None,
) -> None:
    if not persistent_token_store_configured():
        raise RuntimeError(
            "Armazenamento persistente de tokens não configurado. "
            "Defina ML_TOKEN_ENCRYPTION_KEY e ML_TOKEN_STORE_PATH ou ML_TOKEN_STORE_R2_BUCKET."
        )

    with _LOCK:
        current = _read_payload_unlocked()
        if _clean(access_token):
            current["access_token"] = _clean(access_token)
        if _clean(refresh_token):
            current["refresh_token"] = _clean(refresh_token)
        current["updated_at"] = datetime.now(timezone.utc).isoformat()

        raw = json.dumps(
            current,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        encrypted = _fernet().encrypt(raw)
        _write_bytes_unlocked(encrypted)


def token_storage_status() -> dict[str, Any]:
    path = token_store_path()
    r2 = r2_store_config()
    configured = persistent_token_store_configured()
    readable = False
    access = False
    refresh = False
    error = None
    if r2 and configured:
        try:
            with _LOCK:
                exists = bool(_read_bytes_unlocked())
        except OSError as exc:
            exists, error = False, str(exc)
    else:
        exists = bool(path and path.exists())

    if configured and exists:
        try:
            tokens = load_tokens()
            readable = True
            access = bool(tokens.get("access_token"))
            refresh = bool(tokens.get("refresh_token"))
        except RuntimeError as exc:
            error = str(exc)

    return {
        "modo": ("R2_CRIPTOGRAFADO" if r2 else "ARQUIVO_PERSISTENTE_CRIPTOGRAFADO") if configured else "AMBIENTE_LEGADO",
        "configurado": configured,
        "arquivoExiste": exists,
        "legivel": readable,
        "accessTokenPersistido": access,
        "refreshTokenPersistido": refresh,
        "criptografado": configured,
        "erro": error,
    }
