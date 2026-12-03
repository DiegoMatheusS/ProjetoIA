"""Busca administrativa de novos itens em Mercado Livre, Magalu e Amazon."""

from __future__ import annotations
import asyncio
import os
import hmac
import math
import logging
import time
from typing import Literal
from urllib.parse import unquote, urlparse
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from ..catalog_content import technical_description, technical_name
from ..extractors.backend_schemas import SCHEMAS
from ..extractors.category import detect_category
from ..main import build_result
from .store_candidates import (
    StoreCandidates, is_product_url, offer_code_from_url, offer_url_key,
    redirected_to_other_product, store_search_url,
)
from .search_intent import matches_search, normalized, offer_query, sold_kind

router = APIRouter(prefix="/ofertas", tags=["Descoberta de ofertas"])
_slots = asyncio.Semaphore(2)
_logger = logging.getLogger("uvicorn.error")
_DEFAULT_DEADLINE_SECONDS = 22


def search_deadline_seconds():
    """Prazo da busca; precisa ficar abaixo do timeout do backend (PRODUTO_IA_OFFERS_TIMEOUT_MS)."""
    try:
        value = float(os.getenv("OFFER_SEARCH_DEADLINE_SECONDS", _DEFAULT_DEADLINE_SECONDS))
    except ValueError:
        return _DEFAULT_DEADLINE_SECONDS
    return min(60.0, max(10.0, value)) if math.isfinite(value) else _DEFAULT_DEADLINE_SECONDS


_PARTNERS = {"MERCADO_LIVRE": "Mercado Livre", "MAGALU": "Magazine Luiza", "AMAZON": "Amazon"}


class BrowserCandidate(BaseModel):
    """Anúncio lido pela extensão na página de busca aberta no Chrome do usuário."""
    url: str = Field(min_length=10, max_length=2000)
    titulo: str = Field(min_length=2, max_length=500)
    preco: float | None = Field(default=None, gt=0, lt=10_000_000)
    precoAnterior: float | None = Field(default=None, gt=0, lt=10_000_000)
    imagemUrl: str | None = Field(default=None, max_length=2000)


class OfferDiscoveryRequest(BaseModel):
    loja: Literal["MERCADO_LIVRE", "MAGALU", "AMAZON"]
    consulta: str = Field(min_length=2, max_length=300)
    limite: int = Field(default=24, ge=1, le=100)
    somentePromocoes: bool = False
    # Quando presente, a busca usa o que a extensão leu no navegador e não
    # consulta as lojas pelo servidor (que elas bloqueiam).
    candidatosNavegador: list[BrowserCandidate] | None = Field(default=None, max_length=120)


def browser_candidates(store, rows):
    """Converte a leitura da extensão em candidatos com preço da própria loja."""
    candidates = []
    for row in rows or []:
        url = row.url.strip().split("#", 1)[0]
        image = row.imagemUrl if (row.imagemUrl or "").startswith("https://") else None
        if not is_product_url(store, url):
            continue
        raw = {
            "ok": True, "title": row.titulo, "price": row.preco, "currency": "BRL",
            "previous_price": row.precoAnterior, "available": True, "image_url": image,
            "source": "NAVEGADOR_LOJA", "api_used": False,
        } if row.preco else None
        candidates.append({"url": url, "title": row.titulo, "raw": raw, "fonteCandidato": "NAVEGADOR_LOJA"})
    return candidates


def number(value):
    if isinstance(value, bool):
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) and n > 0 else None
    except (ValueError, TypeError):
        return None


