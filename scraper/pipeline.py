"""Pipeline principal pour le scraping des cartes de restaurants."""

import argparse
import json
import logging
import os
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Tuple

import requests

from .cache import FileCache
from .config import DELAI_DEFAUT, DOMAINES_SOCIAUX, DOSSIER_SORTIE_DEFAUT, NOMBRE_THREADS_DEFAUT, TIMEOUT_DEFAUT
from .fetcher import explorer_site_restaurant, _est_site_social

logger = logging.getLogger("scraper_mistral")

# Verrou pour le logging thread-safe
logging_lock = threading.Lock()


def _configurer_logging(log_file: str | None) -> None:
    """Configure le logging pour le scraper."""
    handlers = [logging.StreamHandler()]
    if log_file:
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(threadName)s] [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
        force=True,
    )


def _charger_restaurants(chemin: str) -> list[dict]:
    """Charge les données des restaurants depuis un fichier JSON."""
    with open(chemin, encoding="utf-8") as f:
        donnees = json.load(f)
    return donnees


def _creer_dossier_sortie_restaurant(dossier_base: str, restaurant: dict) -> str:
    """Crée un dossier de sortie spécifique pour un restaurant."""
    # Utiliser le nom ou l'ID du restaurant pour créer un dossier
    display_name = restaurant.get("displayName")
    if isinstance(display_name, dict):
        nom_restaurant = display_name.get("text")
    else:
        nom_restaurant = display_name
    nom_restaurant = nom_restaurant or restaurant.get("name") or restaurant.get("id")
    
    if nom_restaurant:
        # Nettoyer le nom pour qu'il soit valide comme nom de dossier
        nom_nettoye = "".join(c if c.isalnum() or c in (" ", "_", "-") else "_" for c in nom_restaurant)
        nom_nettoye = nom_nettoye.strip(" _-")[:100]  # Limiter la longueur
        dossier_restaurant = Path(dossier_base) / nom_nettoye
    else:
        dossier_restaurant = Path(dossier_base) / "inconnu"
    
    dossier_restaurant.mkdir(parents=True, exist_ok=True)
    return str(dossier_restaurant)


def _classifier_erreur(exc: Exception) -> str:
    """
    Classifie une erreur en catégorie.
    Retourne : 'erreur_reseau', 'erreur_telechargement', 'site_social', 'erreur_inconnue'
    """
    if exc is None:
        return "erreur_inconnue"
    
    exc_str = str(exc).lower()
    exc_type = type(exc).__name__
    
    # Erreurs réseau
    if any(mot in exc_str for mot in ["connection", "timeout", "resolved", "dns", "nameorservice", 
         "max retries", "newconnectionerror", "connectionerror", "httperror", "404", "500", "503", "502"]):
        return "erreur_reseau"
    
    # Erreurs de téléchargement
    if any(mot in exc_str for mot in ["telechargement", "download", "failed to fetch"]):
        return "erreur_telechargement"
    
    return "erreur_inconnue"


def _extraire_info_restaurant(restaurant: dict, index: int, champ_site: str) -> Tuple[str, str, str, str]:
    """Extraire les informations d'un restaurant."""
    display_name = restaurant.get("displayName")
    if isinstance(display_name, dict):
        nom = display_name.get("text")
    else:
        nom = display_name
    nom = nom or restaurant.get("name") or restaurant.get("id", f"restaurant_{index}")
    
    restaurant_id = restaurant.get("id") or restaurant.get("name") or nom
    site_web = restaurant.get(champ_site) or ""
    
    return restaurant_id, nom, site_web, restaurant


