#!/usr/bin/env bash
# Détruit tout : cluster, application, relais, réseau, images construites et clé d'accès au cluster.
# L'application vit entièrement dans le cluster : elle disparaît avec lui, son état OpenTofu aussi.
# --outils : supprime aussi OpenTofu, kubectl et les fournisseurs téléchargés (.outils/).
set -euo pipefail
R="$(cd "$(dirname "$0")/.." && pwd)"
"$R/infra/outils.sh"
"$R/infra/tofu.sh" -chdir="$R/infra/cluster" init -input=false -no-color >/dev/null
"$R/infra/tofu.sh" -chdir="$R/infra/cluster" destroy -auto-approve -input=false -no-color -var modele=faux | grep -E '^(Destroy|Error)'
rm -f "$R"/infra/application/terraform.tfstate*
RESTE="$(docker ps -aq --filter name=^essai-k8s-; docker network ls -q --filter name=^essai-k8s-; docker images -q 'essai-k8s-*')"
[ -z "$RESTE" ] || { echo "ÉCHEC : il reste des objets essai-k8s-*" >&2; exit 1; }
rm -f "$R"/infra/cluster/terraform.tfstate*
if [ "${1:-}" = --outils ]; then rm -rf "$R/.outils" "$R"/infra/{cluster,application}/.terraform; fi
echo "Il ne reste rien."
