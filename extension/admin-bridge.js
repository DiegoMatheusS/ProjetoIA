// Ponte entre o painel admin do Criabyte e a extensão. A página não precisa
// saber o ID da extensão: ela conversa por window.postMessage.
(() => {
  const announce = () => window.postMessage({
    source: "criabyte-extension", type: "READY", version: chrome.runtime.getManifest().version,
    recursos: ["BUSCA_OFERTAS"],
  }, location.origin);
  window.addEventListener("message", (event) => {
    if (event.source !== window || event.origin !== location.origin) return;
    const data = event.data;
    if (!data || data.source !== "criabyte-admin") return;
    if (data.type === "PING") return announce();
    if (data.type !== "SEARCH_OFFERS" || typeof data.requestId !== "string") return;
    chrome.runtime.sendMessage({ type: "SEARCH_OFFERS_IN_BROWSER", payload: data.payload }, (response) => {
      const error = chrome.runtime.lastError?.message;
      window.postMessage({
        source: "criabyte-extension", type: "SEARCH_OFFERS_RESULT", requestId: data.requestId,
        result: error ? { ok: false, erro: error, itens: [] } : response,
      }, location.origin);
    });
  });
  announce();
})();
