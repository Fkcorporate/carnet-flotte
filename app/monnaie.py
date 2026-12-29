"""Monnaies proposées. Changer de monnaie change l'affichage, jamais les montants enregistrés."""
# code : (symbole, décimales, nom)
DEVISES = {"XOF": ("FCFA", 0, "Franc CFA (Afrique de l'Ouest)"), "XAF": ("FCFA", 0, "Franc CFA (Afrique centrale)"), "GNF": ("GNF", 0, "Franc guinéen"), "CDF": ("FC", 0, "Franc congolais"),
           "MAD": ("DH", 2, "Dirham marocain"), "TND": ("DT", 3, "Dinar tunisien"), "DZD": ("DA", 2, "Dinar algérien"), "EUR": ("€", 2, "Euro"), "USD": ("$", 2, "Dollar américain")}
DEFAUT = "XOF"
symbole = lambda cur: DEVISES.get(cur, DEVISES[DEFAUT])[0]
decimales = lambda cur: DEVISES.get(cur, DEVISES[DEFAUT])[1]
valide = lambda cur: cur if cur in DEVISES else DEFAUT


def argent(cur):
    def f(n):
        if n is None:
            return "–"
        return f"{n:,.{decimales(cur)}f}".replace(",", "\u202f").replace(".", ",") + "\u00a0" + symbole(cur)
    return f
