# Design — rendre l’association des plages plus intuitive

## Objectif

Simplifier la création, la vérification et la modification des associations entre
des passages vidéo et des passages GPX, sans imposer à l’utilisateur de relever
quatre horodatages ni de faire coïncider exactement les durées. Préserver une
navigation compréhensible dans toute la vidéo et rendre visible la position GPX
courante, même hors des plages conservées.

Ce document décrit une évolution de l’interface existante. Il ne prescrit pas de
changement du format projet ni du modèle métier tant que les interactions peuvent
être réalisées avec les plages et correspondances actuellement disponibles.

## Analyse de l’existant

L’application est une fenêtre PySide6 unique. Elle affiche le lecteur vidéo et la
trace GPX côte à côte, une barre de lecture vidéo, puis quatre champs numériques :
début et fin vidéo en secondes, début et fin GPX en secondes depuis le premier
point. Le GPX n’a pas de barre temporelle dédiée. Les champs constituent donc le
moyen principal de poser et ajuster ses limites.

Le parcours de montage disponible permet de créer, sélectionner, modifier,
supprimer et réordonner plusieurs associations. Une liste présente les bornes,
et les actions Annuler/Rétablir couvrent les changements. La sélection d’une
ligne recharge ses bornes dans les quatre champs ; l’action « Associer les
plages » crée l’association ou remplace celle sélectionnée. L’état sélectionné
et l’état en cours de préparation ne sont pas distingués visuellement.

La navigation vidéo se fait avec lecture/pause, une barre de position et des
boutons image précédente/suivante. Cliquer sur la trace ou déplacer son marqueur
jaune permet de naviguer vers un instant GPX. Avant toute association, le marqueur
utilise la correspondance entre la durée complète de la vidéo et celle de la
trace. Lorsqu’une association est sélectionnée, le mapping de cette plage prend
le relais. Si la position vidéo sort des bornes de la plage sélectionnée, le
marqueur est explicitement effacé. La trace complète reste dessinée et la portion
associée est surlignée, mais les bornes ne disposent pas de poignées ou de repères
dédiés sur une ligne de temps.

Le modèle métier sait déjà associer des durées différentes : il calcule et expose
l’écart, puis établit une correspondance linéaire entre les bornes. Les plages
doivent être valides, rester dans les limites des sources et ne pas se chevaucher.
Le design ne doit donc ni exiger des durées identiques ni modifier la vitesse de
lecture de la vidéo pour masquer un écart.

Depuis l'étape 6 bis, l'interface fournit deux lignes de temps graduées, des
repères indépendants pour chaque source, un brouillon visuellement distinct et
un aperçu global lorsque la lecture sort de l'association sélectionnée. L'action
facultative de correspondance des durées décrite ci-dessous est une commodité
d'édition ; elle ne remplace ni ces bornes indépendantes ni la validation métier.

## Principes de conception

1. **Marquer depuis le contenu.** L’utilisateur navigue, repère un passage et pose
   ses bornes depuis la vidéo ou la trace, plutôt que de devoir convertir une
   position en valeur numérique.
2. **Garder les quatre bornes indépendantes.** Chaque média a son propre début et
   sa propre fin ; l’association explicite les relie. Les durées peuvent différer.
   Une action explicite peut proposer une plage GPX de même durée que la vidéo,
   sans modifier la plage vidéo ni enregistrer implicitement le brouillon.
3. **Toujours montrer où l’on se trouve.** La navigation hors plage ne doit pas
   faire disparaître le marqueur GPX. L’interface indique clairement si la
   position courante est dans une association ou dans l’aperçu global.
4. **Rendre l’état d’édition explicite.** Distinguer une plage enregistrée, une
   plage sélectionnée et une nouvelle association en préparation.
5. **Conserver la précision et la réversibilité.** Les champs numériques, la
   validation, le réordonnancement et l’historique restent accessibles.

## Parcours proposé

### 1. Charger et explorer

- Conserver la disposition vidéo/trace et les informations de durée existantes.
- Montrer un curseur de position sur une ligne de temps vidéo et une ligne de
  temps GPX, toutes deux graduées et navigables. Les temps GPX sont affichés en
  temps écoulé depuis le premier point ; l’horodatage absolu peut apparaître en
  complément au survol ou dans un détail.
- Garder les contrôles lecture/pause, image précédente/suivante et le clic ou
  glissement sur la trace.
- Les deux lignes de temps montrent le curseur courant et les bornes des plages
  enregistrées. Les plages conservent leurs couleurs et identifiants dans la
  liste et sur les vues.

### 2. Poser les bornes par repères

L’utilisateur peut, sur la vidéo **ou** sur la ligne de temps GPX :

1. naviguer jusqu’au début souhaité ;
2. choisir « Définir le début » (raccourci clavier facultatif) ;
3. naviguer jusqu’à la fin souhaitée ;
4. choisir « Définir la fin ».

