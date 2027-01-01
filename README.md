# Carnet de flotte

Application Flask + PostgreSQL. Chaque entreprise a son espace étanche ; dans cet espace, chaque client ne voit que ses véhicules.

| Rôle | Voit | Peut faire |
|---|---|---|
| Administrateur | tout l'espace | tout, dont accès et réglages |
| Équipe | tout l'espace | tout, sauf accès, réglages et suppression de fiches |
| Client | ses véhicules et leurs coûts | relevés, dépenses, réservations, signalements, demandes de RDV |
| Conducteur | les véhicules de son client, sans les coûts | comme le client |

## Essayer sur votre Mac

Installez Python 3.11 ou plus récent (python.org), puis dans le Terminal, depuis ce dossier :

    bash lancer.sh

La première fois, le script installe ce qu'il faut. Ouvrez http://localhost:5050 et touchez « Créer mon espace ». Les données vont dans `flotte.db` : copiez ce fichier dans le nouveau dossier quand vous changez de version. Sur Windows : `py -m venv .venv`, `.venv\Scripts\python -m pip install -r requirements.txt`, puis `.venv\Scripts\python -m flask --app app run --port 5050`.

## Console de gestion

Le premier compte créé est propriétaire : en ligne, créez le vôtre avant de donner le code d'inscription. La console s'ouvre depuis Plus ou Aide, ou à l'adresse `/super`.

- Clients : état, formule, limites, contact, nouveau lien d'accès. Les volumes seulement, jamais les véhicules, les coûts ni les positions.
- Formules : nom, prix au mois et à l'année, véhicules, modules. Une formule publiée apparaît sur la page publique.
- Paiements : vous notez l'argent reçu. La date de fin du client avance d'autant, sans perdre les jours restants, et un reçu est créé (ce n'est pas une facture). Annuler un paiement remet la date d'avant.
- Demandes : le formulaire public arrive ici, avec une alerte. « Créer son espace » reprend les informations.
- Page publique : nom de l'outil, textes, contacts, icône, monnaie, essai, pages légales. Un texte qui contient encore des crochets n'est pas publié.
- Équipe : profils Gérant, Commercial, Comptable, Support, Éditeur du site. Une personne ajoutée n'entre que dans la console.
- Double vérification : désactivée au départ, elle s'active pour toute la plateforme. Elle est alors exigée pour ouvrir la console, avec un nouveau code après 12 heures.

Le client et le propriétaire sont prévenus 15 jours avant la fin, 5 jours avant, puis à la fin. L'accès se ferme alors, les données restent.

    python -m app.cli super-admin adresse@exemple.fr   # ajouter un autre propriétaire

## Sécurité du compte

Aide > Sécurité : changer de mot de passe, activer la double vérification (code à 6 chiffres) si le super admin la propose, déconnecter les autres appareils. Huit codes de secours sont donnés à l'activation. Sans téléphone ni code de secours :
- un administrateur la retire pour un membre de son équipe, dans Accès ;
- le super admin la retire pour l'administrateur d'une entreprise, dans la console ;
- pour le super admin, dans le Shell de Render : `python -m app.cli sans-double adresse@exemple.fr`.

Ne changez pas `SECRET_KEY` : toutes les doubles vérifications cesseraient de fonctionner.

## Mettre en ligne sur Render

1. Mettez ce dossier à la racine d'un dépôt GitHub privé.
2. Dans Render : New > Blueprint, choisissez le dépôt. `render.yaml` crée le service et la base. Les deux plans sont payants : vérifiez le prix affiché avant de valider.
3. Render demande trois valeurs. Vous pouvez les laisser vides et les ajouter plus tard :
   - `EMAIL_FROM` : adresse d'expédition validée chez Brevo
   - `BREVO_API_KEY` : clé API Brevo, pour les invitations et les rappels
   - `ANTHROPIC_API_KEY` : clé API Claude, pour l'expert IA (facturée à l'usage)
