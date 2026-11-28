#!/usr/bin/env python3
"""Client réseau (poste du comptoir) de la bibliothèque universitaire.

Utilisation : python3 python/client_bibliotheque.py [hote] [port] [-v]
              (défaut : localhost 5000 ; -v affiche les traces réseau pour le débogage)
Protocole texte sur TCP : une ligne = COMMANDE|champ|champ ... (voir le rapport).
"""
import argparse
import errno
import socket
import sys
import time

DELAI = 10          # secondes d'attente maximale d'une réponse
ESSAIS = 3          # tentatives de (re)connexion
ECHECS_HELLO_MAX = 3  # identiques au serveur : il ferme la connexion après 3 refus
HOTE, PORT, TRACES = "localhost", 5000, False

ERREURS = {
    "E01": "identifiant de bibliothécaire inconnu",
    "E02": "poste non identifié (HELLO requis)",
    "E03": "message invalide",
    "E10": "adhérent inconnu",
    "E11": "adhérent inactif (non autorisé à emprunter)",
    "E12": "amende impayée : prêt refusé",
    "E13": "exemplaire inconnu",
    "E14": "exemplaire indisponible (déjà emprunté, abîmé ou perdu)",
    "E15": "aucun emprunt en cours pour cet exemplaire",
    "E16": "exemplaire réservé par un autre adhérent",
    "E99": "erreur interne du serveur (base de données)",
}


def trace(texte):
    """Trace de débogage (option -v), sur la sortie d'erreur pour ne pas gêner l'affichage."""
    if TRACES:
        print(time.strftime("%H:%M:%S") + " [client] " + texte, file=sys.stderr, flush=True)


def lire_arguments(argv):
    global HOTE, PORT, TRACES
    ap = argparse.ArgumentParser(description="Client du comptoir de la bibliothèque universitaire")
    ap.add_argument("hote", nargs="?", default="localhost", help="adresse IP ou nom du serveur (défaut : localhost)")
    ap.add_argument("port", nargs="?", default="5000", help="port TCP du serveur (défaut : 5000)")
    ap.add_argument("-v", "--verbose", action="store_true", help="affiche les traces réseau")
    a = ap.parse_args(argv)
    if not a.port.isdigit() or not 1 <= int(a.port) <= 65535:
        print(f"Port invalide : « {a.port} » (entier entre 1 et 65535 attendu).")
        sys.exit(2)
    HOTE, PORT, TRACES = a.hote, int(a.port), a.verbose


def expliquer(e):
    """Message explicite pour les erreurs réseau courantes."""
    if isinstance(e, socket.gaierror):
        return f"nom d'hôte « {HOTE} » introuvable (DNS non résolu)"
    if isinstance(e, ConnectionRefusedError):
        return f"connexion refusée : aucun serveur n'écoute sur {HOTE}:{PORT} (serveur arrêté ou mauvais port ?)"
    if isinstance(e, socket.timeout):
        return f"{HOTE}:{PORT} ne répond pas (délai de {DELAI} s dépassé)"
    if isinstance(e, OSError) and e.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH):
        return f"hôte {HOTE} injoignable (réseau inaccessible)"
    if isinstance(e, (ConnectionResetError, BrokenPipeError)):
        return "connexion coupée par le serveur"
    return str(e)


class Connexion:
    def __init__(self):
        self.sock = None
        self.f = None
        self.id_biblio = None   # mémorisé pour se ré-identifier après une coupure

    def ouvrir(self):
        for essai in range(1, ESSAIS + 1):
            try:
                trace(f"connexion TCP vers {HOTE}:{PORT} (essai {essai}/{ESSAIS})")
                self.sock = socket.create_connection((HOTE, PORT), timeout=DELAI)
                self.f = self.sock.makefile("rw", encoding="utf-8", newline="\n")
                trace(f"connecté : {self.sock.getsockname()[0]}:{self.sock.getsockname()[1]} -> {HOTE}:{PORT}")
                return True
            except OSError as e:
                print(f"  {expliquer(e)} - essai {essai}/{ESSAIS}")
                trace(f"échec de connexion : {type(e).__name__} {e}")
                if isinstance(e, socket.gaierror):
                    return False        # un nom introuvable ne se corrigera pas en réessayant
                time.sleep(2)
        return False

    def fermer(self):
        if self.sock is not None:
            trace("fermeture de la connexion")
        for obj in (self.f, self.sock):
            try:
                if obj:
                    obj.close()
            except OSError:
                pass
        self.f = self.sock = None

    def _echange(self, msg):
        if self.f is None:
            raise ConnectionError("pas de connexion ouverte")
        trace("> " + msg)
        self.f.write(msg + "\n")
        self.f.flush()
        rep = self.f.readline()
        if rep == "":
            trace("le serveur a fermé la connexion")
            raise ConnectionError("le serveur a fermé la connexion")
        trace("< " + rep.rstrip("\n"))
        return rep.rstrip("\n")

    def _reprendre(self, msg):
        """Rouvre la connexion, ré-identifie le poste puis renvoie msg."""
        self.fermer()
        if not self.ouvrir():
            raise ConnectionError("serveur injoignable")
        if self.id_biblio is not None and not msg.startswith("HELLO"):
            rep = self._echange(f"HELLO|{self.id_biblio}")
            if not rep.startswith("HELLO_OK"):
                raise ConnectionError("ré-identification refusée")
        return self._echange(msg)

    def envoyer(self, msg):
        """Envoie un message et renvoie la réponse (None si le serveur ne répond pas à temps).
        Se reconnecte et se ré-identifie si la connexion a été perdue."""
        try:
            if self.f is None:          # connexion fermée après un serveur muet : on en rouvre une
                return self._reprendre(msg)
            try:
                rep = self._echange(msg)
            except socket.timeout:
                raise
            except (OSError, ConnectionError) as e:
                print(f"  connexion perdue ({expliquer(e)}) : reconnexion...")
                return self._reprendre(msg)
            if rep == "TIMEOUT":
                # le serveur a fermé pour inactivité AVANT de lire msg : msg n'a pas été traité,
                # on peut donc le renvoyer sans risque de doublon sur une nouvelle connexion
                print("  connexion fermée par le serveur (inactivité) : reconnexion...")
                return self._reprendre(msg)
            return rep
        except socket.timeout:
            # Serveur trop lent : on ne renvoie PAS le message (un prêt a pu être enregistré entre-temps).
            # On ferme la connexion pour qu'une réponse tardive ne soit pas prise pour celle de la commande suivante.
            print(f"  le serveur ne répond pas après {DELAI} s : opération abandonnée.")
            print("  Elle a peut-être été enregistrée : vérifiez (consultation) avant de recommencer.")
            trace(f"aucune réponse à « {msg} » en {DELAI} s")
            self.fermer()
            return None


