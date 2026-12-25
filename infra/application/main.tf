# Étage 2 : l'application. Les fichiers manifestes/*.yaml sont du Kubernetes ordinaire ; OpenTofu y remplace
# seulement les ${...} (nom des images, nombre de copies, adresse du modèle), puis les envoie au cluster.

locals {
  cluster = data.terraform_remote_state.cluster.outputs
  valeurs = {
    image_agent  = local.cluster.images.agent
    image_mcp    = local.cluster.images.mcp
    image_ui     = local.cluster.images.ui
    adresse_llm  = local.cluster.adresse_llm
    copies       = var.copies
    revision_cle = var.revision_cle
  }
  objets = {
    for o in flatten([
      for f in fileset("${path.module}/manifestes", "*.yaml") :
      provider::kubernetes::manifest_decode_multi(templatefile("${path.module}/manifestes/${f}", local.valeurs))
    ]) : "${o.kind}/${o.metadata.name}" => o
  }
}

# L'espace de noms d'abord : tout le reste est rangé dedans.
resource "kubernetes_manifest" "espace" {
  manifest = local.objets["Namespace/essai-k8s"]
}

# data_wo (« write-only ») : la clé part au cluster mais n'est jamais écrite dans terraform.tfstate.
resource "kubernetes_secret_v1" "cle_modele" {
  metadata {
    name      = "cle-modele"
    namespace = kubernetes_manifest.espace.manifest.metadata.name
  }
  data_wo          = { LLM_API_KEY = var.cle_modele }
  data_wo_revision = var.revision_cle
}

resource "kubernetes_manifest" "reste" {
  for_each = { for nom, o in local.objets : nom => o if !contains(["Namespace", "Deployment"], o.kind) }
  manifest = each.value

  depends_on = [kubernetes_manifest.espace]
}

# rollout : la commande n'est réussie que lorsque toutes les copies répondent à leur sonde.
resource "kubernetes_manifest" "programme" {
  for_each = { for nom, o in local.objets : nom => o if o.kind == "Deployment" }
  manifest = each.value

  field_manager {
    force_conflicts = true # reprendre la main sur un réglage changé à la main avec kubectl
  }
  wait {
    rollout = true
  }
  timeouts {
    create = "3m"
    update = "3m"
  }
  depends_on = [kubernetes_manifest.reste, kubernetes_secret_v1.cle_modele]
}