4. Copiez `CODE_INSCRIPTION` depuis l'onglet Environment, puis ouvrez `https://votre-adresse/inscription`.
5. Avec votre propre nom de domaine, ajoutez `BASE_URL=https://votre-domaine`.

Le code d'inscription permet de créer une nouvelle entreprise : donnez-le uniquement aux entreprises que vous acceptez, et changez-le quand vous voulez.

## Réglages facultatifs

| Variable | Effet |
|---|---|
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | SMTP à la place de Brevo |
| `INSCRIPTION=ouverte` | inscription libre, sans code. Se règle plutôt dans la console, Page publique, Vente et reçus |
| `IA_QUOTA_MENSUEL` | demandes IA par entreprise et par mois (200 par défaut) |
| `ANTHROPIC_MODEL` | modèle utilisé (`claude-sonnet-5-6` par défaut) |
| `TZ` | fuseau horaire, `Africa/Abidjan` par exemple |

## Première connexion

À sa première entrée, chaque personne voit une visite guidée en six étapes, selon son rôle. Elle ne revient pas ensuite ; on la relance depuis Aide. L'administrateur a aussi une liste « Premiers pas » sur le planning, qui se coche seule et peut être masquée. La page de connexion explique comment entrer la première fois.

## Application mobile

Sur téléphone, l'outil prend la forme d'une application : barre du bas, gros boutons, scanner en plein écran. Pour l'installer : Plus > Installer l'application. Il faut une adresse en https. 

Sans réseau : l'application s'ouvre avec les dernières données vues. Départs, retours, pleins, relevés, pannes, photos et contrôles d'inventaire sont gardés sur le téléphone, puis envoyés dans l'ordre quand l'application est ouverte et que le réseau revient. Un départ ou un retour reçu en retard garde l'heure du téléphone (7 jours au plus) et porte la mention « saisi hors réseau ». Si le serveur refuse une saisie, elle reste dans la liste d'attente avec la raison. Tout est effacé du téléphone à la déconnexion.

Notifications : Plus > Activer les notifications, sur chaque appareil. Aucune clé à fournir, elles se déduisent de `SECRET_KEY` (la changer oblige chacun à les réactiver). Sur iPhone, il faut d'abord installer l'application. Administrateurs : échéances, relances, pannes, départs sans prise. Clients : échéances de leurs véhicules. Conducteurs : saisies oubliées.


Pour le Google Play Store : créez le paquet Android sur pwabuilder.com à partir de votre adresse, puis ajoutez sur Render `ANDROID_PAQUET` (nom du paquet) et `ANDROID_EMPREINTE` (empreinte SHA-256 du certificat). Un compte développeur Google est nécessaire.

## Mode clair ou sombre

L'outil s'ouvre en mode clair. Le bouton en haut de page, ou Aide, passe en sombre ; le choix est gardé sur l'appareil.

## Mode simple et guides

Le mode simple réduit l'écran aux gestes courants : prendre, rendre, plein, compteur, panne et échéances urgentes. Les clients et les conducteurs commencent dans ce mode. Pour l'équipe, le réglage de départ est dans Réglages, ou à la création de l'entreprise dans la console super admin. Chacun change de mode en bas de page, sur son appareil. Ce n'est pas un droit d'accès : les droits restent ceux du rôle.

Trois guides d'une page se trouvent dans Aide, et sont publics à `/guide/conducteur`, `/guide/client` et `/guide/gestionnaire`. Une fois en ligne, ils portent le QR code de votre adresse.

## Situation, garage et rapports

