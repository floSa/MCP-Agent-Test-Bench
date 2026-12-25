output "images" {
  description = "Nom complet de chaque image, repris par l'étage application"
  value       = { for nom, image in docker_image.projet : nom => image.name }
  depends_on  = [terraform_data.copie_image]
}

output "kubeconfig" {
  value      = local.kubeconfig
  depends_on = [terraform_data.kubeconfig]
}

output "adresse_llm" {
  description = "Adresse du relais vers le modèle, seule sortie permise à l'agent"
  value       = local.adresse_llm
}

output "adresse_machine" {
  description = "Adresse sous laquelle le cluster voit ce qui arrive par 127.0.0.1"
  value       = local.passerelle
}
