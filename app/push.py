"""Notifications sur le téléphone (Web Push). Les clés se déduisent de SECRET_KEY : rien à configurer."""
import base64
import hashlib
import hmac
import json
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid
from pywebpush import WebPushException, webpush
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from .models import Abonnement, User

log = logging.getLogger(__name__)
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551  # ordre de la courbe P-256
# le serveur n'écrit qu'aux services de notification connus, jamais à une adresse choisie par un visiteur
HOTES = ("fcm.googleapis.com", "updates.push.services.mozilla.com", ".push.services.mozilla.com", ".push.apple.com", ".notify.windows.com")
_cle = None


def preparer(secret):
    global _cle
    n = int.from_bytes(hmac.new(secret.encode(), b"notifications", hashlib.sha512).digest(), "big") % (N - 1) + 1
    _cle = Vapid(ec.derive_private_key(n, ec.SECP256R1()))


def actif():
    if not _cle and os.getenv("SECRET_KEY"):
        preparer(os.environ["SECRET_KEY"])
    return bool(_cle)


def publique():
    b = _cle.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def valide(sub):
    try:
        u, k = urlparse(sub["endpoint"]), sub["keys"]
        h = u.hostname or ""
        dec = lambda x: len(base64.urlsafe_b64decode(x + "=" * (-len(x) % 4)))
        return u.scheme == "https" and u.port in (None, 443) and not u.username and len(sub["endpoint"]) < 1000 and any(h == x or x[0] == "." and h.endswith(x) for x in HOTES) and dec(k["p256dh"]) == 65 and dec(k["auth"]) == 16
    except Exception:
        return False


def abonnes(s, qui):
    """Abonnements des comptes actifs parmi ces identifiants."""
    return s.scalars(select(Abonnement).join(User, User.id == Abonnement.user_id).where(User.actif, User.id.in_(list(qui)))).all()


def _poster(sub, corps):
    """True : envoyé. None : l'appareil n'existe plus. False : échec passager."""
    site = (os.getenv("BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").rstrip("/")
    contact = f"mailto:{os.environ['CONTACT_EMAIL']}" if os.getenv("CONTACT_EMAIL") else site if site.startswith("https://") else "mailto:contact@example.com"
    try:
        webpush(sub, corps, vapid_private_key=_cle, vapid_claims={"sub": contact}, ttl=86400, timeout=10, headers={"Urgency": "normal"})
        return True
    except WebPushException as e:
        code = getattr(e.response, "status_code", None)
        if code in (404, 410):
            return None
        log.warning("Notification refusée (%s)", code)
    except Exception:
        log.exception("Notification non envoyée")
    return False


def envoyer(s, abos, titre, texte, url="/", tag=""):
    """Envoie à ces abonnements et oublie les appareils disparus. Renvoie le nombre d'envois réussis."""
    if not abos or not actif():
        return 0
    corps = json.dumps({"titre": titre[:80], "texte": texte[:240], "url": url, "tag": tag[:60]}, ensure_ascii=False)
    l = [(a.id, a.sub) for a in abos]
    with ThreadPoolExecutor(8) as p:
        r = list(p.map(lambda x: _poster(x[1], corps), l))
    morts = [i for (i, _), ok in zip(l, r) if ok is None]
    if morts:
        s.execute(delete(Abonnement).where(Abonnement.id.in_(morts)))
        s.commit()
    return sum(x is True for x in r)


def resume(pris, nom):
    """Une phrase courte à partir de lignes (véhicule, clé, texte)."""
    t = " ; ".join(f"{nom(v)}, {p}" for v, _, p in pris[:2])
    return t + (f" ; et {len(pris) - 2} autre{'s' if len(pris) > 3 else ''}" if len(pris) > 2 else "")


def pousser(db, qui, titre, texte, url):
    """Notifie les personnes de cette requête, sans faire attendre la réponse."""
    def f():
        with Session(db) as s:
            envoyer(s, abonnes(s, s.scalars(qui).all()), titre, texte, url)
    threading.Thread(target=f, daemon=True, name="push").start()