- **Situation** de chaque véhicule : Disponible (avec le parking), Réservé, En mission (conducteur et destination), Au garage (garage et motif), Immobilisé. Elle découle des prises, des retours et des passages au garage enregistrés.
- **Délais d'alerte** : Réglages, un délai par type (visite technique, assurance, carte de stationnement, patente) et un nombre de kilomètres pour la vidange. Ils valent aussi pour les e-mails et WhatsApp.
- **Carte d'identité** : fiche du véhicule, à imprimer, avec QR code.
- **Pneus et pièces** : chaque remplacement garde l'emplacement, la référence et le compteur ; l'outil calcule la distance tenue par la pièce précédente au même emplacement.
- **Rapports** : Coûts > Rapports, par mois ou aux dates choisies, pour un véhicule ou tout le parc, en page imprimable ou en Excel. Les conducteurs n'y ont pas accès ; un client ne voit que ses véhicules.

## Audit de parc

Gestion > Audit, réservé aux administrateurs. L'audit porte sur une période et donne trois montants qui ne s'additionnent pas :

- **Perte estimée** : pleins au-delà du réservoir, surconsommation, kilomètres sans conducteur déclaré ;
- **Dépenses à justifier** : doublons possibles, dépenses sans fournisseur ni référence ;
- **Véhicules non retrouvés** : valeur des absents au dernier inventaire clos.

Le rapport est figé à sa création et porte une empreinte : une retouche dans la base s'affiche en tête du rapport. Seul le plan d'action évolue, et chaque changement va au journal. Les limites listent ce que les données ne permettent pas de contrôler : lisez-les avant de présenter un résultat.

**Démonstration** : dans la console super admin, créez une entreprise en cochant « Remplir avec un parc fictif ». La mention « Données fictives » reste sur ses audits.

## Importer un parc

Véhicules > Importer. Fichiers .xlsx ou .csv, 1 000 véhicules et 6 Mo au maximum. Les colonnes sont reconnues d'après leur titre, vous les corrigez si besoin, puis un contrôle liste les erreurs avant l'enregistrement. Un véhicule déjà présent est reconnu à sa plaque ou à son châssis. Le modèle Excel se télécharge sur la même page.

## Traçabilité et inventaire

- **Étiquettes QR** : Véhicules > Étiquettes QR, puis Imprimer. Scanner une étiquette ouvre la fiche, après connexion. Imprimez-les après avoir fixé l'adresse définitive (`BASE_URL`) : elle est inscrite dans le code.
- **Remises** : départ et retour avec compteur, photos, équipements et signature. Une remise enregistrée ne se modifie ni ne se supprime dans l'application.
- **Journal** : chaque ligne porte l'empreinte de la précédente. « Vérifier l'intégrité » détecte une ligne retouchée directement dans la base. Une personne qui aurait accès à la base et recalculerait toute la suite ne serait pas détectée : limitez cet accès.
- **Passeport** : page publique, activée véhicule par véhicule, sans prix ni noms de personnes. Elle affiche des informations déclarées, pas certifiées.
- **Fichiers** : photos et PDF sont stockés dans la base, 500 Mo par entreprise (`STOCKAGE_MO`). Surveillez la taille du disque de la base dans Render.

## Documents des véhicules

- Parc > Documents : tous les véhicules, avec les papiers rangés, à renouveler ou manquants. La même pochette est sur chaque fiche.
- Photo ou PDF, recto et verso, 6 Mo par fichier. Un clic ouvre le document en plein écran : pages, zoom, partage, téléchargement.
- « Renouveler » garde l'ancien dans Anciens documents. Une assurance ou une visite technique renouvelée met l'échéance du véhicule à jour.
- « Tout en un PDF » réunit les papiers en cours d'un véhicule derrière une page de garde.
- Les conducteurs voient les papiers du véhicule, pas les factures, contrats et bons de commande.
- L'espace est limité à 500 Mo par entreprise (`STOCKAGE_MO`). Les fichiers sont dans la base de données : surveillez sa taille sur Render.
- L'aperçu des PDF demande `pypdfium2` : `requirements.txt` doit être à jour sur le serveur.

## Assistant

Onglet **Suivi > Assistant** (sur téléphone : **Plus > Assistant**), réservé aux administrateurs. On pose une question en français : « Qui avait la Hilux 01 le 7 décembre ? », « Quel véhicule coûte le plus cher ? », « Qu'est-ce que je dois payer ? », « Résume ma semaine ».

