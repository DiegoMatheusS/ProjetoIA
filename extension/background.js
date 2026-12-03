import { searchStoreInBrowser } from "./store-search.js";

let panelWindowId = null;
let lastNormalWindowId = null;

async function saveProductUrl(url) {
  if (typeof url === "string" && /^https?:/i.test(url)) {
    const saved = await chrome.storage.local.get(["lastProductUrl"]);
    if (saved.lastProductUrl && saved.lastProductUrl !== url) {
      await chrome.storage.local.remove("lastProductCapture");
    }
    await chrome.storage.local.set({ lastProductUrl: url });
    return url;
  }
  return null;
}

async function activeTabFromNormalWindow() {
  if (lastNormalWindowId !== null) {
    try {
      const tabs = await chrome.tabs.query({ active: true, windowId: lastNormalWindowId });
      if (tabs[0]?.url && /^https?:/i.test(tabs[0].url)) return tabs[0];
    } catch {
      lastNormalWindowId = null;
    }
  }

  const windows = await chrome.windows.getAll({ populate: true, windowTypes: ["normal"] });
  const normalWindow = windows.find((item) => item.focused) || windows[0];
  return normalWindow?.tabs?.find((item) => item.active) || null;
}

function extractProductDataFromPage() {
  const clean = (value) => {
    if (value === null || value === undefined) return null;
    const text = String(value).replace(/\s+/g, " ").trim();
    return text || null;
  };

  const meta = (...selectors) => {
    for (const selector of selectors) {
      const value = document.querySelector(selector)?.getAttribute("content");
      if (clean(value)) return clean(value);
    }
    return null;
  };

  const itemprop = (...names) => {
    for (const name of names) {
      const node = document.querySelector(`[itemprop="${name}"]`);
      const value = node?.getAttribute("content") || node?.textContent;
      if (clean(value)) return clean(value);
    }
    return null;
  };

  const findProduct = (value) => {
    if (!value || typeof value !== "object") return null;
    if (Array.isArray(value)) {
      for (const item of value) {
        const found = findProduct(item);
        if (found) return found;
      }
      return null;
    }
    const type = value["@type"];
    if (type === "Product" || (Array.isArray(type) && type.includes("Product"))) {
      if (typeof value.url === 'string') {
        try {
          const candidate = new URL(value.url, location.href);
          const current = new URL(location.href);
          const canonicalHref = document.querySelector('link[rel="canonical"]')?.getAttribute('href');
          const canonical = canonicalHref ? new URL(canonicalHref, location.href) : null;
          const paths = [location.pathname, ...(canonical?.origin === location.origin ? [canonical.pathname] : [])].map(path => path.replace(/\/$/, ''));
          if (candidate.origin !== location.origin || !paths.includes(candidate.pathname.replace(/\/$/, ''))) return null;
          for (const field of ['sku', 'skuId', 'variant', 'variation']) {
            if (candidate.searchParams.has(field) && current.searchParams.has(field) && candidate.searchParams.get(field) !== current.searchParams.get(field)) return null;
          }
        } catch { return null; }
      }
      return value;
    }
    if (Array.isArray(value["@graph"])) {
      const found = findProduct(value["@graph"]);
      if (found) return found;
    }
    return null;
  };

  let product = null;
  for (const node of document.querySelectorAll('script[type="application/ld+json"]')) {
    try {
      product = findProduct(JSON.parse(node.textContent || "null"));
      if (product) break;
    } catch {
      // JSON-LD inválido não deve impedir a captura dos demais campos.
    }
  }

  const amazon = /(^|\.)amazon\.(?:com\.br|com)$/i.test(location.hostname);
  const amazonTableValue = (...labels) => {
    if (!amazon) return null;
    const wanted = labels.map((label) => label.toLowerCase());
    const rows = document.querySelectorAll(
      "#productDetails_techSpec_section_1 tr, #productDetails_detailBullets_sections1 tr, #detailBullets_feature_div li",
    );
    for (const row of rows) {
      const key = clean(row.querySelector("th, .a-text-bold")?.textContent)?.replace(/[:：]+$/, "").toLowerCase();
      if (!key || !wanted.some((label) => key === label)) continue;
      const value = clean(row.querySelector("td")?.textContent) || clean(row.textContent?.replace(row.querySelector("th, .a-text-bold")?.textContent || "", ""));
      if (value) return value;
    }
    return null;
  };

  const technicalAttributes = [];
  const unrelated = node => Boolean(node.closest?.('nav, footer, aside, [class*="related"], [class*="recommend"], [data-testid*="recommend"]'));
  const specKey = value => String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_\W]+/g, ' ').toLowerCase();
  const commercialSpec = new RegExp("avaliac|customer\\s*reviews?|^\\s*ratings?\\s*$|(?:customer|user)\\s*ratings?|review\\s*count|feedback|ranking|sales\\s*rank\\b|best\\s*seller|mais\\s*vendid|classificacao\\s*(?:dos|de)\\s*mais|parcel|installment|pagamento|payment|preco|price|frete|shipping|entrega|delivery|prazo|vendedor|seller|vendido\\s*por|loja\\b|estoque|stock|disponibilidade|availability|date\\s*first\\s*available|disponivel\\s*(?:para\\s*compra\\s*)?desde|devoluc|return\\s*policy|compras?\\s*no\\s*mes", 'i');
  const scriptSpec = new RegExp("<\\s*(?:script|style)\\b|\\b(?:var|let|const)\\s+\\w+\\s*[=;]|\\bfunction\\s*\\(|=>\\s*\\{|\\b(?:window|document)\\s*[.\\[]|\\bP\\.when\\s*\\(|\\bue\\.count\\s*\\(", 'i');
  function isTechnicalAttribute(key, value) {
    if (!specKey(key).trim() || commercialSpec.test(specKey(key))) return false;
    if (Array.isArray(value)) return value.every(item => isTechnicalAttribute(key, item));
    if (value && typeof value === 'object') return Object.entries(value).every(([k, v]) => isTechnicalAttribute(k, v));
    return value !== null && value !== undefined && value !== '' && !scriptSpec.test(String(value));
  }
  const seenAttributes = new Set();
  const addAttribute = (name, value) => {
    const key = clean(name)?.replace(/[:：]+$/, "");
    const val = clean(value);
    if (!isTechnicalAttribute(key, val) || !key || !val || key.length > 160 || val.length > 1000) return;
    const signature = `${key.toLowerCase()}::${val.toLowerCase()}`;
    if (seenAttributes.has(signature)) return;
    seenAttributes.add(signature);
    technicalAttributes.push({ name: key, value: val });
  };

  const additional = product?.additionalProperty || product?.additionalProperties || [];
  for (const item of Array.isArray(additional) ? additional : [additional]) {
    if (!item || typeof item !== "object") continue;
    const rawValue = typeof item.value === "object" ? item.value?.value : item.value;
    addAttribute(item.name, rawValue);
  }

  // Tabelas técnicas são comuns em KaBuM, Pichau, Terabyte, Amazon e Magalu.
  // Só aceitamos pares chave/valor explícitos para não transformar layout em ficha.
  for (const row of document.querySelectorAll("table tr")) {
    if (unrelated(row)) continue;
    const cells = row.querySelectorAll(":scope > th, :scope > td");
    if (cells.length >= 2) addAttribute(cells[0].textContent, cells[1].textContent);
    if (technicalAttributes.length >= 200) break;
  }

  if (technicalAttributes.length < 200) {
    for (const dt of document.querySelectorAll("dt")) {
      if (unrelated(dt)) continue;
      const dd = dt.nextElementSibling?.matches?.("dd") ? dt.nextElementSibling : null;
      if (dd) addAttribute(dt.textContent, dd.textContent);
      if (technicalAttributes.length >= 200) break;
    }
  }

  if (technicalAttributes.length < 200) {
    const containers = document.querySelectorAll(
      '[class*="spec"], [id*="spec"], [class*="technical"], [id*="technical"], ' +
      '[class*="caracter"], [id*="caracter"], [class*="ficha"], [id*="ficha"], ' +
      '[class*="product-detail"], [id*="product-detail"], #detailBullets_feature_div',
    );
    for (const container of Array.from(containers).slice(0, 50)) {
      if (unrelated(container)) continue;
      for (const node of Array.from(container.querySelectorAll("li, p, div")).slice(0, 300)) {
        const direct = Array.from(node.children || []).filter((child) =>
          ["SPAN", "DIV", "STRONG", "B"].includes(child.tagName),
        );
        if (direct.length === 2 && !direct.some((child) => child.querySelector("div, li, p"))) {
          addAttribute(direct[0].textContent, direct[1].textContent);
        }
        const line = clean(node.textContent);
        if (line && line.includes(":") && line.length <= 1200) {
          const separator = line.indexOf(":");
          const key = line.slice(0, separator).trim();
          const value = line.slice(separator + 1).trim();
          if (key.length >= 1 && key.length <= 160 && value) addAttribute(key, value);
        }
        if (technicalAttributes.length >= 200) break;
      }
      if (technicalAttributes.length >= 200) break;
    }
  }

  const attributeValue = (...labels) => {
    const wanted = labels.map((label) => String(label).toLowerCase());
    for (const item of technicalAttributes) {
      const key = String(item.name || "").toLowerCase();
      if (wanted.some((label) => key === label || key.includes(label))) return clean(item.value);
    }
    return null;
  };

  const featureBullets = Array.from(
    document.querySelectorAll(
      "#feature-bullets li span.a-list-item, [class*='feature'] li, [class*='highlights'] li",
    ),
  )
    .map((node) => clean(node.textContent))
    .filter(Boolean)
    .slice(0, 30);

  const productDescription = clean(product?.description) ||
    clean(document.querySelector("#productDescription, [itemprop='description'], [data-testid*='description']")?.textContent) ||
    clean(document.querySelector("[class*='product-description'], [class*='description__content']")?.textContent) ||
    clean(featureBullets.join(" | ")) ||
    meta('meta[name="description"]', 'meta[property="og:description"]');

  let productImage = product?.image;
  if (Array.isArray(productImage)) productImage = productImage[0];
  if (productImage && typeof productImage === "object") productImage = productImage.url;
  productImage = clean(productImage) ||
    clean(document.querySelector("#landingImage, #imgBlkFront")?.getAttribute("data-old-hires")) ||
    clean(document.querySelector("#landingImage, #imgBlkFront")?.getAttribute("src")) ||
    meta('meta[property="og:image"]', 'meta[name="twitter:image"]') ||
    itemprop("image");

  const brandValue = product?.brand;
  const amazonByline = amazon ? clean(document.querySelector("#bylineInfo")?.textContent) : null;
  const brand = clean(
    typeof brandValue === "object" && brandValue !== null
      ? brandValue.name
      : brandValue,
  ) || itemprop("brand") || attributeValue("marca", "brand", "fabricante", "manufacturer") || amazonTableValue("marca", "brand", "fabricante") ||
    (amazonByline ? amazonByline.replace(/^(?:visite a loja (?:da?|do) |marca:\s*|brand:\s*)/i, "").trim() : null) ||
    meta('meta[property="product:brand"]', 'meta[name="brand"]');

  const gtin = clean(
    product?.gtin || product?.gtin14 || product?.gtin13 || product?.gtin12 || product?.gtin8,
  ) || itemprop("gtin", "gtin14", "gtin13", "gtin12", "gtin8") ||
    attributeValue("ean", "gtin", "código de barras", "codigo de barras", "upc") ||
    amazonTableValue("ean", "gtin", "código de barras") ||
    meta('meta[name="gtin"]', 'meta[property="product:gtin"]');

  const model = clean(product?.model) || itemprop("model") ||
    attributeValue("modelo", "model", "número do modelo", "numero do modelo") ||
    amazonTableValue("número do modelo", "número do modelo do item", "modelo", "model number") ||
    meta('meta[name="model"]', 'meta[property="product:model"]');
  const mpn = clean(product?.mpn) || itemprop("mpn") ||
    attributeValue("mpn", "part number", "número da peça", "numero da peca", "referência do fabricante", "referencia do fabricante") ||
    amazonTableValue("número da peça", "referência do fabricante", "manufacturer part number", "mpn") ||
    meta('meta[name="mpn"]', 'meta[property="product:mpn"]');

  const name = (amazon ? clean(document.querySelector("#productTitle")?.textContent) : null) ||
    clean(document.querySelector('h1, [data-testid="product-title"]')?.textContent) ||
    clean(product?.name) || meta('meta[property="og:title"]', 'meta[name="twitter:title"]') || clean(document.title);

  let offer = product?.offers;
  if (Array.isArray(offer)) offer = offer[0];
  const amazonPrice = amazon ? clean(
    document.querySelector(
      "#corePriceDisplay_desktop_feature_div .priceToPay .a-offscreen, " +
      "#corePrice_feature_div .priceToPay .a-offscreen, " +
      "#apex_desktop .priceToPay .a-offscreen, " +
      "#price_inside_buybox, #priceblock_ourprice, #priceblock_dealprice",
    )?.textContent,
  ) : null;
  const storePriceSelectors = [
    "[data-testid='price']", "[data-testid='price-value']", "[data-testid='product-price']",
    "#valVista", ".valVista", "#valor-promocional",
    "[class*='finalPrice']", "[class*='pricePix']", "[class*='precoAvista']",
    "[class*='product-price-value']", "[class*='price--current']",
  ];
  let visibleStorePrice = null;
  for (const selector of storePriceSelectors) {
    for (const node of Array.from(document.querySelectorAll(selector)).slice(0, 8)) {
      const text = clean(node.textContent);
      if (!text || !/R\$\s*[0-9]/i.test(text) || /\b\d{1,2}\s*x\b|parcela|sem\s+juros/i.test(text)) continue;
      const amounts = text.match(/R\$\s*[0-9][0-9.,]*/gi) || [];
      if (amounts.length === 1) {
        visibleStorePrice = amounts[0];
        break;
      }
    }
    if (visibleStorePrice) break;
  }
  let mercadoLivrePrice = null;
  if (/(^|\.)mercado(?:livre|libre)\.com(?:\.[a-z]{2})?$/i.test(location.hostname)) {
    const priceSelectors = ['.ui-pdp-price__second-line .andes-money-amount', '.ui-pdp-price__main-container .andes-money-amount', '[data-testid="price-part"] .andes-money-amount'];
    for (const selector of priceSelectors) {
      for (const node of document.querySelectorAll(selector)) {
        if (node.classList?.contains('andes-money-amount--previous') || node.closest?.('s, del') || unrelated(node)) continue;
        const context = clean(node.parentElement?.innerText) || '';
        if (/\b\d{1,2}\s*x\b|parcela|sem\s+juros/i.test(context)) continue;
        const fraction = node.querySelector('.andes-money-amount__fraction, [data-andes-money-amount-fraction="true"]');
        const cents = node.querySelector('.andes-money-amount__cents, [data-andes-money-amount-cents="true"]');
        const whole = String(fraction?.textContent || '').replace(/\D/g, '');
        if (!whole) continue;
        const decimal = String(cents?.textContent || '').replace(/\D/g, '').slice(0, 2).padEnd(2, '0');
        const amount = Number(whole) + Number(decimal) / 100;
        if (Number.isFinite(amount) && amount > 0 && amount <= 100000000) { mercadoLivrePrice = String(amount); break; }
      }
      if (mercadoLivrePrice) break;
    }
  }
  const rawPrice = amazonPrice || mercadoLivrePrice || clean(offer?.price) || itemprop("price") ||
    meta('meta[property="product:price:amount"]', 'meta[itemprop="price"]') || visibleStorePrice;
  let preco = null;
  if (rawPrice) {
    let normalized = rawPrice.replace(/[^0-9.,]/g, "");
    const lastComma = normalized.lastIndexOf(",");
    const lastDot = normalized.lastIndexOf(".");
    if (lastComma > lastDot) normalized = normalized.replace(/\./g, "").replace(",", ".");
    else if (lastDot > lastComma) normalized = normalized.replace(/,/g, "");
    else normalized = normalized.replace(",", ".");
    const parsed = Number(normalized);
    if (Number.isFinite(parsed) && parsed > 0) preco = Math.round(parsed * 100) / 100;
  }

  const pathMatch = location.pathname.match(/\/(?:dp|gp\/(?:aw\/d|product)|product)\/([A-Z0-9]{10})(?:[/?]|$)/i);
  const queryAsin = new URL(location.href).searchParams.get("asin");
  const domAsin = amazon
    ? document.querySelector("input#ASIN, input[name='ASIN'], input#twister-plus-asin")?.value || document.querySelector("#ASIN")?.getAttribute("value")
    : document.querySelector("[data-asin]")?.getAttribute("data-asin");
  const asinCandidate = clean(pathMatch?.[1] || queryAsin || domAsin);
  const asin = asinCandidate && /^[A-Z0-9]{10}$/i.test(asinCandidate)
    ? asinCandidate.toUpperCase()
    : null;

  const data = {
    nome: name ? name.slice(0, 300) : null,
    marca: brand,
    modelo: model,
    mpn,
    gtin: gtin ? gtin.replace(/[^0-9A-Za-z-]/g, "") : null,
    asin,
    preco,
    descricao: productDescription,
    imagemUrl: productImage,
    atributos: technicalAttributes,
  };
  return Object.fromEntries(Object.entries(data).filter(([, value]) => value !== null && value !== ""));
}

