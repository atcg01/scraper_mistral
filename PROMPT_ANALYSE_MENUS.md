# PROMPT & WORKFLOW D'ANALYSE DES MENUS DE RESTAURANTS

> **Fichier de référence** - À utiliser pour toute extraction de plats à partir des cartes de restaurants.
> **Règles strictes** : Ne traiter que les **dernières versions françaises** des cartes.

---

## 📌 WORKFLOW COMPLET

### Étape 1 : Pré-filtrage des fichiers
**Objectif** : Ne conserver que les fichiers pertinents avant analyse.

1. **Lister tous les fichiers** dans le dossier du restaurant.
2. **Exclure** :
   - Fichiers `.zip` (archives)
   - Fichiers `.json` (métadonnées)
   - Fichiers cachés (`.DS_Store`, etc.)
3. **Identifier la langue** :
   - **Conserver** : Fichiers avec des indices de français (mots-clés : `menu`, `carte`, `entrées`, `plats`, `desserts`, `€`, `prix`, `restaurant`)
   - **Exclure** : Fichiers clairement en anglais (`menu`, `dishes`, `$`), espagnol (`menú`, `platos`, `€`), etc. **sauf si le nom du restaurant est français**.
4. **Gérer les versions multiples** :
   - Si plusieurs fichiers existent (ex: `carte_2024.pdf`, `carte_2025.pdf`), **ne garder que le plus récent** (par date de modification ou par nom si format `AAAA-MM`).
   - Si plusieurs fichiers ont la même date, privilégier le PDF > Image.

### Étape 2 : Extraction du texte
**Outils** : `pdfplumber` (PDF) → `pytesseract` (Images) avec `lang="fra+eng"`.

1. **PDF** : Utiliser `pdfplumber` pour extraire le texte brut.
2. **Images** : Utiliser OCR avec `pytesseract` (langue : `fra+eng` pour couvrir les termes anglais dans les menus français).
3. **Nettoyage** :
   - Supprimer les artefacts OCR (3+ caractères identiques consécutifs : `aaa`, `111`).
   - Normaliser les espaces et sauts de ligne.

### Étape 3 : Détection de la langue
**Outil** : Utiliser un classifieur léger (ex: `langdetect`) ou des heuristiques.

1. **Vérifier la proportion de mots français** :
   - Si < 30% de mots français → **Exclure** (carte non française).
   - Liste de mots français typiques : `le`, `la`, `les`, `de`, `des`, `à`, `et`, `menu`, `carte`, `plat`, `entrées`, `desserts`, `prix`, `€`.
2. **Cas particuliers** :
   - Si le nom du restaurant est français (ex: "Le Bistrot de Paris") mais que la carte contient des mots anglais → **Conserver** (certains restaurants utilisent des termes anglais pour les plats).

### Étape 4 : Extraction des plats (Prompt LLM)

#### 🔹 PROMPT PRINCIPAL (Mistral-optimisé)