- Il marche **sans IA** : il reconnaît les mots de la question et calcule dans les données. Il indique toujours d'où vient la réponse et ne modifie rien.
- Avec `ANTHROPIC_API_KEY`, une question qu'il ne comprend pas est envoyée à l'IA, qui dit seulement de quoi elle parle. Les données du parc ne partent pas, et les chiffres restent calculés par l'outil. Le texte de la question, lui, part. Cela compte dans le quota mensuel.

## Amendes

Onglet **Usage > Amendes** (sur téléphone : **Plus > Amendes**). Réservé aux gestionnaires et à l'équipe, les conducteurs ne le voient pas.

1. Ajoutez l'amende avec le véhicule, la date et l'heure. L'outil cherche dans les remises qui avait la voiture et propose son nom. Sans remise à cette date, il propose le conducteur habituel, à confirmer.
2. En franc CFA d'Afrique de l'Ouest, la date limite proposée est 8 jours après la réception. Vérifiez-la sur l'avis : elle se change.
3. Une alerte part 3 jours avant la limite, puis en cas de retard.
4. **Noter le paiement** inscrit la dépense dans les coûts du véhicule. Si le conducteur doit rembourser, l'outil suit ce qui reste dû et réduit la dépense à chaque remboursement.

L'outil ne va pas chercher les amendes auprès de l'administration, ne les paie pas et n'envoie pas les réclamations. Avant toute retenue sur salaire, vérifiez le droit du travail avec un juriste.

## Facturation de vos clients

Console > Facturation. Un bouton l'active ou la désactive ; elle est désactivée au départ. Éteinte : pas d'onglet pour l'équipe, pas de facture automatique, pas de relance, et les liens envoyés aux clients ne s'ouvrent plus. Rien n'est effacé.

- **Devis**, **facture**, **avoir**, numérotés sans trou par année (D-2026-0001, F-2026-0001, A-2026-0001). Une pièce émise ne se modifie plus : un avoir l'annule.
- Réglages : pays, TVA ou non, prix HT ou TTC, délai, moyens de paiement, mentions, factures d'abonnement automatiques (non, en brouillon, ou envoyées), relances à 1, 7 et 15 jours.
- Un paiement noté sur la facture la solde, en une ou plusieurs fois, et prolonge l'accès du client si elle porte un abonnement.
- Le client reçoit un PDF et un lien. Il peut accepter un devis en ligne, et retrouve tout dans Mes factures.
- **Côte d'Ivoire** : la facture doit être certifiée sur la plateforme FNE. L'outil ne le fait pas : notez le numéro obtenu sur la facture. L'envoi automatique y est bloqué pour cette raison.
- **France** : l'outil n'est pas une plateforme agréée, obligatoire pour l'émission des petites entreprises à partir du 1er septembre 2027.
- Le PDF demande `fpdf2` : `requirements.txt` doit être à jour sur le serveur.

## Monnaie

Réglages > Monnaie : franc CFA (Ouest ou Centre), franc guinéen, franc congolais, dirham, dinars, euro ou dollar. Le franc CFA est le choix de départ. Changer de monnaie change l'affichage, jamais les montants enregistrés.

## Pneus et fiche complète

- **Pneus montés**, sur la fiche du véhicule : un pneu par roue, avec numéro, code DOT, marque, dimension, type, date et compteur de pose, gomme restante. Moto, voiture et camion ont leur propre plan ; pour un camion, indiquez le nombre d'essieux dans Poids et dimensions. Un numéro déjà noté sur un autre véhicule est refusé. « Le remplacer » ajoute aussi la dépense au carnet. Chaque changement est au journal.
- Alertes dans Conseils : 1,6 mm de gomme ou moins, bientôt usé sous 3 mm, à contrôler dès 6 ans, trop ancien à 10 ans. Ce sont des repères : la règle du pays et l'avis du garagiste priment.
- **Fiche complète** : moteur, poids, pneus recommandés, huile et filtres, achat et financement, assurance, administratif, clés et badges. « Autres informations » reçoit tout le reste. La liste des champs est dans `app/fiche.py` : en ajouter un l'ajoute au formulaire, à la carte d'identité, à l'import et à l'export.
- Les conducteurs ne voient ni l'achat, ni le financement, ni la prime d'assurance.
- **Import Excel** : le modèle contient toutes ces colonnes. Une colonne inconnue est gardée dans Autres informations.

