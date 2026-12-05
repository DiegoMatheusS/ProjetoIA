import os
from urllib.parse import urlencode

import requests
from bs4 import BeautifulSoup
from loguru import logger
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
from ..utils.rate_limiter import PoliteRateLimiter


class BrowserScraper:
    def __init__(self):
        self.timeout_ms = int(os.getenv("BROWSER_TIMEOUT_MS", "30000"))
        self.headless = os.getenv("HEADLESS", "true").lower() != "false"
        self.rate_limiter = PoliteRateLimiter(
            min_delay=float(os.getenv("BROWSER_MIN_DELAY_SECONDS", "1.8")),
            jitter=float(os.getenv("BROWSER_JITTER_SECONDS", "0.6")),
        )


    def surfsky_configured(self):
        if not os.getenv("SURFSKY_TOKEN", "").strip():
            return False
        # SURFSKY_ENABLED=auto (padrão): no PC do admin (Windows, IP residencial)
        # o Chromium local já abre as lojas e o Surfsky só acrescentava 20-60 s
        # de espera antes de falhar. Em servidor (Linux/cloud) segue ligado.
        mode = os.getenv("SURFSKY_ENABLED", "auto").strip().lower()
        if mode in {"0", "false", "no", "nao", "não", "off"}:
            return False
        if mode in {"1", "true", "yes", "sim", "on"}:
            return True
        return os.name != "nt"

    def fetch_surfsky(self, url: str, interaction_profile: str | None = None):
        """Abre a pagina em um Chromium cloud do Surfsky.

        A sessao e criada pela API /profiles/one_time e o Playwright conecta
        ao ws_url retornado. O token nunca e logado nem devolvido.
        """
        token = os.getenv("SURFSKY_TOKEN", "").strip()
        if not token:
            return {"error": "SURFSKY_NAO_CONFIGURADO", "final_url": url, "surfsky": True}

        api_base = os.getenv("SURFSKY_API_URL", "https://api-public.surfsky.io").strip().rstrip("/")
        country = (os.getenv("SURFSKY_PROXY_COUNTRY", "br").strip() or "br").lower()
        tier = os.getenv("SURFSKY_PROXY_TIER", "").strip().lower()
        proxy_url = os.getenv("SURFSKY_PROXY_URL", "").strip()
        inactive_timeout = max(45, int(os.getenv("SURFSKY_INACTIVE_KILL_TIMEOUT", "90")))

        if proxy_url:
            proxy_payload = proxy_url
            proxy_label = "custom"
        else:
            proxy_payload = {"country": country} if country else {}
            if tier:
                proxy_payload["tier"] = tier
            proxy_label = tier or "auto"

        payload = {
            "fingerprint": {"os": os.getenv("SURFSKY_FINGERPRINT_OS", "win").strip() or "win"},
            "browser_settings": {"inactive_kill_timeout": inactive_timeout},
        }
        if proxy_payload:
            payload["proxy"] = proxy_payload

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Cloud-Api-Token": token,
        }
        profile_uuid = None
        browser = None

        try:
            logger.info(
                f"Iniciando Surfsky: host={api_base.replace('https://', '').replace('http://', '')} "
                f"proxy={proxy_label} pais={country or 'auto'}"
            )
            response = requests.post(
                f"{api_base}/profiles/one_time",
                headers=headers,
                json=payload,
                timeout=max(60, int(self.timeout_ms / 1000) + 30),
            )
            if response.status_code >= 400:
                detail = (response.text or "").strip().replace("\n", " ")[:500]
                return {
                    "error": f"Surfsky API HTTP {response.status_code}: {detail or 'sem detalhe'}",
                    "final_url": url,
                    "surfsky": True,
                }

            try:
                started = response.json()
            except ValueError:
                return {
                    "error": "Surfsky API retornou resposta nao-JSON ao iniciar navegador",
                    "final_url": url,
                    "surfsky": True,
                }

            if not started.get("success", True):
                code = started.get("code") or "SURFSKY_START_FALHOU"
                msg = started.get("msg") or "falha ao iniciar navegador"
                return {
                    "error": f"Surfsky API {code}: {msg}",
                    "final_url": url,
                    "surfsky": True,
                }

            ws_url = str(started.get("ws_url") or "").strip()
            profile_uuid = str(started.get("internal_uuid") or "").strip() or None
            if not ws_url:
                return {
                    "error": "Surfsky API nao retornou ws_url",
                    "final_url": url,
                    "surfsky": True,
                }

            with sync_playwright() as p:
                browser = p.chromium.connect_over_cdp(ws_url, timeout=max(self.timeout_ms, 60000))
                contexts = browser.contexts
                context = contexts[0] if contexts else browser.new_context(
                    locale="pt-BR",
                    timezone_id="America/Sao_Paulo",
                    viewport={"width": 1365, "height": 900},
                    color_scheme="light",
                )
                pages = context.pages
                page = pages[0] if pages else context.new_page()
                self.rate_limiter.wait(url)
                page.goto(url, wait_until="domcontentloaded", timeout=max(self.timeout_ms, 60000))
                page.wait_for_timeout(4000)

                if interaction_profile == "magalu":
                    # A borda do Magalu às vezes mostra uma verificação automática
                    # por poucos segundos e depois libera a própria PDP. Apenas
                    # aguardamos essa navegação normal; não resolvemos CAPTCHA nem
                    # simulamos interação de usuário.
                    for _ in range(4):
                        try:
                            current_url = page.url.lower()
                            sample = f"{page.title()}\n{page.locator('body').inner_text(timeout=5000)[:3500]}".casefold()
                        except Exception:
                            break
                        verification = (
                            "az-request-verify" in current_url
                            or "account-verification" in current_url
                            or "acessou nosso site de uma forma um pouco diferente do comum" in sample
                            or "para sua segurança precisamos de uma verificação rápida" in sample
                            or "para sua seguranca precisamos de uma verificacao rapida" in sample
                        )
                        if not verification:
                            break
                        page.wait_for_timeout(2500)
                        try:
                            page.wait_for_load_state("domcontentloaded", timeout=5000)
                        except Exception:
                            pass

                # v14.13: algumas PDPs do Mercado Livre deixam a ficha técnica
                # atrás de conteúdo preguiçoso/expansível. O perfil de interação
                # só rola a própria PDP e tenta expandir botões de características/
                # descrição. Não navega por resultados nem por outras ofertas.
                if interaction_profile == "mercadolivre":
                    try:
                        page.locator("h1").first.wait_for(state="visible", timeout=12000)
                    except Exception:
                        pass
                    try:
                        page.evaluate("window.scrollTo(0, Math.max(700, document.body.scrollHeight * 0.45))")
                        page.wait_for_timeout(900)
                    except Exception:
                        pass

                    expand_labels = [
                        "Ver características do produto",
                        "Ver caracteristicas do produto",
                        "Ver características",
                        "Ver caracteristicas",
                        "Ver todas as características",
                        "Ver todas as caracteristicas",
                        "Mostrar todas as características",
                        "Mostrar todas as caracteristicas",
                        "Ver mais características",
                        "Ver mais caracteristicas",
                        "Ver descrição completa",
                        "Ver descricao completa",
                    ]
                    for label in expand_labels:
                        for selector in (
                            f'button:has-text("{label}")',
                            f'a:has-text("{label}")',
                            f'[role="button"]:has-text("{label}")',
                        ):
                            try:
                                locator = page.locator(selector).first
                                if locator.count() and locator.is_visible():
                                    locator.click(timeout=2500)
                                    page.wait_for_timeout(700)
                                    break
                            except Exception:
                                continue
                    try:
                        page.evaluate("window.scrollTo(0, Math.max(1200, document.body.scrollHeight * 0.72))")
                        page.wait_for_timeout(1200)
                    except Exception:
                        pass

                # A verificacao do Magalu pode ser resolvida pelo navegador
                # cloud alguns segundos depois do primeiro DOMContentLoaded. Nao
                # declaramos bloqueio imediatamente: aguardamos a mesma pagina,
                # sem navegar para outros produtos e sem interagir com CAPTCHA.
                if interaction_profile == "magalu":
                    for _ in range(6):
                        try:
                            probe_url = page.url
                            probe_title = page.title()
                            probe_text = page.locator("body").inner_text(timeout=5000)
                            probe_sample = f"{probe_title}\n{probe_text[:5000]}".casefold()
                            verification = (
                                "account-verification" in probe_url.lower()
                                or "az-request-verify" in probe_url.lower()
                                or "acessou nosso site de uma forma um pouco diferente do comum" in probe_sample
                                or "para sua segurança precisamos de uma verificação rápida" in probe_sample
                                or "para sua seguranca precisamos de uma verificacao rapida" in probe_sample
                                or "access denied" in probe_sample
                                or "403 forbidden" in probe_sample
                            )
                            if not verification:
                                break
                        except Exception:
                            pass
                        page.wait_for_timeout(2000)

                final_url = page.url
                title = page.title()
                html = page.content()
                body_text = page.locator("body").inner_text(timeout=10000)
                sample = f"{title}\n{body_text[:5000]}".casefold()
                blocked = (
                    "account-verification" in final_url.lower()
                    or "az-request-verify" in final_url.lower()
                    or "acessou nosso site de uma forma um pouco diferente do comum" in sample
                    or "para sua segurança precisamos de uma verificação rápida" in sample
                    or "para sua seguranca precisamos de uma verificacao rapida" in sample
                    or "access denied" in sample
                    or "403 forbidden" in sample
                )
                return {
                    "html": html,
                    "text": body_text,
                    "title": title,
                    "final_url": final_url,
                    "blocked": blocked,
                    "surfsky": True,
                    "surfsky_mode": "CDP_ONE_TIME",
                    "proxy": proxy_label,
                    "proxy_country": country or None,
                }
        except Exception as exc:
            return {
                "error": f"Falha no Surfsky: {type(exc).__name__}: {exc}",
                "final_url": url,
                "surfsky": True,
            }
        finally:
            if browser is not None:
                try:
                    browser.close()
                except Exception:
                    pass
            if profile_uuid:
                try:
                    requests.post(
                        f"{api_base}/profiles/{profile_uuid}/stop",
                        headers=headers,
                        json={},
                        timeout=15,
                    )
                except Exception:
                    pass

    def browserless_configured(self):
        return bool(os.getenv("BROWSERLESS_TOKEN", "").strip())

    def fetch_browserless(self, url: str):
        """Abre a pagina no Browserless usando proxy residencial configurado.

        v14.8: tenta primeiro Playwright/CDP e, se a conexao WebSocket falhar,
        usa a REST API /content. O token nunca e logado nem devolvido.
        """
        token = os.getenv("BROWSERLESS_TOKEN", "").strip()
        if not token:
            return {"error": "BROWSERLESS_NAO_CONFIGURADO", "final_url": url, "browserless": True}

        ws_base = os.getenv("BROWSERLESS_WS_URL", "wss://production-sfo.browserless.io").strip().rstrip("/")
        http_base = os.getenv("BROWSERLESS_HTTP_URL", "https://production-sfo.browserless.io").strip().rstrip("/")
        proxy = os.getenv("BROWSERLESS_PROXY", "residential").strip() or "residential"
        country = os.getenv("BROWSERLESS_PROXY_COUNTRY", "BR").strip() or "BR"
        sticky = os.getenv("BROWSERLESS_PROXY_STICKY", "true").strip().lower() not in {"0", "false", "no", "nao"}
        stealth = os.getenv("BROWSERLESS_STEALTH", "true").strip().lower() not in {"0", "false", "no", "nao"}
        locale_match = os.getenv("BROWSERLESS_PROXY_LOCALE_MATCH", "true").strip().lower() not in {"0", "false", "no", "nao"}

        params = {
            "token": token,
            "proxy": proxy,
            "proxyCountry": country,
            "proxySticky": "true" if sticky else "false",
            "proxyLocaleMatch": "true" if locale_match else "false",
        }

        # Browserless BaaS v2 / Playwright CDP. O caminho stealth documentado e /stealth.
        ws_host = ws_base
        if stealth and not ws_host.endswith("/stealth"):
            ws_host += "/stealth"
        ws_endpoint = f"{ws_host}?{urlencode(params)}"
        cdp_error = None

        with sync_playwright() as p:
            browser = None
            try:
                safe_host = ws_host.replace("wss://", "").replace("ws://", "")
                logger.info(
                    f"Abrindo Browserless: host={safe_host} proxy={proxy} "
                    f"pais={country} sticky={sticky} stealth={stealth}"
                )
                browser = p.chromium.connect_over_cdp(ws_endpoint, timeout=max(self.timeout_ms, 60000))
                contexts = browser.contexts
                context = contexts[0] if contexts else browser.new_context(
                    locale="pt-BR",
                    timezone_id="America/Sao_Paulo",
                    viewport={"width": 1365, "height": 900},
                    color_scheme="light",
                )
                page = context.new_page()
                self.rate_limiter.wait(url)
                page.goto(url, wait_until="domcontentloaded", timeout=max(self.timeout_ms, 60000))
                page.wait_for_timeout(3500)
                final_url = page.url
                title = page.title()
                html = page.content()
                body_text = page.locator("body").inner_text(timeout=10000)
                sample = f"{title}\n{body_text[:5000]}".casefold()
                blocked = (
                    "account-verification" in final_url.lower()
                    or "az-request-verify" in final_url.lower()
                    or "acessou nosso site de uma forma um pouco diferente do comum" in sample
                    or "para sua segurança precisamos de uma verificação rápida" in sample
                    or "para sua seguranca precisamos de uma verificacao rapida" in sample
                    or "access denied" in sample
                    or "403 forbidden" in sample
                )
                return {
                    "html": html,
                    "text": body_text,
                    "title": title,
                    "final_url": final_url,
                    "blocked": blocked,
                    "browserless": True,
                    "browserless_mode": "CDP",
                    "proxy": proxy,
                    "proxy_country": country,
                }
            except Exception as exc:
                cdp_error = f"{type(exc).__name__}: {exc}"
                logger.warning(f"Browserless CDP falhou; tentando REST /content: {type(exc).__name__}")
            finally:
                if browser is not None:
                    try:
                        browser.close()
                    except Exception:
                        pass

        # Fallback REST oficial. Ajuda a distinguir problema de CDP de problema de token/plano/proxy.
        rest_params = dict(params)
        if stealth:
            rest_params["stealth"] = "true"
        endpoint = f"{http_base}/content?{urlencode(rest_params)}"
        try:
            response = requests.post(
                endpoint,
                json={
                    "url": url,
                    "gotoOptions": {"waitUntil": "domcontentloaded", "timeout": max(self.timeout_ms, 60000)},
                },
                timeout=max(90, int(self.timeout_ms / 1000) + 30),
                headers={"Content-Type": "application/json"},
            )
            if response.status_code >= 400:
                detail = (response.text or "").strip().replace("\n", " ")[:500]
                return {
                    "error": f"Browserless REST HTTP {response.status_code}: {detail or 'sem detalhe'}",
                    "final_url": url,
                    "browserless": True,
                    "browserless_mode": "REST_CONTENT",
                    "cdp_error": cdp_error,
                }
            html = response.text or ""
            soup = BeautifulSoup(html, "html.parser")
            title = soup.title.get_text(" ", strip=True) if soup.title else ""
            body_text = soup.get_text("\n", strip=True)
            sample = f"{title}\n{body_text[:5000]}".casefold()
            blocked = (
                "acessou nosso site de uma forma um pouco diferente do comum" in sample
                or "para sua segurança precisamos de uma verificação rápida" in sample
                or "para sua seguranca precisamos de uma verificacao rapida" in sample
                or "access denied" in sample
                or "403 forbidden" in sample
            )
            return {
                "html": html,
                "text": body_text,
                "title": title,
                "final_url": url,
                "blocked": blocked,
                "browserless": True,
                "browserless_mode": "REST_CONTENT",
                "proxy": proxy,
                "proxy_country": country,
                "cdp_error": cdp_error,
            }
        except Exception as exc:
            return {
                "error": f"Falha no Browserless CDP e REST: CDP={cdp_error}; REST={type(exc).__name__}: {exc}",
                "final_url": url,
                "browserless": True,
            }

    def fetch(self, url: str, *, public_only=False, product_details=False):
        from ..utils.public_http import validate_public_url
        import re
        import time

        if public_only:
            validate_public_url(url)
        deadline = time.monotonic() + self.timeout_ms / 1000
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=self.headless)
            context = browser.new_context(
                locale="pt-BR",
                timezone_id="America/Sao_Paulo",
                viewport={"width": 1365, "height": 900},
                color_scheme="light",
                service_workers="block" if public_only else "allow",
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/152.0.0.0 Safari/537.36"
                ),
            )
            if public_only:
                def public_route(route):
                    try:
                        if route.request.resource_type in {"image", "media", "font"}:
                            route.abort()
                            return
                        validate_public_url(route.request.url)
                    except (ValueError, OSError):
                        route.abort()
                        return
                    route.continue_()

                context.route("**/*", public_route)
                if hasattr(context, "route_web_socket"):
                    context.route_web_socket("**/*", lambda websocket: websocket.close())
            page = context.new_page()
            try:
                self.rate_limiter.wait(url)
                logger.info(f"Abrindo navegador: {url}")
                remaining_ms = max(1, int((deadline - time.monotonic()) * 1000))
                page.goto(url, wait_until="domcontentloaded", timeout=remaining_ms)
                page.wait_for_timeout(min(2500, max(0, int((deadline - time.monotonic()) * 1000) - 1000)))
                if product_details:
                    label = re.compile(r"^(?:(?:ver |mostrar |ler )?descri[cç][aã]o(?: do produto| completa)?|description|especifica[cç][oõ]es(?: t[eé]cnicas)?|specifications|ficha t[eé]cnica|caracter[ií]sticas)$", re.I)
                    # Somente abas/botões de descrição e ficha, nunca compra/login.
                    for role in ("tab", "button"):
                        for control in page.get_by_role(role, name=label).all()[:3]:
                            if time.monotonic() + 1 >= deadline:
                                break
                            try:
                                if control.is_visible():
                                    control.click(timeout=600)
                            except PlaywrightTimeoutError:
                                pass
                    if time.monotonic() + 1 < deadline:
                        page.evaluate("window.scrollBy(0, Math.min(document.body.scrollHeight, 1200))")
                        page.wait_for_timeout(500)
                final_url = page.url
                if public_only:
                    validate_public_url(final_url)
                title = page.title()
                html = page.content()
                body_text = page.locator("body").inner_text(timeout=max(1, min(5000, int((deadline - time.monotonic()) * 1000))))
                sample = f"{title}\n{body_text[:5000]}".casefold()
                blocked = (
                    "account-verification" in final_url.lower()
                    or "az-request-verify" in final_url.lower()
                    or "acessou nosso site de uma forma um pouco diferente do comum" in sample
                    or "para sua segurança precisamos de uma verificação rápida" in sample
                    or "para sua seguranca precisamos de uma verificacao rapida" in sample
                    or "verify you are human" in sample
                    or "verificação de segurança" in title.casefold()
                    or "verificacao de seguranca" in title.casefold()
                    or "captcha" in title.casefold()
                    or "não é possível acessar a página" in sample
                    or "nao e possivel acessar a pagina" in sample
                    or "this site can't be reached" in sample
                    or "this site can’t be reached" in sample
                    or "access denied" in sample
                    or "403 forbidden" in sample
                    or "err_connection_" in sample
                    or "err_timed_out" in sample
                )
                return {
                    "html": html,
                    "text": body_text,
                    "title": title,
                    "final_url": final_url,
                    "blocked": blocked,
                }
            except PlaywrightTimeoutError as exc:
                return {"error": f"Timeout do navegador: {exc}", "final_url": page.url}
            finally:
                context.close()
                browser.close()
