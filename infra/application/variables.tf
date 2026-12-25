variable "cle_modele" {
  description = "Clé du service de modèles. Éphémère : OpenTofu la transmet au cluster sans l'écrire dans son état ni dans un plan."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "revision_cle" {
  description = "Nombre qui change quand la clé change (calculé par creer.sh) : OpenTofu ne peut pas comparer une valeur qu'il ne garde pas."
  type        = number
}

variable "copies" {
  description = "Nombre de copies de l'agent et de chaque serveur MCP"
  type        = number
  default     = 2
}