## Vue patron

Suivi > Vue patron, réservée aux administrateurs. Sur téléphone : Plus > Gestion, ou le bandeau jaune de l'accueil.

- **Véhicules qui dorment** : ni prise, ni plein, ni compteur en hausse, ni déplacement GPS depuis 30 jours (réglable, 0 pour arrêter). Un véhicule au garage ou sorti sans GPS n'est pas compté. « Décider » note le choix (remettre en service, louer, vendre, réserve) et suspend l'alerte jusqu'à la date voulue.
- **La nuit ailleurs** : véhicule vu par GPS, garé depuis la veille hors des lieux de type Parking, Garage ou Site. Il faut avoir enregistré ses parkings sur la carte. Une mission avec une date de retour à venir ne déclenche rien. La fiche du véhicule permet d'autoriser la nuit chez le conducteur. Un véhicule déplacé en dehors des horaires GPS n'est pas vu.
- **Dehors** et **pas retrouvés au dernier inventaire** complètent la page.

Les alertes partent aux administrateurs avec les relances : une fois par mois pour un véhicule qui dort, une fois par semaine pour une nuit ailleurs, jamais avant 6 h.

## Ce que l'outil fait seul

À régler dans Réglages > Automatismes. Les envois demandent que les e-mails soient configurés et que l'outil soit en ligne.
- Relances : véhicule non rendu, garage dépassé, compteur non relevé, stock bas. Au conducteur s'il a un accès au même nom que sur la remise, et aux administrateurs.
- Rapport du mois précédent, avec le fichier Excel, entre le 1er et le 7 : aux administrateurs, et à chaque client pour ses seuls véhicules. Arrêté par défaut.
- Audit du trimestre, début janvier, avril, juillet et octobre. Arrêté par défaut.
- Rendez-vous de révision proposé dans Planning : premier jour ouvré où le véhicule est libre. L'outil ne connaît pas les disponibilités du garage : prévenez-le.
- Liste d'achat dans Inventaire, d'après les seuils de stock.
- Avec une clé IA : lecture du ticket, du compteur et des papiers. Les champs restent à vérifier avant d'enregistrer.

## GPS

Fiche du véhicule > GPS crée une adresse secrète. Elle accepte :
- l'application Traccar Client ou un boîtier qui envoie `lat`, `lon` et `timestamp` ;
- un serveur Traccar qui transfère ses positions en JSON.

Les positions sont gardées 60 jours, et seulement dans les horaires de Réglages (7 h à 20 h en semaine par défaut). Le compteur est estimé au plus une fois par jour. Avant d'activer le suivi de salariés, vérifiez vos obligations : information des personnes, justification, registre des traitements, règles locales (CNIL en France, ARTCI en Côte d'Ivoire). La carte utilise les serveurs publics d'OpenStreetMap, prévus pour un usage modéré : prenez un fournisseur de cartes si le trafic grandit.

### Démarrage et stationnement

Enregistrez d'abord vos parkings et garages dans Carte > Ajouter un lieu.
- Boîtier relié au fil de contact (ACC) : l'outil lit le contact dans `ignition` (`true` ou `false`) et connaît l'heure du démarrage et de l'arrêt.
- Boîtier sans ce fil, ou téléphone : le départ est déduit d'un déplacement de 100 m, l'arrêt de 5 minutes sans bouger.
- Avec un serveur Traccar, réglez-le pour recopier `ignition` dans chaque position (attributs copiés), car certains boîtiers ne l'envoient qu'au changement.
- Un véhicule garé dans un lieu de type Garage y est noté entré ; il est noté sorti quand il se gare ailleurs.
- Un départ sans prise enregistrée prévient les administrateurs, une fois par jour.
- Hors des horaires de suivi, aucun départ ni arrêt n'est enregistré.

