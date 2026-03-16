"""Création automatique d'annonces Vinted depuis items.csv."""

import asyncio
import csv
import logging
import os
import random
import time

import config
from src import ai

logger = logging.getLogger(__name__)


def _human_delay():
    delay = random.uniform(config.MIN_ACTION_DELAY, config.MAX_ACTION_DELAY)
    logger.debug("Délai humain : %.1fs", delay)
    time.sleep(delay)


def _read_items_csv() -> list[dict]:
    """Lit le CSV des articles et retourne les lignes en attente."""
    if not os.path.exists(config.ITEMS_CSV):
        logger.warning("Fichier %s introuvable", config.ITEMS_CSV)
        return []

    items = []
    with open(config.ITEMS_CSV, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            items.append(dict(row))

    pending = [item for item in items if item.get("status", "").strip() == "pending"]
    logger.info("%d article(s) en attente dans %s", len(pending), config.ITEMS_CSV)
    return items, pending


def _update_item_in_csv(items: list[dict], photo_filename: str, item_id: str):
    """Met à jour le status et l'item_id d'un article dans le CSV."""
    for item in items:
        if item.get("photo_filename") == photo_filename:
            item["status"] = "listed"
            item["item_id"] = item_id
            break

    fieldnames = ["photo_filename", "title", "description", "price", "size",
                  "category", "condition", "status", "item_id"]

    with open(config.ITEMS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(items)

    logger.info("CSV mis à jour pour %s (item_id=%s)", photo_filename, item_id)


async def _create_single_listing(page, item: dict) -> str | None:
    """Crée une annonce pour un article donné. Retourne l'item_id Vinted ou None."""
    photo_filename = item.get("photo_filename", "")
    photo_path = os.path.join(config.PHOTOS_DIR, photo_filename)

    if not os.path.exists(photo_path):
        logger.error("Photo introuvable : %s", photo_path)
        return None

    # Générer titre et description via Claude
    logger.info("Génération du listing pour : %s", photo_filename)
    listing = ai.generate_listing(
        photo_description=item.get("description", f"Article {item.get('category', '')}"),
        category=item.get("category", ""),
        condition=item.get("condition", ""),
        size=item.get("size", ""),
    )

    title = listing.get("title") or item.get("title", "")
    description = listing.get("description") or item.get("description", "")
    price = item.get("price", "0")

    try:
        # Naviguer vers la page de création d'annonce
        logger.info("Navigation vers %s", config.VINTED_NEW_ITEM_URL)
        await page.goto(config.VINTED_NEW_ITEM_URL, wait_until="networkidle", timeout=30000)
        await asyncio.sleep(random.uniform(config.MIN_ACTION_DELAY, config.MAX_ACTION_DELAY))

        # Upload photo
        logger.info("Upload de la photo : %s", photo_path)
        try:
            file_input = await page.query_selector('input[type="file"]')
            if file_input:
                await file_input.set_input_files(photo_path)
                await asyncio.sleep(random.uniform(2, 4))
            else:
                logger.warning("Champ d'upload photo introuvable")
        except Exception as e:
            logger.error("Erreur upload photo : %s", e)

        # Remplir le titre
        try:
            await page.fill('input[data-testid="title-input"], input[name="title"]', title[:60])
            await asyncio.sleep(random.uniform(0.5, 1.5))
        except Exception as e:
            logger.error("Erreur remplissage titre : %s", e)

        # Remplir la description
        try:
            await page.fill(
                'textarea[data-testid="description-input"], textarea[name="description"]',
                description[:300],
            )
            await asyncio.sleep(random.uniform(0.5, 1.5))
        except Exception as e:
            logger.error("Erreur remplissage description : %s", e)

        # Remplir le prix
        try:
            await page.fill('input[data-testid="price-input"], input[name="price"]', str(price))
            await asyncio.sleep(random.uniform(0.5, 1.5))
        except Exception as e:
            logger.error("Erreur remplissage prix : %s", e)

        # Sélectionner la taille si disponible
        size = item.get("size", "")
        if size:
            try:
                await page.select_option(
                    'select[data-testid="size-select"], select[name="size"]', label=size
                )
                await asyncio.sleep(random.uniform(0.5, 1.0))
            except Exception as e:
                logger.warning("Impossible de sélectionner la taille '%s' : %s", size, e)

        # Sélectionner la catégorie si disponible
        category = item.get("category", "")
        if category:
            try:
                await page.select_option(
                    'select[data-testid="category-select"], select[name="category"]',
                    label=category,
                )
                await asyncio.sleep(random.uniform(0.5, 1.0))
            except Exception as e:
                logger.warning("Impossible de sélectionner la catégorie '%s' : %s", category, e)

        # Sélectionner l'état
        condition = item.get("condition", "")
        if condition:
            try:
                await page.select_option(
                    'select[data-testid="condition-select"], select[name="condition"]',
                    label=condition,
                )
                await asyncio.sleep(random.uniform(0.5, 1.0))
            except Exception as e:
                logger.warning("Impossible de sélectionner l'état '%s' : %s", condition, e)

        # Soumettre le formulaire
        logger.info("Soumission de l'annonce pour : %s", title)
        try:
            await page.click('button[type="submit"][data-testid="submit-button"], button[type="submit"]')
            await page.wait_for_load_state("networkidle", timeout=15000)
        except Exception as e:
            logger.error("Erreur soumission formulaire : %s", e)
            return None

        # Récupérer l'item_id depuis l'URL de redirection
        current_url = page.url
        item_id = _extract_item_id_from_url(current_url)

        if item_id:
            logger.info("Annonce créée avec succès : item_id=%s, URL=%s", item_id, current_url)
        else:
            logger.warning("Annonce possiblement créée mais item_id non extrait depuis : %s", current_url)
            item_id = "unknown"

        return item_id

    except Exception as e:
        logger.error("Erreur création annonce pour %s : %s", photo_filename, e)
        return None


def _extract_item_id_from_url(url: str) -> str | None:
    """Extrait l'item_id depuis l'URL Vinted (ex: /items/123456789-...)."""
    import re
    match = re.search(r"/items/(\d+)", url)
    if match:
        return match.group(1)
    return None


def create_listings_from_csv(session: dict):
    """Lit items.csv et crée les annonces pour tous les articles en status=pending."""
    try:
        result = _read_items_csv()
        if isinstance(result, tuple):
            all_items, pending_items = result
        else:
            logger.info("Aucun article en attente")
            return

        if not pending_items:
            logger.info("Aucun article en attente à publier")
            return

        logger.info("Création de %d annonce(s)...", len(pending_items))

        asyncio.run(_create_listings_async(session, all_items, pending_items))

    except Exception as e:
        logger.error("Erreur dans create_listings_from_csv : %s", e)


async def _create_listings_async(session: dict, all_items: list[dict], pending_items: list[dict]):
    """Crée les annonces de façon asynchrone avec Playwright."""
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        )

        # Injecter les cookies de session
        if session and session.get("cookies"):
            await context.add_cookies(session["cookies"])
            logger.info("Cookies de session injectés (%d cookies)", len(session["cookies"]))

        page = await context.new_page()

        try:
            for item in pending_items:
                photo_filename = item.get("photo_filename", "?")
                logger.info("Traitement de l'article : %s", photo_filename)

                item_id = await _create_single_listing(page, item)

                if item_id:
                    _update_item_in_csv(all_items, photo_filename, item_id)
                else:
                    logger.error("Échec création annonce pour : %s", photo_filename)

                # Délai humain entre les annonces
                delay = random.uniform(config.MIN_ACTION_DELAY, config.MAX_ACTION_DELAY)
                logger.debug("Pause de %.1fs avant la prochaine annonce", delay)
                await asyncio.sleep(delay)

        finally:
            await browser.close()

    logger.info("Création d'annonces terminée")
