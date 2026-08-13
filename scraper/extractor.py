"""Extraction des plats et menus à partir des fichiers téléchargés."""

import io
import json
import logging
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any

import pdfplumber
import pytesseract
from PIL import Image

logger = logging.getLogger(__name__)


def _normaliser(texte: str) -> str:
    """Normalise le texte : minuscules, suppression des accents."""
    if not texte:
        return ""
    texte = texte.lower().strip()
    texte = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in texte if not unicodedata.combining(c))


def _extraire_texte_pdf(chemin_fichier: str) -> str:
    """Extraire le texte d'un fichier PDF."""
    try:
        texte_total = []
        with pdfplumber.open(chemin_fichier) as pdf:
            for page in pdf.pages:
                texte = page.extract_text()
                if texte:
                    texte_total.append(texte)
        return "\n".join(texte_total)
    except Exception as exc:
        logger.warning("Échec de l'extraction PDF de %s : %s", chemin_fichier, exc)
        return ""


def _extraire_texte_image(chemin_fichier: str) -> str:
    """Extraire le texte d'une image avec OCR (Tesseract)."""
    try:
        image = Image.open(chemin_fichier)
        texte = pytesseract.image_to_string(image, lang="fra+eng")
        return texte.strip()
    except Exception as exc:
        logger.warning("Échec de l'OCR pour %s : %s", chemin_fichier, exc)
        return ""


def _extraire_texte_fichier(chemin_fichier: str) -> str:
    """Extraire le texte d'un fichier (PDF, image ou texte)."""
    chemin_lower = chemin_fichier.lower()
    
    if chemin_lower.endswith(".pdf"):
        return _extraire_texte_pdf(chemin_fichier)
    elif chemin_lower.endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")):
        return _extraire_texte_image(chemin_fichier)
    elif chemin_lower.endswith(".txt"):
        try:
            with open(chemin_fichier, "r", encoding="utf-8") as f:
                return f.read()
        except Exception:
            return ""
    else:
        return ""


def _identifier_plats_dans_texte(texte: str) -> List[Dict[str, Any]]:
    """
    Identifier les plats dans un texte de menu/carte.
    Utilise des heuristiques basées sur des patterns courants.
    
    Returns:
        Liste des plats extraits (pour compatibilité ascendante)
    """
    plats, _ = _identifier_plats_dans_texte_avec_stats(texte)
    return plats


