# Scraper Mistral - Documentation du Projet

## Description
Scraper de cartes de restaurants. détecte et télécharge les menus/carte (PDF ou pages HTML) depuis les sites web des restaurants.

## Spécifications Techniques

### Fonctionnement
1. **Exploration limitée** : Seul la homepage est explorée (avec détection de splashscreen)
2. **Pas de crawl récursif** : Pas d'exploration de tout le site
3. **Détection de splashscreen** : Si la homepage est un splashscreen (peu de contenu, peu de liens), suit le premier lien vers la vraie homepage
4. **Types de cartes détectées** :
   - Fichiers PDF
   - Images (JPG, PNG, etc.)
   - Pages HTML avec mots-clés de carte dans l'URL ou le texte du lien
5. **Exclusions** :
   - Sites sociaux (Facebook, Instagram, Twitter, etc.)
   - Pages avec mots-clés exclus (actualites, blog, contact, etc.)

### Gestion du Cache
- Tous les restaurants sont enregistrés dans le cache, même sans cartes
- Les fichiers déjà téléchargés ne sont pas retéléchargés
- Le cache persiste entre les exécutions
- Fichier de cache : `cache.json`

### Rapport JSON
Le rapport généré contient :
- Statistiques globales (total restaurants, succès, échecs)
- Décomposition des échecs :
  - `erreur_reseau` : Problèmes de connexion, timeout, DNS, 404, 500, etc.
  - `site_social` : Plateformes sociales non supportées
  - `exploration_infructueuse` : Aucune carte trouvée sur le site
  - `pas_url` : Restaurant sans URL de site web
- Cartes par langue
- Langues détectées par restaurant
- Liste détaillée des échecs

## Commandes

### Première exécution (complète)
```bash
python3 main.py --input restaurants_caen.json --output-dir downloads --use-cache --cache-file cache.json --threads 5
```

### Exécution incrémentale (ignore les restaurants déjà traités)
```bash
python3 main.py --input restaurants_caen.json --output-dir downloads --use-cache --cache-file cache.json --threads 5
```

### Forcer le retraitement de tous les restaurants
```bash
python3 main.py --input restaurants_caen.json --output-dir downloads --force --use-cache --cache-file cache.json --threads 5
```

## Règles Importantes

### ⚠️ RÈGLE CRITIQUE : TOUJOURS DEMANDER AVANT DE LANCER
**Ne jamais lancer le processus de scraping sans confirmation explicite de l'utilisateur.**
Même si la demande semble claire, toujours demander : "Puis-je lancer le processus ?"

### Autres Règles
1. **Ne pas supprimer les archives** : Les résultats précédents sont archivés dans `archives/`
2. **Respecter le cache** : Toujours utiliser `--use-cache` pour éviter de retélécharger
3. **Threads** : Utiliser un nombre raisonnable de threads (5-10) pour éviter de surcharger
4. **Timeout** : Le timeout par défaut est de 15 secondes, ajustable si nécessaire
5. **Fichiers de sortie** : Les rapports sont sauvegardés avec un timestamp

## Structure des Fichiers

```
scraper_mistral/
├── main.py                 # Point d'entrée
├── scraper/
│   ├── __init__.py
│   ├── config.py           # Configuration (mots-clés, domaines, etc.)
│   ├── cache.py            # Gestion du cache
│   ├── fetcher.py          # Téléchargement et détection de cartes
│   ├── pipeline.py         # Pipeline principal et génération de rapport
│   └── extractor.py        # Extraction de plats (non utilisé dans ce workflow)
├── restaurants_caen.json   # Données d'entrée
├── cache.json             # Cache des restaurants traités
├── downloads/             # Dossier de sortie des cartes
├── archives/              # Archives des anciens rapports
└── rapports/              # Rapports d'analyse (optionnel)
```

## Exemple de Rapport JSON

```json
{
  "statistiques": {
    "total_restaurants": 60,
    "restaurants_traités": 60,
    "succes": 37,
    "echecs": 23,
    "echecs_details": {
      "erreur_reseau": 0,
      "site_social": 7,
      "exploration_infructueuse": 10,
      "pas_url": 6,
      "autres": 0
    },
    "cartes_totales": 115,
    "cartes_par_langue": {
      "fr": 115,
      "en": 15,
      "de": 5,
      "it": 10,
      "es": 5
    },
    "langues_detectees": {
      "fr": 37,
      "en": 3,
      "de": 1,
      "it": 2,
      "es": 1
    }
  },
  "echecs": [...],
  "resultats": {...}
}
```

## Historique des Modifications

### 2026-08-13
- Ajout détection sites sociaux
- Dédoublonnage des URLs
- Amélioration détection splashscreen
- Cache complet (tous les restaurants enregistrés)
- Rapport JSON amélioré avec décomposition des échecs
- Exclusion des pages non-carte (actualites, blog, contact, etc.)

## Notes

- Le scraper est conçu pour être utilisé avec des restaurants de Caen
- Les mots-clés de carte sont configurables dans `config.py`
- Les domaines CDN autorisés sont configurables dans `config.py`
- Le User-Agent peut être modifié dans `config.py` si nécessaire
