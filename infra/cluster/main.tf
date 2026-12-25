# Étage 1 : la machine Kubernetes (un conteneur k3s), le relais vers le modèle et les images du projet.
# Tout est nommé essai-k8s-* et publié sur 127.0.0.1 seulement.

locals {
  racine       = abspath("${path.module}/../..")
  passerelle   = "10.77.77.1"
  adresse_k3s  = "10.77.77.2"
  adresse_llm  = "10.77.77.3"
  adresse_faux = "10.77.77.4"
  kubeconfig   = "${local.racine}/.outils/kubeconfig"

  # Une image par dossier de code. L'étiquette est l'empreinte du contenu : changer le code change l'étiquette,
  # donc déclenche une mise à jour ; ne rien changer ne déclenche rien.
  dossiers = { agent = "agent", mcp = "mcp_servers", ui = "ui" }
  empreintes = {
    for nom, dossier in local.dossiers : nom => substr(sha256(join("", [
      for f in sort(fileset("${local.racine}/${dossier}", "**")) :
      "${f}:${filesha256("${local.racine}/${dossier}/${f}")}" if !strcontains(f, "__pycache__")
    ])), 0, 12)
  }
}

# --- Réseaux ---------------------------------------------------------------------------------------------

resource "docker_network" "essai" {
  name = "essai-k8s-net"
  ipam_config {
    subnet  = "10.77.77.0/24"
    gateway = local.passerelle
  }
}

# --- Relais vers le modèle : le seul conteneur posé à la fois sur le réseau du cluster et sur llm-net --------

resource "docker_image" "haproxy" {
  name = "haproxy:3.4.10-alpine@sha256:eb760ad68bff4bef110822057c299adf13919dcf21bcd4883e16516e8c7f9388"
}

resource "docker_container" "relais" {
  name        = "essai-k8s-relais-llm"
  image       = docker_image.haproxy.image_id
  memory      = 64
  memory_swap = 64
  restart     = "unless-stopped"

  networks_advanced {
    name         = docker_network.essai.name
    ipv4_address = local.adresse_llm
  }
  dynamic "networks_advanced" {
    for_each = var.modele == "central" ? ["llm-net"] : []
    content { name = networks_advanced.value }
  }
  upload {
    file    = "/usr/local/etc/haproxy/haproxy.cfg"
    content = templatefile("${path.module}/relais.cfg.tftpl", { cible = var.modele == "central" ? "llm-central" : "essai-k8s-faux-modele" })
  }
}

# --- Faux modèle, pour les essais seulement ----------------------------------------------------------------

resource "docker_image" "python" {
  count        = var.modele == "faux" ? 1 : 0
  name         = "python:3.12-slim"
  keep_locally = true # image de base partagée avec d'autres projets : ne jamais la supprimer
}

resource "docker_container" "faux" {
  count       = var.modele == "faux" ? 1 : 0
  name        = "essai-k8s-faux-modele"
  image       = docker_image.python[0].image_id
  memory      = 128
  memory_swap = 128
  user        = "1000"
  command     = ["python", "/faux_modele.py"]

  networks_advanced {
    name         = docker_network.essai.name
    ipv4_address = local.adresse_faux
  }
  upload {
    file    = "/faux_modele.py"
    content = file("${path.module}/../essais/faux_modele.py")
  }
}

# --- Le cluster : un nœud k3s dans un conteneur --------------------------------------------------------------

resource "docker_image" "k3s" {
  name = "rancher/k3s:v1.37.4-k3s1@sha256:df13d70f3ae9f8b4fc60516ef6c78d6f7da7367e41016611ed9a7f2e9b804f9a"
}

resource "docker_container" "k3s" {
  name         = "essai-k8s-noeud"
  hostname     = "essai-k8s-noeud"
  image        = docker_image.k3s.image_id
  privileged   = true # imposé par k3s : il crée lui-même des conteneurs. Les pods, eux, n'ont aucun privilège.
  memory       = var.memoire_cluster
  memory_swap  = var.memoire_cluster
  restart      = "unless-stopped"
  wait         = true
  wait_timeout = 180
  tmpfs        = { "/run" = "", "/var/run" = "" }

  command = [
    "server",
    "--secrets-encryption",                                     # secrets chiffrés dans la base du cluster
    "--disable=traefik,servicelb,metrics-server,local-storage", # inutiles ici
    "--disable-helm-controller",
  ]

  networks_advanced {
    name         = docker_network.essai.name
    ipv4_address = local.adresse_k3s
  }
  dynamic "ports" {
    for_each = { 18600 = 30600, 18601 = 30601, 18602 = 6443 } # interface, agent, commandes kubectl
    content {
      ip       = "127.0.0.1"
      external = ports.key
      internal = ports.value
    }
  }
  healthcheck {
    test         = ["CMD-SHELL", "kubectl get --raw /readyz && kubectl get serviceaccount default"]
    interval     = "2s"
    timeout      = "5s"
    retries      = 90
    start_period = "0s"
  }
}

# Clé d'accès au cluster, écrite dans .outils/ (ignoré par git), lisible par son seul propriétaire.
resource "terraform_data" "kubeconfig" {
  triggers_replace = [docker_container.k3s.id]
  input            = local.kubeconfig
  provisioner "local-exec" {
    command = "umask 077; docker exec essai-k8s-noeud cat /etc/rancher/k3s/k3s.yaml | sed 's/127.0.0.1:6443/127.0.0.1:18602/' > '${self.input}'"
  }
  provisioner "local-exec" {
    when    = destroy
    command = "rm -f '${self.input}'"
  }
}

# --- Images du projet : construites par Docker, puis copiées dans le cluster (aucun registre) ------------------

resource "docker_image" "projet" {
  for_each = local.dossiers
  name     = "essai-k8s-${each.key}:${local.empreintes[each.key]}"
  build {
    context = "${local.racine}/${each.value}"
  }
}

resource "terraform_data" "copie_image" {
  for_each         = local.dossiers
  triggers_replace = [docker_container.k3s.id, docker_image.projet[each.key].name]
  provisioner "local-exec" {
    interpreter = ["bash", "-c"]
    command     = "set -o pipefail; docker save '${docker_image.projet[each.key].name}' | docker exec -i essai-k8s-noeud ctr -n k8s.io images import - >/dev/null"
  }
}
