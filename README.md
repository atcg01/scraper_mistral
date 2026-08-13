# Scraper Mistral - Cartes de Restaurants

Un scraper pour télécharger les documents (PDF, images) contenant les cartes/menus depuis les sites web des restaurants.

## Structure

```
scraper_mistral/
├── main.py                 # Point d'entrée
├── requirements.txt        # Dépendances Python
├── restaurants_caen.json   # Fichier d'entrée avec les données des restaurants
└── scraper/
    ├── __init__.py
    ├── config.py           # Configuration (mots-clés, timeouts, etc.)
    ├── fetcher.py          # Logique de téléchargement des documents
    └── pipeline.py         # Pipeline principal de scraping
```

## Prérequis

- Python 3.8+
- Bibliothèques Python : `requests`, `beautifulsoup4`, `lxml`

## Installation

```bash
# Créer un environnement virtuel (optionnel mais recommandé)
python -m venv .venv

# Activer l'environnement
# Sur Linux/Mac:
source .venv/bin/activate
# Sur Windows:
.venv\Scripts\activate

# Installer les dépendances
pip install -r requirements.txt
```

## Utilisation

### Commande de base

```bash
python main.py --input restaurants_caen.json --output-dir downloads
```

### Options disponibles

```bash
python main.py --help
```

Options :
- `--input` : Fichier JSON d'entrée (requis) - contient la liste des restaurants
- `--output-dir` : Dossier de sortie pour les documents (par défaut: `downloads`)
- `--delai` : Délai en secondes entre les lots de restaurants (par défaut: 1.0)
- `--timeout` : Timeout en secondes pour les requêtes HTTP (par défaut: 15)
- `--champ-site` : Nom du champ contenant l'URL du site dans le JSON (par défaut: `websiteUri`)
- `--max-documents` : Nombre maximal de documents à télécharger par restaurant (par défaut: 5)
- `--threads` : Nombre de threads pour le traitement parallèle (par défaut: 20)
- `--log-file` : Fichier de log en plus de la sortie console
- `--use-cache` : Active le cache pour éviter de retélécharger les fichiers inchangés
- `--cache-file` : Chemin vers le fichier de cache (par défaut: `cache.json`)
- `--force` : Retraiter tous les restaurants (ignore le cache si `--use-cache` est actif)
- `--no-zip` : Désactive la création de l'archive ZIP
- `--no-mapping` : Désactive la création du fichier de correspondance

### Exemple avec options personnalisées

```bash
python main.py \
    --input restaurants_caen.json \
    --output-dir cartes_restaurants \
    --delai 2 \
    --timeout 20 \
    --max-documents 3 \
    --log-file scraper.log
```

## Format du fichier d'entrée

Le fichier JSON doit contenir une liste d'objets restaurant avec au minimum :
- Un champ `websiteUri` (ou autre, configurable via `--champ-site`) contenant l'URL du site web
- Un champ `displayName` ou `name` pour identifier le restaurant

Exemple :
```json
[
  {
    "name": "places/ChIJ...",
    "id": "ChIJ...",
    "displayName": {"text": "Balthazar", "languageCode": "fr"},
    "websiteUri": "https://balthazar-caen.fr/",
    "formattedAddress": "2 Pl. Malherbe, 14000 Caen, France"
  }
]
```

## Sortie

Le scraper génère automatiquement **trois types de fichiers** :

### 1. Structure de dossiers

Les documents sont sauvegardés dans une structure de dossiers :
```
output-dir/
├── Nom_du_Restaurant_1/
│   ├── document1.pdf
│   └── document2.pdf
└── Nom_du_Restaurant_2/
    └── menu.jpg
```

### 2. Archive ZIP

Une archive ZIP est créée automatiquement avec tous les documents téléchargés :
```
output-dir/cartes_YYYYMMDD_HHMMSS.zip
```

### 3. Fichier de correspondance

Un fichier JSON de correspondance est généré pour faire le lien entre le fichier d'entrée et les cartes téléchargées :
```
output-dir/correspondance_YYYYMMDD_HHMMSS.json
```

