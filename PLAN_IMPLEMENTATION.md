# Cahier des charges pour l'éditeur vidéo + GPX

Ce document est destiné à un agent LLM chargé de concevoir, réaliser et tester une première version du logiciel. Il décrit le produit attendu et ses critères de validation ; **ne pas commencer par modifier les fichiers d'exemple ni par coder avant d'avoir établi le plan technique et les tests**.

L'agent LLM ne devra jamais faire commiter ou push sur  git sans demande explicite de l'utilisateur.

## 1. Objectif

Créer une application de bureau permettant de charger une vidéo MP4 et une trace GPX, de les visualiser et de les synchroniser manuellement, puis d'exporter des fichiers utilisables par Incyclist et d'autres logiciels de home training.

L'utilisateur doit pouvoir repérer les passages à conserver dans chacun des deux médias, les associer et retirer les passages inutiles. L'édition doit rester non destructive jusqu'à l'export.

## 2. Contexte et ressources du projet

Examiner les fichiers fournis avant de choisir les formats d'entrée et de sortie :

- `example/FR_Le_petit_Menglonnais/FR_Le_petit_Menglonnais.mp4`
- `example/FR_Le_petit_Menglonnais/FR_Le_petit_Menglonnais.gpx`
- `example/FR_Le_petit_Menglonnais/FR_Le_petit_Menglonnais.xml`
- `track/Afternoon_Ride.gpx`
- `track/Afternoon_Ride.fit`
- `vangestelonlineDOC/`, documentation locale de préparation de vidéos pour Incyclist

La trace GPX du dossier `example` contient des points horodatés à une seconde d'intervalle et des extensions de vitesse, fréquence cardiaque et cadence. Le fichier XML associé montre notamment les champs Incyclist `video-file-path`, `gpx-file-path`, `framerate`, `start-frame` et `end-frame`. La trace du dossier `track` est une autre variante à prendre en charge, avec des extensions de puissance, fréquence cardiaque et cadence. Ne pas supposer que toutes les traces ont le même schéma d'extensions, une cadence d'échantillonnage, un fuseau horaire ou des données complètes.

La documentation locale indique que l'import Incyclist utilise la vidéo, le GPX et un fichier XML de contrôle ; elle cite MPEG 1280 × 720 à 30 images/s comme valeurs fonctionnelles, et insiste sur la correspondance des durées. Ce sont des exemples et non des limites à imposer à tous les fichiers.

## 3. Décision technique à prendre avant le développement

Évaluer les options et consigner brièvement la décision dans le dépôt avant de coder. Pour un premier logiciel local, privilégier une application de bureau Python (par exemple PySide6) avec FFmpeg/ffprobe pour les médias et une bibliothèque GPX éprouvée. Elle facilite l'accès aux fichiers, le traitement des vidéos et la génération des exports. Une interface HTML/JavaScript n'est acceptable que si l'agent démontre comment elle réalisera de façon fiable l'export vidéo et l'accès aux fichiers locaux.

Ne pas ajouter de dépendances lourdes sans nécessité. Vérifier les licences, la disponibilité sur les systèmes ciblés et les instructions d'installation. Documenter les versions et les commandes de démarrage, de test et de construction.

## 4. Fonctionnalités requises

### Chargement et inspection

- Sélectionner une vidéo MP4 et une trace GPX, avec possibilité de les remplacer.
- Afficher les erreurs de lecture, les fichiers invalides et les incompatibilités de façon explicite ; ne jamais afficher un projet vide comme s'il avait été chargé correctement.
- Lire les métadonnées vidéo nécessaires à la navigation et à l'export : durée, dimensions, fréquence d'images et, si disponibles, nombre d'images.
- Lire les segments et points GPX, leurs coordonnées, horodatages, altitudes et extensions reconnues. Conserver les extensions inconnues pendant l'édition ; les exclure de l'export pour ne pas divulguer de données personnelles.
- Afficher les informations de durée et signaler les incohérences (points sans heure, horodatages non croissants, segments multiples, trace vide, absence de coordonnées valides). Ne pas corriger ou ignorer silencieusement les données douteuses.

### Visualisation et navigation synchronisée

