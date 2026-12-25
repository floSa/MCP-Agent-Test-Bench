#!/usr/bin/env bash
# Crée tout, ou met à jour ce qui a changé : outils, cluster, images, application.
#   infra/creer.sh           avec le vrai modèle (LLM-Service démarré, clé LLM_API_KEY dans .env)
#   infra/creer.sh --faux    avec un modèle scripté, sans LLM-Service (essais)
# Options d'OpenTofu pour l'application, après : infra/creer.sh --faux -var copies=3
set -euo pipefail
R="$(cd "$(dirname "$0")/.." && pwd)"; T="$R/infra/tofu.sh"
MODELE=central
if [ "${1:-}" = --faux ]; then MODELE=faux; shift; fi

if [ "$MODELE" = faux ]; then CLE=cle-du-faux-modele
else
  CLE="$(sed -n 's/^LLM_API_KEY=//p' "$R/.env" 2>/dev/null | tail -1)"
  [ -n "$CLE" ] || { echo "ÉCHEC : LLM_API_KEY absente de .env (voir docs/kubernetes/mode-d-emploi.md)" >&2; exit 1; }
  docker network inspect llm-net >/dev/null 2>&1 || { echo "ÉCHEC : LLM-Service n'est pas démarré (réseau llm-net absent)" >&2; exit 1; }
fi
# La clé passe par l'environnement, jamais par la ligne de commande (visible dans la liste des processus).
export TF_VAR_cle_modele="$CLE"
TF_VAR_revision_cle=$((16#$(printf %s "$CLE" | sha256sum | cut -c1-8))); export TF_VAR_revision_cle

"$R/infra/outils.sh"
for etage in cluster application; do
  "$T" -chdir="$R/infra/$etage" init -input=false -no-color >/dev/null
done
"$T" -chdir="$R/infra/cluster" apply -auto-approve -input=false -no-color -compact-warnings -var "modele=$MODELE" | grep -E '^(Apply|Error|Plan)|(Creation|Modifications|Destruction) complete'
"$T" -chdir="$R/infra/application" apply -auto-approve -input=false -no-color -compact-warnings "$@" | grep -E '^(Apply|Error|Plan)|(Creation|Modifications|Destruction) complete'
echo
echo "Interface : http://127.0.0.1:18600"
echo "Agent     : http://127.0.0.1:18601/docs"
echo "Modèle    : $MODELE"
