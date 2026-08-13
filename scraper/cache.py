"""Gestion du cache pour éviter de retélécharger les fichiers inchangés."""

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Dict, Any, Optional
from urllib.parse import urlparse


class FileCache:
    """
    Gère un cache des fichiers téléchargés pour éviter les retéléchargements inutiles.
    
    Le cache stocke pour chaque fichier :
    - L'URL source
    - Le chemin local du fichier
    - Le hash MD5 du contenu
    - La taille du fichier
    - Le timestamp du téléchargement
    """
    
    def __init__(self, cache_file: str = "cache.json"):
        """
        Initialise le cache.
        
        Args:
            cache_file: Chemin vers le fichier de cache JSON
        """
        self.cache_file = Path(cache_file)
        self.cache: Dict[str, Dict[str, Any]] = {}
        self._charger()
    
    def _charger(self) -> None:
        """Charge le cache depuis le fichier."""
        if self.cache_file.exists():
            try:
                with open(self.cache_file, 'r', encoding='utf-8') as f:
                    self.cache = json.load(f)
            except (json.JSONDecodeError, IOError):
                self.cache = {}
        else:
            self.cache = {}
    
    def _sauvegarder(self) -> None:
        """Sauvegarde le cache dans le fichier."""
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.cache_file, 'w', encoding='utf-8') as f:
            json.dump(self.cache, f, ensure_ascii=False, indent=2)
    
    def _calculer_hash(self, contenu: bytes) -> str:
        """Calcule le hash MD5 d'un contenu."""
        return hashlib.md5(contenu).hexdigest()
    
    def _calculer_hash_fichier(self, chemin: str) -> Optional[str]:
        """Calcule le hash MD5 d'un fichier local."""
        try:
            with open(chemin, 'rb') as f:
                return self._calculer_hash(f.read())
        except IOError:
            return None
    
    def est_deja_telecharge(
        self,
        url: str,
        dossier_destination: str,
        nom_fichier: Optional[str] = None
    ) -> Optional[str]:
        """
        Vérifie si un fichier a déjà été téléchargé et s'il est à jour.
        
        Args:
            url: URL du fichier à télécharger
            dossier_destination: Dossier où le fichier doit être sauvegardé
            nom_fichier: Nom du fichier (optionnel, sinon généré à partir de l'URL)
        
        Returns:
            Chemin du fichier local si déjà téléchargé et valide, None sinon
        """
        # Générer un identifiant unique pour cette URL
        url_key = url
        
        # Chercher dans le cache
        if url_key in self.cache:
            info = self.cache[url_key]
            chemin_fichier = Path(dossier_destination) / info.get('nom_fichier', nom_fichier or Path(urlparse(url).path).name)
            
            # Vérifier si le fichier existe
            if chemin_fichier.exists():
                # Vérifier si le hash correspond
                hash_actuel = self._calculer_hash_fichier(str(chemin_fichier))
                if hash_actuel and hash_actuel == info.get('hash'):
                    # Le fichier n'a pas changé
                    return str(chemin_fichier)
        
        return None
    
    def enregistrer_telechargement(
        self,
        url: str,
        chemin_local: str,
        nom_fichier: str,
        taille: int
    ) -> None:
        """
        Enregistre un téléchargement dans le cache.
        
        Args:
            url: URL du fichier téléchargé
            chemin_local: Chemin local du fichier
            nom_fichier: Nom du fichier
            taille: Taille du fichier en octets
        """
        url_key = url
        hash_fichier = self._calculer_hash_fichier(chemin_local)
        
        self.cache[url_key] = {
            'url': url,
            'nom_fichier': nom_fichier,
            'chemin_local': chemin_local,
            'hash': hash_fichier,
            'taille': taille,
            'timestamp': int(os.path.getmtime(chemin_local)) if os.path.exists(chemin_local) else int(time.time())
        }
        
        self._sauvegarder()
    
    def registrer_restaurant_traite(
        self,
        restaurant_id: str,
        site_web: str,
        fichiers: list
    ) -> None:
        """
        Enregistre qu'un restaurant a été traité avec ses fichiers.
        
        Args:
            restaurant_id: Identifiant du restaurant
            site_web: URL du site web
            fichiers: Liste des fichiers téléchargés
        """
        self.cache.setdefault('restaurants', {})[restaurant_id] = {
            'site_web': site_web,
            'fichiers': fichiers,
            'timestamp': int(time.time())
        }
        self._sauvegarder()
    
    def est_restaurant_deja_traite(self, restaurant_id: str) -> bool:
        """
        Vérifie si un restaurant a déjà été traité.
        
        Args:
            restaurant_id: Identifiant du restaurant
        
        Returns:
            True si le restaurant a déjà été traité, False sinon
        """
        return restaurant_id in self.cache.get('restaurants', {})
    
    def netoyer_cache(self) -> None:
        """Nettoie les entrées du cache dont les fichiers n'existent plus.
        
        Pour les restaurants, on ne supprime PAS les entrées même si aucun fichier n'existe.
        Cela permet de garder une trace des restaurants déjà traités (y compris ceux sans cartes).
        """
        if 'restaurants' in self.cache:
            for resto_id, info in list(self.cache['restaurants'].items()):
                fichiers_valides = []
                for f in info.get('fichiers', []):
                    if Path(f.get('chemin', '')).exists():
                        fichiers_valides.append(f)
                
                # Mettre à jour les fichiers, mais ne pas supprimer le restaurant
                info['fichiers'] = fichiers_valides
        
        # Nettoyer les entrées de fichiers
        for url_key in list(self.cache.keys()):
            if url_key == 'restaurants':
                continue
            info = self.cache[url_key]
            # S'assurer que info est un dictionnaire
            if not isinstance(info, dict):
                del self.cache[url_key]
                continue
            if not Path(info.get('chemin_local', '')).exists():
                del self.cache[url_key]
        
        self._sauvegarder()
