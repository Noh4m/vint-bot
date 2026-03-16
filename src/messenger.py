"""Lecture des messages Vinted et réponses automatiques via Claude."""

import asyncio
import json
import logging
import os
import random

import config
from src import ai

logger = logging.getLogger(__name__)


def _load_processed_ids(filepath: str) -> set:
    """Charge les IDs déjà traités depuis un fichier JSON."""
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
    """Sauvegarde les IDs traités dans un fichier JSON."""
    os.makedirs(config.DATA_DIR, exist_ok=True)
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(sorted(list(ids)), f, indent=2)
    except Exception as e:
        logger.error("Erreur sauvegarde %s : %s", filepath, e)


async def _get_inbox_conversations(page) -> list[dict]:
    """Scrappe la page inbox et retourne les conversations avec messages non lus."""
    conversations = []

    try:
        logger.info("Navigation vers %s", config.VINTED_INBOX_URL)
        await page.goto(config.VINTED_INBOX_URL, wait_until="networkidle", timeout=30000)
        await asyncio.sleep(random.uniform(1, 2))

        # Sauvegarder le DOM pour inspection adaptive (première fois)
        page_content = await page.content()

        # Chercher les conversations avec messages non lus
        # Les sélecteurs s'adaptent selon le DOM réel de Vinted
        conversation_links = await page.query_selector_all(
            '[data-testid="conversation-item"], '
            '.conversation-item, '
            'a[href*="/conversation/"], '
            '[class*="conversation"]'
        )

        logger.info("Conversations trouvées : %d", len(conversation_links))

        for conv in conversation_links:
            try:
                # Vérifier s'il y a des messages non lus
                unread_badge = await conv.query_selector(
                    '[data-testid="unread-badge"], .unread-badge, [class*="unread"]'
                )

                href = await conv.get_attribute("href")
                if not href:
                    # Chercher un lien enfant
                    link = await conv.query_selector("a[href]")
                    if link:
                        href = await link.get_attribute("href")

                if href and unread_badge:
                    conv_id = _extract_id_from_url(href)
                    if conv_id:
                        conversations.append({
                            "id": conv_id,
                            "url": href if href.startswith("http") else f"{config.VINTED_BASE_URL}{href}",
                        })
                        logger.debug("Conversation non lue trouvée : id=%s", conv_id)

            except Exception as e:
                logger.debug("Erreur traitement conversation : %s", e)
                continue

    except Exception as e:
        logger.error("Erreur scraping inbox : %s", e)

    return conversations


async def _get_conversation_details(page, conv_url: str) -> dict | None:
    """Récupère les détails d'une conversation : historique + description article."""
    try:
        await page.goto(conv_url, wait_until="networkidle", timeout=30000)
        await asyncio.sleep(random.uniform(1, 2))

        messages = []

        # Scrapper les messages de la conversation
        message_elements = await page.query_selector_all(
            '[data-testid="message-bubble"], '
            '.message-bubble, '
            '[class*="message--"], '
            '[class*="MessageBubble"]'
        )

        for msg_el in message_elements:
            try:
                text = await msg_el.inner_text()
                # Déterminer si message envoyé ou reçu
                classes = await msg_el.get_attribute("class") or ""
                is_sent = "sent" in classes.lower() or "outgoing" in classes.lower()
                role = "seller" if is_sent else "buyer"
                messages.append({"role": role, "content": text.strip()})
            except Exception:
                continue

        # Récupérer la description de l'article
        item_description = ""
        try:
            item_el = await page.query_selector(
                '[data-testid="item-description"], '
                '.item-description, '
                '[class*="item-details"]'
            )
            if item_el:
                item_description = await item_el.inner_text()
        except Exception:
            pass

        # Récupérer l'ID du dernier message pour déduplication
        last_message_id = None
        try:
            last_msg_el = await page.query_selector(
                '[data-testid="message-bubble"]:last-child, '
                '[class*="MessageBubble"]:last-child'
            )
            if last_msg_el:
                last_message_id = await last_msg_el.get_attribute("data-id")
                if not last_message_id:
                    # Utiliser le texte haché comme ID de substitution
                    import hashlib
                    if messages:
                        last_message_id = hashlib.md5(
                            messages[-1]["content"].encode()
                        ).hexdigest()[:16]
        except Exception:
            pass

        return {
            "messages": messages,
            "item_description": item_description.strip(),
            "last_message_id": last_message_id,
        }

    except Exception as e:
        logger.error("Erreur récupération conversation %s : %s", conv_url, e)
        return None