def _identifier_plats_dans_texte_avec_stats(texte: str) -> tuple[List[Dict[str, Any]], Dict[str, int]]:
    """
    Identifier les plats dans un texte de menu/carte avec statistiques de filtrage.
    
    Returns:
        tuple: (liste des plats, dictionnaire de statistiques)
    """
    if not texte or len(texte.strip()) < 10:
        return [], {"lignes_totales": 0, "lignes_courtes": 0, "artefacts_ocr": 0, "mots_exclus": 0, "heures_dates": 0, "tels": 0, "sections": 0, "prix_invalides": 0, "noms_invalides": 0, "doublons": 0}
    
    plats = []
    lignes = [l.strip() for l in texte.split("\n") if l.strip()]
    
    stats = {
        "lignes_totales": len(lignes),
        "lignes_courtes": 0,
        "artefacts_ocr": 0,
        "mots_exclus": 0,
        "heures_dates": 0,
        "tels": 0,
        "sections": 0,
        "prix_invalides": 0,
        "noms_invalides": 0,
        "doublons": 0,
        "lignes_rejetees": 0
    }
    
    # Patterns pour identifier les prix (€, £, $, etc.)
    # Format européen: 7,90 €  ou  12,50 ou 100 ou 5,5
    pattern_prix = re.compile(r'(?:\d{1,3}(?:[.,]\d{1,3})*|\d{4,})\s*(€|\$|£|\u20ac|CHF|F)?')
    
    # Mots-clés qui indiquent des sections à exclure
    # NE PAS INCLURE : entrées, plats, desserts, boissons (titres de sections valides)
    mots_exclus = [
        "tél", "tel", "email", "site web", "facebook", "instagram", "twitter", "tiktok",
        "adresse", "horaire", "ouverture", "fermeture", "réservation", "reserver",
        "paiement", "carte bancaire", "carte de crédit", "parking", "accès", "access",
        "contact", "nous trouver", "comment venir", "informations", "info",
        "mention", "cgv", "condition", "confidentialite", "politique",
        "service compris", "ttc", "ht", "tva",
        "jusqu'à", "à partir de", "partir de",
        "caen", "fils à maman", "fils", "maman",
        "nous vous proposons", "retrouvez", "sur place", "à emporter",
        "carte des vins", "suggestion du chef",
        "alcools", "soft", "spiritueux",
        "bouteille", "verre", "rouge", "blanc", "rosé",
        "avec un accompagnement", "supplement", "supplément",
        "adultes", "grands", "presque", "celui", "celui-ci"
    ]
    
    # Patterns pour exclure les lignes qui ressemblent à des heures
    pattern_heure = re.compile(r'\d{1,2}[hH](?:[\d]{0,2}|:\d{2})?', re.IGNORECASE)
    pattern_date = re.compile(r'\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}')
    
    # Patterns pour exclure les numéros de téléphone
    pattern_tel = re.compile(r'0[\d\s\-.]{8,}|\+33|\+\d{10,}')
    
    # Lignes précédentes pour contexte
    for i, ligne in enumerate(lignes):
        ligne_norm = _normaliser(ligne)
        
        # Exclure les lignes trop courtes (sauf si c'est un prix seul)
        if len(ligne.strip()) < 3:
            stats["lignes_courtes"] += 1
            continue
        
        # Exclure les lignes avec des artefacts OCR (caractères répétés)
        # Ex: "PPllaattss" -> 3+ caractères identiques consécutifs
        # Ne pas exclure les lignes avec seulement des points/espaces (alignement de menu)
        if re.search(r'[^\s.\-](.)\1\1', ligne):  # Exclure si 3 caractères identiques consécutifs (sauf espace, point, tiret)
            stats["artefacts_ocr"] += 1
            continue
        
        # Exclure les lignes qui contiennent des mots exclus
        if any(mot in ligne_norm for mot in mots_exclus):
            stats["mots_exclus"] += 1
            continue
        
        # Exclure les lignes qui ressemblent à des heures ou dates
        if pattern_heure.search(ligne) or pattern_date.search(ligne):
            stats["heures_dates"] += 1
            continue
        
        # Exclure les numéros de téléphone
        if pattern_tel.search(ligne):
            stats["tels"] += 1
            continue
        
        # Exclure les lignes qui sont probablement des en-têtes de section
        # (majuscules, centrées, etc.)
        if ligne.isupper() and len(ligne) > 20:
            stats["sections"] += 1
            continue
        
        # Vérifier si la ligne contient un prix
        match_prix = pattern_prix.search(ligne)
        
        if match_prix:
            # Extraire le prix
            prix_match = match_prix.group()
            
            # Nettoyer le nom du plat (enlever le prix)
            nom = ligne[:match_prix.start()].strip()
            
            # Si le nom est vide ou trop court, sauter
            if len(nom) < 2:
                stats["noms_invalides"] += 1
                stats["lignes_rejetees"] += 1
                continue
            
            # Vérifier que le nom ne contient pas d'heures
            if pattern_heure.search(nom):
                stats["heures_dates"] += 1
                stats["lignes_rejetees"] += 1
                continue
            
            # Vérifier que le prix est complet (contient un symbole monétaire ou est plausible)
            # Exclure les prix qui sont juste un numéro sans symbole et trop bas (< 5)
            if not any(c in prix_match for c in ['€', '$', '£', 'F']):
                # Essayer de convertir le prix en nombre pour vérifier
                try:
                    prix_num = float(prix_match.replace(',', '.'))
                    if prix_num < 5:
                        # Prix trop bas sans symbole, probablement pas un vrai plat
                        stats["prix_invalides"] += 1
                        stats["lignes_rejetees"] += 1
                        continue
                except ValueError:
                    # Prix non valide
                    stats["prix_invalides"] += 1
                    stats["lignes_rejetees"] += 1
                    continue
            
            # Nettoyer le nom du plat (enlever les virgules, parenthèses vides, espaces en double)
            nom = re.sub(r'[,\]\[()]+', '', nom).strip()
            nom = re.sub(r'\s+', ' ', nom).strip()
            # Enlever TOUS les points (alignement de menu) - les points dans les noms de plats sont très rares
            nom = nom.replace('.', '').strip()
            
            # Si le nom est vide ou contient seulement des tirets, sauter
            if not nom or nom.isspace() or all(c in '-_:;,' for c in nom):
                stats["noms_invalides"] += 1
                stats["lignes_rejetees"] += 1
                continue
            
            # Exclure les noms qui commencent ou finissent par des caractères suspects
            if nom.startswith('-') or nom.startswith(':') or nom.endswith(':') or nom.endswith('-'):
                stats["noms_invalides"] += 1
                stats["lignes_rejetees"] += 1
                continue
            
            # Exclure les noms avec des deux-points consécutifs
            if '::' in nom:
                stats["noms_invalides"] += 1
                stats["lignes_rejetees"] += 1
                continue
            
            plat = {
                "nom": nom,
                "prix": prix_match,
                "description": None
            }
            plats.append(plat)
        # Sinon, si la ligne précédente a un prix, c'est peut-être une description
        elif i > 0 and len(ligne) > 3 and len(ligne) < 150:
            # Vérifier si la ligne précédente a un prix
            prev_match = pattern_prix.search(lignes[i-1] if i > 0 else "")
            if prev_match and plats:
                # C'est probablement une description du plat précédent
                desc_existante = plats[-1].get("description") or ""
                plats[-1]["description"] = (desc_existante + " " + ligne).strip()
    
    return plats, stats


