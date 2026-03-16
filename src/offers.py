"""Détection et gestion automatique des offres Vinted."""

import asyncio
import json
import logging
import os
import random
import re

import config
from src import ai

logger = logging.getLogger(__name__)


def _load_processed_ids(filepath: str) -> set:
    if not os.path.exists(filepath):
        return set()
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        return set(data) if isinstance(data, list) else set()
    except Exception as e:
        logger.error("Erreur chargement %s : %s", filepath, e)
        return set()


def _save_processed_ids(filepath: str, ids: set):
    os.makedirs(config.DATA_DIR, exist_ok=True)
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(sorted(list(ids)), f, indent=2)
    except Exception as e:
        logger.error("Erreur sauvegarde %s : %s", filepath, e)


def _parse_price(price_text: str) -> float | None:
    """Extrait un prix numérique depuis une chaîne (ex: '12,50 €' -> 12.50)."""
    if not price_text:
        return None
    cleaned = re.sub(r"[^\d,.]", "", price_text).replace(",", ".")
    try:
        return float(cleaned)
    except (ValueError, TypeError):
        return None


async def _get_pending_offers(page) -> list[dict]:
    """Scrappe les offres en attente sur tous les articles actifs."""
    offers = []

    try:
        # Page des offres reçues
        offers_url = f"{config.VINTED_BASE_URL}/my-offers"
        logger.info("Navigation vers les offres : %s", offers_url)
        await page.goto(offers_url, wait_until="networkidle", timeout=30000)
        await asyncio.sleep(random.uniform(1, 2))

        # Chercher les offres en attente
        offer_elements = await page.query_selector_all(
            '[data-testid="offer-item"], '
            '.offer-item, '
            '[class*="offer"], '
            '[href*="/offer/"]'
        )

        logger.info("%d offre(s) trouvée(s)", len(offer_elements))

        for offer_el in offer_elements:
            try:
                # Vérifier le statut (uniquement les offres "en attente")
                status_el = await offer_el.query_selector(
                    '[data-testid="offer-status"], [class*="status"], [class*="pending"]'
                )
                if status_el:
                    status_text = (await status_el.inner_text()).lower()
                    if "refus" in status_text or "accept" in status_text or "expir" in status_text:
                        continue  # Déjà traitée

                # Récupérer l'URL de l'offre
                href = await offer_el.get_attribute("href")
                if not href:
                    link = await offer_el.query_selector("a[href]")
                    if link:
                        href = await link.get_attribute("href")

                offer_id = _extract_id_from_url(href or "")

                # Récupérer le prix de l'offre
                offer_price_el = await offer_el.query_selector(
                    '[data-testid="offer-price"], [class*="offer-price"], [class*="OfferPrice"]'
                )
                offer_price_text = await offer_price_el.inner_text() if offer_price_el else ""
                offer_price = _parse_price(offer_price_text)

                # Récupérer le prix original de l'article
                original_price_el = await offer_el.query_selector(
                    '[data-testid="item-price"], [class*="item-price"], [class*="ItemPrice"]'
                )
                original_price_text = await original_price_el.inner_text() if original_price_el else ""
                original_price = _parse_price(original_price_text)

                # Récupérer l'URL de conversation associée
                conv_link = await offer_el.query_selector('a[href*="/conversation/"]')
                conv_url = None
                if conv_link:
                    conv_href = await conv_link.get_attribute("href")
                    if conv_href:
                        conv_url = (
                            conv_href
                            if conv_href.startswith("http")
                            else f"{config.VINTED_BASE_URL}{conv_href}"
                        )

                if offer_id and offer_price is not None and original_price is not None:
                    offers.append({
                        "id": offer_id,
                        "offer_price": offer_price,
                        "original_price": original_price,
                        "url": href if href and href.startswith("http") else f"{config.VINTED_BASE_URL}{href or ''}",
                        "conv_url": conv_url,
                    })
                    logger.debug(
                        "Offre trouvée : id=%s, offre=%.2f€, original=%.2f€",
                        offer_id, offer_price, original_price,
                    )

            except Exception as e:
                logger.debug("Erreur traitement élément offre : %s", e)
                continue

    except Exception as e:
        logger.error("Erreur scraping des offres : %s", e)

    return offers