```
Tu es un expert en analyse de cartes de restaurant. Ta mission : extraire **uniquement** les plats, menus et boissons en français à partir du texte brut ci-dessous.

### 📜 CONTEXTE
- Le texte provient d'une carte de restaurant **française** (ou principalement en français).
- Ignore TOUT ce qui n'est pas un plat, une boisson ou un menu (horaires, adresses, notes, etc.).
- Les prix sont toujours en **€** (ou sans symbole, mais en euros).

### 🎯 TÂCHE
Analyse le texte et extrait les données dans un **JSON strict** avec la structure suivante :

```json
{
  "plats": [
    {
      "nom": "Nom du plat (obligatoire, en français)",
      "description": "Description détaillée (optionnelle, null si absente)",
      "prix": "Prix au format original (ex: '12,50 €', '15€', 'Sur demande', null si non indiqué)",
      "categorie": "Entrée | Plat principal | Dessert | Boisson | Menu | Accompagnement | Autre"
    }
  ],
  "menus": [
    {
      "nom": "Nom du menu (ex: 'Menu Découverte')",
      "description": "Contenu du menu (ex: 'Entrée + Plat + Dessert')",
      "prix": "Prix du menu (ex: '25,00 €')",
      "details": ["Liste des plats inclus (optionnel)"]
    }
  ],
  "notes": [
    "Liste des notes ou restrictions (ex: 'Plats sans gluten disponibles', 'Service compris')"
  ]
}
```

### 📝 RÈGLES D'EXTRACTION
1. **Plats** :
   - Un plat = une ligne avec un **nom + prix** (ex: "Salade César ................. 12,50 €").
   - Si une ligne **sans prix** suit un plat, c'est sa **description** (ex: "Poulet grillé, sauce maison").
   - **Catégoriser** en utilisant les titres de section (ex: "ENTRÉES" → `categorie: "Entrée"`).
   - Si pas de section, catégoriser par **heuristique** :
     - Mots-clés "salade", "soupe", "terrine" → `Entrée`
     - Mots-clés "viande", "poisson", "pâtes", "risotto" → `Plat principal`
     - Mots-clés "tiramisu", "mousse", "glace", "fromage" → `Dessert`
     - Mots-clés "vin", "bière", "cocktail", "jus" → `Boisson`

2. **Menus** :
   - Un menu = une offre groupée (ex: "Menu du Jour - 25€ : Entrée + Plat + Dessert").
   - **Ne pas confondre** avec les plats individuels.

3. **Prix** :
   - Conserver le **format original** (ex: "12,50 €", "15€", "20").
   - Si plusieurs prix pour un plat (ex: "15€ / 20€"), garder les deux : "15€ / 20€".
   - Si prix non indiqué → `null`.

4. **Exclusions** :
   - **Mots exclus** : "tél", "tel", "email", "site web", "facebook", "instagram", "adresse", "horaire", "réservation", "paiement", "carte bancaire", "parking", "accès", "contact", "nous trouver", "mention", "cgv", "confidentialite".
   - **Patterns exclus** : Heures ("12h-14h"), dates ("15/08/2025"), numéros de téléphone ("02 12 34 56 78").
   - **Lignes trop courtes** (< 3 caractères) ou artefacts OCR ("aaa", "111").

5. **Normalisation** :
   - Remplacer `¤` ou `$` par `€` si le contexte est français.
   - Remplacer `,` par `.` pour les prix (ex: "12,50" → "12.50") **UNIQUEMENT si nécessaire pour la cohérence** (sinon conserver l'original).
   - Nettoyer les noms de plats : supprimer les `[`, `]`, `(`, `)`, `,` inutiles.

6. **Langue** :
   - **Ne jamais traduire** : conserver le texte **verbatim**.
   - Si un plat a un nom en anglais (ex: "Cheeseburger") mais que la carte est en français → **Garder le nom original**.

### 📄 TEXTE À ANALYSER
---
[TEXTE_BRUT_DU_MENU_ICI]
---

### ⚠️ INSTRUCTIONS FINALES
- **Ne retourne QUE le JSON** (pas de texte explicatif avant/après).
- Si aucun plat n'est trouvé → `{"plats": [], "menus": [], "notes": []}`.
- Utilise `null` pour les champs manquants (ne les omet pas).
- **Ne pas inventer** : si une information manque, la laisser comme `null`.
```

---

### Étape 5 : Post-traitement
1. **Dédoublonnage** :
   - Supprimer les plats en double (basé sur le `nom` normalisé : minuscules, sans accents).
2. **Validation** :
   - Vérifier que le JSON est valide.
   - Vérifier que tous les plats ont un `nom` non vide.
3. **Enrichissement** :
   - Ajouter des métadonnées : `langue_detectee`, `nombre_plats`, `nombre_menus`.

---

## 🚀 EXEMPLES

### Exemple 1 : Menu simple
**Texte** :
```
ENTRÉES
Salade César ................. 12,50 €
Poulet grillé, sauce maison

PLATS
Filet de bœuf ................ 28,00 €
Cuisson au choix

DESSERTS
Tiramisu ...................... 8,50 €
```

**Sortie attendue** :
```json
{
  "plats": [
    {"nom": "Salade César", "description": "Poulet grillé, sauce maison", "prix": "12,50 €", "categorie": "Entrée"},
    {"nom": "Filet de bœuf", "description": "Cuisson au choix", "prix": "28,00 €", "categorie": "Plat principal"},
    {"nom": "Tiramisu", "description": null, "prix": "8,50 €", "categorie": "Dessert"}
  ],
  "menus": [],
  "notes": []
}
```

### Exemple 2 : Menu avec offre groupée
**Texte** :
```
MENU DU JOUR
Entrée + Plat + Dessert ........ 25,00 €

À LA CARTE
Soupe de légumes ............... 6,00 €
Steak-frites .................... 18,00 €
```

**Sortie attendue** :
```json
{
  "plats": [
    {"nom": "Soupe de légumes", "description": null, "prix": "6,00 €", "categorie": "Entrée"},
    {"nom": "Steak-frites", "description": null, "prix": "18,00 €", "categorie": "Plat principal"}
  ],
  "menus": [
    {"nom": "Menu du Jour", "description": "Entrée + Plat + Dessert", "prix": "25,00 €", "details": null}
  ],
  "notes": []
}
```

---

## 🔧 PARAMÈTRES TECHNIQUES (LLM)