Exemple de contenu :
```json
{
  "ChIJifl2PfZDCkgR3-cKv7sZkgs": {
    "nom": "Balthazar",
    "site_web": "https://balthazar-caen.fr/",
    "fichiers": [
      {
        "chemin": "output-dir/Balthazar/Carte-food-1208.pdf",
        "nom_fichier": "Carte-food-1208.pdf",
        "chemin_relatif": "Balthazar/Carte-food-1208.pdf"
      }
    ],
    "status": "succes",
    "raison": null
  }
}
```

## Fonctionnement

1. Le scraper lit le fichier JSON d'entrée
2. Pour chaque restaurant :
   - Il explore le site web (homepage + liens de niveau 1)
   - Il recherche les liens vers des documents (PDF, images) contenant des mots-clés comme "menu", "carte", "plats", etc.
   - Il télécharge les documents trouvés
   - Il sauvegarde les fichiers dans un sous-dossier dédié
3. À la fin, il crée automatiquement :
   - Une archive ZIP avec tous les documents
   - Un fichier JSON de correspondance restaurant → cartes
4. Les logs sont affichés en console et optionnellement dans un fichier

## Configuration

Les paramètres par défaut peuvent être modifiés dans `scraper/config.py` :
- `MOTS_CLES_CARTE` : Mots-clés pour identifier les pages cartes
- `EXTENSIONS_DOCUMENTS` : Extensions de fichiers à télécharger
- `PROFONDEUR_MAX` : Profondeur maximale de crawl
- `MAX_DOCUMENTS_PAR_RESTAURANT` : Nombre maximal de documents par restaurant
- `DELAI_DEFAUT` : Délai entre les requêtes
- `TIMEOUT_DEFAUT` : Timeout HTTP

## Exemple avec le fichier fourni

```bash
# Lancer le scraper sur tous les restaurants de Caen
python main.py --input restaurants_caen.json --output-dir cartes_caen
```

Cela créera un dossier `cartes_caen/` contenant les cartes des restaurants.

## Utilisation du cache

Le scraper prend en charge un système de cache pour éviter de retélécharger les fichiers inchangés.

### Premier lancement (sans cache)
```bash
python main.py --input restaurants_caen.json --output-dir cartes_caen
```

### Lancement ultérieur (avec cache)
```bash
python main.py --input restaurants_caen.json --output-dir cartes_caen --use-cache
```

Le scraper va :
- Vérifier si le fichier `cache.json` existe
- Pour chaque fichier à télécharger, vérifier s'il a déjà été téléchargé
- Comparer le hash MD5 du fichier existant avec celui stocké dans le cache
- Si le fichier n'a pas changé, le réutiliser au lieu de le retélécharger
- Si un restaurant a déjà été traité, l'ignorer (sauf avec `--force`)

### Forcer le retraitement
```bash
# Forcer le retraitement de tous les restaurants (même ceux déjà en cache)
python main.py --input restaurants_caen.json --output-dir cartes_caen --use-cache --force
```

### Fichier de cache

Le fichier `cache.json` contient :
```json
{
  "restaurants": {
    "ChIJifl2PfZDCkgR3-cKv7sZkgs": {
      "site_web": "https://balthazar-caen.fr/",
      "fichiers": [
        {
          "chemin": "cartes_caen/Balthazar/Carte-food-1208.pdf",
          "nom_fichier": "Carte-food-1208.pdf",
          "chemin_relatif": "Balthazar/Carte-food-1208.pdf"
        }
      ],
      "timestamp": 1723456789
    }
  },
  "https://balthazar-caen.fr/wp-content/uploads/2026/08/Carte-food-1208.pdf": {
    "url": "https://balthazar-caen.fr/wp-content/uploads/2026/08/Carte-food-1208.pdf",
    "nom_fichier": "Carte-food-1208.pdf",
    "chemin_local": "cartes_caen/Balthazar/Carte-food-1208.pdf",
    "hash": "d41d8cd98f00b204e9800998ecf8427e",
    "taille": 234567,
    "timestamp": 1723456789
  }
}
```

### Avantage du cache

- **Gain de temps** : Les fichiers déjà téléchargés ne sont pas retéléchargés
- **Reprise possible** : Si le scraping est interrompu, relancez avec `--use-cache` pour continuer
- **Mise à jour automatique** : Si un fichier a changé sur le site, il sera retéléchargé
