"""Wrapper Claude API pour la génération de contenu Vinted."""

import logging
from typing import Optional
import anthropic
import config

logger = logging.getLogger(__name__)

_client: Optional[anthropic.Anthropic] = None


def get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


def generate_listing(
    photo_description: str,
    category: str,
    condition: str,
    size: str,
) -> dict:
    """Génère un titre accrocheur et une description vendeuse pour une annonce Vinted."""
    lang_instruction = (
        "en français" if config.RESPONSE_LANGUAGE == "fr" else "in English"
    )
    prompt = f"""Tu es un vendeur particulier sur Vinted.fr. Génère {lang_instruction} :
1. Un titre accrocheur de maximum 60 caractères
2. Une description vendeuse de maximum 300 caractères

Article :
- Description/photo : {photo_description}
- Catégorie : {category}
- État : {condition}
- Taille : {size}

Ton naturel, honnête, style vendeur particulier. Mets en valeur les points positifs.

Réponds UNIQUEMENT avec ce format JSON exact :
{{"title": "...", "description": "..."}}"""

    try:
        client = get_client()
        message = client.messages.create(
            model=config.CLAUDE_MODEL,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        import json
        content = message.content[0].text.strip()
        # Extraire le JSON si entouré de backticks
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
        result = json.loads(content.strip())
        logger.info("Listing généré : title=%s", result.get("title"))
        return result
    except Exception as e:
        logger.error("Erreur generate_listing : %s", e)
        return {
            "title": f"Article {category} taille {size}",
            "description": f"Article en état {condition}. Taille {size}. N'hésitez pas à me contacter.",
        }


def generate_reply(
    conversation_history: list[dict],
    item_description: str,
    new_message: str,
) -> str:
    """Génère une réponse courte et naturelle à un message d'acheteur Vinted."""
    lang_instruction = (
        "en français" if config.RESPONSE_LANGUAGE == "fr" else "in English"
    )

    history_text = "\n".join(
        f"{msg['role'].capitalize()} : {msg['content']}"
        for msg in conversation_history[-6:]  # Garder les 6 derniers messages max
    )

    prompt = f"""Tu es un vendeur particulier sur Vinted.fr. Réponds {lang_instruction} au message d'un acheteur.

Article vendu : {item_description}

Historique de la conversation :
{history_text}

Nouveau message de l'acheteur : {new_message}

Règles :
- Réponse courte (2-3 phrases maximum)
- Ton naturel et sympathique, style particulier (pas professionnel)
- Ne fais jamais de promesses impossibles sur les délais
- Si question sur disponibilité : confirme que l'article est disponible
- Si question sur état : reste honnête et précis
- Si négociation : reste poli mais ferme sur le prix
- Termine toujours par une invitation à continuer la conversation si pertinent

Réponds UNIQUEMENT avec le texte de la réponse, sans guillemets ni formatage."""

    try:
        client = get_client()
        message = client.messages.create(
            model=config.CLAUDE_MODEL,
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        reply = message.content[0].text.strip()
        logger.info("Réponse générée pour message : %s...", new_message[:50])
        return reply
    except Exception as e:
        logger.error("Erreur generate_reply : %s", e)
        return "Bonjour ! Merci pour votre message. N'hésitez pas à me poser vos questions."


def generate_counter_offer_message(
    original_price: float,
    offer_price: float,
    counter_price: float,
) -> str:
    """Génère un message poli pour proposer une contre-offre."""
    lang_instruction = (
        "en français" if config.RESPONSE_LANGUAGE == "fr" else "in English"
    )

    prompt = f"""Tu es un vendeur particulier sur Vinted.fr. Génère {lang_instruction} un message court et poli pour répondre à une offre et proposer une contre-offre.

Prix original : {original_price:.2f}€
Offre reçue : {offer_price:.2f}€
Contre-offre proposée : {counter_price:.2f}€

Le message doit :
- Remercier pour l'offre
- Proposer poliment la contre-offre à {counter_price:.2f}€
- Rester ouvert à la discussion
- Faire maximum 2-3 phrases

Réponds UNIQUEMENT avec le texte du message, sans guillemets ni formatage."""

    try:
        client = get_client()
        message = client.messages.create(
            model=config.CLAUDE_MODEL,
            max_tokens=150,
            messages=[{"role": "user", "content": prompt}],
        )
        reply = message.content[0].text.strip()
        logger.info(
            "Message contre-offre généré : %.2f€ -> %.2f€", offer_price, counter_price
        )
        return reply
    except Exception as e:
        logger.error("Erreur generate_counter_offer_message : %s", e)
        return (
            f"Merci pour votre offre ! Je vous propose {counter_price:.2f}€, "
            f"ce qui est mon meilleur prix. N'hésitez pas à me faire signe !"
        )
