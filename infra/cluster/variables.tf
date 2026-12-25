variable "modele" {
  description = "« central » : le vrai modèle de LLM-Service. « faux » : un modèle scripté, pour les essais de panne et de charge."
  type        = string
  default     = "central"

  validation {
    condition     = contains(["central", "faux"], var.modele)
    error_message = "Valeurs admises : central, faux."
  }
}

variable "memoire_cluster" {
  description = "Mémoire maximale du nœud Kubernetes entier, en Mo"
  type        = number
  default     = 3072
}