def _extract_id_from_url(url: str) -> str | None:
    match = re.search(r"/(\d+)(?:[/-]|$)", url)
    return match.group(1) if match else None


async def _accept_offer(page, offer: dict) -> bool:
    """Accepte une offre."""
    try:
        await page.goto(offer["url"], wait_until="networkidle", timeout=30000)
        await asyncio.sleep(random.uniform(1, 2))

        accept_btn = await page.query_selector(
            'button[data-testid="accept-offer-button"], '
            'button[data-testid="accept-btn"], '
            '[class*="accept"]'
        )
        if accept_btn:
            await accept_btn.click()
            await asyncio.sleep(random.uniform(1, 3))

            # Confirmer si nécessaire
            confirm_btn = await page.query_selector(
                'button[data-testid="confirm-button"], '
                'button[data-testid="confirm-accept"]'
            )
            if confirm_btn:
                await confirm_btn.click()
                await asyncio.sleep(random.uniform(1, 2))

            logger.info(
                "Offre %s ACCEPTÉE (%.2f€)",
                offer["id"], offer["offer_price"]
            )
            return True
        else:
            logger.warning("Bouton d'acceptation introuvable pour l'offre %s", offer["id"])
            return False

    except Exception as e:
        logger.error("Erreur acceptation offre %s : %s", offer["id"], e)
        return False


async def _refuse_offer(page, offer: dict) -> bool:
    """Refuse une offre."""
    try:
        await page.goto(offer["url"], wait_until="networkidle", timeout=30000)
        await asyncio.sleep(random.uniform(1, 2))

        refuse_btn = await page.query_selector(
            'button[data-testid="decline-offer-button"], '
            'button[data-testid="decline-btn"], '
            '[class*="decline"], [class*="refuse"]'
        )
        if refuse_btn:
            await refuse_btn.click()
            await asyncio.sleep(random.uniform(1, 3))

            # Confirmer si nécessaire
            confirm_btn = await page.query_selector(
                'button[data-testid="confirm-button"], '
                'button[data-testid="confirm-decline"]'
            )
            if confirm_btn:
                await confirm_btn.click()
                await asyncio.sleep(random.uniform(1, 2))

            logger.info(
                "Offre %s REFUSÉE (%.2f€ < %.0f%% du prix)",
                offer["id"],
                offer["offer_price"],
                config.AUTO_REFUSE_BELOW * 100,
            )
            return True
        else:
            logger.warning("Bouton de refus introuvable pour l'offre %s", offer["id"])
            return False

    except Exception as e:
        logger.error("Erreur refus offre %s : %s", offer["id"], e)
        return False


