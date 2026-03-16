"""Planificateur APScheduler pour le polling des messages et offres."""

import logging
import signal
import sys

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED

import config
from src.messenger import check_and_reply_messages
from src.offers import check_and_handle_offers

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None
_session: dict | None = None


def _job_listener(event):
    """Loggue les succès et erreurs des jobs APScheduler."""
    if event.exception:
        logger.error("Erreur dans le job '%s' : %s", event.job_id, event.exception)
    else:
        logger.debug("Job '%s' terminé avec succès", event.job_id)


def _job_check_messages():
    """Wrapper job APScheduler pour la vérification des messages."""
    if _session:
        check_and_reply_messages(_session)
    else:
        logger.warning("Session non disponible pour check_messages")


def _job_check_offers():
    """Wrapper job APScheduler pour la vérification des offres."""
    if _session:
        check_and_handle_offers(_session)
    else:
        logger.warning("Session non disponible pour check_offers")


def start_scheduler(session: dict):
    """Démarre le scheduler APScheduler avec les jobs de polling."""
    global _scheduler, _session
    _session = session

    _scheduler = BackgroundScheduler(timezone="Europe/Paris")
    _scheduler.add_listener(_job_listener, EVENT_JOB_ERROR | EVENT_JOB_EXECUTED)

    # Job 1 : vérification des messages
    _scheduler.add_job(
        _job_check_messages,
        trigger="interval",
        seconds=config.POLL_MESSAGES_INTERVAL,
        id="check_messages",
        name="Vérification messages Vinted",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )

    # Job 2 : vérification des offres
    _scheduler.add_job(
        _job_check_offers,
        trigger="interval",
        seconds=config.POLL_OFFERS_INTERVAL,
        id="check_offers",
        name="Vérification offres Vinted",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )

    _scheduler.start()

    logger.info(
        "Scheduler démarré — messages toutes les %ds, offres toutes les %ds",
        config.POLL_MESSAGES_INTERVAL,
        config.POLL_OFFERS_INTERVAL,
    )

    return _scheduler


def stop_scheduler():
    """Arrête proprement le scheduler."""
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("Scheduler arrêté")
    _scheduler = None


def setup_signal_handlers():
    """Configure les gestionnaires de signaux pour un arrêt propre (Ctrl+C)."""
    def _handle_shutdown(signum, frame):
        logger.info("Signal d'arrêt reçu (%s), arrêt propre...", signum)
        stop_scheduler()
        sys.exit(0)

    signal.signal(signal.SIGINT, _handle_shutdown)
    signal.signal(signal.SIGTERM, _handle_shutdown)
    logger.debug("Gestionnaires de signaux configurés (SIGINT, SIGTERM)")


def run_forever(session: dict):
    """Lance le scheduler et bloque jusqu'à Ctrl+C."""
    setup_signal_handlers()
    start_scheduler(session)

    logger.info("Bot en cours d'exécution. Appuyez sur Ctrl+C pour arrêter.")

    # Exécuter les jobs immédiatement au démarrage
    logger.info("Exécution initiale des jobs...")
    _job_check_messages()
    _job_check_offers()

    # Boucle principale — bloque jusqu'au signal d'arrêt
    try:
        import time
        while True:
            time.sleep(1)
    except (KeyboardInterrupt, SystemExit):
        logger.info("Arrêt du bot...")
        stop_scheduler()