La borne choisie est visible immédiatement sur la ligne de temps. Poser une borne
depuis la vidéo ne déplace pas implicitement une borne GPX, et inversement :
l’application ne doit pas déduire une sélection silencieuse dans l’autre média.
L’utilisateur peut ensuite naviguer dans l’autre vue et poser les deux autres
bornes de la même façon.

En complément, les bornes peuvent être ajustées en faisant glisser leurs poignées
sur la ligne de temps. Les champs numériques existants restent disponibles dans
un panneau « Ajustement précis » repliable ou dans les détails de la sélection.
Ils continuent d’accepter les secondes avec la précision actuelle et reflètent
chaque déplacement de poignée.

Une nouvelle association reprend les bornes déjà saisies comme point de départ,
mais affiche clairement « Nouvelle association — non enregistrée ». Les actions
de pose des bornes et les valeurs courantes ne doivent pas être confondues avec
une plage déjà sauvegardée.

### 3. Associer et vérifier

- Afficher les durées vidéo et GPX calculées, puis l’écart signé (GPX − vidéo)
  près de l’action « Enregistrer l’association ».
- Proposer « Faire correspondre les durées » comme action facultative : conserver
  les bornes vidéo et le début GPX courant, puis calculer la fin GPX à partir de la
  durée vidéo. L'action ne confirme ni n'enregistre le brouillon. Si la durée demandée
  dépasse la portion GPX disponible, conserver les bornes inchangées et expliquer
  comment corriger le début GPX ou raccourcir la plage vidéo. Une collision avec une
  autre plage reste soumise à la validation habituelle.
- Expliquer que l'égalité des durées ne garantit pas à elle seule une synchronisation
  exacte des événements : les débuts doivent aussi être repérés correctement et le
  mapping reste linéaire entre les bornes.
- Présenter une indication neutre si les durées diffèrent : la correspondance
  des positions est linéaire entre les bornes, mais la vidéo conserve sa vitesse
  normale. Ne pas traiter un écart non nul comme une erreur.
- En cas de bornes inversées, de dépassement des sources ou de chevauchement,
  garder la saisie visible, expliquer quelle borne corriger et empêcher
  l’enregistrement invalide.
- Pour modifier une association existante, la sélection dans la liste charge ses
  bornes et met en évidence cette association. L’action est nommée « Mettre à
  jour l’association » ; l’utilisateur voit qu’il modifie une plage existante.
- La liste conserve l’ordre de sortie et montre pour chaque élément un résumé
  lisible : bornes ou durée vidéo, bornes ou durée GPX, écart et éventuel
  indicateur de sélection.

### 4. Naviguer hors de la plage sélectionnée

Le marqueur GPX reste visible pendant toute la navigation. Deux contextes sont
distingués :

- **Dans la plage sélectionnée :** utiliser le mapping linéaire exact de cette
  association ; afficher le curseur et la portion associée.
- **Hors de la plage sélectionnée :** utiliser le mapping global de prévisualisation
  entre les bornes complètes de la vidéo et du GPX, comme avant la création d’une
  association. Afficher le marqueur dans un style distinct et l’état « Hors de
  l’association sélectionnée — aperçu global ».

Le passage d’un mapping à l’autre doit être annoncé à l’écran, pas seulement
représenté par un déplacement du marqueur. L’interface ne prétend pas que
l’aperçu global prolonge la synchronisation éditée : il sert à garder un repère
et à continuer d’explorer les sources. Cliquer ou glisser le marqueur hors de la
plage sélectionnée permet toujours de naviguer dans le GPX et la vidéo selon cet
aperçu global. Sélectionner une autre association réactive son mapping lorsque
la position se trouve dans ses limites.

Cette règle évite le marqueur invisible sans extrapoler une association hors de
ses bornes. Comme le mapping global et celui d’une plage peuvent produire des
positions différentes à la frontière, l’indication de contexte est indispensable ;
la transition doit être évaluée sur des exemples réels lors de la validation
visuelle.

## Hiérarchie de l’interface

1. **Zone de travail :** lecteur vidéo et carte/trace, côte à côte.
2. **Navigation et sélection :** contrôles de lecture, ligne de temps vidéo et
   ligne de temps GPX avec curseurs, poignées et repères des plages.
3. **Actions de repérage :** « Définir le début » / « Définir la fin », avec
   indication du média ciblé et de la valeur courante.
4. **Association en cours :** résumé des deux durées, de l’écart, état de
   validation et action d’enregistrement ou de mise à jour.
5. **Montage :** liste ordonnée des associations et actions existantes
   (nouvelle, supprimer, déplacer, annuler, rétablir).
6. **Précision et diagnostic :** champs numériques détaillés, avertissements
   des sources et informations complémentaires.

Les contrôles d’export et de projet restent disponibles sans concurrencer les
actions de repérage dans la zone principale.