def _offer_result(store, query, candidate, raw):
    if not isinstance(raw, dict):
        raw = {}
    if raw.get("available") is False and not raw.get("blocked"):
        return None
    url = candidate["url"]
    verified_title = technical_name(raw.get("title"), raw.get("brand"), raw.get("model"))
    verified = bool(raw.get("ok") and not raw.get("blocked") and verified_title)
    if verified and redirected_to_other_product(store, url, raw.get("url_final")):
        return None
    requested_code = offer_code_from_url(store, url)

    title = verified_title if verified else technical_name(candidate.get("title"))
    if not title or not matches_search(query, title):
        return None
    currency = str(raw.get("currency") or "BRL").upper()
    price = number(raw.get("price")) if verified and currency == "BRL" else None
    previous = number(raw.get("previous_price")) if price else None
    promotion = bool(previous and previous > price)
    category = detect_category(title)
    technical = {}
    if verified and category in SCHEMAS:
        result = build_result({**raw, "title": title}, category)
        imported = result["payloadParcialBackend"]
        spec_field = SCHEMAS[category][1]
        specs = imported.get(spec_field) if spec_field else result.get("especificacoesEncontradas")
        if spec_field and specs:
            technical[spec_field] = specs
        if imported.get("metadados") and specs:
            technical["metadados"] = {"especificacoesEncontradas": specs}
        if category != "PC_MONTADO":
            description = technical_description(category, title, specs, imported.get("descricao"))
            if description:
                technical["descricao"] = description
    return {
        "nome": title,
        "preco": price,
        "precoConfirmado": price is not None,
        "precoAnterior": previous if promotion else None,
        "emPromocao": promotion,
        "disponivel": raw.get("available") if verified else None,
        "urlOriginal": url,
        "urlAfiliada": None,
        "imagemUrl": raw.get("image_url") if verified else None,
        "itemId": (raw.get("item_id") or raw.get("marketplace_product_code") if verified else None) or requested_code,
        "shopId": str(raw.get("seller_id") or "") if verified else "",
        "loja": (raw.get("seller_name") or "") if verified else "",
        "marca": raw.get("brand") if verified else None,
        "modelo": raw.get("model") if verified else None,
        "mpn": raw.get("mpn") if verified else None,
        "gtin": raw.get("gtin") if verified else None,
        "categoriaDetectada": category,
        "dadosTecnicos": technical or None,
        "marketplace": store,
        "parceiroNome": _PARTNERS[store],
        "fonte": raw.get("source") if verified else candidate.get("fonteCandidato"),
        "apiOficial": bool(verified and raw.get("api_used")),
    }


def search_offers(payload, factory=StoreCandidates):
    query = offer_query(payload.consulta)
    if len(query) < 2:
        raise HTTPException(
            status_code=422, detail="Digite pelo menos dois caracteres para pesquisar."
        )
    deadline = time.monotonic() + search_deadline_seconds()
    source = factory(payload.loja, deadline)
    limit = payload.limite
    products, pending = {}, {}
    discarded, detail_attempted = set(), set()
    attempts, warnings = [], []
    detail_count = 0
    limited = False
    query_kind = sold_kind(normalized(query))

    def safe_results(method, *args):
        try:
            return method(*args)
        except Exception:
            _logger.warning("Falha na fonte de ofertas loja=%s", payload.loja, exc_info=True)
            return [], "FALHA_TEMPORARIA"

    def process(candidates, status, origin):
        nonlocal detail_count, limited
        attempts.append({"origem": origin, "status": status, "candidatos": len(candidates)})
        for candidate in candidates:
            if len(products) >= limit:
                break
            url = candidate.get("url")
            if not url or not is_product_url(payload.loja, url):
                continue
            key = offer_url_key(url)
            if key in products or key in discarded:
                continue
            candidate_title = candidate.get("title")
            if not candidate_title:
                url_kind = sold_kind(normalized(unquote(urlparse(url).path)))
                if url_kind and url_kind != query_kind:
                    continue
            raw = candidate.get("raw")
            if raw is None and key not in detail_attempted:
                remaining = deadline - time.monotonic()
                # Reserva leituras para o índice enquanto a listagem não confirma ofertas.
                max_details = 4 if origin == "LISTAGEM_LOJA" and not products else 6
                min_remaining = 1 if origin == "INDICE_WEB" else (7 if candidate_title else 9)
                if detail_count < max_details and remaining > min_remaining:
                    detail_count += 1
                    detail_attempted.add(key)
                    try:
                        raw = source.collect(url)
                    except Exception:
                        _logger.warning("Falha na leitura de oferta loja=%s", payload.loja, exc_info=True)
                        raw = {"ok": False, "blocked": True}
                        attempts.append({"origem": "DETALHE", "status": "FALHA_TEMPORARIA", "candidatos": 1})
                else:
                    limited = True
            result = _offer_result(payload.loja, query, candidate, raw)
            if not result:
                # A página fora de estoque ou com outro modelo não volta como
                # candidato pendente caso apareça em uma fonte posterior.
                if (isinstance(raw, dict) and not raw.get("blocked")
                        and (raw.get("available") is False or (raw.get("ok") and raw.get("title")))):
                    discarded.add(key)
                    pending.pop(key, None)
                continue
            if result["precoConfirmado"]:
                pending.pop(key, None)
                if not payload.somentePromocoes or result["emPromocao"]:
                    products[key] = result
            elif not payload.somentePromocoes and len(pending) < limit:
                pending.setdefault(key, result)

    if payload.candidatosNavegador is not None:
        candidates = browser_candidates(payload.loja, payload.candidatosNavegador)
        process(candidates, "ENCONTRADO" if candidates else "NAO_ENCONTRADO", "NAVEGADOR_LOJA")
    elif payload.loja == "MERCADO_LIVRE":
        candidates, api_status = safe_results(source.api_results, query, limit)
        process(candidates, api_status, "API_MERCADO_LIVRE")
    server_sources = payload.candidatosNavegador is None
    if server_sources and len(products) < limit and time.monotonic() < deadline:
        candidates, status = safe_results(source.listing_results, query, max(24, min(limit * 2, 50)))
        process(candidates, status, "LISTAGEM_LOJA")
    if server_sources and len(products) < limit and time.monotonic() < deadline:
        candidates, status = safe_results(source.indexed_results, query, max(12, min(limit * 2, 30)))
        process(candidates, status, "INDICE_WEB")

    items = [*products.values(), *pending.values()][:limit]
    if any(not item["precoConfirmado"] for item in items):
        warnings.append("Alguns anúncios foram encontrados, mas o preço ainda precisa ser confirmado na loja.")
    if limited and not pending:
        warnings.append("A busca atingiu o limite de leitura de páginas. Refine pelo modelo para consultar mais detalhes.")
    statuses = {attempt["status"] for attempt in attempts}
    if products:
        status = "ENCONTRADO"
    elif items:
        status = "PARCIAL"
    elif statuses & {"BLOQUEADO", "FALHA_TEMPORARIA", "TEMPO_LIMITE"}:
        status = next(value for value in ("BLOQUEADO", "TEMPO_LIMITE", "FALHA_TEMPORARIA") if value in statuses)
        warnings.append("A consulta automática não pôde ser concluída. Abra a busca na loja ou cole o link do anúncio para analisar.")
    else:
        status = "NAO_ENCONTRADO"
    _logger.info(
        "Ofertas loja=%s status=%s confirmados=%s pendentes=%s tentativas=%s",
        payload.loja, status, len(products), len(pending), attempts,
    )
    return {
        "itens": items,
        "avisos": warnings,
        "statusBusca": status,
        "diagnostico": {"fontes": attempts, "confirmados": len(products), "pendentes": len(items) - min(len(products), len(items))},
        "urlBusca": store_search_url(payload.loja, query),
        "loja": payload.loja,
    }