Si utilisation de l'API Mistral :
```python
{
    "model": "mistral-small"  # ou "mistral-medium" pour plus de précision
    "temperature": 0.1,        # Faible pour une extraction déterministe
    "max_tokens": 4096,       # Suffisant pour les cartes longues
    "format": "json"          # Forcer la sortie JSON (si supporté)
}
```

---

## 📂 FICHIERS DE RÉFÉRENCE
- **Prompt original Ollama** : `/crawler_restaurant/prompt-scraper-cartes-ollama.md`
- **Code d'extraction actuel** : `/scraper_mistral/scraper/extractor.py` (méthode regex)

---

## 🎯 CRITÈRES DE SUCCÈS
1. **Précision** : > 95% des plats correctement extraits (évalué sur un échantillon manuel).
2. **Complétude** : > 90% des plats présents dans la carte sont identifiés.
3. **Langue** : 100% des cartes non françaises sont **exclues** avant traitement.
4. **Performance** : < 5s par carte (hors temps de téléchargement/OCR).

---

## 📋 RAPPORT D'ANALYSE PAR CARTE (OBLIGATOIRE)

> **Pour chaque carte analysée**, générer un fichier `{nom_restaurant}_rapport_analyse.md` qui explique **en langage naturel** :
> 1. La méthodologie appliquée pour distinguer plats/menus du reste
> 2. Les problèmes rencontrés
> 3. Les décisions prises pour générer un JSON valide

---

### 📝 TEMPLATE DE RAPPORT

```markdown
# Rapport d'analyse - {NOM_RESTAURANT}
> Généré le {DATE} à {HEURE} | Fichier analysé : {NOM_FICHIER}

---

## 📊 CONTEXTE
- **Fichier source** : `{chemin_fichier}` (Type : {PDF/Image}, Taille : {X} Ko)
- **Langue détectée** : {français/autre} (Score : {X}%)
- **Version** : {Dernière/Ancienne} (Date fichier : {YYYY-MM-DD})
- **Nombre de pages/images** : {X}

---

## 🔍 ANALYSE PRÉLIMINAIRE

### Étape 1 : Détection de la langue
- **Méthode** : Analyse des mots-clés français (`menu`, `carte`, `entrées`, `€`, etc.) et proportion de texte en français.
- **Résultat** : **FRANÇAIS** (conservé pour analyse) / **EXCLU** (raison : {langue détectée = anglais, score = 15%})
- **Justification** : [Exemple : "Le fichier contient 85% de mots français (12/14 mots-clés détectés). Le nom du restaurant 'Le Bistrot' confirme l'hypothèse."]

### Étape 2 : Extraction du texte brut
- **Outil utilisé** : `pdfplumber` (PDF) / `pytesseract` (Image, lang=fra+eng)
- **Longueur du texte** : {X} caractères, {Y} lignes
- **Problèmes rencontrés** :
  - [ ] Artefacts OCR (ex: "PPllaattss" → corrigé en "Plats")
  - [ ] Texte mal aligné (sauts de ligne intempestifs)
  - [ ] Caractères spéciaux non reconnus (ex: "€" → "E")
  - [ ] Pages vides ou illisibles : {nombre}

---

## 🎯 IDENTIFICATION DES PLATS/MENUS

### Méthodologie appliquée
Pour chaque ligne du texte, j'ai appliqué les règles suivantes **dans l'ordre** :

1. **Filtrage initial** :
   - Exclusion des lignes **trop courtes** (< 3 caractères) → {X} lignes exclues
   - Exclusion des **artefacts OCR** (3+ caractères identiques) → {X} lignes exclues
   - Exclusion des lignes avec **mots-clés exclus** (tél, email, horaire, etc.) → {X} lignes exclues

2. **Détection des prix** :
   - **Pattern utilisé** : `r'(?:\d{1,3}(?:[.,]\d{1,3})*|\d{4,})\s*(€|\$|£|\u20ac|CHF|F)?'`
   - **Lignes avec prix** : {X} lignes identifiées comme potentiels plats
   - **Exemples de matchs** : "12,50 €", "15€", "20"

3. **Validation des plats** :
   - **Critères pour conserver une ligne comme plat** :
     - ✅ Contient un **prix valide** (ex: "12,50 €")
     - ✅ Nom du plat **non vide** (>= 2 caractères après nettoyage)
     - ✅ Nom **ne commence/ne finit pas** par `-`, `:`, ou `_`
     - ✅ Prix **plausible** (>= 5€ ou contient un symbole monétaire)
   - **Lignes rejetées** : {X} (raisons : nom trop court, prix non valide, etc.)

4. **Catégorisation** :
   - **Par sections** : Détection des titres "ENTRÉES", "PLATS", "DESSERTS" → {X} plats catégorisés automatiquement
   - **Par heuristique** : Mots-clés pour les {X} plats restants (ex: "salade" → Entrée, "steak" → Plat principal)
   - **Plats non catégorisés** : {X} (raison : absence d'indices)

5. **Détection des menus** :
   - **Critères** : Lignes contenant "Menu" + description de type "Entrée + Plat + Dessert" + prix
   - **Menus identifiés** : {X}
   - **Exemple** : "Menu du Jour - 25€ : Entrée + Plat + Dessert"

6. **Gestion des descriptions** :
   - **Règle** : Si une ligne **sans prix** suit un plat, elle est considérée comme sa description
   - **Descriptions ajoutées** : {X}
   - **Exemple** : "Salade César" (ligne 1) + "Poulet grillé, sauce maison" (ligne 2) → description associée

---

## ⚠️ PROBLÈMES RENCONTRÉS & SOLUTIONS

| Problème | Impact | Solution appliquée | Résultat |
|---------|--------|-------------------|----------|
| {Exemple : "Artefacts OCR ('aaa', '111')"} | Fausses détections de plats | Filtrage via regex `r'(.)\1\1'` | {X} lignes nettoyées |
| {Exemple : "Prix sans symbole (20)"} | Risque de confusion avec d'autres nombres | Validation : prix >= 5 ou contient symbole monétaire | {X} prix conservés |
| {Exemple : "Plats en double"} | Redondance dans le JSON | Dédoublonnage sur le nom normalisé | {X} doublons supprimés |
| {Exemple : "Texte multicolonne mal aligné"} | Lignes tronquées | Fusion des lignes courtes avec la précédente | {X} lignes corrigées |
| {Exemple : "Langue mixte (français + anglais)"} | Incertitude sur les plats | Conservation si nom du restaurant est français | Tous les plats conservés |

---

## 📤 RÉSULTAT FINAL

- **Plats extraits** : {X} (dont {Y} avec description, {Z} avec prix)
- **Menus extraits** : {A}
- **Taux de couverture estimé** : {X}% (basé sur le nombre de lignes avec prix / lignes totales après filtrage)
- **JSON valide** : ✅ Oui / ❌ Non (raison : {erreur de parsing})

### Exemple de sortie JSON
```json
{
  "plats": [
    {"nom": "{exemple}", "description": "{exemple}", "prix": "{exemple}", "categorie": "{exemple}"}
  ],
  "menus": [...],
  "notes": [...]
}
```

---

## 💡 RECOMMANDATIONS POUR AMÉLIORATION
- [ ] Ajouter une **validation manuelle** pour les {X} plats incertains
- [ ] Corriger l'OCR pour les pages {Y} (qualité insuffisante)
- [ ] Vérifier la catégorisation des plats : {liste}
- [ ] Inclure les **allergènes** (non détectés dans cette version)

---

*Rapport généré par {Mistral-Model} | Version du prompt : {X.Y}*
```

