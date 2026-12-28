"""Page publique : textes, prix, demandes de contact, pages légales et icône."""
import hashlib
import io
import os
import re
from flask import abort, g, redirect, render_template, request, url_for
from PIL import Image, ImageOps
from sqlalchemy import select
from . import offre
from .models import Demande, Formule, Media, Site
from .rapport import argent

DEFAUT = {"marque": "Carnet de flotte", "titre": "Vos véhicules suivis, du premier kilomètre à la revente",
          "accroche": "Révisions, papiers, conducteurs, pannes et coûts au même endroit, sur ordinateur et sur téléphone.",
          "email": "", "tel": "", "whatsapp": "", "devise": "XOF", "prix": "oui", "formulaire": "oui", "essai": 15, "essai_formule": None, "libre": "",
          "raison": "", "adresse": "", "immat": "", "mentions": "", "confidentialite": "", "cgv": ""}
PAGES = {"mentions-legales": ("mentions", "Mentions légales"), "confidentialite": ("confidentialite", "Confidentialité"), "conditions": ("cgv", "Conditions de vente")}
MODELES = {
    "mentions": """Éditeur
[Raison sociale ou nom et prénom], [forme juridique]
Adresse : [adresse complète]
Immatriculation : [numéro RCCM, SIREN ou équivalent]
Responsable de la publication : [nom et prénom]
Contact : [e-mail], [téléphone]

Hébergement
Render Services, Inc., [adresse de l'hébergeur, à recopier depuis son site]

Propriété
Les textes, dessins et le logiciel appartiennent à l'éditeur. Les données saisies par un client restent à ce client.""",
    "confidentialite": """Qui est responsable
[Raison sociale] édite l'outil. Chaque entreprise cliente décide des données qu'elle y saisit et reste responsable de l'information de ses salariés.

Données traitées
Comptes : nom, e-mail, rôle. Véhicules : immatriculation, entretiens, papiers, coûts. Remises : nom du conducteur, photos, signature. Si l'option est activée : position des véhicules, pendant les horaires choisis par l'entreprise.

Pourquoi et combien de temps
Pour fournir le service. Les positions sont effacées après 60 jours. Les autres données sont gardées pendant l'abonnement, puis supprimées dans un délai de [durée].

Avec qui
Hébergeur : Render, région [région]. E-mails : [prestataire]. Si les fonctions d'IA sont utilisées, les textes et photos envoyés sont traités par Anthropic. Si WhatsApp est activé, les messages passent par Meta. Aucune donnée n'est vendue.

Vos droits
Vous pouvez demander l'accès, la correction ou l'effacement de vos données à [e-mail]. Vous pouvez aussi saisir l'autorité compétente : [ARTCI, CNIL ou autre].""",
    "cgv": """Objet
[Raison sociale] donne accès, par internet, à un outil de suivi de véhicules.

Abonnement et prix
Les formules et prix sont ceux affichés le jour de la commande, en [monnaie], [hors taxes ou toutes taxes comprises]. L'abonnement est payable d'avance, par [moyens de paiement].

Durée et arrêt
L'abonnement dure la période payée. Le client peut l'arrêter en le signalant [délai] avant la fin. [Conditions de remboursement.]

Accès suspendu
Sans paiement à l'échéance, l'accès est suspendu. Les données restent disponibles pendant [durée] avant suppression.

Disponibilité et responsabilité
L'éditeur fait de son mieux pour assurer le service sans interruption. L'outil aide au suivi : le client reste responsable de l'entretien, de l'assurance et de la conformité de ses véhicules. [Limite de responsabilité.]

Droit applicable
[Droit applicable et tribunal compétent.]"""}


def lire(s):
    x = s.get(Site, "site")
    d = DEFAUT | (x.data if x else {})
    if not d["email"]:
        d["email"] = os.getenv("CONTACT_EMAIL", "")
    return d