- Présenter un lecteur vidéo et une carte affichant la trace GPX, son point courant et les points retenus.
- Fournir une navigation temporelle vidéo et une navigation dans le temps GPX, avec indication lisible de la position courante et de la durée.
- Permettre le déplacement par clic sur une barre de temps, lecture/pause, et navigation fine image par image pour la vidéo.
- Synchroniser les deux vues dans les deux sens : sélectionner une position vidéo met à jour la position GPX correspondante, et sélectionner un point/instant GPX met à jour la vidéo correspondante.
- Afficher clairement les positions de début et de fin ainsi que les segments supprimés et conservés. Une carte sans fond de carte réseau doit rester utilisable au minimum pour voir la trace et son marqueur.

### Montage et synchronisation

- Créer des plages à conserver en définissant séparément début et fin sur la vidéo et sur le GPX. Les marqueurs doivent être identifiables, modifiables et supprimables.
- Permettre plusieurs plages conservées, les associer explicitement dans l'ordre de sortie et afficher leur durée vidéo et leur durée GPX.
- Définir et afficher sans ambiguïté la correspondance temporelle dans chaque plage associée. Si les durées diffèrent, indiquer l'écart et utiliser une correspondance linéaire entre les bornes pour l'aperçu et l'export GPX ; ne pas accélérer ou ralentir la vidéo en secret.
- Refuser ou faire confirmer les plages invalides : début après fin, limites hors fichier, chevauchements ou ordre incohérent. Ne pas écraser la source.
- Offrir annulation/rétablissement des opérations de montage et avertir avant de quitter avec des modifications non exportées.
- Un projet doit pouvoir être sauvegardé et rouvert, avec les chemins source, les marqueurs et les associations. Signaler proprement si une source a été déplacée.

### Export

