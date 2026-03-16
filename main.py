"""Point d'entrée du bot Vinted."""

import logging
import os
import sys

from dotenv import load_dotenv

# Chargement des variables d'environnement en premier
load_dotenv()

import config  # noqa: E402 — après load_dotenv

# ---------------------------------------------------------------------------
# Configuration du logging
# ---------------------------------------------------------------------------

def setup_logging():
    """Configure le logging vers fichier ET terminal."""
    log_format = "%(asctime)s [%(levelname)s] %(name)s — %(message)s"
    date_format = "%Y-%m-%d %H:%M:%S"

    level = getattr(logging, config.LOG_LEVEL, logging.INFO)

    handlers = [
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(config.LOG_FILE, encoding="utf-8"),
    ]

    logging.basicConfig(level=level, format=log_format, datefmt=date_format, handlers=handlers)
    return logging.getLogger(__name__)


logger = setup_logging()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    logger.info("=== Démarrage du bot Vinted ===")

    # Vérification des credentials
    email = os.getenv("VINTED_EMAIL")
    password = os.getenv("VINTED_PASSWORD")
    anthropic_key = os.getenv("ANTHROPIC_API_KEY")

    if not email or not password:
        logger.error("VINTED_EMAIL et VINTED_PASSWORD sont requis dans .env")
        sys.exit(1)

    if not anthropic_key:
        logger.error("ANTHROPIC_API_KEY est requis dans .env")
        sys.exit(1)

    logger.info("Credentials chargés pour %s", email)

    # ---------------------------------------------------------------------------
    # 1. Chargement/création de session
    # ---------------------------------------------------------------------------
    from src.auth import ensure_valid_session

    logger.info("Initialisation de la session Vinted...")
    try:
        session = ensure_valid_session(email, password)
        logger.info("Session active")
    except Exception as e:
        logger.error("Impossible d'obtenir une session valide : %s", e)
        sys.exit(1)

    # ---------------------------------------------------------------------------
    # 2. Publication des annonces en attente
    # ---------------------------------------------------------------------------
    from src.lister import create_listings_from_csv

    logger.info("Vérification des annonces à publier...")
    try:
        create_listings_from_csv(session)
    except Exception as e:
        logger.error("Erreur lors de la création des annonces : %s", e)
        # Non bloquant — on continue vers le scheduler

    # ---------------------------------------------------------------------------
    # 3. Démarrage du scheduler (polling messages + offres)
    # ---------------------------------------------------------------------------
    from src.scheduler import run_forever

    logger.info("Lancement du scheduler de polling...")
    run_forever(session)


if __name__ == "__main__":
    main()
