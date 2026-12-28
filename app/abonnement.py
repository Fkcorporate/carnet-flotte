"""Contrats et échéances d'abonnement des entreprises clientes."""
import logging
import os
from datetime import date, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from . import courriels, offre, push, site
from .models import Contrat, Formule, Offre, Org, Super, User
from .rappels import _tenter
from .regles import plus_mois

log = logging.getLogger(__name__)


def ligne_offre(s, org_id):
    of = s.get(Offre, org_id)
    if not of:
        of = Offre(org_id=org_id, actif=True, sans=[], note="")
        s.add(of)
    return of


def appliquer(s, org_id, f, periode, prix=None, essai=15):
    """Donne à l'entreprise les limites de la formule. La date de fin ne change que pour un essai."""
    of = ligne_offre(s, org_id)
    of.max_vehicules, of.sans, of.actif = f.max_vehicules, [m for m in offre.MODULES if m not in (f.modules or [])], True
    if periode == "essai":
        of.jusqua = date.today() + timedelta(days=essai)
    s.merge(Contrat(org_id=org_id, formule_id=f.id, periode=periode, prix=prix if prix is not None else f.annuel if periode == "an" else f.mensuel if periode == "mois" else None))


def periode_payee(of, mois):
    """La période payée suit la période en cours, sans jour perdu."""
    debut = of.jusqua + timedelta(days=1) if of.jusqua and of.jusqua >= date.today() else date.today()
    return debut, plus_mois(debut, mois) - timedelta(days=1)


def rappeler(moteur, auj=None):
    """Prévient l'administrateur du client et le propriétaire, 15 jours avant, 5 jours avant, puis à la fin."""
    auj, total = auj or date.today(), 0
    base = (os.getenv("BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").rstrip("/")
    with Session(moteur, expire_on_commit=False) as s:
        si, sup = site.lire(s), s.scalars(select(User).join(Super, Super.user_id == User.id).where(User.actif)).all()
        miens = {u.org_id for u in sup}
        contact = " ou ".join(x for x in (si["email"], si["tel"]) if x)
        for of, org in s.execute(select(Offre, Org).join(Org, Org.id == Offre.org_id).where(Offre.actif, Offre.jusqua.isnot(None))).all():
            n = (of.jusqua - auj).days
            etape = "fin" if -3 <= n < 0 else "5" if 0 <= n <= 5 else "15" if 5 < n <= 15 else None
            if not etape or org.id in miens:
                continue
            quand = f"s'est terminé le {of.jusqua:%d/%m/%Y}" if n < 0 else f"se termine le {of.jusqua:%d/%m/%Y}"
            item = [({"id": "abo", "name": "Abonnement"}, f"{of.jusqua}|{etape}", quand)]
            for u in s.scalars(select(User).where(User.org_id == org.id, User.role == "admin", User.actif)).all():
                if courriels.actif():
                    t = f"Bonjour {u.nom},\n\nVotre abonnement {quand}." + (" L'accès est suspendu, vos données sont conservées." if n < 0 else " Pour continuer sans coupure, pensez à le renouveler.") + (f"\n\nContact : {contact}" if contact else "") + f"\n\n{si['marque']}"
                    total += _tenter(s, org, f"abo{u.id}", item, lambda p: courriels.envoyer(u.email, "Votre abonnement", t, si["marque"]))
                if a := push.abonnes(s, [u.id]):
                    total += _tenter(s, org, f"abop{u.id}", item, lambda p: push.envoyer(s, a, "Votre abonnement", f"Il {quand}.", "/") > 0)
            for u in sup:
                if courriels.actif():
                    total += _tenter(s, org, f"abos{u.id}", item, lambda p: courriels.envoyer(u.email, f"Abonnement de {org.nom}", f"L'abonnement de {org.nom} {quand}.\n\n{base}/super/clients/{org.id}", si["marque"]))
                if a := push.abonnes(s, [u.id]):
                    total += _tenter(s, org, f"abosp{u.id}", item, lambda p: push.envoyer(s, a, org.nom, f"Son abonnement {quand}.", f"/super/clients/{org.id}") > 0)
    return total


def pour_client(s, org_id):
    """Ce que l'administrateur d'une entreprise voit de son abonnement."""
    of, c = offre.lire(s, org_id), s.get(Contrat, org_id)
    f = s.get(Formule, c.formule_id) if c and c.formule_id else None
    si = site.lire(s)
    return {"formule": f.nom if f else "", "essai": bool(c and c.periode == "essai"), "jusqua": of.jusqua.isoformat() if of.jusqua else "", "max": of.max_vehicules, "email": si["email"], "tel": si["tel"], "whatsapp": si["whatsapp"]}
