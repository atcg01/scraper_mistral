"""Téléchargement de documents (PDF, images) depuis les sites des restaurants."""

import logging
import os
import unicodedata
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from .cache import FileCache
from .config import (
    DELAI_DEFAUT,
    DOMAINES_CDN,
    DOMAINES_SOCIAUX,
    EXTENSIONS_DOCUMENTS,
    EXTENSIONS_CARTE,
    EXTENSIONS_IMAGE,
    EXTENSIONS_HTML,
    MOTS_CLES_CARTE,
    MOTS_CLES_EXCLUS,
    PROFONDEUR_MAX,
    TIMEOUT_DEFAUT,
    USER_AGENT,
    MAX_DOCUMENTS_PAR_RESTAURANT,
)

logger = logging.getLogger(__name__)


class ErreurTelechargement(Exception):
    """Erreur lors du téléchargement d'un document."""
    pass


# Mots-clés pour détecter les langues dans les liens
MOTS_CLES_LANGUES = {
    "fr": ["francais", "française", "fr", "français", "carte", "menu", "la carte", "le menu"],
    "en": ["english", "en", "eng", "menu", "menus", "the menu", "food"],
    "es": ["español", "espagnol", "es", "menú", "carta", "platos"],
    "de": ["deutsch", "de", "ger", "speisekarte", "menü"],
    "it": ["italiano", "it", "menu", "carta", "piatti"],
    "pt": ["português", "pt", "cardápio", "menu", "pratos"],
    "nl": ["nederlands", "nl", "menukaart", "kaart"],
}


def _detecter_langue_lien(texte_lien: str, url: str) -> str:
    """
    Détecte la langue d'un lien de carte à partir du texte du lien et de l'URL.
    Retourne le code de langue (fr, en, es, etc.) ou 'inconnue'.
    """
    texte_norm = _normaliser(texte_lien + " " + url)
    
    for langue, mots_cles in MOTS_CLES_LANGUES.items():
        for mot in mots_cles:
            if mot in texte_norm:
                return langue
    
    # Détecter via l'URL (paths comme /fr/, /en/, etc.)
    url_lower = url.lower()
    for langue in MOTS_CLES_LANGUES.keys():
        if f"/{langue}/" in url_lower or f"-{langue}-" in url_lower or f"_{langue}_" in url_lower:
            return langue
    
    return "inconnue"


def _normaliser(texte: str) -> str:
    """Minuscule + suppression des accents, pour un matching insensible à la casse/accents."""
    texte = texte.lower().strip()
    texte = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in texte if not unicodedata.combining(c))


def _domaine_autorise(url: str, url_base: str) -> bool:
    """Vérifie si une URL appartient au domaine principal ou à un CDN autorisé."""
    domaine_url = urlparse(url).netloc.lower().lstrip("www.")
    domaine_base = urlparse(url_base).netloc.lower().lstrip("www.")
    
    # Domaine principal
    if domaine_url == domaine_base:
        return True
    
    # Domaines CDN autorisés
    if domaine_url in DOMAINES_CDN:
        return True
    
    return False


def _meme_domaine(url_a: str, url_b: str) -> bool:
    """Vérifie si deux URLs appartiennent au même domaine (dépracé, utiliser _domaine_autorise)."""
    return urlparse(url_a).netloc.lower().lstrip("www.") == urlparse(url_b).netloc.lower().lstrip("www.")


def _score_lien(texte_lien: str, url: str) -> int:
    """Calcule un score de pertinence pour un lien basé sur les mots-clés."""
    texte_norm = _normaliser(texte_lien)
    url_norm = _normaliser(url)
    score = 0
    
    # Bonus pour les mots-clés dans le texte du lien
    for mot_cle in MOTS_CLES_CARTE:
        if mot_cle in texte_norm:
            score += 3
        if mot_cle in url_norm:
            score += 2
    
    # Bonus pour les extensions de documents
    if url_norm.endswith(EXTENSIONS_DOCUMENTS):
        score += 5
    
    return score


def _est_url_document(url: str) -> bool:
    """Vérifie si une URL pointe vers un document à télécharger (PDF, image, HTML)."""
    url_lower = url.lower()
    return url_lower.endswith(EXTENSIONS_DOCUMENTS) or url_lower.endswith(EXTENSIONS_HTML)


