#!/usr/bin/env python3
"""Sonde EXTÉRIEURE de l'agenda de réservation (rdv.corentin-lambert.com), lancée par GitHub Actions,
donc depuis un autre endroit que le serveur OVH : elle voit la panne même si le serveur entier est tombé.

Chaque minute pendant ~5 h 50 (une tâche GitHub dure 6 h au plus ; la suivante prend le relais) :
  1. la vraie page de réservation /r/soiree/sonde-externe : 200 et le titre « Ton appel de candidature » ;
  2. les créneaux /api/rdv/soiree/apercu : 200 et du JSON « jours » (la couche lit Cal.com et sa base) ;
  3. le https et le DNS (compris dans 1 et 2).
2 échecs d'affilée = Telegram + SMS à Corentin ; rappel Telegram toutes les 15 min ; « rétabli » au retour.
Zéro créneau visible après CRENEAUX_DES = un Telegram par heure (tout est peut-être réservé : à vérifier).
Le serveur redémarre lui-même ce qui tombe (gardien) ; cette sonde ne fait que prévenir.
Variables : TG_JETON, TG_SALON, FREE_USER, FREE_CLE (secrets du dépôt). TEST_PANNE=1 : sonde une adresse qui
n'existe pas, pour prouver que l'alerte part (messages marqués TEST).
"""
import json, os, time, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta

PARIS = timezone(timedelta(hours=1))
FIN_MISSION = datetime(2026, 12, 19, 12, 0, tzinfo=PARIS)
CRENEAUX_DES = datetime.fromisoformat(os.environ.get("CRENEAUX_DES") or "2026-12-15T20:00:00+01:00")
DUREE = int(os.environ.get("DUREE_S", str(5 * 3600 + 50 * 60)))
TEST = os.environ.get("TEST_PANNE") == "1"
BASE = "https://rdv.corentin-lambert.com"
PAGE = BASE + ("/r/projet-qui-n-existe-pas/sonde-test" if TEST else "/r/soiree/sonde-externe")
APERCU = BASE + "/api/rdv/soiree/apercu"
PREFIXE = "TEST de la sonde (rien n'est en panne) : " if TEST else ""


def lire(url, t=25):
    req = urllib.request.Request(url, headers={"User-Agent": "sonde-externe-agenda/1.0", "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=t) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return 0, str(e)[:120]


def controle():
    """Renvoie (souci ou None, nombre de créneaux ou None)."""
    code, corps = lire(PAGE)
    if code != 200:
        return "page de réservation : code %s %s" % (code, corps if code == 0 else ""), None
    if "Ton appel de candidature" not in corps:
        return "page de réservation : titre absent", None
    code, corps = lire(APERCU, 40)
    if code != 200:
        return "créneaux illisibles (code %s)" % code, None
    try:
        jours = json.loads(corps)["jours"]
    except Exception:
        return "créneaux : réponse illisible", None
    return None, sum(jours.values())


def telegram(texte):
    print("TELEGRAM :", texte, flush=True)
    j, s = os.environ.get("TG_JETON"), os.environ.get("TG_SALON")
    if j and s:
        try:
            urllib.request.urlopen("https://api.telegram.org/bot%s/sendMessage" % j,
                                   urllib.parse.urlencode({"chat_id": s, "text": texte}).encode(), timeout=20)
        except Exception as e:
            print("telegram impossible", e)


def sms(texte):
    print("SMS :", texte, flush=True)
    u, c = os.environ.get("FREE_USER"), os.environ.get("FREE_CLE")
    if u and c:
        try:
            urllib.request.urlopen("https://smsapi.free-mobile.fr/sendmsg?" + urllib.parse.urlencode(
                {"user": u, "pass": c, "msg": texte[:300]}), timeout=20)
        except Exception as e:
            print("sms impossible", e)


def main():
    debut = time.time()
    echecs, panne_depuis, dernier_rappel, dernier_zero = 0, None, 0, 0
    while time.time() - debut < DUREE and datetime.now(PARIS) < FIN_MISSION:
        t0 = time.time()
        souci, n = controle()
        maintenant = datetime.now(PARIS)
        print(maintenant.strftime("%d/%m %H:%M:%S"), souci or "ok (%s créneaux)" % n, flush=True)
        if souci:
            echecs += 1
            if echecs == 2:
                panne_depuis = time.time() - 60
                texte = PREFIXE + "AGENDA DE RÉSERVATION EN PANNE vu de l'extérieur (2 essais) : %s. Le serveur tente de se réparer seul. Si ça dure : bash lib/agenda-maison/incassable/bascule.sh secours" % souci
                telegram(texte); sms(texte); dernier_rappel = time.time()
            elif echecs > 2 and time.time() - dernier_rappel >= 15 * 60:
                telegram(PREFIXE + "Agenda toujours en panne depuis %d min : %s" % ((time.time() - panne_depuis) / 60, souci))
                dernier_rappel = time.time()
        else:
            if echecs >= 2:
                telegram(PREFIXE + "Agenda de réservation rétabli (vu de l'extérieur), panne de %d min." % ((time.time() - panne_depuis) / 60 + 1))
            echecs = 0
            if n == 0 and maintenant >= CRENEAUX_DES and time.time() - dernier_zero >= 3600:
                telegram("Agenda : la page répond mais AUCUN créneau n'est visible. Soit tout est réservé, soit Cal.com a perdu l'accès à l'agenda. À vérifier.")
                dernier_zero = time.time()
        if TEST and echecs >= 3:
            break
        time.sleep(max(1, 60 - (time.time() - t0)))


if __name__ == "__main__":
    main()