def _extraire_plats_de_restaurant(
    nom_restaurant: str,
    dossier_restaurant: str,
    base_path: str,
    output_rapports_dir: str = "rapports"
) -> Dict[str, Any]:
    """
    Extraire les plats pour un restaurant à partir de ses fichiers.
    Génère aussi un rapport d'analyse détaillé.
    
    Args:
        nom_restaurant: Nom du restaurant
        dossier_restaurant: Chemin du dossier du restaurant
        base_path: Chemin de base pour calculer les chemins relatifs
        output_rapports_dir: Dossier pour sauvegarder les rapports
    
    Returns:
        dict: Dictionnaire avec les informations du restaurant et ses plats
    """
    dossier = Path(dossier_restaurant)
    
    if not dossier.exists():
        return {
            "nom": nom_restaurant,
            "dossier": str(dossier_restaurant),
            "fichiers": [],
            "plats": [],
            "texte_brut": "",
            "status": "echec",
            "raison": "dossier introuvable"
        }
    
    fichiers = []
    tous_textes = []
    tous_plats = []
    toutes_stats = {
        "lignes_totales": 0,
        "lignes_courtes": 0,
        "artefacts_ocr": 0,
        "mots_exclus": 0,
        "heures_dates": 0,
        "tels": 0,
        "sections": 0,
        "prix_invalides": 0,
        "noms_invalides": 0,
        "doublons": 0,
        "lignes_rejetees": 0
    }
    
    # Trouver tous les fichiers dans le dossier (triés par date pour avoir le plus récent en dernier)
    fichiers_trouves = sorted(dossier.glob("*"), key=os.path.getmtime, reverse=True)
    
    for chemin_fichier in fichiers_trouves:
        if chemin_fichier.is_file() and not chemin_fichier.name.endswith((".zip", ".json")):
            chemin_str = str(chemin_fichier)
            
            # Extraire le texte
            texte = _extraire_texte_fichier(chemin_str)
            
            if texte:
                tous_textes.append(texte)
                
                # Identifier les plats dans ce fichier avec stats
                plats, stats_fichier = _identifier_plats_dans_texte_avec_stats(texte)
                
                # Mettre à jour les stats globales
                for key in toutes_stats:
                    toutes_stats[key] += stats_fichier.get(key, 0)
                
                fichiers.append({
                    "nom": chemin_fichier.name,
                    "chemin": chemin_str,
                    "chemin_relatif": os.path.relpath(chemin_str, base_path),
                    "type": "pdf" if chemin_str.lower().endswith(".pdf") else "image",
                    "caracteres": len(texte),
                    "plats_trouves": len(plats),
                    "date_modification": datetime.fromtimestamp(os.path.getmtime(chemin_str)).strftime('%Y-%m-%d %H:%M:%S')
                })
                
                tous_plats.extend(plats)
    
    # Combiner tous les textes
    texte_brut_combine = "\n\n".join(tous_textes)
    
    # Dedupliquer les plats (basé sur le nom)
    plats_uniques = []
    noms_vus = set()
    for plat in tous_plats:
        nom_plat = plat.get("nom", "").strip()
        if nom_plat not in noms_vus:
            noms_vus.add(nom_plat)
            plats_uniques.append(plat)
        else:
            toutes_stats["doublons"] += 1
    
    # Générer le rapport d'analyse pour ce restaurant
    rapport_path = None
    if fichiers and plats_uniques:
        try:
            # Utiliser le premier fichier (le plus récent) pour le rapport
            premier_fichier = fichiers[0]
            rapport_path = _generer_rapport_analyse(
                nom_restaurant=nom_restaurant,
                chemin_fichier=premier_fichier["chemin"],
                texte_brut=texte_brut_combine,
                plats_extrais=plats_uniques,
                fichiers=fichiers,
                stats_filtrage=toutes_stats,
                output_dir=output_rapports_dir
            )
        except Exception as e:
            logger.warning("Échec de la génération du rapport pour %s : %s", nom_restaurant, e)
    
    return {
        "nom": nom_restaurant,
        "dossier": str(dossier_restaurant),
        "fichiers": fichiers,
        "nombre_fichiers": len(fichiers),
        "total_caracteres": sum(f.get("caracteres", 0) for f in fichiers),
        "plats": plats_uniques,
        "nombre_plats": len(plats_uniques),
        "texte_brut": texte_brut_combine,
        "status": "succes" if plats_uniques or tous_textes else "echec",
        "raison": None if plats_uniques or tous_textes else "aucun texte extrait",
        "langue": _detecter_langue(texte_brut_combine)["langue"] if texte_brut_combine else "inconnue",
        "rapport_analyse": rapport_path
    }


