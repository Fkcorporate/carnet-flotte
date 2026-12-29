"""Fiche technique complète : une seule liste sert au formulaire, à la carte d'identité, à l'import et à l'export.

Champ : (clé, libellé, genre, unité, motif de colonne à l'import). Genre : texte, nombre, date, ou la liste des choix.
"""
PNEUS = ["Route", "Toutes saisons", "Été", "Hiver", "Tout-terrain (AT)", "Boue (MT)", "Renforcé, charge lourde (C)", "Lisse ou travaux publics", "Autre"]
GROUPES = [
    ("moteur", "Moteur et technique", [
        ("moteur", "N° de moteur", "texte", "", r"(n|no|num|numero).*moteur"), ("version", "Version ou finition", "texte", "", r"finition|version"),
        ("cylindree", "Cylindrée", "nombre", "cm³", r"cylindree"), ("cv", "Puissance fiscale", "nombre", "CV", r"puissance.*(fiscal|adm)|chevaux fiscaux"),
        ("puissance", "Puissance moteur", "nombre", "ch", r"puissance"), ("boite", "Boîte de vitesses", ["Manuelle", "Automatique"], "", r"boite|transmission"),
        ("traction", "Roues motrices", ["Avant", "Arrière", "4 roues motrices"], "", r"motrice|traction"), ("carrosserie", "Carrosserie", "texte", "", r"carrosserie"),
        ("places", "Places assises", "nombre", "", r"places"), ("portes", "Portes", "nombre", "", r"portes"), ("norme", "Norme antipollution", "texte", "", r"antipollution|norme euro")]),
    ("poids", "Poids et dimensions", [
        ("ptac", "PTAC (poids total autorisé)", "nombre", "kg", r"ptac|poids total"), ("pvide", "Poids à vide", "nombre", "kg", r"vide$"), ("charge", "Charge utile", "nombre", "kg", r"charge utile"),
        ("essieux", "Nombre d'essieux", "nombre", "", r"essieu"), ("longueur", "Longueur", "nombre", "m", r"longueur"), ("largeur", "Largeur", "nombre", "m", r"largeur"), ("hauteur", "Hauteur", "nombre", "m", r"hauteur"), ("volume", "Volume de chargement", "nombre", "m³", r"volume")]),
    ("pneus", "Pneus recommandés", [
        ("pneuAv", "Dimension avant", "texte", "", r"(dimension|taille|pneu).*avant$"), ("pneuAr", "Dimension arrière", "texte", "", r"(dimension|taille|pneu).*arriere$"),
        ("pneuType", "Type de pneu", PNEUS, "", r"type.*pneu"), ("pressAv", "Pression avant", "nombre", "bar", r"pression.*avant"), ("pressAr", "Pression arrière", "nombre", "bar", r"pression.*arriere")]),
    ("fluides", "Huile, batterie et filtres", [
        ("huile", "Huile moteur", "texte", "", r"huile$|type.*huile"), ("huileL", "Quantité d'huile", "nombre", "L", r"(quantite|litres).*huile"), ("batterie", "Batterie, référence", "texte", "", r"^(la )?batterie|ref.*batterie"), ("batterieDate", "Batterie posée le", "date", "", r"date.*batterie"),
        ("filtreH", "Filtre à huile, référence", "texte", "", ""), ("filtreA", "Filtre à air, référence", "texte", "", ""), ("filtreC", "Filtre à carburant, référence", "texte", "", ""), ("plaquettes", "Plaquettes, référence", "texte", "", ""), ("courroie", "Distribution, référence", "texte", "", "")]),
    ("achat", "Achat et financement", [
        ("etatAchat", "État à l'achat", ["Neuf", "Occasion"], "", r"etat.*achat|neuf.*occasion"), ("fournisseur", "Vendeur ou concessionnaire", "texte", "", r"vendeur|concession|fournisseur"), ("facture", "N° de facture d'achat", "texte", "", r"facture"), ("kmAchat", "Kilométrage à l'achat", "nombre", "km", ""),
        ("douane", "N° de dédouanement", "texte", "", r"douane"), ("finMode", "Financement", ["Comptant", "Crédit", "Crédit-bail", "Location longue durée", "Don ou dotation"], "", r"financement"), ("finOrg", "Banque ou organisme", "texte", "", r"banque|organisme"),
        ("mensualite", "Mensualité", "argent", "", r"mensualite|loyer"), ("finFin", "Fin du financement", "date", "", ""), ("garantieFin", "Fin de garantie", "date", "", r"garantie"), ("garantieKm", "Garantie jusqu'à", "nombre", "km", "")]),
    ("assurance", "Assurance", [
        ("assureur", "Compagnie d'assurance", "texte", "", r"assureur|compagnie"), ("police", "N° de police", "texte", "", r"police"), ("garanties", "Formule", ["Au tiers", "Tiers étendu", "Tous risques"], "", ""),
        ("prime", "Prime annuelle", "argent", "", r"prime"), ("franchise", "Franchise", "argent", "", r"franchise"), ("assistance", "Téléphone d'assistance", "texte", "", r"assistance")]),
    ("admin", "Administratif", [
        ("interne", "N° de parc ou code interne", "texte", "", r"code interne|numero de parc|n de parc"), ("titulaire", "Titulaire de la carte grise", "texte", "", r"titulaire"), ("carteGriseDate", "Carte grise établie le", "date", "", r"date.*carte grise"),
        ("circulation", "Première mise en circulation", "date", "", r"premiere.*circulation"), ("anciennePlaque", "Ancienne plaque", "texte", "", r"ancien.*(plaque|immat)"), ("pays", "Pays d'immatriculation", "texte", "", r"\bpays\b"),
        ("service", "Service ou direction", "texte", "", r"^(le )?service$|direction|departement"), ("usage", "Usage", "texte", "", r"usage")]),
    ("bord", "Clés, badges et boîtiers", [
        ("cles", "Nombre de clés", "nombre", "", r"\bcles?\b"), ("cleRef", "N° de clé", "texte", "", ""), ("carteCarb", "Carte carburant, référence", "texte", "", r"carte.*carburant"), ("badge", "Badge de péage", "texte", "", r"badge|telepeage"),
        ("boitier", "N° du boîtier GPS", "texte", "", r"gps|boitier"), ("sim", "N° de la carte SIM du boîtier", "texte", "", r"\bsim\b"), ("alarme", "Alarme ou antivol", "texte", "", r"alarme|antivol")]),
]
CHAMPS = {c[0]: c for _, _, l in GROUPES for c in l}
# un conducteur a besoin des pneus, de l'assurance et de l'assistance, pas des prix ni du financement
RESERVES = {c[0] for g, _, l in GROUPES if g == "achat" for c in l} | {"prime", "cleRef"}
publique = [{"k": k, "t": t, "c": [{"k": c[0], "l": c[1], "g": c[2], "u": c[3]} for c in l]} for k, t, l in GROUPES]


def texte(c, x, argent, fr):
    """Valeur lisible d'un champ."""
    if x in (None, ""):
        return ""
    if c[2] == "date":
        return fr(x)
    if c[2] == "argent":
        return argent(x)
    if c[2] == "nombre":
        return f"{x:,.10g}".replace(",", "\u202f").replace(".", ",") + (f"\u00a0{c[3]}" if c[3] else "")
    return str(x)