async def _send_message(page, conv_url: str, message: str) -> bool:
    """Envoie un message dans une conversation."""
    try:
        # S'assurer qu'on est sur la bonne page
        if page.url != conv_url:
            await page.goto(conv_url, wait_until="networkidle", timeout=30000)
            await asyncio.sleep(random.uniform(1, 2))

        # Trouver et remplir le champ de message
        input_selectors = [
            'textarea[data-testid="message-input"]',
            'textarea[name="body"]',
            'textarea[placeholder*="message"]',
            'textarea[placeholder*="Message"]',
            '[contenteditable="true"][data-testid*="message"]',
        ]

        filled = False
        for selector in input_selectors:
            try:
                el = await page.query_selector(selector)
                if el:
                    await el.fill(message)
                    filled = True
                    break
            except Exception:
                continue

        if not filled:
            logger.error("Champ de message introuvable pour %s", conv_url)
            return False

        await asyncio.sleep(random.uniform(0.5, 1.5))

        # Envoyer le message
        send_selectors = [
            'button[data-testid="send-button"]',
            'button[type="submit"]',
            '[aria-label="Envoyer"]',
            '[aria-label="Send"]',
        ]

        for selector in send_selectors:
            try:
                btn = await page.query_selector(selector)
                if btn:
                    await btn.click()
                    await asyncio.sleep(random.uniform(1, 2))
                    logger.info("Message envoyé dans la conversation %s", conv_url)
                    return True
            except Exception:
                continue

        logger.error("Bouton d'envoi introuvable pour %s", conv_url)
        return False

    except Exception as e:
        logger.error("Erreur envoi message : %s", e)
        return False


def _extract_id_from_url(url: str) -> str | None:
    """Extrait un ID numérique depuis une URL."""
    import re
    match = re.search(r"/(\d+)(?:[/-]|$)", url)
    return match.group(1) if match else None


async def _process_messages_async(session: dict):
    """Traitement asynchrone des messages non lus."""
    from playwright.async_api import async_playwright

    processed_ids = _load_processed_ids(config.PROCESSED_MESSAGES_FILE)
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
            conversations = await _get_inbox_conversations(page)
            logger.info("%d conversation(s) avec messages non lus", len(conversations))

            for conv in conversations:
                conv_id = conv["id"]

                if conv_id in processed_ids:
                    logger.debug("Conversation %s déjà traitée, skip", conv_id)
                    continue

                logger.info("Traitement de la conversation %s", conv_id)
                details = await _get_conversation_details(page, conv["url"])

                if not details or not details.get("messages"):
                    logger.warning("Impossible de récupérer les détails de la conversation %s", conv_id)
                    continue

                messages = details["messages"]
                last_message_id = details.get("last_message_id", conv_id)

                # Éviter de traiter le même dernier message deux fois
                message_key = f"{conv_id}_{last_message_id}"
                if message_key in processed_ids:
                    logger.debug("Message %s déjà traité, skip", message_key)
                    continue

                # Trouver le dernier message de l'acheteur
                buyer_messages = [m for m in messages if m["role"] == "buyer"]
                if not buyer_messages:
                    logger.debug("Pas de message acheteur dans la conversation %s", conv_id)
                    continue

                last_buyer_message = buyer_messages[-1]["content"]

                # Générer la réponse via Claude
                logger.info("Génération de réponse pour conversation %s", conv_id)
                reply = ai.generate_reply(
                    conversation_history=messages[:-1],
                    item_description=details.get("item_description", ""),
                    new_message=last_buyer_message,
                )

                # Envoyer la réponse
                success = await _send_message(page, conv["url"], reply)

                if success:
                    new_processed.add(message_key)
                    logger.info("Réponse envoyée pour conversation %s", conv_id)
                else:
                    logger.error("Échec envoi réponse pour conversation %s", conv_id)

                await asyncio.sleep(random.uniform(config.MIN_ACTION_DELAY, config.MAX_ACTION_DELAY))

        finally:
            await browser.close()

    # Sauvegarder les IDs traités
    if new_processed:
        all_processed = processed_ids | new_processed
        _save_processed_ids(config.PROCESSED_MESSAGES_FILE, all_processed)
        logger.info("%d nouveau(x) message(s) traité(s)", len(new_processed))


def check_and_reply_messages(session: dict):
    """Vérifie les messages non lus et génère des réponses automatiques."""
    try:
        logger.info("Vérification des messages...")
        asyncio.run(_process_messages_async(session))
    except Exception as e:
        logger.error("Erreur dans check_and_reply_messages : %s", e)