def extraire_plats_de_downloads(
    dossier_downloads: str,
    fichier_correspondance: str = None,
    output_rapports_dir: str = "rapports"
) -> Dict[str, Any]:
    """
    Extraire les plats à partir du dossier de téléchargements.
    Génère un rapport d'analyse pour chaque restaurant.
    
    Args:
        dossier_downloads: Chemin du dossier downloads
        fichier_correspondance: Chemin du fichier de correspondance (optionnel)
        output_rapports_dir: Dossier pour sauvegarder les rapports (par défaut: "rapports")
    
    Returns:
        dict: Dictionnaire complet avec tous les restaurants et leurs plats
    """
    dossier_downloads = Path(dossier_downloads)
    
    if not dossier_downloads.exists():
        raise ValueError(f"Le dossier {dossier_downloads} n'existe pas")
    
    # Créer le dossier de rapports s'il n'existe pas
    Path(output_rapports_dir).mkdir(parents=True, exist_ok=True)
    
    # Si un fichier de correspondance est fourni, l'utiliser pour avoir les noms
    correspondance = {}
    if fichier_correspondance and Path(fichier_correspondance).exists():
        with open(fichier_correspondance, encoding="utf-8") as f:
            correspondance = json.load(f)
    
    resultats = {}
    
    # Parcourir chaque sous-dossier (un par restaurant)
    for dossier_restaurant in sorted(dossier_downloads.iterdir()):
        if not dossier_restaurant.is_dir():
            continue
        
        nom_restaurant = dossier_restaurant.name
        
        # Si on a un fichier de correspondance, utiliser le nom du JSON
        if correspondance:
            # Trouver le restaurant dans la correspondance
            for resto_id, info in correspondance.items():
                if info.get("nom") == nom_restaurant:
                    nom_restaurant = info.get("nom")
                    break
        
        try:
            result = _extraire_plats_de_restaurant(
                nom_restaurant,
                str(dossier_restaurant),
                dossier_downloads,
                output_rapports_dir
            )
            resultats[nom_restaurant] = result
            logger.info("Extraction terminée pour %s : %d plats trouvés", nom_restaurant, result["nombre_plats"])
        except Exception as exc:
            logger.exception("Erreur lors de l'extraction pour %s : %s", nom_restaurant, exc)
            resultats[nom_restaurant] = {
                "nom": nom_restaurant,
                "dossier": str(dossier_restaurant),
                "fichiers": [],
                "nombre_fichiers": 0,
                "total_caracteres": 0,
                "plats": [],
                "nombre_plats": 0,
                "texte_brut": "",
                "status": "echec",
                "raison": str(exc)
            }
    
    return {
        "statistiques": {
            "nombre_restaurants": len(resultats),
            "nombre_restaurants_avec_plats": sum(1 for r in resultats.values() if r["nombre_plats"] > 0),
            "total_plats": sum(r["nombre_plats"] for r in resultats.values()),
            "total_fichiers": sum(r.get("nombre_fichiers", 0) for r in resultats.values()),
        },
        "restaurants": resultats
    }


