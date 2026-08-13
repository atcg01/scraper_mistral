# Projet Scraper Mistral - Synthèse Complète

## Contexte du Projet

Projet de scraping de cartes de restaurants à Caen. L'objectif était de corriger un scraper existant qui avait les problèmes suivants :
- Téléchargeait toutes les cartes en parcourant l'intégralité du site à la recherche de PDF
- Ne détectait pas correctement les splashscreens
- Ne gérait pas le cache des restaurants déjà traités
- Ne différenciait pas les types d'échecs dans le rapport

## Problèmes Identifiés Initially

1. **Exploration trop large** : Le scraper explorait tout le site au lieu de se limiter à la homepage
2. **Pas de détection de splashscreen** : Certains sites comme "Le Bouchon du Vaugueux" ont une page d'accueil qui redirige vers la vraie homepage
3. **Cache incomplet** : Les restaurants sans cartes n'étaient pas enregistrés dans le cache
4. **Rapport peu clair** : Impossible de différencier les erreurs réseau des explorations infructueuses
5. **Téléchargements multiples** : Les mêmes URLs étaient téléchargées plusieurs fois
6. **Pas de détection des sites sociaux** : Les liens Facebook/Instagram étaient traités comme des sites normaux
7. **Pages non-carte téléchargées** : Pages comme /actualites/, /blog/ étaient téléchargées inutilement

## Solutions Implémentées

### 1. Détection de Splashscreen (`fetcher.py`)
- Détection automatique des pages avec peu de contenu (< 150 caractères) et peu de liens (<= 5)
- Détection des pages avec des liens internes mais sans lien de carte et peu de texte (< 650 caractères)
- Suivi du premier lien valide vers la vraie homepage
- Exemple fonctionnel : Le Bouchon du Vaugueux (www.bouchonduvaugueux.com → restaurant-cuisine-bistrot-caen/)

### 2. Exploration Limitée à la Homepage
- **Plus de crawl récursif** : Seul la homepage (ou la page après splashscreen) est explorée
- Détection des liens vers des cartes directement sur cette page
- Pas d'exploration des liens internes

### 3. Cache Complet (`pipeline.py`, `cache.py`)
- **Tous les restaurants sont enregistrés** dans le cache, même :
  - Ceux sans cartes trouvés
  - Ceux avec des erreurs réseau
  - Les sites sociaux
  - Ceux sans URL
- **Fichiers déjà téléchargés** : Le cache vérifie le hash MD5 pour éviter les retéléchargements
- **Persistance** : Le cache survit entre les exécutions via `cache.json`
- **Nettoyage amélioré** : Les restaurants sans fichiers ne sont plus supprimés du cache

### 4. Détection et Exclusion des Sites Sociaux
- Liste des domaines sociaux dans `config.py` :
  - instagram.com, facebook.com, twitter.com, tiktok.com, linkedin.com, youtube.com, pinterest.com, snapchat.com, threads.net
- Détection avant le traitement pour éviter les requêtes inutiles
- Marqués comme échec avec `type_echec: "site_social"` dans le rapport

### 5. Filtrage des Pages Non-Carte
- Liste des mots-clés exclus dans `config.py` :
  - actualites, actu, news, blog, article, contact, reservation, reserver, galerie, gallery, photos, etc.
- Une URL contenant ces mots est automatiquement exclue
- Réduit considérablement les faux positifs

### 6. Dédoublonnage des URLs
- Avant téléchargement, détection et fusion des URLs dupliquées
- Conserve uniquement la version avec le score le plus élevé
- Évite les téléchargements multiples du même fichier

### 7. Amélioration de la Détection des Cartes
- **Critères pour considérer un lien comme une carte** :
  - Fichier PDF → toujours accepté
  - Image (JPG, PNG, etc.) → toujours acceptée
  - Page HTML avec mots-clés de carte dans l'URL → acceptée
  - Page HTML avec mots-clés de carte dans le texte du lien → acceptée
  - Exclut les sites sociaux et les pages avec mots-clés exclus