- Exporter une vidéo MP4 et une trace GPX correspondant uniquement aux plages conservées, dans le même ordre.
- Le GPX exporté ne contient que les coordonnées, l'altitude disponible et les nouveaux horodatages. Exclure les extensions, métadonnées, noms, commentaires, liens et données personnelles telles que fréquence cardiaque, puissance, cadence et vitesse. Ne pas inventer de positions ; interpoler linéairement les frontières uniquement dans le segment source, pour les coordonnées et l'altitude.
- Produire une série d'horodatages cohérente avec la durée de la vidéo exportée, avec des temps strictement croissants. Normaliser les temps de sortie à partir du début de l'activité (UTC) pour retirer les pauses entre plages, sans changer l'ordre spatial des points. Expliquer dans l'interface et la documentation que les horodatages de sortie sont ainsi recalculés.
- Respecter les limites des segments GPX et ne pas créer de liaison géographique artificielle entre des points discontinus. Signaler les discontinuités entre plages conservées.
- Exporter, en option, le XML de contrôle Incyclist à partir du modèle fourni. Renseigner les noms de fichiers, la fréquence d'images et les numéros de première et dernière images réellement exportés. Générer un identifiant unique si le format retenu le requiert. Ne pas promettre la compatibilité tant que l'import n'a pas été vérifié avec un outil cible ou une validation documentée.
- Afficher un récapitulatif avant export (fichiers de sortie, durées, fréquences d'images, plages, avertissements) et une confirmation de succès uniquement après vérification que les fichiers ont été écrits et sont lisibles.
- Ne jamais remplacer les sources ; demander un chemin de destination et prévenir avant de remplacer un export existant.

## 5. Parcours utilisateur MVP

1. L'utilisateur ouvre l'application et charge une vidéo MP4 et un GPX.
2. L'application vérifie les fichiers, montre le lecteur, la carte, les deux durées et les éventuels avertissements.
3. L'utilisateur navigue dans l'une ou l'autre vue et pose les bornes de début et de fin des plages à conserver.
4. L'utilisateur associe les plages vidéo aux plages GPX et examine leurs correspondances et écarts de durée.
5. L'utilisateur réordonne ou retire des plages, puis vérifie l'aperçu synchronisé.
6. L'utilisateur choisit les fichiers de destination et lance l'export vidéo et GPX ; il peut également demander le XML Incyclist.
7. L'application vérifie les sorties et présente leur emplacement et les avertissements résiduels.

## 6. Hors périmètre initial

- Édition d'image avancée, effets, transitions, stabilisation ou étalonnage.
- Synchronisation automatique fondée sur l'image, le son ou des capteurs.
- Édition des données de parcours (altitude, vitesse, puissance) hors recalcul nécessaire des horodatages et interpolation de frontière.
- Conversion FIT → GPX, sauf si elle est indispensable et explicitement ajoutée après définition de tests séparés.
- Dépendance obligatoire à un service web ou envoi des fichiers de l'utilisateur vers un serveur.

## 7. Exigences de qualité

- Les sources restent intactes, y compris si l'export échoue ou si l'application est interrompue.
- Les fichiers volumineux ne doivent pas être chargés entièrement en mémoire sans justification ; l'interface reste réactive pendant les opérations longues et indique leur progression.
- Les messages d'erreur indiquent l'action à prendre. Ne pas masquer les erreurs avec un succès apparent.
- Les chemins contenant espaces et caractères accentués doivent fonctionner.
- Le traitement GPX doit respecter les espaces de noms XML et les champs/attributs existants. Éviter les recherches XML qui dépendent d'un seul préfixe de namespace.
- Les choix de qualité vidéo (copie sans réencodage ou réencodage) doivent être présentés clairement. Choisir la précision de coupe et la compatibilité plutôt qu'un export « sans perte » qui couperait aux mauvais instants.
- Ne pas télécharger les fonds de carte sans que l'utilisateur le sache. Indiquer toute dépendance réseau, respecter les conditions d'utilisation du fournisseur de tuiles et permettre au moins l'affichage local de la trace.

## 8. Plan de réalisation attendu de l'agent

1. Inspecter le contenu et les métadonnées des échantillons, les documentations du projet et l'environnement disponible. Vérifier les durées et les taux d'échantillonnage réels sans modifier les fichiers.
2. Écrire une courte proposition d'architecture, les formats du projet sauvegardé et les règles exactes de conversion temporelle ; relever les questions bloquantes avant de faire des choix destructifs ou ambigus.
3. Définir des tests pour le parsing GPX, la correspondance temporelle, les coupes, la conservation des champs/segments et la validation des exports.
4. Implémenter le plus petit parcours vertical fonctionnel, puis les autres fonctionnalités dans des changements cohérents. Conserver les échantillons comme données de test en lecture seule.
5. Lancer les tests ciblés après chaque étape, puis les tests complets, le lint et le build disponibles. Ajouter des tests de non-régression aux bugs découverts.
6. Faire un essai manuel documenté avec les fichiers d'exemple : charger, poser au moins deux plages, les associer, exporter et rouvrir les sorties. Vérifier les durées, la monotonie des horodatages, les frontières, l'absence de données personnelles dans le GPX et la lecture MP4 avec ffprobe ou un outil équivalent.
7. Terminer par un compte rendu concis : fonctionnalités livrées, commandes exécutées et résultats, compatibilité vérifiée, limites restantes et instructions d'utilisation.

## 9. Critères d'acceptation

- Une vidéo MP4 et chacun des GPX d'exemple peuvent être chargés, ou une incompatibilité est expliquée précisément.
- La navigation depuis la vidéo et depuis la carte actualise le même couple de positions conformément à la correspondance configurée.
- Au moins deux plages associées peuvent être conservées dans l'ordre choisi ; les plages rejetées ne figurent pas dans les exports.
- L'export vidéo est décodable et sa durée correspond aux plages vidéo retenues dans la tolérance annoncée par l'application.
- Le GPX exporté contient uniquement les positions, altitudes disponibles et horodatages recalculés des plages retenues, dans le bon ordre ; aucune extension ni donnée personnelle n'est présente. Il ne contient aucun lien artificiel entre des segments discontinus et ses horodatages croissants couvrent la durée vidéo selon la règle documentée.
- Un XML Incyclist généré, si cette fonction est incluse, référence les bons fichiers et valeurs mesurées ; sa compatibilité est testée ou explicitement indiquée comme non vérifiée.
- Les erreurs de fichier, les plages invalides, les destinations non accessibles et les échecs d'export sont présentés sans altérer les sources.
- Les tests automatiques passent et les commandes de lancement et de test sont documentées.

## 10. Notes sur les ressources et licences

La vidéo d'exemple et la page sauvegardée proviennent d'une ressource tierce. Vérifier les droits et conditions d'utilisation avant de redistribuer les médias, de les intégrer aux tests publics ou d'utiliser le logiciel pour publier des exports. Ne pas copier la page HTML dans l'application. Les échantillons présents dans ce dépôt servent à la mise au point locale ; ils ne constituent pas une autorisation de redistribution.
