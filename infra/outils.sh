#!/usr/bin/env bash
# Télécharge OpenTofu et kubectl dans .outils/ (ignoré par git), depuis leurs sites officiels,
# et vérifie signature et sommes de contrôle. Rien n'est installé sur le système.
set -euo pipefail
R="$(cd "$(dirname "$0")/.." && pwd)"; . "$R/infra/versions.env"
O="$R/.outils"; mkdir -p "$O/fournisseurs"
[ "$(cat "$O/versions" 2>/dev/null)" = "$TOFU $KUBECTL" ] && exit 0
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT; cd "$T"

# OpenTofu : somme de contrôle signée par la clé publiée sur get.opentofu.org
CLE=E3E6E43D84CB852EADB0051D0C0AF313E5FD9F80
A="tofu_${TOFU}_linux_amd64.tar.gz"; S="tofu_${TOFU}_SHA256SUMS"
for f in "$A" "$S" "$S.gpgsig"; do
  curl -fsSLO "https://github.com/opentofu/opentofu/releases/download/v$TOFU/$f"
done
curl -fsSLO https://get.opentofu.org/opentofu.gpg
mkdir -m 700 gpg
gpg --homedir gpg --quiet --import opentofu.gpg 2>/dev/null
gpg --homedir gpg --status-fd 1 --verify "$S.gpgsig" "$S" 2>/dev/null | grep -q "VALIDSIG $CLE" \
  || { echo "ÉCHEC : signature d'OpenTofu invalide" >&2; exit 1; }
sha256sum --ignore-missing -c "$S"
tar -xzf "$A" -C "$O" tofu

# kubectl : somme de contrôle publiée par le projet Kubernetes
curl -fsSLO "https://dl.k8s.io/release/$KUBECTL/bin/linux/amd64/kubectl"
echo "$(curl -fsSL "https://dl.k8s.io/release/$KUBECTL/bin/linux/amd64/kubectl.sha256")  kubectl" | sha256sum -c -
install -m 755 kubectl "$O/kubectl"
echo "$TOFU $KUBECTL" > "$O/versions"
