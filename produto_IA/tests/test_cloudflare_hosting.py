"""Hospedagem sem disco persistente (Cloudflare Containers)."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from src.auth import mercadolivre_token_store as store
from src.offers import discovery_router


class _NoSuchKey(Exception):
    pass


class _FakeR2:
    def __init__(self):
        self.objects = {}
        self.exceptions = type("E", (), {"NoSuchKey": _NoSuchKey})

    def get_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise _NoSuchKey()
        body = self.objects[(Bucket, Key)]
        return {"Body": type("B", (), {"read": lambda self: body})()}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[(Bucket, Key)] = Body


R2_ENV = {
    "ML_TOKEN_STORE_R2_BUCKET": "projetoia-privado",
    "R2_ENDPOINT": "https://conta.r2.cloudflarestorage.com",
    "R2_ACCESS_KEY_ID": "id",
    "R2_SECRET_ACCESS_KEY": "segredo",
    "ML_TOKEN_STORE_PATH": "",
}


class R2TokenStoreTest(unittest.TestCase):
    def test_tokens_rotacionados_ficam_no_r2_criptografados(self):
        fake = _FakeR2()
        env = {**R2_ENV, "ML_TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode()}
        with patch.dict(os.environ, env), patch.object(store, "_r2_client", return_value=fake):
            self.assertEqual(store.token_storage_status()["arquivoExiste"], False)
            store.save_tokens(access_token="acc-1", refresh_token="ref-1")
            store.save_tokens(refresh_token="ref-2")
            tokens = store.load_tokens()
            status = store.token_storage_status()
        self.assertEqual(tokens, {"access_token": "acc-1", "refresh_token": "ref-2"})
        self.assertEqual(status["modo"], "R2_CRIPTOGRAFADO")
        self.assertTrue(status["refreshTokenPersistido"])
        blob = fake.objects[("projetoia-privado", "projetoia/mercadolivre_tokens.enc")]
        self.assertNotIn(b"ref-2", blob)

    def test_r2_incompleto_nao_conta_como_configurado(self):
        env = {**R2_ENV, "R2_SECRET_ACCESS_KEY": "", "ML_TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode()}
        with patch.dict(os.environ, env):
            self.assertFalse(store.persistent_token_store_configured())


class OfferDeadlineTest(unittest.TestCase):
    def test_prazo_configuravel_com_limites(self):
        for raw, expected in (("", 22), ("30", 30), ("5", 10), ("500", 60), ("abc", 22)):
            with patch.dict(os.environ, {"OFFER_SEARCH_DEADLINE_SECONDS": raw}):
                if raw == "":
                    os.environ.pop("OFFER_SEARCH_DEADLINE_SECONDS")
                self.assertEqual(discovery_router.search_deadline_seconds(), expected)

    def test_status_lista_pendencias_da_migracao(self):
        env = {"ML_ACCESS_TOKEN": "", "ML_TOKEN_STORE_PATH": "", "ML_TOKEN_STORE_R2_BUCKET": "",
               "ML_TOKEN_ENCRYPTION_KEY": "", "BRAVE_SEARCH_API_KEY": "", "OPENAI_API_KEY": ""}
        with patch.dict(os.environ, env), patch("src.auth.mercadolivre_oauth._stored_token", return_value=None):
            status = discovery_router.integration_status()
        self.assertFalse(status["mercadoLivre"]["tokenConfigurado"])
        self.assertFalse(status["indiceBrave"])
        self.assertTrue(any("BRAVE_SEARCH_API_KEY" in item for item in status["pendencias"]))
        self.assertTrue(any("ML_TOKEN_STORE_R2_BUCKET" in item for item in status["pendencias"]))


if __name__ == "__main__":
    unittest.main()