def integration_status():
    """Indica o que precisa ser configurado no ambiente após mudar de hospedagem."""
    from ..auth.mercadolivre_oauth import _env
    from ..auth.mercadolivre_token_store import token_storage_status
    from ..technical_ai.providers import OpenAIProvider

    storage = token_storage_status()
    openai = OpenAIProvider()
    ml_token = bool(_env("ML_ACCESS_TOKEN"))
    pending = []
    if not ml_token:
        pending.append("Mercado Livre sem token: faça o login OAuth em /mercadolivre/oauth/autorizar.")
    if not storage["configurado"]:
        pending.append("Token do Mercado Livre sem armazenamento persistente: configure ML_TOKEN_ENCRYPTION_KEY "
                       "e ML_TOKEN_STORE_R2_BUCKET (ou ML_TOKEN_STORE_PATH em disco persistente).")
    elif storage["erro"]:
        pending.append("Falha ao ler o armazenamento de tokens do Mercado Livre: " + storage["erro"])
    if not os.getenv("BRAVE_SEARCH_API_KEY", "").strip():
        pending.append("BRAVE_SEARCH_API_KEY ausente: o índice web depende só de DuckDuckGo/Bing, que bloqueiam IPs de servidor.")
    if not (openai.configured and openai.web_search):
        pending.append("Busca web da OpenAI desligada (OPENAI_API_KEY + OPENAI_WEB_SEARCH=true).")
    return {
        "prazoBuscaSegundos": search_deadline_seconds(),
        "mercadoLivre": {"tokenConfigurado": ml_token, "armazenamento": storage["modo"],
                         "armazenamentoConfigurado": storage["configurado"],
                         "refreshTokenPersistido": storage["refreshTokenPersistido"],
                         "redirectUri": _env("ML_REDIRECT_URI")},
        "indiceBrave": bool(os.getenv("BRAVE_SEARCH_API_KEY", "").strip()),
        "buscaWebOpenAI": bool(openai.configured and openai.web_search),
        "pendencias": pending,
    }


def _check_key(x_api_key):
    expected = os.getenv("PRODUTO_IA_API_KEY", "").strip()
    if not expected:
        raise HTTPException(
            status_code=503, detail="Integração interna não configurada."
        )
    if not x_api_key or not hmac.compare_digest(expected, x_api_key):
        raise HTTPException(status_code=401, detail="API key inválida")


@router.get("/descobrir/status")
async def discover_offers_status(x_api_key: str | None = Header(default=None)):
    _check_key(x_api_key)
    return await asyncio.to_thread(integration_status)


@router.post("/descobrir")
async def discover_offers(
    payload: OfferDiscoveryRequest, x_api_key: str | None = Header(default=None)
):
    _check_key(x_api_key)
    async with _slots:
        return await asyncio.to_thread(search_offers, payload)