async function captureProductData(tab) {
  const url = tab?.url;
  if (!tab?.id || !url || !/^https?:/i.test(url)) return null;
  await saveProductUrl(url);
  try {
    const injected = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: extractProductDataFromPage,
    });
    const dados = injected?.[0]?.result && typeof injected[0].result === "object"
      ? injected[0].result
      : {};
    const capture = { url, dados, capturadoEm: Date.now() };
    await chrome.storage.local.set({ lastProductCapture: capture });
    return capture;
  } catch {
    const saved = await chrome.storage.local.get(["lastProductCapture"]);
    if (saved.lastProductCapture?.url === url) return saved.lastProductCapture;
    return { url, dados: {} };
  }
}

async function findExistingPanel() {
  const panelUrl = chrome.runtime.getURL("popup.html");
  const windows = await chrome.windows.getAll({ populate: true });
  return windows.find((win) => win.tabs?.some((item) => item.url === panelUrl)) || null;
}

chrome.action.onClicked.addListener(async (tab) => {
  if (tab?.windowId !== undefined) lastNormalWindowId = tab.windowId;
  await captureProductData(tab);

  if (panelWindowId !== null) {
    try {
      await chrome.windows.update(panelWindowId, { focused: true });
      return;
    } catch {
      panelWindowId = null;
    }
  }

  const existing = await findExistingPanel();
  if (existing?.id !== undefined) {
    panelWindowId = existing.id;
    await chrome.windows.update(existing.id, { focused: true });
    return;
  }

  const created = await chrome.windows.create({
    url: chrome.runtime.getURL("popup.html"),
    type: "popup",
    width: 520,
    height: 720,
    focused: true,
  });
  panelWindowId = created.id ?? null;
});

