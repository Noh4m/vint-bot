# Seuils de gestion des offres
ACCEPT_THRESHOLD = 0.90       # Accepte si offre >= 90% du prix
COUNTER_THRESHOLD = 0.70      # Contre-offre entre 70% et 90% (à 95% du prix original)
AUTO_REFUSE_BELOW = 0.70      # Refuse si offre < 70%

# Intervalles de polling (en secondes)
POLL_MESSAGES_INTERVAL = 120  # Vérifier les messages toutes les 2 min
POLL_OFFERS_INTERVAL = 180    # Vérifier les offres toutes les 3 min

# Comportement humain (délais aléatoires entre actions)
MIN_ACTION_DELAY = 2.0
MAX_ACTION_DELAY = 5.0

# Langue des réponses générées par Claude
RESPONSE_LANGUAGE = "fr"      # "fr" ou "en"

# Chemins des fichiers de données
DATA_DIR = "data"
PHOTOS_DIR = "data/photos"
ITEMS_CSV = "data/items.csv"
COOKIES_FILE = "data/cookies.json"
PROCESSED_MESSAGES_FILE = "data/processed_messages.json"
PROCESSED_OFFERS_FILE = "data/processed_offers.json"

# Logging
LOG_FILE = "vinted_bot.log"
LOG_LEVEL = "INFO"

# URLs Vinted
VINTED_BASE_URL = "https://www.vinted.fr"
VINTED_LOGIN_URL = "https://www.vinted.fr/login"
VINTED_INBOX_URL = "https://www.vinted.fr/inbox"
VINTED_NEW_ITEM_URL = "https://www.vinted.fr/items/new"

# Modèle Claude
CLAUDE_MODEL = "claude-haiku-4-5-20251001"