def _est_url_carte_potentielle(url: str, texte_lien: str = "") -> bool:
    """
    Vérifie si une URL pointe vers une carte potentielle (PDF ou page HTML dédiée).
    Une carte peut être :
    - Un fichier PDF
    - Une image
    - Une page HTML avec des mots-clés de carte dans l'URL OU dans le texte du lien
    
    On exclut :
    - Les sites sociaux
    - Les pages avec mots-clés exclus (actualites, blog, contact, etc.)
    """
    url_lower = url.lower()
    texte_norm = _normaliser(texte_lien)
    url_norm = _normaliser(url)
    
    # Exclure les sites sociaux
    if _est_site_social(url):
        return False
    
    # Exclure les URLs avec mots-clés exclus
    if _url_contient_mots_exclus(url):
        return False
    
    # Si c'est un PDF ou une image, c'est une carte potentielle
    if url_lower.endswith(EXTENSIONS_CARTE) or url_lower.endswith(EXTENSIONS_IMAGE):
        return True
    
    # Vérifier si l'URL contient des mots-clés de carte (ex: /menu/, /carte/, /menus/)
    for mot_cle in MOTS_CLES_CARTE:
        if mot_cle in url_norm:
            return True
    
    # Vérifier si le texte du lien contient des mots-clés de carte
    # C'est moins strict, mais permet de capturer des liens comme "Voir notre menu"
    for mot_cle in MOTS_CLES_CARTE:
        if mot_cle in texte_norm:
            return True
    
    return False


def _est_url_section(url: str) -> bool:
    """Vérifie si une URL pointe vers une section (hash link)."""
    return "#" in url and not url.lower().endswith(EXTENSIONS_DOCUMENTS)


def _est_site_social(url: str) -> bool:
    """Vérifie si une URL pointe vers une plateforme sociale."""
    url_lower = url.lower()
    for domaine in DOMAINES_SOCIAUX:
        if domaine in url_lower:
            return True
    return False


def _url_contient_mots_exclus(url: str) -> bool:
    """Vérifie si une URL contient des mots-clés indiquant qu'elle n'est pas une carte."""
    url_lower = url.lower()
    for mot in MOTS_CLES_EXCLUS:
        if f"/{mot}/" in url_lower or f"/{mot}.html" in url_lower or f"/{mot}.htm" in url_lower:
            return True
    return False


def _extraire_liens_de_section(html: str, section_id: str, base_url: str) -> list[tuple[str, int, str]]:
    """
    Extrait les liens de documents d'une section spécifique de la page.
    Cherche dans la section avec l'id ou classe correspondant au hash.
    Retourne une liste de tuples (url, score, langue).
    """
    documents = []
    
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception as exc:
        logger.warning("Échec du parsing HTML pour extraire section %s : %s", section_id, exc)
        return []
    
    # Trouver la section par id ou par classe
    section = soup.find(id=section_id)
    if not section:
        # Essayer de trouver par classe (ex: div.menu-downloads)
        section = soup.find(class_=section_id)
    if not section:
        # Essayer de trouver une section qui contient le mot-clé dans son id ou classe
        for mot_cle in MOTS_CLES_CARTE:
            section = soup.find(id=lambda x: x and mot_cle in x.lower())
            if section:
                break
            section = soup.find(class_=lambda x: x and mot_cle in str(x).lower())
            if section:
                break
    
    if not section:
        # Si aucune section spécifique trouvée, chercher dans toute la page
        section = soup
    
    # Extraire tous les liens de documents de cette section
    for lien in section.find_all("a", href=True):
        href = lien["href"].strip()
        if not href or href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        
        url_absolue = urljoin(base_url, href)
        if not _domaine_autorise(url_absolue, base_url):
            continue
        
        texte_lien = lien.get_text(" ")
        if _est_url_carte_potentielle(url_absolue, texte_lien):
            score = _score_lien(texte_lien, url_absolue) + 10  # Bonus pour les liens dans une section menu
            langue = _detecter_langue_lien(texte_lien, url_absolue)
            documents.append((url_absolue, score, langue))
    
    return documents


def _nettoyer_nom_fichier(nom: str) -> str:
    """Nettoie un nom pour être utilisé comme nom de fichier."""
    # Remplacer les caractères spéciaux
    nom = nom.replace("/", "_").replace("\\", "_").replace(":", "-")
    nom = nom.replace("*", "").replace("?", "").replace('"', "")
    nom = nom.replace("<", "").replace(">", "").replace("|", "")
    # Supprimer les espaces de début et fin
    nom = nom.strip()
    # Remplacer les espaces multiples par un seul underscore
    nom = "_".join(nom.split())
    return nom