chrome.windows.onRemoved.addListener((windowId) => {
  if (windowId === panelWindowId) panelWindowId = null;
  if (windowId === lastNormalWindowId) lastNormalWindowId = null;
});

chrome.windows.onFocusChanged.addListener(async (windowId) => {
  if (windowId === chrome.windows.WINDOW_ID_NONE || windowId === panelWindowId) return;
  try {
    const win = await chrome.windows.get(windowId);
    if (win.type !== "normal") return;
    lastNormalWindowId = windowId;
    const tab = await activeTabFromNormalWindow();
    await saveProductUrl(tab?.url);
  } catch {
    // A janela pode ter sido fechada entre os eventos.
  }
});

chrome.tabs.onActivated.addListener(async ({ windowId }) => {
  try {
    const win = await chrome.windows.get(windowId);
    if (win.type !== "normal") return;
    lastNormalWindowId = windowId;
    const tab = await activeTabFromNormalWindow();
    await saveProductUrl(tab?.url);
  } catch {
    // Ignora tabs/janelas encerradas durante a troca.
  }
});

chrome.tabs.onUpdated.addListener(async (_tabId, changeInfo, tab) => {
  if (!changeInfo.url && changeInfo.status !== "complete") return;
  if (tab.windowId !== lastNormalWindowId || !tab.active) return;
  await saveProductUrl(tab.url);
});