def erreur(code):
    return f"{code} - {ERREURS.get(code, 'erreur inconnue')}"


def saisir_entier(invite):
    v = input(invite).strip()
    return v if v.isdigit() and len(v) <= 9 else None


def saisir_code(invite):
    v = input(invite).strip().upper()
    return v if v.startswith("EX") and v[2:].isdigit() and 3 <= len(v[2:]) <= 10 else None


# nombre de champs attendus pour chaque réponse positive (protection contre une réponse tronquée)
NB_CHAMPS = {"HELLO_OK": 3, "ADH_OK": 6, "PRET_OK": 4, "RETOUR_OK": 5}


def bien_formee(p):
    return len(p) == NB_CHAMPS.get(p[0], len(p))


def afficher(rep):
    if rep is None:             # serveur muet : déjà signalé
        return
    p = rep.split("|")
    t = p[0]
    if not bien_formee(p):
        print("  Réponse mal formée du serveur : " + rep)
    elif t == "ADH_OK":
        print(f"  Adhérent : {p[1]} {p[2]} ({p[3]}) - {p[4]} emprunt(s) en cours - amendes impayées : {p[5]} EUR")
    elif t == "PRET_OK":
        print(f"  Prêt n°{p[1]} enregistré - retour prévu le {p[2]}" + (" - réservation honorée" if p[3] == "1" else ""))
    elif t == "RETOUR_OK":
        if not p[2].isdigit():
            print("  Réponse mal formée du serveur : " + rep)
            return
        txt = f"  Retour de l'emprunt n°{p[1]} enregistré"
        if int(p[2]) > 0:
            txt += f" - retard de {p[2]} jour(s), amende de {p[3]} EUR"
        if p[4] == "1":
            txt += " - une réservation attend ce livre : mettre l'exemplaire de côté"
        print(txt)
    elif t.endswith("_KO") or t == "ERR":
        print("  Refus : " + erreur(p[1] if len(p) > 1 else "?"))
    elif t == "TIMEOUT":
        print("  Le serveur a fermé la connexion (inactivité)")
    else:
        print("  Réponse inattendue : " + rep)


def identifier(c):
    """Identification du poste (HELLO). Renvoie True si le serveur a reconnu le bibliothécaire."""
    for _ in range(ECHECS_HELLO_MAX):
        ident = saisir_entier("Identifiant du bibliothécaire : ")
        if ident is None:
            print("  identifiant invalide (entier attendu)")
            continue
        rep = c.envoyer(f"HELLO|{ident}")
        if rep is None:
            continue
        p = rep.split("|")
        if p[0] == "HELLO_OK" and bien_formee(p):
            c.id_biblio = int(ident)
            print(f"Bonjour {p[1]} {p[2]}.")
            return True
        print("  Refus : " + erreur(p[1] if len(p) > 1 else "?"))
    print("Trop d'essais d'identification : fin du programme.")
    return False


def main():
    lire_arguments(sys.argv[1:])
    c = Connexion()
    if not c.ouvrir():
        print("Serveur injoignable.")
        return 1
    try:
        # 1. identification du poste : sans bibliothécaire reconnu, inutile de continuer
        if not identifier(c):
            return 1
        # 2. menu
        while True:
            print("\n1) Consulter un adhérent  2) Enregistrer un prêt  3) Enregistrer un retour  4) Quitter")
            choix = input("> ").strip()
            msg = None
            if choix == "1":
                a = saisir_entier("  n° adhérent : ")
                msg = f"ADH|{a}" if a else None
            elif choix == "2":
                a = saisir_entier("  n° adhérent : ")
                e = saisir_code("  code exemplaire (ex. EX004) : ")
                msg = f"PRET|{a}|{e}" if a and e else None
            elif choix == "3":
                e = saisir_code("  code exemplaire (ex. EX001) : ")
                msg = f"RETOUR|{e}" if e else None
            elif choix == "4":
                if c.f is None:         # plus de connexion ouverte : inutile d'en rouvrir une pour dire au revoir
                    print("  fin du programme")
                    return 0
                print("  " + (c.envoyer("QUIT") or "fermeture sans réponse du serveur"))
                return 0
            else:
                print("  choix invalide")
                continue
            if msg is None:
                print("  saisie invalide, rien n'est envoyé")
                continue
            afficher(c.envoyer(msg))
    except ConnectionError as e:
        print(f"Erreur : {e}")
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nInterruption : fermeture de la connexion.")
        try:
            if c.f is not None:
                c._echange("QUIT")   # pas de reconnexion juste pour dire au revoir
        except (OSError, ConnectionError):
            pass
        return 0
    finally:
        c.fermer()


if __name__ == "__main__":
    sys.exit(main())