def trouver_liens_documents(session: requests.Session, url: str, timeout: int = TIMEOUT_DEFAUT) -> tuple[list[tuple[str, int, str]], str]:
    """
    Trouve tous les liens vers des documents (PDF, images) ou pages HTML de carte sur une page.
    Retourne une liste de tuples (url, score, langue) triée par score décroissant et le HTML de la page.
    """
    documents = []
    html_content = ""
    
    try:
        resp = session.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
    except requests.RequestException as exc:
        logger.warning("Échec du chargement de %s : %s", url, exc)
        return [], ""
    
    # Déterminer l'encodage
    if resp.encoding is None or resp.encoding.lower() == "iso-8859-1":
        resp.encoding = resp.apparent_encoding
    
    # URL finale après redirection
    url_finale = resp.url
    html_content = resp.text
    
    try:
        soup = BeautifulSoup(html_content, "lxml")
    except Exception as exc:
        logger.warning("Échec du parsing HTML de %s : %s", url, exc)
        return [], html_content
    
    for lien in soup.find_all("a", href=True):
        href = lien["href"].strip()
        if not href or href.startswith(("mailto:", "tel:", "javascript:")):
            continue
        
        # Gérer les hash links (#menu, #carte, etc.)
        if href.startswith("#"):
            # Vérifier si le hash contient des mots-clés de carte
            hash_part = href[1:].lower()
            if any(mot_cle in hash_part for mot_cle in MOTS_CLES_CARTE):
                # C'est un lien vers une section menu/carte, on va chercher les documents sur la même page
                # On ajoute un marqueur spécial pour indiquer qu'il faut chercher dans cette section
                url_absolue = f"{url_finale}#{href[1:]}"
                if _domaine_autorise(url_absolue, url_finale):
                    score = _score_lien(lien.get_text(" "), url_absolue)
                    langue = _detecter_langue_lien(lien.get_text(" "), url_absolue)
                    documents.append((url_absolue, score, langue))
            continue
        
        url_absolue = urljoin(url_finale, href)
        if not _domaine_autorise(url_absolue, url_finale):
            continue
        
        # Vérifier si c'est un document ou une page HTML de carte
        texte_lien = lien.get_text(" ")
        if _est_url_carte_potentielle(url_absolue, texte_lien):
            score = _score_lien(texte_lien, url_absolue)
            langue = _detecter_langue_lien(texte_lien, url_absolue)
            documents.append((url_absolue, score, langue))
    
    # Trier par score décroissant
    documents.sort(key=lambda x: x[1], reverse=True)
    return documents, html_content


