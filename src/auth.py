"""Authentification Vinted : login, sauvegarde/chargement des cookies."""

import json
import logging
import os
import time
import random

import config

logger = logging.getLogger(__name__)


def _human_delay():
    time.sleep(random.uniform(config.MIN_ACTION_DELAY, config.MAX_ACTION_DELAY))


def login(email: str, password: str):
    """Navigue sur vinted.fr/login, remplit les champs, soumet et sauvegarde les cookies."""
    try:
        from scrapling.fetchers import PlayWrightFetcher

        logger.info("Lancement du login Vinted pour %s", email)

        fetcher = PlayWrightFetcher(auto_match=False)

        # Naviguer vers la page de login
        page_result = fetcher.fetch(
            config.VINTED_LOGIN_URL,
            headless=True,
            network_idle=True,
        )

        # Utiliser Playwright directement pour interagir avec les formulaires
        with fetcher.async_fetch.__func__.__code__ if False else _login_with_playwright(
            fetcher, email, password
        ) as session_data:
            pass

        return session_data

    except Exception as e:
        logger.error("Erreur lors du login : %s", e)
        raise


def _login_with_playwright(fetcher, email: str, password: str):
    """Effectue le login via Playwright et retourne les données de session."""
    import asyncio
    from playwright.async_api import async_playwright

    async def _do_login():
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                )
            )
            page = await context.new_page()

            try:
                logger.info("Navigation vers %s", config.VINTED_LOGIN_URL)
                await page.goto(config.VINTED_LOGIN_URL, wait_until="networkidle")
                _human_delay_sync()

                # Accepter les cookies si présent
                try:
                    await page.click(
                        'button[data-testid="gdpr-banner-accept-all"]',
                        timeout=5000,
                    )
                    logger.info("Cookies acceptés")
                    _human_delay_sync()
                except Exception:
                    pass

                # Remplir email
                await page.fill('input[name="email"]', email)
                _human_delay_sync()

                # Remplir password
                await page.fill('input[name="password"]', password)
                _human_delay_sync()

                # Soumettre le formulaire
                await page.click('button[type="submit"]')
                await page.wait_for_load_state("networkidle")
                _human_delay_sync()

                # Vérifier la redirection
                current_url = page.url
                if "/login" in current_url:
                    logger.error("Login échoué : toujours sur la page de login")
                    raise ValueError("Identifiants invalides ou captcha requis")

                logger.info("Login réussi, URL actuelle : %s", current_url)

                # Sauvegarder les cookies
                cookies = await context.cookies()
                _save_cookies(cookies)

                return {"cookies": cookies, "logged_in": True}

            finally:
                await browser.close()

    def _human_delay_sync():
        time.sleep(random.uniform(config.MIN_ACTION_DELAY, config.MAX_ACTION_DELAY))

    return asyncio.run(_do_login())


class _ContextManager:
    def __init__(self, fetcher, email, password):
        self.fetcher = fetcher
        self.email = email
        self.password = password
        self._result = None

    def __enter__(self):
        self._result = _login_with_playwright(self.fetcher, self.email, self.password)
        return self._result

    def __exit__(self, *args):
        pass


def _save_cookies(cookies: list):
    """Sauvegarde les cookies dans data/cookies.json."""
    os.makedirs(config.DATA_DIR, exist_ok=True)
    with open(config.COOKIES_FILE, "w", encoding="utf-8") as f:
        json.dump(cookies, f, indent=2)
    logger.info("Cookies sauvegardés dans %s (%d cookies)", config.COOKIES_FILE, len(cookies))


def load_session():
    """Charge les cookies existants et retourne une session active."""
    if not os.path.exists(config.COOKIES_FILE):
        logger.info("Aucun fichier de cookies trouvé : %s", config.COOKIES_FILE)
        return None

    try:
        with open(config.COOKIES_FILE, "r", encoding="utf-8") as f:
            cookies = json.load(f)

        logger.info("Session chargée depuis %s (%d cookies)", config.COOKIES_FILE, len(cookies))
        return {"cookies": cookies, "logged_in": True}
    except Exception as e:
        logger.error("Erreur lors du chargement de la session : %s", e)
        return None


def is_session_valid(session: dict) -> bool:
    """Vérifie si la session est toujours valide via une requête authentifiée."""
    if not session or not session.get("cookies"):
        return False

    try:
        import asyncio
        from playwright.async_api import async_playwright

        async def _check():
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                context = await browser.new_context()

                # Injecter les cookies
                await context.add_cookies(session["cookies"])
                page = await context.new_page()

                try:
                    await page.goto(
                        f"{config.VINTED_BASE_URL}/member/profile",
                        wait_until="networkidle",
                        timeout=15000,
                    )
                    current_url = page.url
                    is_valid = "/login" not in current_url
                    logger.info(
                        "Vérification session : %s (URL: %s)",
                        "valide" if is_valid else "invalide",
                        current_url,
                    )
                    return is_valid
                finally:
                    await browser.close()

        return asyncio.run(_check())

    except Exception as e:
        logger.error("Erreur lors de la vérification de session : %s", e)
        return False


def ensure_valid_session(email: str, password: str) -> dict:
    """Charge la session existante ou relance le login si invalide."""
    session = load_session()

    if session and is_session_valid(session):
        logger.info("Session existante valide, réutilisation")
        return session

    logger.info("Session invalide ou inexistante, lancement du login")
    return _login_with_playwright(None, email, password)


def get_playwright_context():
    """Retourne un context manager Playwright avec les cookies injectés."""
    session = load_session()
    if not session:
        raise RuntimeError("Aucune session disponible. Lancez d'abord login().")
    return session
