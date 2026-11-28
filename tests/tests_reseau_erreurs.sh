#!/usr/bin/env bash
# Erreurs réseau courantes (grille critériée) : port déjà utilisé, paramètres invalides,
# port fermé, DNS non résolu, serveur qui ne répond plus. Le serveur doit tourner sur 5000.
# Usage : ./tests/tests_reseau_erreurs.sh
cd "$(dirname "$0")/.."
OK=0; KO=0
pass() { echo "PASS  $1"; OK=$((OK+1)); }
fail() { echo "FAIL  $1  ($2)"; KO=$((KO+1)); }
CLIENT="python3 python/client_bibliotheque.py"

echo "== Serveur"
SORTIE=$(timeout 20 ./scripts/run_serveur.sh 2>&1)
echo "$SORTIE" | grep -q "Impossible d'ouvrir le port 5000" && pass "E1 bind : port 5000 déjà utilisé -> message explicite" || fail "E1" "$(echo "$SORTIE" | tail -1)"
SORTIE=$(PORT_SERVEUR=abc timeout 20 ./scripts/run_serveur.sh 2>&1)
echo "$SORTIE" | grep -q "Paramètre invalide : PORT_SERVEUR" && pass "E2 PORT_SERVEUR=abc -> message explicite" || fail "E2" "$(echo "$SORTIE" | tail -1)"
SORTIE=$(ADRESSE_ECOUTE=hote-inexistant.invalid PORT_SERVEUR=5010 timeout 20 ./scripts/run_serveur.sh 2>&1)
echo "$SORTIE" | grep -q "Adresse d'écoute introuvable" && pass "E3 ADRESSE_ECOUTE introuvable -> message explicite" || fail "E3" "$(echo "$SORTIE" | tail -1)"

echo "== Client"
SORTIE=$(timeout 20 $CLIENT localhost 5999 < /dev/null 2>&1)
echo "$SORTIE" | grep -q "aucun serveur n'écoute sur localhost:5999" && pass "E4 port fermé -> connexion refusée expliquée" || fail "E4" "$(echo "$SORTIE" | tail -1)"
SORTIE=$($CLIENT localhost abc < /dev/null 2>&1)
echo "$SORTIE" | grep -q "Port invalide" && pass "E5 port non numérique -> message explicite" || fail "E5" "$(echo "$SORTIE" | tail -1)"
SORTIE=$(timeout 20 $CLIENT hote-inexistant.invalid < /dev/null 2>&1)
echo "$SORTIE" | grep -q "DNS non résolu" && pass "E6 nom d'hôte introuvable -> message explicite" || fail "E6" "$(echo "$SORTIE" | tail -1)"

# E7 : faux serveur (netcat) qui répond à HELLO puis se tait
RECU=$(mktemp)
( sleep 1; printf 'HELLO_OK|Laurent|Thomas\n'; sleep 15 ) | timeout 17 nc -l 5003 > "$RECU" &
sleep 0.5
SORTIE=$( ( printf '2\n'; sleep 1; printf '2\n2\nEX004\n'; sleep 12; printf '4\n' ) | timeout 16 $CLIENT localhost 5003 2>&1 )
wait
if echo "$SORTIE" | grep -q "ne répond pas après" && [ "$(grep -c '^PRET' "$RECU")" = "1" ]; then
  pass "E7 serveur muet : abandon après 10 s, le prêt n'est pas renvoyé"
else
  fail "E7" "comportement inattendu"
fi
rm -f "$RECU"

echo
echo "Résultat : $OK réussi(s), $KO échec(s)"
[ "$KO" -eq 0 ]
