#!/usr/bin/env bash
# Lance le kubectl du projet sur le cluster d'essai, jamais sur un autre : ~/.kube/config n'est ni lu ni modifié.
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec "$R/.outils/kubectl" --kubeconfig "$R/.outils/kubeconfig" "$@"