async def _send_counter_offer(page, offer: dict, counter_price: float) -> bool:
    """Envoie une contre-offre et un message explicatif."""
    try:
        await page.goto(offer["url"], wait_until="networkidle", timeout=30000)
        await asyncio.sleep(random.uniform(1, 2))

        # Chercher le bouton de contre-offre
        counter_btn = await page.query_selector(
            'button[data-testid="counter-offer-button"], '
            'button[data-testid="counter-btn"], '
            '[class*="counter"]'
        )
        if counter_btn:
            await counter_btn.click()
            await asyncio.sleep(random.uniform(1, 2))

            # Remplir le prix de contre-offre
            price_input = await page.query_selector(
                'input[data-testid="counter-price-input"], '
                'input[name="counter_price"], '
                'input[type="number"]'
            )
            if price_input:
                await price_input.fill(str(counter_price))
                await asyncio.sleep(random.uniform(0.5, 1))

            # Soumettre la contre-offre
            submit_btn = await page.query_selector(
                'button[data-testid="submit-counter-offer"], '
                'button[type="submit"]'
            )
            if submit_btn:
                await submit_btn.click()
                await asyncio.sleep(random.uniform(1, 2))

        # Envoyer le message de contre-offre dans la conversation
        if offer.get("conv_url"):
            message = ai.generate_counter_offer_message(
                original_price=offer["original_price"],
                offer_price=offer["offer_price"],
                counter_price=counter_price,
            )
            await page.goto(offer["conv_url"], wait_until="networkidle", timeout=30000)
            await asyncio.sleep(random.uniform(1, 2))

            # Envoyer le message
            input_el = await page.query_selector(
                'textarea[data-testid="message-input"], '
                'textarea[name="body"]'
            )
            if input_el:
                await input_el.fill(message)
                await asyncio.sleep(random.uniform(0.5, 1))

                send_btn = await page.query_selector(
                    'button[data-testid="send-button"], button[type="submit"]'
                )
                if send_btn:
                    await send_btn.click()
                    await asyncio.sleep(random.uniform(1, 2))

        logger.info(
            "Contre-offre %s envoyée : %.2f€ -> %.2f€",
            offer["id"], offer["offer_price"], counter_price
        )
        return True

    except Exception as e:
        logger.error("Erreur contre-offre %s : %s", offer["id"], e)
        return False


async def _handle_offers_async(session: dict):
    """Traitement asynchrone des offres."""
    from playwright.async_api import async_playwright

    processed_ids = _load_processed_ids(config.PROCESSED_OFFERS_FILE)
    new_processed = set()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        )

        if session and session.get("cookies"):
            await context.add_cookies(session["cookies"])

        page = await context.new_page()

        try:
            offers = await _get_pending_offers(page)
            logger.info("%d offre(s) en attente à traiter", len(offers))

            for offer in offers:
                offer_id = offer["id"]

                if offer_id in processed_ids:
                    logger.debug("Offre %s déjà traitée, skip", offer_id)
                    continue

                offer_price = offer["offer_price"]
                original_price = offer["original_price"]
                ratio = offer_price / original_price if original_price > 0 else 0

                logger.info(
                    "Offre %s : %.2f€ / %.2f€ = %.0f%%",
                    offer_id, offer_price, original_price, ratio * 100
                )

                success = False

                if ratio >= config.ACCEPT_THRESHOLD:
                    logger.info("Action : ACCEPTER (ratio %.0f%% >= %.0f%%)",
                                ratio * 100, config.ACCEPT_THRESHOLD * 100)
                    success = await _accept_offer(page, offer)

                elif ratio >= config.COUNTER_THRESHOLD:
                    counter_price = round(original_price * 0.95, 2)
                    logger.info(
                        "Action : CONTRE-OFFRE %.2f€ (ratio %.0f%% entre %.0f%% et %.0f%%)",
                        counter_price, ratio * 100,
                        config.COUNTER_THRESHOLD * 100,
                        config.ACCEPT_THRESHOLD * 100,
                    )
                    success = await _send_counter_offer(page, offer, counter_price)

                else:
                    logger.info("Action : REFUSER (ratio %.0f%% < %.0f%%)",
                                ratio * 100, config.AUTO_REFUSE_BELOW * 100)
                    success = await _refuse_offer(page, offer)

                if success:
                    new_processed.add(offer_id)

                await asyncio.sleep(random.uniform(config.MIN_ACTION_DELAY, config.MAX_ACTION_DELAY))

        finally:
            await browser.close()

    if new_processed:
        all_processed = processed_ids | new_processed
        _save_processed_ids(config.PROCESSED_OFFERS_FILE, all_processed)
        logger.info("%d offre(s) traitée(s)", len(new_processed))


def check_and_handle_offers(session: dict):
    """Vérifie et gère automatiquement les offres en attente."""
    try:
        logger.info("Vérification des offres...")
        asyncio.run(_handle_offers_async(session))
    except Exception as e:
        logger.error("Erreur dans check_and_handle_offers : %s", e)