const ADMIN_ORIGINS = /^(https:\/\/(www\.)?criabyte\.com\.br|https:\/\/[a-z0-9-]+\.frontend-pc3d\.pages\.dev|http:\/\/localhost(:\d+)?)$/;

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type === "SEARCH_OFFERS_IN_BROWSER") {
    // Só o painel admin (via admin-bridge.js) pode pedir buscas.
    if (!sender.tab || !ADMIN_ORIGINS.test(sender.origin || "")) {
      sendResponse({ ok: false, erro: "ORIGEM_NAO_PERMITIDA", itens: [] });
      return false;
    }
    searchStoreInBrowser(message.payload || {})
      .then(sendResponse)
      .catch((error) => sendResponse({ ok: false, erro: String(error?.message || error), itens: [] }));
    return true;
  }

  if (message?.type === "GET_CURRENT_PRODUCT_URL") {
    activeTabFromNormalWindow()
      .then(async (tab) => {
        const url = await saveProductUrl(tab?.url);
        sendResponse({ url });
      })
      .catch(() => sendResponse({ url: null }));
    return true;
  }

  if (message?.type === "GET_CURRENT_PRODUCT_DATA") {
    activeTabFromNormalWindow()
      .then(captureProductData)
      .then((capture) => sendResponse(capture || { url: null, dados: {} }))
      .catch(() => sendResponse({ url: null, dados: {} }));
    return true;
  }

  return false;
});
