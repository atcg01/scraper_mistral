#!/usr/bin/env python3
"""Script pour extraire les plats et menus à partir des fichiers téléchargés.

Usage :
    python extract_plats.py --downloads-dir downloads --correspondance correspondance.json --output plats.json
"""

import argparse
import logging
import sys
from pathlib import Path

from scraper.extractor import extraire_plats_de_downloads, sauvegarder_resultats_plats

logger = logging.getLogger("extract_plats")


def _configurer_logging(log_file: str | None = None) -> None:
    """Configure le logging."""
    handlers = [logging.StreamHandler()]
    if log_file:
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
        force=True,
    )


def main():
    parser = argparse.ArgumentParser(
        description="Extraire les plats et menus à partir des fichiers téléchargés."
    )
    parser.add_argument(
        "--downloads-dir",
        default="downloads",
        help="Dossier contenant les fichiers téléchargés (par défaut: downloads)"
    )
    parser.add_argument(
        "--correspondance",
        default=None,
        help="Fichier JSON de correspondance restaurant-fichiers (optionnel)"
    )
    parser.add_argument(
        "--output",
        default="plats_extraits.json",
        help="Fichier JSON de sortie (par défaut: plats_extraits.json)"
    )
    parser.add_argument(
        "--log-file",
        default=None,
        help="Fichier de log en plus de la sortie console"
    )
    parser.add_argument(
        "--rapports-dir",
        default="rapports",
        help="Dossier pour sauvegarder les rapports d'analyse (par défaut: rapports)"
    )
    
    args = parser.parse_args()
    
    _configurer_logging(args.log_file)
    
    try:
        logger.info("Début de l'extraction des plats depuis %s", args.downloads_dir)
        logger.info("Rapports d'analyse sauvegardés dans %s", args.rapports_dir)
        
        resultats = extraire_plats_de_downloads(
            args.downloads_dir,
            args.correspondance,
            args.rapports_dir
        )
        
        sauvegarder_resultats_plats(resultats, args.output)
        
        stats = resultats["statistiques"]
        logger.info(
            "Extraction terminée: %d restaurants, %d avec plats, %d plats au total",
            stats["nombre_restaurants"],
            stats["nombre_restaurants_avec_plats"],
            stats["total_plats"]
        )
        
    except Exception as exc:
        logger.exception("Erreur lors de l'extraction: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
