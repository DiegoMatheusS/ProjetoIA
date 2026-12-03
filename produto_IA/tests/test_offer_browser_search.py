"""Busca de ofertas lida pela extensão no Chrome do usuário."""
import pytest

from src.offers.discovery_router import OfferDiscoveryRequest, search_offers


class ServerMustNotBeUsed:
    def __init__(self, store, deadline):
        self.store = store

    def _fail(self, *args, **kwargs):  # pragma: no cover - não deve rodar
        raise AssertionError("a busca pelo navegador não consulta a loja pelo servidor")

    api_results = listing_results = indexed_results = collect = _fail


ROWS = {
    "AMAZON": [
        {"url": "https://www.amazon.com.br/dp/B0C7W8GZMJ",
         "titulo": "Placa de Video RTX 4060 8GB GDDR6 128Bits Ventus 2X Black OC MSI",
         "preco": 3799.05, "precoAnterior": 3999, "imagemUrl": "https://m.media-amazon.com/x.jpg"},
        {"url": "https://www.amazon.com.br/dp/B0GMTTYYQK",
         "titulo": "Caixa de armazenamento para RTX4060/RTX4070 capa rígida", "preco": 185.14},
        {"url": "https://www.amazon.com.br/s?k=rtx", "titulo": "RTX 4060 busca", "preco": 10},
    ],
    "MAGALU": [
        {"url": "https://www.magazineluiza.com.br/placa-de-video-rtx-4060-8gb/p/ab12cd34ef/in/pvid/",
         "titulo": "Placa de Vídeo RTX 4060 8GB GDDR6 Galax", "preco": 2199.9},
    ],
    "MERCADO_LIVRE": [
        {"url": "https://www.mercadolivre.com.br/placa-de-video-rtx-4060/p/MLB25811234",
         "titulo": "Placa De Vídeo Nvidia Geforce Rtx 4060 8gb Gddr6", "preco": 1899},
    ],
}


@pytest.mark.parametrize("store", ["AMAZON", "MAGALU", "MERCADO_LIVRE"])
def test_browser_rows_become_confirmed_offers_without_touching_the_server(store):
    result = search_offers(
        OfferDiscoveryRequest(loja=store, consulta="RTX 4060", candidatosNavegador=ROWS[store]),
        factory=ServerMustNotBeUsed,
    )
    assert result["statusBusca"] == "ENCONTRADO"
    assert result["diagnostico"]["fontes"][0]["origem"] == "NAVEGADOR_LOJA"
    first = result["itens"][0]
    assert first["precoConfirmado"] is True
    assert first["fonte"] == "NAVEGADOR_LOJA"
    assert first["urlAfiliada"] is None
    # Acessórios e páginas de busca não viram oferta.
    assert all("Caixa" not in item["nome"] for item in result["itens"])
    assert all("/s?" not in item["urlOriginal"] for item in result["itens"])


def test_browser_promotion_needs_real_previous_price():
    result = search_offers(
        OfferDiscoveryRequest(loja="AMAZON", consulta="RTX 4060", candidatosNavegador=ROWS["AMAZON"]),
        factory=ServerMustNotBeUsed,
    )
    assert result["itens"][0]["emPromocao"] is True
    assert result["itens"][0]["precoAnterior"] == 3999


def test_browser_row_without_price_stays_pending():
    rows = [{"url": "https://www.amazon.com.br/dp/B0C7W8GZMJ", "titulo": "Placa de Video RTX 4060 8GB MSI"}]
    result = search_offers(
        OfferDiscoveryRequest(loja="AMAZON", consulta="RTX 4060", candidatosNavegador=rows),
        factory=ServerMustNotBeUsed,
    )
    assert result["statusBusca"] == "PARCIAL"
    assert result["itens"][0]["precoConfirmado"] is False


def test_empty_browser_result_reports_not_found():
    result = search_offers(
        OfferDiscoveryRequest(loja="MAGALU", consulta="RTX 4060", candidatosNavegador=[]),
        factory=ServerMustNotBeUsed,
    )
    assert result["statusBusca"] == "NAO_ENCONTRADO"
    assert result["itens"] == []
