<p align="right"><a href="README.md">English</a> · <b>Français</b></p>

# Govee Game Sync

**Synchronisation écran → lumières 100 % locale et gratuite pour les barres Govee RGBIC.**
Vos lumières suivent ce qui s'affiche à l'écran (jeux, films, tout) — **sans cloud,
sans compte, sans abonnement**, et très léger.

<p align="center"><img src="docs/screenshot.png" alt="Fenêtre de Govee Game Sync" width="360"></p>

## Pourquoi l'utiliser plutôt que l'application Govee officielle ?

| | **Govee Game Sync** | Application Govee officielle |
|---|---|---|
| Fonctionne **100 % en local** (UDP sur votre réseau) | ✅ | selon la fonction / le compte |
| Compte Govee, cloud ou internet nécessaire | ❌ jamais | compte requis |
| Taille sur disque | **~30 Mo** (un seul EXE, sans installation) | ~330 Mo installés |
| Contrôle **par segment** (DreamView), jusqu'à 10 segments | ✅ une zone d'écran par segment de LED | ✅ |
| Choisir précisément la zone d'écran suivie par chaque segment | ✅ | limité |
| Réglage lissage / saturation / luminosité / FPS | ✅ | partiel |
| Gratuit et open source (MIT) | ✅ | ❌ |
| Mode simracing (drapeaux iRacing + barre de régime) | ✅ | ❌ |

*Local* = faible latence (pas d'aller-retour vers un serveur) et tout marche sans
internet. Rien ne quitte votre réseau : pas de télémétrie, aucun contenu d'écran envoyé.

## Fonctionnalités

- 🔍 **Détection automatique** de vos lumières Govee sur le réseau local
- 🖥️ **Choix de l'écran** à suivre (écrans 4K / haute fréquence compris)
- 🎨 **Disposition par segment** : associez un rectangle d'écran à chaque segment de LED, avec un outil de calibration (« Light it ») pour trouver l'ordre physique
- 🎚️ **Réglage du rendu** : luminosité, lissage, saturation, FPS, avec **aperçu en direct** des couleurs envoyées
- 🧰 **Icône dans la zone de notification** : fermer la fenêtre **laisse la synchro tourner en arrière-plan** ; clic droit sur l'icône pour afficher / démarrer / arrêter / quitter
- 🚀 **Lancement au démarrage de Windows** (une case à cocher) — démarre caché et synchronise tout seul
- 🔒 **Résiste au verrouillage** de la session Windows (pause, puis reprise)
- 🏎️ **Mode iRacing** : drapeaux de course + barre de régime sur vos lumières (optionnel, nécessite `pyirsdk`)
- ⚡ **Capture d'écran DXGI** (GPU) : **plus de clignotement du curseur ni de perte de fluidité** sur les écrans 144/240 Hz. L'ancienne capture GDI (`mss`) faisait clignoter le curseur et ramenait le déplacement des fenêtres à 30–60 fps. Après un verrouillage, une veille ou un changement d'écran, l'appli attend le retour de DXGI ; `mss` ne sert que sur les PC où DXGI ne marche jamais, et la ligne d'état l'indique.

## Démarrage rapide

1. Dans l'appli **Govee Home** : appareil → Paramètres → **Contrôle LAN = activé**. PC et lumières sur le même réseau.
2. **[Télécharger GoveeGameSync.exe](https://github.com/HatiFlash/govee-game-sync/releases/latest)** (Windows, sans installation) — ou lancer depuis les sources : `pip install -r requirements.txt` puis `python app.py` (ou construire l'EXE, voir plus bas)
3. Dans l'appli : **Discover lights** → choisir l'**écran à capturer** → régler segments / disposition → **Apply layout** → **Start**.
4. (Optionnel) cocher **Launch at Windows startup**.

Construire son propre EXE : double-cliquer sur `build_exe.bat` → `dist\GoveeGameSync.exe` (le `config.json` est enregistré à côté de l'EXE).

## Configuration (`config.json`)

| Clé | Rôle |
|-----|------|
| `mode` | `segments` (par LED), `ambient` (une couleur par barre) ou `iracing` (télémétrie sim). |
| `fps` | Fréquence de capture / mise à jour (30 pour commencer). |
| `brightness` | 0–100, appliqué au démarrage. |
| `smoothing` | 0 = instantané, 0,9 = très lissé (plus de latence). |
| `saturation` | > 1 renforce les couleurs (1,3 par défaut). |
| `keepalive_sec` | Fréquence de ré-armement du mode DreamView (segments). |
| `monitor` | Écran à capturer (1 = principal, 2 = suivant…). |
| `devices` | Appareils + zones d'écran par segment (vide = automatique). |

Chaque segment est un rectangle en fractions de l'écran (`x`,`y` = coin haut-gauche, `w`,`h` = taille, de 0 à 1). **L'ordre des segments est physique** : le segment 0 est une extrémité de la barre.

## Dépannage

- **Aucun appareil trouvé** : Contrôle LAN activé ? Même sous-réseau ? Isolation Wi-Fi (« AP/client isolation ») désactivée sur la box ?
- **Rien ne change en mode segments** : le modèle doit supporter DreamView. Essayer `mode: "ambient"` pour vérifier le contrôle de base.
- **Mauvaise LED allumée** : réordonner la liste `segments` (ordre physique) ou utiliser « Light it ».
- **Saccadé** : baisser `smoothing`, monter `fps`. **Ça clignote** : monter `smoothing`.
- **Les lumières suivent le mauvais écran** : changer `monitor`.

## Documentation technique

Les modes `segments`, `ambient`, `iracing`, les scripts en ligne de commande et le détail du protocole sont décrits dans le [README en anglais](README.md#command-line-scripts-optional).

## Licence

MIT.