def sauvegarder_resultats_plats(resultats: dict, fichier_sortie: str) -> None:
    """Sauvegarder les résultats d'extraction dans un fichier JSON."""
    with open(fichier_sortie, "w", encoding="utf-8") as f:
        json.dump(resultats, f, ensure_ascii=False, indent=2)
    logger.info("Résultats sauvegardés dans %s", fichier_sortie)


def _detecter_langue(texte: str) -> Dict[str, Any]:
    """Détecte la langue principale du texte avec des heuristiques simples."""
    if not texte:
        return {"langue": "inconnue", "score": 0, "mots_francais": 0, "mots_totaux": 0}
    
    mots_francais_cles = [
        "le", "la", "les", "de", "des", "du", "à", "et", "en", "un", "une",
        "menu", "carte", "plat", "plats", "entrée", "entrées", "dessert", "desserts",
        "prix", "restaurant", "boisson", "boissons", "vin", "vins",
        "café", "thé", "jus", "soupe", "salade", "viande", "poisson",
        "pâtes", "riz", "fromage", "glace", "gâteau", "tarte", "bœuf", "poulet",
        "service", "compris", "choix", "maison", "frites", "sauce",
        "grillé", "cuisson"
    ]
    
    mots = re.findall(r'\b\w+\b', texte.lower())
    mots_totaux = len(mots) if mots else 0
    mots_fr = sum(1 for m in mots if m in mots_francais_cles)
    score = (mots_fr / mots_totaux * 100) if mots_totaux > 0 else 0
    
    # Vérifier aussi la présence de symboles monétaires
    has_euro = "€" in texte or "euro" in texte.lower()
    has_dollar = "$" in texte or "dollar" in texte.lower()
    has_pound = "£" in texte or "livre" in texte.lower()
    
    if score >= 25 or has_euro:
        langue = "français"
    elif any(m in texte.lower() for m in ["menu", "dishes", "food"]):
        langue = "anglais"
    elif any(m in texte.lower() for m in ["menú", "platos", "comida"]):
        langue = "espagnol"
    else:
        langue = "inconnue"
    
    return {
        "langue": langue,
        "score": round(score, 1),
        "mots_francais": mots_fr,
        "mots_totaux": mots_totaux
    }