### 8. Rapport JSON Amélioré
Nouvelle structure du rapport avec :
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
    "echecs_par_type": {
      "site_social": 7,
      "exploration_infructueuse": 10,
      "pas_url": 6
    },
    "cartes_totales": 115,
    "cartes_par_langue": {"fr": 115, "en": 15, "de": 5, "it": 10, "es": 5},
    "langues_detectees": {"fr": 37, "en": 3, "de": 1, "it": 2, "es": 1}
  },
  "echecs": [{"restaurant_id": "...", "nom": "...", "site_web": "...", "raison": "...", "type_echec": "..."}],
  "resultats": {...}
}
```

## Fichiers Modifiés

| Fichier | Modifications |
|--------|--------------|
| `scraper/config.py` | Ajout DOMAINES_SOCIAUX et MOTS_CLES_EXCLUS |
| `scraper/fetcher.py` | Détection sites sociaux, dédoublonnage URLs, exclusion pages non-carte, amélioration _est_url_carte_potentielle |
| `scraper/pipeline.py` | Cache complet, détection sites sociaux, type_echec dans résultats, echecs_details dans statistiques |
| `scraper/cache.py` | Nettoyage du cache sans suppression des restaurants |

## Résultats Finaux

### Statistiques du Dernier Run
- **Total restaurants** : 60
- **Restaurants traités** : 60
- **Succès** : 37 (61.7%)
- **Échecs** : 23 (38.3%)
  - Sites sociaux : 7
  - Exploration infructueuse : 10
  - Pas d'URL : 6
- **Cartes téléchargées** : 115
- **Langues détectées** :
  - Cartes : fr (115), en (15), de (5), it (10), es (5)
  - Restaurants : fr (37), en (3), de (1), it (2), es (1)

### Restaurants avec Cartes Trouvées (37)
Balthazar, Monsieur Louis, Les Fils à Maman Caen, El Olivo, Le Bouchon du Vaugueux, La Casinière, Une Cuillère Carrée, Les Touristes, Le Bistronome, L'Hydropathe, Le Mancel, La Tomate, Sequence Restaurant, A Contre Sens, Café de Caen, Stephane Carbone Restaurant, Maison La Poterne, L'Étoile Caen, L'Insolite, Le Comptoir, Horace, AUGIA, La Table du Palais, Le Maharajah, Sacrée Mathilde, Villa Eugène, Restaurant Guinguette, Le Bistrot Basque, Le café amour

### Échecs (23)
- **Sites sociaux** (7) : Ju'ste Chez Moi, Moon & Sons, L'R de rien, La Planche A, Restaurant l'Imprimerie, Speakeasy, Le Mug
- **Pas d'URL** (6) : Le Chef et sa Femme, Le Bistrot, Mookys, Le Refuge, La Veranda, Bouillon Saint Martin
- **Exploration infructueuse** (10) : L'assiette au beurre, Le Royal, Le Diplomate, Bayla, Le Potager, Indigène, Le Carlotta, Le Sans Gêne Caen, La Taverne, MAGMA

## Commandes Utiles

### Première exécution (complète)
```bash
python3 main.py --input restaurants_caen.json --output-dir downloads --use-cache --cache-file cache.json --threads 5
```

### Exécution incrémentale (ignore les déjà traités)
```bash
python3 main.py --input restaurants_caen.json --output-dir downloads --use-cache --cache-file cache.json --threads 5
```

### Forcer le retraitement de tous
```bash
python3 main.py --input restaurants_caen.json --output-dir downloads --force --use-cache --cache-file cache.json --threads 5
```

### Voir les statistiques du dernier rapport
```bash
python3 -c "import json; r=json.load(open('downloads/rapport_*.json')); print(json.dumps(r['statistiques'], indent=2))"
```

## Structure du Projet

```
scraper_mistral/
├── AGENTS.md                  # Documentation pour les agents
├── SYNTHESE_PROJET.md         # Ce fichier - synthèse complète
├── main.py                    # Point d'entrée principal
├── restaurants_caen.json      # Données d'entrée (60 restaurants)
├── cache.json                 # Cache des restaurants traités
├── requirements.txt           # Dépendances Python
│
├── scraper/
│   ├── __init__.py
│   ├── config.py              # Configuration globale
│   ├── cache.py               # Gestion du cache
│   ├── fetcher.py             # Téléchargement et détection
│   ├── pipeline.py            # Pipeline et rapport
│   └── extractor.py           # Extraction de plats (non utilisé)
│
├── downloads/                # Dossier des cartes téléchargées
│   ├── Balthazar/
│   ├── Monsieur Louis/
│   └── ... (60 dossiers)
│
├── archives/                 # Archives des anciens rapports
│   └── rapports_20260813/
│       ├── cartes_*.zip
│       ├── correspondance_*.json
│       └── rapport_*.json
│
└── rapports/                 # Rapports d'analyse (optionnel)
```

## Dépendances

```
beautifulsoup4==4.12.2
lxml==4.9.4
pdfplumber==0.10.3
pytesseract==0.3.10
Pillow==10.1.0
requests==2.31.0
```

## Améliorations Possibles

1. **Détection de langue plus précise** : Utiliser une librairie de détection de langue
2. **OCR pour les images** : Extraire le texte des images de carte
3. **Détection de duplication** : Comparer le contenu des cartes téléchargées
4. **Gestion des CAPTCHA** : Certains sites bloquent le scraping
5. **Retry intelligente** : Reessayer les échecs réseau après un délai
6. **Notification** : Envoyer un email/notification avec le rapport
7. **Interface web** : Dashboard pour visualiser les résultats

## Règles à Respecter

1. **TOUJOURS DEMANDER CONFIRMATION** avant de lancer un scraping
2. Ne pas supprimer les archives existantes
3. Toujours utiliser le cache pour éviter les retéléchargements
4. Respecter le robots.txt des sites (optionnel mais recommandé)
5. Limiter le nombre de threads pour éviter de surcharger les serveurs
6. Ne pas scraper les sites sociaux (déjà implémenté)

## Historique

- **2026-08-13** : Refonte complète du scraper selon les spécifications utilisateur
  - Détection splashscreen
  - Cache complet
  - Filtrage intelligent
  - Rapport détaillé
  - Détection sites sociaux
