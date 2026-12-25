#!/usr/bin/env bash
# Lance l'OpenTofu du projet (.outils/). Les fournisseurs téléchargés sont partagés entre les deux dossiers.
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export TF_PLUGIN_CACHE_DIR="$R/.outils/fournisseurs"
exec "$R/.outils/tofu" "$@"