## États et retours visuels nécessaires

| État | Indication |
|---|---|
| Sources incomplètes ou non navigables | Message existant, bornes indisponibles et raison explicite |
| Aucune plage sélectionnée | Aperçu global vidéo/GPX ; aucune portion ne doit sembler éditable |
| Nouvelle plage en préparation | Brouillon visuel distinct, bornes visibles et action d’enregistrement |
| Plage enregistrée sélectionnée | Bornes et portion mises en évidence ; action de mise à jour explicite |
| Curseur dans la plage sélectionnée | Marqueur normal et mapping de la plage |
| Curseur hors plage sélectionnée | Marqueur toujours visible, style distinct et mention d’aperçu global |
| Saisie invalide | Borne fautive identifiée, explication locale, aucune sauvegarde |
| Annulation/rétablissement possible | Actions activées selon l’historique existant |

Ne pas reposer uniquement sur la couleur : associer aux repères une forme,
un libellé, une infobulle ou un numéro de plage.

## Règles fonctionnelles conservées

- Les bornes vidéo sont en secondes depuis le début du fichier.
- Les bornes GPX sont manipulées en temps écoulé depuis le premier point
  exploitable et reliées aux dates UTC des points.
- Une association mappe linéairement ses bornes vidéo et GPX. L’écart de durée
  est informatif ; aucune égalité de durée n’est requise.
- L'action facultative « Faire correspondre les durées » garde le début GPX et
  les bornes vidéo, ajuste uniquement la fin GPX du brouillon et refuse explicitement
  un résultat hors des limites de la trace.
- Les limites, durées strictement positives, chevauchements et identifiants
  restent validés par le modèle existant.
- L’ordre des plages enregistrées reste indépendant de leur ordre temporel.
- Les limites invalides ne peuvent être ni confirmées ni exportées.
- La navigation et le dessin du tracé restent utilisables sans fond de carte
  réseau.

## Hors périmètre de ce design

- Synchronisation automatique fondée sur l’image, le son ou des capteurs.
- Accélération ou ralentissement automatique de la vidéo pour faire coïncider les
  durées.
- Modification de la règle de mapping ou du format de projet sans besoin démontré.
- Export GPX multi-plages, XML Incyclist ou autres fonctionnalités d’export.
- Remplacement de la vue cartographique, du lecteur ou de la bibliothèque UI.

## Critères d’acceptation UX

1. Il est possible de créer une association complète en naviguant dans chaque
   source et en posant quatre repères, sans devoir calculer ou recopier les
   quatre temps.
2. Les champs de précision restent disponibles et synchronisés avec les repères
   visuels.
3. Les bornes vidéo et GPX sont distinctes et ajustables indépendamment.
4. Une association aux durées différentes peut être enregistrée ; l’écart et la
   règle de correspondance sont compréhensibles avant validation.
5. Une erreur de borne ou un chevauchement indique la correction attendue sans
   effacer le brouillon.
6. La sélection et la modification d’une association existante sont
   distinguables de la création d’une nouvelle.
7. Pendant une navigation avant, arrière ou par déplacement de la barre vidéo,
   le marqueur GPX reste visible dans et hors de la plage sélectionnée.
8. Le contexte de mapping est indiqué lorsque la navigation bascule entre
   l’association sélectionnée et l’aperçu global.
9. Cliquer/glisser sur la trace et naviguer depuis les deux lignes de temps
   gardent les positions vidéo et GPX cohérentes avec le contexte affiché.
10. Les parcours existants (plusieurs plages, ordre, annuler/rétablir,
    sauvegarder/rouvrir) restent disponibles.
11. L'action de correspondance des durées ajuste uniquement la fin GPX du brouillon ;
    elle ne modifie pas les bornes vidéo, n'enregistre pas automatiquement et signale
    explicitement une durée qui dépasserait les limites GPX disponibles.

## Validation recommandée avant implémentation

- Faire un essai d’utilisabilité sur une vidéo et un GPX dont les durées sont
  proches, puis sur des durées nettement différentes.
- Vérifier le repérage au clavier et à la souris, la précision des poignées,
  l’usage sur une fenêtre réduite et la lisibilité des lignes de temps.
- Tester la transition du marqueur aux deux bornes d’une plage, en lecture
  continue et lors d’une recherche directe hors plage.
- Vérifier que les positions globales de prévisualisation ne sont pas présentées
  comme une synchronisation validée.
- Tester création, modification, suppression, réordonnancement, annulation et
  rétablissement avec deux plages non chevauchantes.
- Tester l'alignement explicite des durées, le maintien du début GPX et le refus
  d'un alignement qui dépasserait la fin de la trace.
- Vérifier les états avec trace sans deux temps utilisables, vidéo de durée
  indisponible, segments GPX multiples et avertissements de parsing.
