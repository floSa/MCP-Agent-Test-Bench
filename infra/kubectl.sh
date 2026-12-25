#!/usr/bin/env bash
# Lance le kubectl du projet sur le cluster d'essai, jamais sur un autre : ~/.kube/config n'est ni lu ni modifié,
# et le cache de kubectl reste dans .outils/ (sinon il crée un dossier ~/.kube).
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec "$R/.outils/kubectl" --kubeconfig "$R/.outils/kubeconfig" --cache-dir "$R/.outils/cache-kubectl" "$@"