def _traiter_restaurant(
    restaurant_info: Tuple[int, str, str, str, dict, str, int, int, FileCache],
    dossier_sortie: str,
    timeout: int,
    max_documents: int,
) -> dict:
    """
    Traite un seul restaurant et retourne les résultats.
    
    Args:
        restaurant_info: Tuple contenant (index, restaurant_id, nom, site_web, restaurant, champ_site, timeout, max_documents, cache)
        dossier_sortie: Dossier de base pour la sortie
        timeout: Timeout pour les requêtes HTTP
        max_documents: Nombre maximal de documents par restaurant
    
    Returns:
        dict: Résultat pour ce restaurant
    """
    index, restaurant_id, nom, site_web, restaurant, champ_site, timeout, max_documents, cache = restaurant_info
    
    if not site_web:
        with logging_lock:
            logger.warning("Restaurant %s : pas d'URL de site web (champ '%s' manquant)", nom, champ_site)
        # Enregistrer dans le cache pour éviter de retraiter
        if cache:
            cache.registrer_restaurant_traite(restaurant_id, None, [])
        return {
            "index": index,
            "restaurant_id": restaurant_id,
            "nom": nom,
            "site_web": None,
            "cartes": [],
            "nombre_cartes": 0,
            "langues": [],
            "status": "echec",
            "raison": "pas d'URL de site web",
            "type_echec": "pas_url"
        }
    
    # Vérifier si c'est un site social avant de traiter
    if _est_site_social(site_web):
        with logging_lock:
            logger.info("[%d] Restaurant %s : site social (%s), ignoré", index, nom, site_web)
        # Enregistrer dans le cache pour éviter de retraiter
        if cache:
            cache.registrer_restaurant_traite(restaurant_id, site_web, [])
        return {
            "index": index,
            "restaurant_id": restaurant_id,
            "nom": nom,
            "site_web": site_web,
            "cartes": [],
            "nombre_cartes": 0,
            "langues": [],
            "status": "echec",
            "raison": "site social (plateforme non supportée)",
            "type_echec": "site_social"
        }
    
    with logging_lock:
        logger.info("[%d] Traitement : %s (%s)", index, nom, site_web)
    
    cartes = []
    try:
        # Créer une nouvelle session pour ce thread
        session = requests.Session()
        
        # Créer un sous-dossier pour ce restaurant
        dossier_restaurant = _creer_dossier_sortie_restaurant(dossier_sortie, restaurant)
        
        # Explorer le site et télécharger les cartes
        cartes = explorer_site_restaurant(
            session,
            site_web,
            dossier_restaurant,
            timeout=timeout,
            max_documents=max_documents,
            cache=cache,
        )
        
        # Extraire les langues uniques
        langues = list(set(c["langue"] for c in cartes if c["langue"] != "inconnue"))
        
        result = {
            "index": index,
            "restaurant_id": restaurant_id,
            "nom": nom,
            "site_web": site_web,
            "cartes": [
                {
                    "chemin": c["chemin"],
                    "nom_fichier": os.path.basename(c["chemin"]),
                    "chemin_relatif": os.path.relpath(c["chemin"], dossier_sortie),
                    "url": c["url"],
                    "langue": c["langue"],
                    "type": c["type"],
                    "score": c["score"],
                    "deja_en_cache": c["deja_en_cache"]
                }
                for c in cartes
            ],
            "nombre_cartes": len(cartes),
            "langues": langues,
            "status": "succes" if cartes else "echec",
            "raison": None if cartes else "aucune carte trouvée",
            "type_echec": None if cartes else "exploration_infructueuse"
        }
        
        with logging_lock:
            if cartes:
                logger.info("  → %d carte(s) trouvée(s) dans %s (langues: %s)", len(cartes), dossier_restaurant, ", ".join(langues) if langues else "inconnue")
            else:
                logger.warning("  → Aucune carte trouvée pour %s", nom)
        
    except Exception as exc:
        with logging_lock:
            logger.exception("Erreur lors du traitement de %s : %s", nom, exc)
        type_echec = _classifier_erreur(exc)
        result = {
            "index": index,
            "restaurant_id": restaurant_id,
            "nom": nom,
            "site_web": site_web,
            "cartes": [],
            "nombre_cartes": 0,
            "langues": [],
            "status": "echec",
            "raison": str(exc),
            "type_echec": type_echec
        }
    
    # Enregistrer dans le cache que ce restaurant a été traité
    # Même sans cartes ou en cas d'erreur, on enregistre pour éviter de retraiter
    if cache:
        cache.registrer_restaurant_traite(
            restaurant_id,
            site_web,
            [{
                "chemin": c["chemin"],
                "nom_fichier": os.path.basename(c["chemin"]),
                "chemin_relatif": os.path.relpath(c["chemin"], dossier_sortie),
                "url": c["url"],
                "langue": c["langue"],
                "type": c["type"]
            } for c in cartes]
        )
    
    return result