## Rappels

Le serveur vérifie les échéances toutes les heures entre 8 h et 20 h et envoie par e-mail, par WhatsApp, ou les deux. Une même étape (à prévoir, 7 jours, retard, veille de RDV) n'est envoyée qu'une fois. Les administrateurs les reçoivent toujours ; les clients seulement si l'option est activée dans Réglages et que leur fiche a un e-mail. Gardez `--workers 1` et un plan payant : un service gratuit s'endort et n'enverrait rien.

## WhatsApp

Les messages partent par l'API Cloud officielle de Meta. Un seul numéro d'envoi sert à toutes les entreprises de l'application ; le nom de chacune figure dans le message.

1. Sur developers.facebook.com, créez une application de type Business et ajoutez le produit WhatsApp. Reliez-y votre entreprise, un numéro dédié et un moyen de paiement.
2. Créez un jeton permanent (utilisateur système, droits `whatsapp_business_messaging` et `whatsapp_business_management`). Le jeton d'essai expire vite.
3. Dans Render, renseignez :
   - `WHATSAPP_TOKEN` : le jeton permanent
   - `WHATSAPP_PHONE_ID` : l'identifiant du numéro (pas le numéro lui-même)
   - `WHATSAPP_WABA_ID` : l'identifiant du compte WhatsApp Business
   - `WHATSAPP_APP_SECRET` : la clé secrète de l'application
4. Dans le Shell de Render : `python -m app.cli modeles-whatsapp`. Les deux modèles, `flotte_rappel` et `flotte_alerte`, partent en validation chez Meta. Rien ne peut être envoyé avant leur approbation.
5. Dans la configuration du webhook Meta : adresse `https://votre-adresse/whatsapp/retour`, jeton de vérification = valeur de `WHATSAPP_VERIFY_TOKEN` dans Render, puis abonnez le champ `messages`. Sans cette étape, les réponses STOP ne sont pas prises en compte : n'activez pas les rappels clients avant.
6. Dans l'application : Réglages > WhatsApp de l'équipe, enregistrez, puis « Envoyer un WhatsApp de test ».
7. Activez les rappels aux clients, et sur la fiche de chaque client indiquez qu'il a donné son accord.

| Variable facultative | Effet |
|---|---|
| `WHATSAPP_QUOTA_MENSUEL` | messages par entreprise et par mois (500 par défaut) |
| `WHATSAPP_VERSION` | version de l'API Meta (`v26.0` par défaut), à relever quand Meta en retire une |
| `WHATSAPP_MODELE_RAPPEL`, `WHATSAPP_MODELE_ALERTE`, `WHATSAPP_LANGUE` | si vos modèles portent d'autres noms |

Un message « accepté » n'est pas forcément remis : les échecs signalés par Meta apparaissent dans le Journal.

## Dépannage

    python -m app.cli lien vous@exemple.fr   # nouveau lien de mot de passe, valable 24 h
    python -m app.cli rappels                # lance les rappels maintenant
    pip install pytest && python -m pytest   # tests

## Avant de vendre

À prévoir : pages légales relues par un juriste (l'IA transmet la fiche du véhicule et les photos à Anthropic), contrat de sous-traitance RGPD, sauvegardes vérifiées de la base, encaissement des abonnements.

## Page d'accueil et film

Le titre, la phrase, les contacts et les formules se changent dans la console, Page publique. Le film est dans `app/static/film/` : `film.mp4` (ordinateur) et `film-m.mp4` (téléphone tenu droit). Pour le remplacer, gardez les mêmes noms, sans oublier `affiche.webp` et `affiche-m.webp`, les images montrées pendant le chargement.