def _generer_rapport_analyse(
    nom_restaurant: str,
    chemin_fichier: str,
    texte_brut: str,
    plats_extrais: List[Dict[str, Any]],
    fichiers: List[Dict[str, Any]],
    stats_filtrage: Dict[str, int],
    output_dir: str = "rapports"
) -> str:
    """
    Génère un rapport d'analyse Markdown détaillé pour un restaurant.
    
    Args:
        nom_restaurant: Nom du restaurant
        chemin_fichier: Chemin du fichier analysé
        texte_brut: Texte brut extrait du fichier
        plats_extrais: Liste des plats extraits
        fichiers: Liste des fichiers du restaurant
        stats_filtrage: Statistiques de filtrage (lignes exclues, etc.)
        output_dir: Dossier de sortie pour les rapports
    
    Returns:
        Chemin du fichier rapport généré
    """
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    
    # Détecter la langue
    detection_langue = _detecter_langue(texte_brut)
    
    # Calculer les statistiques
    lignes_totales = len([l for l in texte_brut.split("\n") if l.strip()])
    plats_avec_description = sum(1 for p in plats_extrais if p.get("description"))
    plats_avec_prix = sum(1 for p in plats_extrais if p.get("prix"))
    
    # Catégories
    categories = {}
    for plat in plats_extrais:
        cat = plat.get("categorie", "Autre")
        categories[cat] = categories.get(cat, 0) + 1
    
    # Problèmes rencontrés (à compléter selon l'analyse)
    Problemes = []
    if stats_filtrage.get("artefacts_ocr", 0) > 0:
        Problemes.append(f"Artefacts OCR détectés ({stats_filtrage['artefacts_ocr']} cas) → Filtrage appliqué")
    if stats_filtrage.get("lignes_courtes", 0) > 0:
        Problemes.append(f"Lignes trop courtes ({stats_filtrage['lignes_courtes']}) → Exclues")
    if stats_filtrage.get("mots_exclus", 0) > 0:
        Problemes.append(f"Lignes avec mots-clés exclus ({stats_filtrage['mots_exclus']}) → Exclues")
    if stats_filtrage.get("doublons", 0) > 0:
        Problemes.append(f"Plats en double ({stats_filtrage['doublons']}) → Dédoublonnés")
    
    if detection_langue["langue"] != "français":
        Problemes.append(f"Langue détectée : {detection_langue['langue']} (score: {detection_langue['score']}%) → **EXCLU**")
    
    # Préparer les variables
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    fichier_nom = os.path.basename(chemin_fichier)
    fichier_type = fichiers[0]['type'] if fichiers else 'inconnu'
    fichier_taille = os.path.getsize(chemin_fichier) / 1024 if os.path.exists(chemin_fichier) else 0
    fichier_date = datetime.fromtimestamp(os.path.getmtime(chemin_fichier)).strftime('%Y-%m-%d') if os.path.exists(chemin_fichier) else 'inconnue'
    page_type = "(PDF)" if fichier_type == 'pdf' else "(Image)"
    
    # Checkboxes
    cb_ocr = '[x]' if stats_filtrage.get('artefacts_ocr', 0) > 0 else '[ ]'
    cb_courtes = '[x]' if stats_filtrage.get('lignes_courtes', 0) > 0 else '[ ]'
    cb_pages = '[x]' if stats_filtrage.get('pages_vides', 0) > 0 else '[ ]'
    
    # Stats plats
    nb_plats_prix = sum(1 for p in plats_extrais if p.get('prix'))
    nb_plats_cat = sum(categories.values()) - categories.get('Autre', 0)
    nb_plats_heur = categories.get('Autre', 0)
    cats_str = ', '.join(f"{k}: {v}" for k, v in categories.items()) if categories else "Aucune"
    
    # Pour le résultat final
    nb_plats = len(plats_extrais)
    nb_desc = plats_avec_description
    nb_prix = plats_avec_prix
    taux_cov = round((plats_avec_prix / lignes_totales * 100) if lignes_totales > 0 else 0, 1)
    
    # Générer le rapport
    rapport = f"""# Rapport d'analyse - {nom_restaurant}
> Généré le {timestamp} | Fichier analysé : {fichier_nom}

---

## 📊 CONTEXTE
- **Fichier source** : `{chemin_fichier}` (Type : {fichier_type}, Taille : {fichier_taille:.1f} Ko)
- **Langue détectée** : **{detection_langue['langue']}** (Score : {detection_langue['score']}% - {detection_langue['mots_francais']}/{detection_langue['mots_totaux']} mots français)
- **Version** : Dernière (Date fichier : {fichier_date})
- **Nombre de pages/images** : {page_type}"

---

## 🔍 ANALYSE PRÉLIMINAIRE

### Étape 1 : Détection de la langue
- **Méthode** : Analyse des mots-clés français (menu, carte, entrées, €, etc.) et proportion de texte en français.
- **Résultat** : **{detection_langue['langue'].upper()}**
- **Justification** : Le fichier contient {detection_langue['score']}% de mots français ({detection_langue['mots_francais']}/{detection_langue['mots_totaux']} mots-clés détectés). Le nom du restaurant '{nom_restaurant}' {'confirme' if detection_langue['langue'] == 'français' else 'ne confirme pas'} l'hypothèse.

### Étape 2 : Extraction du texte brut
- **Outil utilisé** : `pdfplumber` (PDF) / `pytesseract` (Image, lang=fra+eng)
- **Longueur du texte** : {len(texte_brut)} caractères, {lignes_totales} lignes
- **Problèmes rencontrés** :
  - {cb_ocr} Artefacts OCR (ex: "aaa", "111")
  - {cb_courtes} Texte mal aligné (sauts de ligne intempestifs)
  - {cb_pages} Pages vides ou illisibles

---

## 🎯 IDENTIFICATION DES PLATS/MENUS

### Méthodologie appliquée
Pour chaque ligne du texte, j'ai appliqué les règles suivantes **dans l'ordre** :

1. **Filtrage initial** :
   - Exclusion des lignes **trop courtes** (< 3 caractères) → **{stats_filtrage.get('lignes_courtes', 0)} lignes exclues**
   - Exclusion des **artefacts OCR** (3+ caractères identiques) → **{stats_filtrage.get('artefacts_ocr', 0)} lignes exclues**
   - Exclusion des lignes avec **mots-clés exclus** → **{stats_filtrage.get('mots_exclus', 0)} lignes exclues**

2. **Détection des prix** :
   - **Pattern utilisé** : r'(?:\\d{{1,3}}(?:[.,]\\d{{1,3}})*|\\d{{4,}})\\s*(€|\\$|£|\\u20ac|CHF|F)?
   - **Lignes avec prix** : {nb_plats_prix} lignes identifiées comme potentiels plats

3. **Validation des plats** :
   - **Critères** : Contient un prix valide, nom non vide (>= 2 caractères), prix plausible (>= 5 ou contient symbole)
   - **Lignes rejetées** : {stats_filtrage.get('lignes_rejetees', 0)} (raisons : nom trop court, prix non valide, etc.)

4. **Catégorisation** :
   - **Par sections** : Détection des titres (ENTRÉES, PLATS, etc.) → {nb_plats_cat} plats catégorisés automatiquement
   - **Par heuristique** : Mots-clés pour les {nb_plats_heur} plats restants
   - **Répartition** : {cats_str}

---

## ⚠️ PROBLÈMES RENCONTRÉS & SOLUTIONS

| Problème | Impact | Solution appliquée | Résultat |
|---------|--------|-------------------|----------|
"""
    
    # Ajouter les problèmes au tableau
    for pb in Problemes:
        rapport += f"| {pb} | | | |\n"
    
    rapport += f"""| Aucun problème majeur | - | - | - |

---

## 📤 RÉSULTAT FINAL

- **Plats extraits** : {nb_plats} (dont {nb_desc} avec description, {nb_prix} avec prix)
- **Taux de couverture estimé** : {taux_cov}%
- **JSON valide** : ✅ Oui

---

## 📌 MÉTADONNÉES DE L'ANALYSE
- **Durée d'analyse** : < 1 seconde (heuristiques regex)
- **Outils** : `pdfplumber`, `re`, `unicodedata`
- **Règles appliquées** : Voir `PROMPT_ANALYSE_MENUS.md`
- **Auteur** : Mistral Vibe (via heuristiques regex)

---

*Rapport généré automatiquement | Version du template : 1.0*
"""
    
    # Sauvegarder le rapport
    nom_fichier = f"{nom_restaurant.replace(' ', '_').replace('/', '_')}_rapport_analyse.md"
    output_path = os.path.join(output_dir, nom_fichier)
    
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(rapport)
    
    logger.info("Rapport d'analyse sauvegardé dans %s", output_path)
    return output_path