def executer(
    fichier_entree: str,
    dossier_sortie: str,
    force: bool = False,
    delai: float = DELAI_DEFAUT,
    timeout: int = TIMEOUT_DEFAUT,
    champ_site: str = "websiteUri",
    max_documents: int = 5,
    nombre_threads: int = NOMBRE_THREADS_DEFAUT,
    use_cache: bool = False,
    cache_file: str = "cache.json",
) -> dict:
    """
    Exécute le pipeline de scraping avec support multi-thread et cache.
    
    Args:
        fichier_entree: Chemin vers le fichier JSON d'entrée
        dossier_sortie: Dossier de base pour sauvegarder les documents
        force: Si True, retraiter tous les restaurants (ignore le cache des restaurants)
        delai: Délai entre deux lots de restaurants (secondes)
        timeout: Timeout pour les requêtes HTTP (secondes)
        champ_site: Nom du champ contenant l'URL du site dans le JSON
        max_documents: Nombre maximal de documents à télécharger par restaurant
        nombre_threads: Nombre de threads à utiliser (par défaut: 20)
        use_cache: Si True, utilise le cache pour éviter de retélécharger
        cache_file: Chemin vers le fichier de cache (par défaut: cache.json)
    
    Returns:
        dict: Dictionnaire avec les résultats et statistiques
    """
    restaurants = _charger_restaurants(fichier_entree)
    
    # Créer le dossier de sortie principal
    Path(dossier_sortie).mkdir(parents=True, exist_ok=True)
    
    # Initialiser le cache si demandé
    cache = FileCache(cache_file) if use_cache else None
    
    total_restaurants = len(restaurants)
    
    if use_cache:
        # Nettoyer le cache (supprimer les entrées invalides)
        cache.netoyer_cache()
        logger.info("Cache chargé : %d fichiers en cache, %d restaurants déjà traités",
                   len([k for k in cache.cache.keys() if k != 'restaurants']),
                   len(cache.cache.get('restaurants', {})))
    
    logger.info("Début du scraping de %d restaurants avec %d threads", total_restaurants, nombre_threads)
    
    # Préparer la liste des tâches
    tasks = []
    for i, restaurant in enumerate(restaurants, start=1):
        restaurant_id, nom, site_web, _ = _extraire_info_restaurant(restaurant, i, champ_site)
        
        # Vérifier si le restaurant a déjà été traité et qu'on ne force pas
        if use_cache and not force and cache.est_restaurant_deja_traite(restaurant_id):
            logger.info("[%d] Restaurant %s déjà traité (cache), ignoré", i, nom)
            continue
        
        tasks.append((i, restaurant_id, nom, site_web, restaurant, champ_site, timeout, max_documents, cache))
    
    # Traiter les restaurants en parallèle
    resultats_restaurants = {}
    succes = 0
    echecs = 0
    cartes_totales = 0
    langues_totales = {}
    echecs_par_type = {}
    
    with ThreadPoolExecutor(max_workers=nombre_threads) as executor:
        # Soumettre toutes les tâches
        future_to_index = {
            executor.submit(_traiter_restaurant, task, dossier_sortie, timeout, max_documents): task[0]
            for task in tasks
        }
        
        # Traiter les résultats au fur et à mesure qu'ils se terminent
        echecs_par_type = {}
        
        for future in as_completed(future_to_index):
            index = future_to_index[future]
            try:
                result = future.result()
                
                # Mettre à jour les statistiques
                if result["status"] == "succes":
                    succes += 1
                else:
                    echecs += 1
                    # Compter les échecs par type
                    type_echec = result.get("type_echec", "inconnu")
                    echecs_par_type[type_echec] = echecs_par_type.get(type_echec, 0) + 1
                
                cartes_totales += result["nombre_cartes"]
                
                # Mettre à jour les langues globales
                for langue in result["langues"]:
                    langues_totales[langue] = langues_totales.get(langue, 0) + 1
                
                # Ajouter aux résultats
                resultats_restaurants[result["restaurant_id"]] = {
                    "nom": result["nom"],
                    "site_web": result["site_web"],
                    "cartes": result["cartes"],
                    "nombre_cartes": result["nombre_cartes"],
                    "langues": result["langues"],
                    "status": result["status"],
                    "raison": result["raison"],
                    "type_echec": result.get("type_echec")
                }
                
            except Exception as exc:
                logger.exception("Erreur inattendue dans le thread pour le restaurant %d: %s", index, exc)
                echecs += 1
    
    # Générer le rapport JSON
    # Calculer des statistiques supplémentaires
    cartes_par_langue = {}
    for rid, info in resultats_restaurants.items():
        for langue in info.get("langues", []):
            cartes_par_langue[langue] = cartes_par_langue.get(langue, 0) + info.get("nombre_cartes", 0)
    
    # Différencier les types d'échecs dans le rapport
    echecs_reseau = sum(1 for rid, info in resultats_restaurants.items() 
                       if info.get("status") == "echec" and info.get("type_echec") == "erreur_reseau")
    echecs_sociaux = sum(1 for rid, info in resultats_restaurants.items() 
                        if info.get("status") == "echec" and info.get("type_echec") == "site_social")
    echecs_exploration = sum(1 for rid, info in resultats_restaurants.items() 
                            if info.get("status") == "echec" and info.get("type_echec") == "exploration_infructueuse")
    echecs_pas_url = sum(1 for rid, info in resultats_restaurants.items() 
                        if info.get("status") == "echec" and info.get("type_echec") == "pas_url")
    echecs_autres = echecs - (echecs_reseau + echecs_sociaux + echecs_exploration + echecs_pas_url)
    
    rapport = {
        "statistiques": {
            "total_restaurants": total_restaurants,
            "restaurants_traités": len(tasks),
            "succes": succes,
            "echecs": echecs,
            "echecs_details": {
                "erreur_reseau": echecs_reseau,
                "site_social": echecs_sociaux,
                "exploration_infructueuse": echecs_exploration,
                "pas_url": echecs_pas_url,
                "autres": echecs_autres
            },
            "echecs_par_type": echecs_par_type,
            "cartes_totales": cartes_totales,
            "cartes_par_langue": cartes_par_langue,
            "langues_detectees": langues_totales,
            "threads_utilises": nombre_threads,
            "cache_utilise": use_cache,
        },
        "echecs": [
            {
                "restaurant_id": rid,
                "nom": info["nom"],
                "site_web": info["site_web"],
                "raison": info["raison"],
                "type_echec": info.get("type_echec")
            }
            for rid, info in resultats_restaurants.items()
            if info["status"] == "echec"
        ],
        "resultats": resultats_restaurants,
        "dossier_sortie": dossier_sortie,
        "fichier_entree": fichier_entree,
    }
    
    logger.info("Terminé : %d restaurant(s) traité(s), %d succès, %d échec(s), %d carte(s) téléchargée(s)",
                len(tasks), succes, echecs, cartes_totales)
    
    return rapport