def telecharger_document(
    session: requests.Session,
    url: str,
    dossier_sortie: str,
    timeout: int = TIMEOUT_DEFAUT,
    cache: Optional[FileCache] = None,
    est_page_html: bool = False
) -> tuple[str, bool]:
    """
    Télécharge un document ou une page HTML depuis une URL et le sauvegarde dans le dossier de sortie.
    
    Args:
        session: Session requests
        url: URL du document ou de la page à télécharger
        dossier_sortie: Dossier de destination
        timeout: Timeout pour la requête
        cache: Optionnel - instance FileCache pour vérifier le cache
        est_page_html: Si True, force l'extension .html
    
    Returns:
        tuple: (chemin_du_fichier, deja_en_cache)
        - chemin_du_fichier: Chemin absolu du fichier sauvegardé
        - deja_en_cache: True si le fichier était déjà en cache
    """
    # Vérifier le cache d'abord
    if cache:
        chemin_existant = cache.est_deja_telecharge(url, dossier_sortie)
        if chemin_existant:
            logger.info("Document déjà en cache : %s", chemin_existant)
            return chemin_existant, True
    
    try:
        resp = session.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT}, stream=True)
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise ErreurTelechargement(f"Échec du téléchargement de {url} : {exc}")
    
    # Déterminer l'extension du fichier
    content_type = resp.headers.get("Content-Type", "").lower()
    url_lower = url.lower()
    
    # Déterminer l'extension à partir de l'URL ou du Content-Type
    if est_page_html or url_lower.endswith(EXTENSIONS_HTML):
        extension = ".html"
    elif url_lower.endswith(".pdf"):
        extension = ".pdf"
    elif url_lower.endswith((".jpg", ".jpeg")):
        extension = ".jpg"
    elif url_lower.endswith(".png"):
        extension = ".png"
    elif url_lower.endswith(".webp"):
        extension = ".webp"
    elif url_lower.endswith(".gif"):
        extension = ".gif"
    elif "pdf" in content_type:
        extension = ".pdf"
    elif "image/jpeg" in content_type:
        extension = ".jpg"
    elif "image/png" in content_type:
        extension = ".png"
    elif "image/webp" in content_type:
        extension = ".webp"
    elif "image/gif" in content_type:
        extension = ".gif"
    elif "text/html" in content_type:
        extension = ".html"
    else:
        # Essayer de deviner à partir du Content-Type
        if "image/" in content_type:
            extension = ".jpg"  # par défaut
        else:
            extension = ".bin"
    
    # Créer un nom de fichier unique
    parsed = urlparse(url)
    nom_base = _nettoyer_nom_fichier(parsed.path.split("/")[-1] or "document")
    if not nom_base.endswith(extension):
        nom_base += extension
    
    # S'assurer que le nom est unique
    chemin = Path(dossier_sortie) / nom_base
    counter = 1
    while chemin.exists():
        nom_base = f"{Path(nom_base).stem}_{counter}{extension}"
        chemin = Path(dossier_sortie) / nom_base
        counter += 1
    
    # Créer le dossier s'il n'existe pas
    os.makedirs(dossier_sortie, exist_ok=True)
    
    # Sauvegarder le fichier
    contenu = b''
    with open(chemin, "wb") as f:
        for chunk in resp.iter_content(chunk_size=8192):
            if chunk:
                f.write(chunk)
                contenu += chunk
    
    # Enregistrer dans le cache si disponible
    if cache and chemin.exists():
        cache.enregistrer_telechargement(
            url=url,
            chemin_local=str(chemin),
            nom_fichier=nom_base,
            taille=len(contenu)
        )
    
    logger.info("Document sauvegardé : %s", chemin)
    return str(chemin), False


