#!/usr/bin/env python3
"""Point d'entrée principal pour le scraper Mistral.

Usage :
    python main.py --input restaurants_caen.json --output-dir downloads
"""

from scraper.pipeline import main

if __name__ == "__main__":
    main()
