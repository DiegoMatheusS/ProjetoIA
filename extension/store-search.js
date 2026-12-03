// Busca de ofertas no navegador do usuário: as lojas bloqueiam servidores
// (login no Mercado Livre, desafio anti-robô na Magalu, página vazia na Amazon),
// mas aceitam o Chrome logado. A extensão abre a busca numa aba em segundo
// plano, lê os cartões renderizados e devolve só dados públicos dos anúncios.

export const STORE_SEARCH = {
  MERCADO_LIVRE: (q) => "https://lista.mercadolivre.com.br/" + encodeURIComponent(q.trim().replace(/\s+/g, "-")),
  MAGALU: (q) => "https://www.magazineluiza.com.br/busca/" + encodeURIComponent(q.trim()) + "/",
  AMAZON: (q) => "https://www.amazon.com.br/s?k=" + encodeURIComponent(q.trim()),
};

// Executada dentro da página da loja (chrome.scripting): precisa ser autocontida.
export function extractListingFromPage(store, limit) {
  const clean = (value) => (value === null || value === undefined ? "" : String(value).replace(/\s+/g, " ").trim());
  const money = (text) => {
    const match = clean(text).match(/R\$\s*([\d.]+(?:,\d{1,2})?)/);
    if (!match) return null;
    const value = Number(match[1].replace(/\./g, "").replace(",", "."));
    return Number.isFinite(value) && value > 0 ? Math.round(value * 100) / 100 : null;
  };
  const absolute = (href) => {
    try { return new URL(href, location.href).href.split("#")[0]; } catch { return null; }
  };
  const href = location.href;
  if (/account-verification|\/login|\/jms\/.*\/lgz/i.test(href) || /para continuar, acesse/i.test(document.body?.innerText?.slice(0, 400) || "")) {
    return { bloqueio: "LOGIN", itens: [], url: href };
  }
  const title = document.title.toLowerCase();
  if (/captcha|robot|verificação de segurança|access denied/.test(title)) {
    return { bloqueio: "CAPTCHA", itens: [], url: href };
  }

  const items = [];
  const seen = new Set();
  const push = (item) => {
    if (!item?.url || !item.titulo || seen.has(item.url) || items.length >= limit) return;
    seen.add(item.url);
    items.push(item);
  };

  if (store === "AMAZON") {
    for (const card of document.querySelectorAll('div[data-component-type="s-search-result"][data-asin]')) {
      const asin = card.dataset.asin;
      if (!/^[A-Z0-9]{10}$/i.test(asin || "")) continue;
      const heading = card.querySelector("h2");
      push({
        url: `${location.origin}/dp/${asin.toUpperCase()}`,
        titulo: clean(heading?.getAttribute("aria-label") || heading?.textContent).replace(/^Anúncio patrocinado\s*[–-]\s*/i, ""),
        preco: money(card.querySelector(".a-price:not(.a-text-price) .a-offscreen")?.textContent),
        precoAnterior: money(card.querySelector(".a-price.a-text-price .a-offscreen")?.textContent),
        imagemUrl: card.querySelector("img.s-image")?.src || null,
      });
    }
  } else if (store === "MAGALU") {
    for (const card of document.querySelectorAll('[data-testid="product-card-container"]')) {
      const link = card.querySelector('a[data-testid="product-card-link"], a[href*="/p/"]');
      push({
        url: absolute(link?.getAttribute("href")),
        titulo: clean(card.querySelector('[data-testid="product-card-title"], h2, h3')?.textContent),
        preco: money(card.querySelector('[data-testid="product-card-price-final"], [data-testid="price-value"]')?.textContent),
        precoAnterior: money(card.querySelector('[data-testid="price-original"]')?.textContent),
        imagemUrl: card.querySelector("img")?.src || null,
      });
    }
  } else if (store === "MERCADO_LIVRE") {
    const cards = document.querySelectorAll("li.ui-search-layout__item, div.poly-card, div.ui-search-result__wrapper");
    for (const card of cards) {
      const link = card.querySelector("a.poly-component__title, h2 a, h3 a, a.ui-search-link, a[href*='MLB']");
      let url = absolute(link?.getAttribute("href"));
      if (url && /click\d*\.mercadolivre|mclics/i.test(url)) {
        const target = new URL(url).searchParams.get("url") || new URL(url).searchParams.get("u");
        url = target ? absolute(decodeURIComponent(target)) : null;
      }
      if (url) url = url.split("#")[0];
      const current = card.querySelector(".poly-price__current, .ui-search-price__second-line, .andes-money-amount:not(.andes-money-amount--previous)");
      const fraction = current?.querySelector(".andes-money-amount__fraction")?.textContent;
      const cents = current?.querySelector(".andes-money-amount__cents")?.textContent;
      const previousNode = card.querySelector("s.andes-money-amount--previous, .andes-money-amount--previous");
      const prevFraction = previousNode?.querySelector(".andes-money-amount__fraction")?.textContent;
      const prevCents = previousNode?.querySelector(".andes-money-amount__cents")?.textContent;
      push({
        url,
        titulo: clean(link?.textContent || card.querySelector("h2, h3")?.textContent),
        preco: fraction ? money(`R$ ${fraction},${cents || "00"}`) : money(current?.textContent),
        precoAnterior: prevFraction ? money(`R$ ${prevFraction},${prevCents || "00"}`) : null,
        imagemUrl: card.querySelector("img")?.getAttribute("src") || card.querySelector("img")?.dataset?.src || null,
      });
    }
  }
  return { bloqueio: null, itens: items, url: href };
}

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export async function searchStoreInBrowser({ loja, consulta, limite = 24, timeoutMs = 25000 }) {
  const build = STORE_SEARCH[loja];
  if (!build) return { ok: false, erro: "LOJA_NAO_SUPORTADA", itens: [] };
  const query = String(consulta || "").trim().slice(0, 300);
  if (query.length < 2) return { ok: false, erro: "CONSULTA_CURTA", itens: [] };
  const limit = Math.min(Math.max(Number(limite) || 24, 1), 60);
  const tab = await chrome.tabs.create({ url: build(query), active: false });
  const deadline = Date.now() + timeoutMs;
  let last = { bloqueio: null, itens: [], url: null };
  try {
    while (Date.now() < deadline) {
      await wait(1500);
      let result;
      try {
        const injected = await chrome.scripting.executeScript({
          target: { tabId: tab.id },
          func: extractListingFromPage,
          args: [loja, limit],
        });
        result = injected?.[0]?.result;
      } catch {
        continue; // Página ainda carregando ou redirecionando.
      }
      if (!result) continue;
      last = result;
      if (result.bloqueio || result.itens.length >= Math.min(limit, 8)) break;
      const info = await chrome.tabs.get(tab.id).catch(() => null);
      if (info?.status === "complete" && result.itens.length) break;
    }
  } finally {
    chrome.tabs.remove(tab.id).catch(() => {});
  }
  return { ok: !last.bloqueio, bloqueio: last.bloqueio, itens: last.itens, urlBusca: last.url || build(query) };
}