def _est_page_splashscreen(html: str, url: str, session: requests.Session, timeout: int) -> str:
    """
    Détecte si une page est un splashscreen et retourne l'URL de la vraie homepage.
    Un splashscreen est une page avec :
    - Peu de contenu textuel ET peu de liens (splashscreen classique)
    - OU peu/nul lien de carte mais des liens internes (page d'accueil qui redirige vers le vrai site)
    
    Retourne l'URL à explorer (la vraie homepage) ou la même URL si ce n'est pas un splashscreen.
    """
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        return url
    
    # Compter le texte visible
    texte = soup.get_text(" ", strip=True)
    liens = soup.find_all("a", href=True)
    
    # Cas 1 : Splashscreen classique (peu de texte, peu de liens)
    if len(texte) < 150 and len(liens) <= 5:
        # Chercher une redirection meta
        meta_refresh = soup.find("meta", attrs={"http-equiv": lambda x: x and "refresh" in x.lower()})
        if meta_refresh:
            content = meta_refresh.get("content", "")
            if "url=" in content:
                url_redirection = content.split("url=")[1].strip()
                return url_redirection
        
        # Chercher un lien avec des mots-clés de redirection
        mots_cles_splash = ["accueil", "home", "enter", "entrer", "continuer", "site", "main", "start"]
        for lien in liens:
            href = lien.get("href", "").strip()
            if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
                continue
            
            texte_lien = _normaliser(lien.get_text(" "))
            for mot in mots_cles_splash:
                if mot in texte_lien:
                    url_absolue = urljoin(url, href)
                    if _domaine_autorise(url_absolue, url):
                        return url_absolue
        
        # Sinon, retourner la première URL interne valide
        for lien in liens:
            href = lien.get("href", "").strip()
            if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
                continue
            
            url_absolue = urljoin(url, href)
            if _domaine_autorise(url_absolue, url) and not url_absolue.lower().endswith(EXTENSIONS_DOCUMENTS):
                return url_absolue
    
    # Cas 2 : Page qui ne contient pas de lien de carte mais a des liens internes
    # Cela peut être une page d'accueil générique qui pointe vers le vrai site
    # On vérifie si la page contient des liens internes mais aucun lien de carte
    liens_internes = []
    liens_carte = []
    
    for lien in liens:
        href = lien.get("href", "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        
        url_absolue = urljoin(url, href)
        if not _domaine_autorise(url_absolue, url):
            continue
        
        texte_lien = lien.get_text(" ")
        if _est_url_carte_potentielle(url_absolue, texte_lien):
            liens_carte.append((url_absolue, texte_lien))
        elif not url_absolue.lower().endswith(EXTENSIONS_DOCUMENTS):
            liens_internes.append((url_absolue, texte_lien))
    
    # Si pas de lien de carte trouvé mais des liens internes, et que la page a peu de texte
    # alors c'est probablement une page d'accueil qui redirige vers le vrai contenu
    if not liens_carte and liens_internes and len(texte) < 650:
        # Retourner le premier lien interne
        return liens_internes[0][0]
    
    return url


def explorer_site_restaurant(
    session: requests.Session,
    url_homepage: str,
    dossier_sortie: str,
    timeout: int = TIMEOUT_DEFAUT,
    max_documents: int = MAX_DOCUMENTS_PAR_RESTAURANT,
    cache: Optional[FileCache] = None,
) -> list[dict]:
    """
    Explore la page d'accueil (en gérant les splashscreens) pour trouver et télécharger 
    les liens vers les cartes (PDF ou pages HTML).
    
    Processus :
    1. Détecte si la page d'accueil est un splashscreen
    2. Si oui, suit le lien vers la vraie homepage
    3. Cherche les cartes (PDF ou liens HTML) sur cette page
    
    Retourne la liste des cartes trouvées avec leurs métadonnées (langue, type, chemin).
    
    Args:
        session: Session requests
        url_homepage: URL de la homepage du restaurant
        dossier_sortie: Dossier de sortie pour les fichiers
        timeout: Timeout pour les requêtes HTTP
        max_documents: Nombre maximal de documents à télécharger
        cache: Optionnel - instance FileCache pour la gestion du cache
    
    Returns:
        list[dict]: Liste de dictionnaires avec les informations des cartes :
            - chemin: Chemin du fichier téléchargé
            - url: URL de la carte
            - langue: Langue détectée (fr, en, es, etc.)
            - type: Type de la carte (pdf, html, image)
            - score: Score de pertinence
            - deja_en_cache: Si le fichier était déjà en cache
    """
    cartes_trouvees = []
    
    # Vérifier si l'URL initiale est un site social
    if _est_site_social(url_homepage):
        logger.info("Site social détecté : %s (exclu)", url_homepage)
        return []
    
    # Première requête : obtenir la page initiale
    try:
        resp = session.get(url_homepage, timeout=timeout, headers={"User-Agent": USER_AGENT}, allow_redirects=True)
        resp.raise_for_status()
    except requests.RequestException as exc:
        logger.warning("Échec du chargement de %s : %s", url_homepage, exc)
        return []
    
    # URL finale après redirection HTTP
    url_finale = resp.url
    html_content = resp.text
    
    # Vérifier si la page finale est un site social (redirection vers plateforme sociale)
    if _est_site_social(url_finale):
        logger.info("Redirection vers site social détectée : %s -> %s (exclu)", url_homepage, url_finale)
        return []
    
    # Détecter si c'est un splashscreen et obtenir la vraie URL à explorer
    vraie_url = _est_page_splashscreen(html_content, url_finale, session, timeout)
    
    if vraie_url != url_finale:
        logger.info("Splashscreen détecté : %s -> %s", url_finale, vraie_url)
        # Recharger la vraie page
        try:
            resp2 = session.get(vraie_url, timeout=timeout, headers={"User-Agent": USER_AGENT})
            resp2.raise_for_status()
            url_finale = resp2.url
            html_content = resp2.text
        except requests.RequestException as exc:
            logger.warning("Échec du chargement de la vraie homepage %s : %s", vraie_url, exc)
            # Continuer avec le contenu initial
            pass
    
    logger.info("Exploration de %s", url_finale)
    
    # Trouver les documents/cartes sur cette page
    documents, _ = trouver_liens_documents(session, url_finale, timeout)
    
    # Dédoublonner les URLs tout en gardant le meilleur score
    urls_uniques = {}
    for doc_url, score, langue in documents:
        if doc_url not in urls_uniques:
            urls_uniques[doc_url] = (doc_url, score, langue)
        else:
            # Garder le tuple avec le score le plus élevé
            existing_score = urls_uniques[doc_url][1]
            if score > existing_score:
                urls_uniques[doc_url] = (doc_url, score, langue)
    
    # Trier par score décroissant
    documents_dedoublonnes = sorted(urls_uniques.values(), key=lambda x: x[1], reverse=True)
    
    for doc_url, score, langue in documents_dedoublonnes:
        if len(cartes_trouvees) >= max_documents:
            break
        
        # Déterminer le type de la carte
        url_lower = doc_url.lower()
        if url_lower.endswith(EXTENSIONS_CARTE):
            carte_type = "pdf"
        elif url_lower.endswith(EXTENSIONS_HTML):
            carte_type = "html"
        elif url_lower.endswith(EXTENSIONS_IMAGE):
            carte_type = "image"
        else:
            carte_type = "autre"
        
        # Si c'est une section (hash link), extraire les documents de cette section
        if _est_url_section(doc_url):
            # Extraire l'id de la section du hash
            section_id = doc_url.split("#")[-1]
            # Extraire les liens de documents de cette section
            section_docs = _extraire_liens_de_section(html_content, section_id, url_finale)
            
            if section_docs:
                # Si on a trouvé des documents dans la section, les télécharger
                for section_doc_url, section_score, section_langue in section_docs:
                    if len(cartes_trouvees) >= max_documents:
                        break
                    
                    # Déterminer le type pour la section
                    section_url_lower = section_doc_url.lower()
                    if section_url_lower.endswith(EXTENSIONS_CARTE):
                        section_type = "pdf"
                    elif section_url_lower.endswith(EXTENSIONS_HTML):
                        section_type = "html"
                    elif section_url_lower.endswith(EXTENSIONS_IMAGE):
                        section_type = "image"
                    else:
                        section_type = "autre"
                    
                    try:
                        est_html = section_type == "html"
                        chemin, deja_en_cache = telecharger_document(
                            session, section_doc_url, dossier_sortie, timeout, cache, est_html
                        )
                        
                        cartes_trouvees.append({
                            "chemin": chemin,
                            "url": section_doc_url,
                            "langue": section_langue,
                            "type": section_type,
                            "score": section_score,
                            "deja_en_cache": deja_en_cache
                        })
                        
                        logger.info("  → Téléchargement réussi depuis section %s : %s (type: %s, langue: %s, score: %d)", 
                                   section_id, section_doc_url, section_type, section_langue, section_score)
                    except ErreurTelechargement as exc:
                        logger.warning("  → Échec du téléchargement depuis section %s : %s : %s", section_id, section_doc_url, exc)
                    except Exception as exc:
                        logger.warning("  → Erreur inattendue lors du téléchargement depuis section %s : %s : %s", section_id, section_doc_url, exc)
                continue
            else:
                # Sinon, traiter le hash link comme une URL normale (sans le hash)
                # Cela permet de télécharger la page si elle contient la carte
                doc_url_sans_hash = doc_url.split("#")[0]
                url_lower = doc_url_sans_hash.lower()
                if url_lower.endswith(EXTENSIONS_CARTE):
                    carte_type = "pdf"
                elif url_lower.endswith(EXTENSIONS_HTML):
                    carte_type = "html"
                elif url_lower.endswith(EXTENSIONS_IMAGE):
                    carte_type = "image"
                else:
                    carte_type = "autre"
                
                # Remplacer doc_url par l'URL sans hash pour le téléchargement
                doc_url = doc_url_sans_hash
        
        try:
            est_html = carte_type == "html"
            chemin, deja_en_cache = telecharger_document(
                session, doc_url, dossier_sortie, timeout, cache, est_html
            )
            
            cartes_trouvees.append({
                "chemin": chemin,
                "url": doc_url,
                "langue": langue,
                "type": carte_type,
                "score": score,
                "deja_en_cache": deja_en_cache
            })
            
            logger.info("  → Téléchargement réussi : %s (type: %s, langue: %s, score: %d, cache: %s)", 
                       doc_url, carte_type, langue, score, "hit" if deja_en_cache else "miss")
        except ErreurTelechargement as exc:
            logger.warning("  → Échec du téléchargement de %s : %s", doc_url, exc)
        except Exception as exc:
            logger.warning("  → Erreur inattendue lors du téléchargement de %s : %s", doc_url, exc)
    
    return cartes_trouvees