def sauvegarder_rapport(rapport: dict, fichier_sortie: str) -> None:
    """Sauvegarde le rapport JSON."""
    with open(fichier_sortie, "w", encoding="utf-8") as f:
        json.dump(rapport, f, ensure_ascii=False, indent=2)
    logger.info("Rapport JSON sauvegardé : %s", fichier_sortie)


def sauvegarder_correspondance(correspondance: dict, fichier_sortie: str) -> None:
    """Sauvegarde le fichier de correspondance au format JSON (pour compatibilité)."""
    with open(fichier_sortie, "w", encoding="utf-8") as f:
        json.dump(correspondance, f, ensure_ascii=False, indent=2)
    logger.info("Fichier de correspondance sauvegardé : %s", fichier_sortie)


def creer_archive_zip(dossier_source: str, fichier_zip: str) -> None:
    """Crée une archive ZIP contenant tous les fichiers du dossier source."""
    dossier_source = Path(dossier_source)
    fichier_zip = Path(fichier_zip)
    
    # Créer le dossier parent du ZIP s'il n'existe pas
    fichier_zip.parent.mkdir(parents=True, exist_ok=True)
    
    logger.info("Création de l'archive ZIP : %s", fichier_zip)
    
    with zipfile.ZipFile(fichier_zip, "w", zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(dossier_source):
            for file in files:
                chemin_fichier = Path(root) / file
                # Chemin relatif dans le ZIP (sans le dossier source)
                arcname = chemin_fichier.relative_to(dossier_source)
                # Exclure les fichiers JSON et ZIP (correspondance et archives)
                if not (file.endswith('.json') or file.endswith('.zip')):
                    zipf.write(chemin_fichier, arcname)
    
    logger.info("Archive ZIP créée avec succès : %s", fichier_zip)


def sauvegarder_resultats(resultats: dict, dossier_sortie: str) -> dict:
    """
    Sauvegarde les résultats : rapport JSON + fichier de correspondance + archive ZIP.
    Retourne les chemins des fichiers créés.
    """
    dossier_sortie = Path(dossier_sortie)
    
    # Créer un nom de base avec timestamp
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Sauvegarder le rapport JSON (nouveau format avec échecs et langues)
    fichier_rapport = dossier_sortie / f"rapport_{timestamp}.json"
    sauvegarder_rapport(resultats, str(fichier_rapport))
    
    # Sauvegarder aussi le fichier de correspondance (pour compatibilité)
    fichier_correspondance = dossier_sortie / f"correspondance_{timestamp}.json"
    # Extraire la correspondance du rapport pour la sauvegarder séparément
    correspondance = {rid: {
        "nom": info["nom"],
        "site_web": info["site_web"],
        "cartes": info["cartes"],
        "status": info["status"],
        "raison": info["raison"]
    } for rid, info in resultats.get("resultats", {}).items()}
    sauvegarder_correspondance(correspondance, str(fichier_correspondance))
    
    # Créer l'archive ZIP
    fichier_zip = dossier_sortie / f"cartes_{timestamp}.zip"
    creer_archive_zip(resultats["dossier_sortie"], str(fichier_zip))
    
    return {
        "fichier_rapport": str(fichier_rapport),
        "fichier_correspondance": str(fichier_correspondance),
        "fichier_zip": str(fichier_zip)
    }


def main() -> None:
    """Point d'entrée principal du scraper."""
    parser = argparse.ArgumentParser(
        description="Scraper de cartes de restaurants - Télécharge les documents (PDF, images) contenant les cartes depuis les sites des restaurants."
    )
    parser.add_argument("--input", required=True, help="Fichier JSON d'entrée (liste de restaurants)")
    parser.add_argument("--output-dir", default=DOSSIER_SORTIE_DEFAUT, 
                        help="Dossier de sortie pour les documents téléchargés (par défaut: downloads)")
    parser.add_argument("--delai", type=float, default=DELAI_DEFAUT,
                        help="Délai en secondes entre les lots de restaurants (par défaut: 1.0)")
    parser.add_argument("--timeout", type=int, default=TIMEOUT_DEFAUT,
                        help="Timeout en secondes pour les requêtes HTTP (par défaut: 15)")
    parser.add_argument("--champ-site", default="websiteUri",
                        help="Nom du champ contenant l'URL du site dans le JSON (par défaut: websiteUri)")
    parser.add_argument("--max-documents", type=int, default=5,
                        help="Nombre maximal de documents à télécharger par restaurant (par défaut: 5)")
    parser.add_argument("--threads", type=int, default=NOMBRE_THREADS_DEFAUT,
                        help=f"Nombre de threads (par défaut: {NOMBRE_THREADS_DEFAUT})")
    parser.add_argument("--log-file", default=None,
                        help="Fichier de log en plus de la sortie console")
    parser.add_argument("--no-zip", action="store_true",
                        help="Ne pas créer d'archive ZIP")
    parser.add_argument("--no-mapping", action="store_true",
                        help="Ne pas créer de fichier de correspondance")
    parser.add_argument("--use-cache", action="store_true",
                        help="Utiliser le cache pour éviter de retélécharger les fichiers inchangés")
    parser.add_argument("--cache-file", default="cache.json",
                        help="Chemin vers le fichier de cache (par défaut: cache.json)")
    parser.add_argument("--force", action="store_true",
                        help="Retraiter tous les restaurants (par défaut, saute les restaurants déjà traités si --use-cache est actif)")
    
    args = parser.parse_args()
    
    _configurer_logging(args.log_file)
    
    resultats = executer(
        fichier_entree=args.input,
        dossier_sortie=args.output_dir,
        force=args.force,
        delai=args.delai,
        timeout=args.timeout,
        champ_site=args.champ_site,
        max_documents=args.max_documents,
        nombre_threads=args.threads,
        use_cache=args.use_cache,
        cache_file=args.cache_file,
    )
    
    # Sauvegarder les résultats (rapport JSON + ZIP + correspondance)
    if not args.no_zip or not args.no_mapping:
        fichiers_crees = sauvegarder_resultats(resultats, args.output_dir)
        
        if not args.no_zip:
            logger.info("Archive ZIP créée : %s", fichiers_crees.get("fichier_zip"))
        if not args.no_mapping:
            logger.info("Fichier de correspondance créé : %s", fichiers_crees.get("fichier_correspondance"))
            logger.info("Rapport JSON créé : %s", fichiers_crees.get("fichier_rapport"))


if __name__ == "__main__":
    main()