def carre(b):
    """Transforme un logo en icônes carrées 192 et 512."""
    i = ImageOps.exif_transpose(Image.open(io.BytesIO(b)))
    if i.width * i.height > 30_000_000:
        raise ValueError
    i = i.convert("RGBA")
    coin, out = i.getpixel((0, 0)), {}
    for n in (192, 512):
        if i.width == i.height and coin[3] == 255:
            c = i.resize((n, n), Image.LANCZOS)
        else:
            k = n * .84 / max(i.size)
            j = i.resize((max(1, round(i.width * k)), max(1, round(i.height * k))), Image.LANCZOS)
            c = Image.new("RGBA", (n, n), coin if coin[3] == 255 else (255, 255, 255, 255))
            c.alpha_composite(j, ((n - j.width) // 2, (n - j.height) // 2))
        s = io.BytesIO()
        c.convert("RGB").save(s, "PNG")
        out[f"icone-{n}"] = s.getvalue()
    return out


def brancher(o):
    app, Refus = o.app, o.Refus

    def site():
        if "site" not in g:
            g.site = lire(g.s) if g.get("s") else dict(DEFAUT)
        return g.site

    def icone(n=192):
        if "icone" not in g:
            m = g.s.get(Media, "icone-192") if g.get("s") else None
            g.icone = hashlib.sha256(m.donnees).hexdigest()[:10] if m else ""
        return url_for("icone_servie", n=n, v=g.icone) if g.icone else url_for("static", filename=f"icone-{n}.png")

    def essai_libre():
        """Formule offerte à l'essai quand l'inscription est libre. Sans formule choisie, l'inscription reste fermée."""
        if "essai_libre" not in g:
            i = site()["essai_formule"] if site()["libre"] == "oui" or os.getenv("INSCRIPTION") == "ouverte" else None
            f = g.s.get(Formule, i) if i and g.get("s") else None
            g.essai_libre = f if f and not f.archivee else None
        return g.essai_libre

    app.jinja_env.globals.update(site=site, icone=icone, marque=lambda: site()["marque"], essai_libre=essai_libre)
    o.site, o.icone, o.essai_libre = site, icone, essai_libre

    @app.get("/icone-<int:n>.png")
    def icone_servie(n):
        m = g.s.get(Media, f"icone-{n}") or abort(404)
        return app.response_class(m.donnees, mimetype="image/png")

    def formules():
        return g.s.scalars(select(Formule).where(Formule.publique, Formule.archivee.is_(False)).order_by(Formule.ordre, Formule.id)).all()
    o.formules_publiques = formules

    @app.get("/accueil")
    def page_publique():
        return render_template("accueil.html", contact=site()["email"], formules=formules(), modules=offre.MODULES, argent=argent(site()["devise"]), pages=PAGES, merci="merci" in request.args)

    @app.get("/legal/<page>")
    def page_legale(page):
        k, titre = PAGES.get(page) or abort(404)
        if not site()[k]:
            abort(404)
        return render_template("legal.html", titre=titre, blocs=[[l for l in b.split("\n") if l.strip()] for b in re.split(r"\n\s*\n", site()[k].strip())])

    @app.post("/demande")
    def demander():
        if site()["formulaire"] != "oui":
            abort(404)
        f = lambda k, n=120: " ".join(request.form.get(k, "").split())[:n]
        if f("site"):  # champ invisible, rempli seulement par les robots
            return redirect("/accueil?merci=1#contact")
        o.freiner(f"dem:{request.remote_addr}", 5, 60)
        o.freiner("dem", 60, 60)
        nom, soc, tel, nb = f("nom"), f("societe"), f("tel", 40), f("vehicules", 7)
        if not nom or not soc:
            raise Refus("Indiquez votre nom et votre entreprise.")
        d = Demande(nom=nom, societe=soc, email=o.email_ok(request.form.get("email")), tel=tel, vehicules=int(nb) if nb.isdigit() else None, formule=f("formule", 60),
                    message=request.form.get("message", "").strip()[:1500])
        g.s.add(d)
        g.s.commit()
        o.alerter_console("demandes", f"Nouvelle demande : {soc}", f"{nom}{', ' + nb + ' véhicules' if d.vehicules else ''}{', formule ' + d.formule if d.formule else ''}\n{tel}\n{d.email}\n\n{d.message}", "/super/demandes")
        return redirect("/accueil?merci=1#contact")