---

### 🔧 INTÉGRATION DANS LE CODE

Pour générer ce rapport automatiquement, ajouter dans `extractor.py` :

```python
def generer_rapport_analyse(
    nom_restaurant: str,
    chemin_fichier: str,
    texte_brut: str,
    plats_extrais: list,
    menus_extrais: list,
    Probleme_rencontres: list,
    output_dir: str = "rapports"
) -> str:
    """Génère un rapport d'analyse Markdown pour un restaurant."""
    Path(output_dir).mkdir(exist_ok=True)
    
    # Compter les statistiques
    stats = {
        "nombre_lignes_totales": len([l for l in texte_brut.split("\n") if l.strip()]),
        "nombre_plats": len(plats_extrais),
        "nombre_menus": len(menus_extrais),
        "nombre_descriptions": sum(1 for p in plats_extrais if p.get("description")),
        "nombre_prix": sum(1 for p in plats_extrais if p.get("prix")),
        # ... autres stats
    }
    
    # Remplir le template avec les données
    rapport = f"""# Rapport d'analyse - {nom_restaurant}
> Généré le {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

## 📊 CONTEXTE
- **Fichier source** : `{chemin_fichier}`
- **Langue détectée** : français (Score : {detecter_langue(texte_brut)}%)

## 🔍 ANALYSE PRÉLIMINAIRE
... (remplir avec les stats)

## ⚠️ PROBLÈMES RENCONTRÉS
{chr(10).join(f"- {pb}" for pb in Probleme_rencontres)}
"""
    
    output_path = f"{output_dir}/{nom_restaurant}_rapport_analyse.md"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(rapport)
    
    return output_path
```

---

## 🔄 Mises à jour futures
- Ajouter un **score de confiance** pour chaque plat extrait.
- Intégrer un **classifieur de langue** plus robuste (ex: `fasttext`).
- Gérer les **cartes multilingues** (ex: français + anglais) en extrayant uniquement les parties françaises.
