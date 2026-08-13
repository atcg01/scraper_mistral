"""Configuration du scraper de cartes de restaurants."""

import os

# User-Agent pour les requêtes HTTP
USER_AGENT = "Mozilla/5.0 (compatible; MistralScraperBot/1.0; +https://example.local)"

# Délai entre les requêtes (secondes)
DELAI_DEFAUT = 1.0

# Timeout pour les requêtes HTTP (secondes)
TIMEOUT_DEFAUT = 15

# Domaines CDN autorisés pour les fichiers de carte (en plus du domaine principal)
DOMAINES_CDN = [
    "cdn.website.dish.co",
    "cdn.eatbu.com",
    "static.wixstatic.com",
    "images.squarespace-cdn.com",
]

# Domaines de plateformes sociales à exclure
DOMAINES_SOCIAUX = [
    "instagram.com",
    "facebook.com",
    "twitter.com",
    "tiktok.com",
    "linkedin.com",
    "youtube.com",
    "pinterest.com",
    "snapchat.com",
    "threads.net",
]

# Mots-clés dans les URLs à exclure (pages qui ne sont pas des cartes)
MOTS_CLES_EXCLUS = [
    "actualites",
    "actu",
    "news",
    "blog",
    "article",
    "contact",
    "reservation",
    "reserver",
    "galerie",
    "gallery",
    "photos",
    "apropos",
    "about",
    "qui-sommes-nous",
    "team",
    "emploi",
    "recrutement",
    "jobs",
    "mentions-legales",
    "cgv",
    "privacy",
    "confidentialite",
    "cookies",
    "sitemap",
    "login",
    "connexion",
    "register",
    "inscription",
    "compte",
    "account",
    "panier",
    "cart",
    "checkout",
    "paiement",
    "payment",
    "livraison",
    "delivery",
    "horaires",
    "opening",
    "access",
    "acces",
    "parking",
    "find-us",
    "nous-trouver",
]

# Mots-clés pour identifier les pages cartes/menus (sans accent, minuscule)
MOTS_CLES_CARTE = [
    "carte",
    "menu", 
    "nos plats",
    "a la carte",
    "nos menus",
    "la carte",
    "le menu",
    "menus",
    "cartes",
    "plats",
    "food",
    "dishes",
]

# Extensions de fichiers à télécharger
EXTENSIONS_DOCUMENTS = (
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".gif",
)

# Extensions considérées comme des documents de carte
EXTENSIONS_CARTE = (
    ".pdf",
)

# Extensions considérées comme des images de carte
EXTENSIONS_IMAGE = (
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".gif",
)

# Extensions considérées comme des pages HTML
EXTENSIONS_HTML = (
    ".html",
    ".htm",
    ".shtml",
    ".php",
    ".aspx",
    ".cfm",
)

# Dossier de sortie par défaut
DOSSIER_SORTIE_DEFAUT = "downloads"

# Profondeur maximale de crawl (0 = seule la homepage, 1 = homepage + liens directs, 2 = + liens des pages internes)
PROFONDEUR_MAX = 2

# Nombre maximal de documents à télécharger par restaurant
MAX_DOCUMENTS_PAR_RESTAURANT = 5

# Nombre de threads par défaut pour le traitement multi-thread
NOMBRE_THREADS_DEFAUT = 20
