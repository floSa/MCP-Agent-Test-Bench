# Décision : Kubernetes pour ce projet ?

**Non. Pour cette application, sur une seule machine, Docker Compose suffit et reste l'installation normale du projet.** Le déploiement Kubernetes est gardé à côté comme démonstration : il est complet, mesuré, et se crée ou se détruit en une commande. Essais du 25 décembre 2026.

## Les chiffres

| Mesuré ici, même application, faux modèle | Docker Compose | Kubernetes local |
|---|---|---|
| Mémoire, un exemplaire de chaque programme | **288 Mo** | 1 006 Mo (1 253 Mo avec 7 copies) |
| Démarrage, images déjà construites | **19 s** | 41 s |
| Lignes de configuration, hors commentaires | **66** | 685 (356 de manifestes, 268 d'OpenTofu, 61 de scripts) |
| Demandes perdues pendant une mise à jour de l'agent, à 4 par seconde | 11 sur 60, silence de 3 s | **0 sur 118** |
| Une copie d'un serveur MCP meurt pendant une demande | une seule copie : la demande échoue (déduit, non mesuré) | **la demande aboutit** |
| Règles réseau entre programmes | non écrites dans ce projet | **13 liaisons interdites, 13 bloquées** |

Trois fois et demie la mémoire et dix fois plus de lignes, pour éviter trois secondes de coupure que personne ne voit sur un poste personnel.

**Ce qui ferait passer à Kubernetes** : plusieurs machines ; des utilisateurs pendant les mises à jour ; plusieurs équipes qui déploient chacune leur serveur MCP ; une entreprise qui a déjà un cluster. Aucun de ces cas n'est réuni ici.

## Les choix, si l'on fait quand même du Kubernetes

| Question | Options | Choix | Pourquoi | Ce qui ferait changer |
|---|---|---|---|---|
| Quel cluster local ? | k3d ; kind ; k3s lancé directement | **k3s dans un conteneur, décrit par OpenTofu** | image de 93 Mo à télécharger, contre 388 Mo pour kind ; règles réseau appliquées d'origine (vérifié) ; le fournisseur Docker d'OpenTofu, à jour, décrit tout sans outil de plus. Les fournisseurs OpenTofu pour k3d datent de 2022 et 2023 | plusieurs nœuds : k3d, qui est k3s avec cette mécanique en plus. Reproduire un Kubernetes standard, pour des tests automatiques : kind |
| Comment décrire l'application ? | manifestes YAML ; Helm ; ressources OpenTofu | **YAML ordinaire, envoyé par OpenTofu** | lisible par quiconque connaît Kubernetes, réutilisable ailleurs, et OpenTofu montre l'écart avant d'agir | la même application pour plusieurs clients : Helm ou Kustomize |
| Comment joindre le modèle ? | poser le cluster sur `llm-net` ; ouvrir le port 8080 au réseau ; un relais | **un relais HAProxy** | lui seul touche les deux réseaux, et l'agent n'a droit qu'à son adresse. Rien n'est ouvert, LLM-Service n'est pas modifié | un modèle servi dans le cluster |
| Où passe la clé ? | dans le YAML ; dans OpenTofu ; valeur éphémère | **valeur éphémère** | la clé va de `.env` au cluster sans être écrite dans git ni dans l'état d'OpenTofu ; le cluster la chiffre dans sa base | plusieurs personnes : un coffre à secrets |
| Combien de copies ? | 1 ; 2 ; plus | **2, sauf l'interface** | deux suffisent pour survivre à une mort et à une mise à jour. L'interface garde la conversation en mémoire | une vraie charge : mesurer, puis augmenter |

## Ce qui est prouvé

Chaque ligne se rejoue par `infra/essais/essais.py` ; sorties dans [`infra/essais/resultats/`](../../infra/essais/resultats).

| Sujet | Résultat |
|---|---|
| Sondes de santé | un agent figé est mis à l'écart en 16 s, relancé et prêt en 33 s, sans intervention |
| Mémoire | un programme qui dépasse 160 Mo est tué et relancé seul, les autres continuent |
| Secrets | clé absente de git, de l'état OpenTofu et, en clair, de la base du cluster (un témoin non chiffré y est bien retrouvé) |
| Privilèges | aucun droit, fichiers en lecture seule ; un conteneur root ou privilégié est refusé par le cluster |
| Réseau | 5 liaisons utiles passent, 13 interdites sont bloquées ; sans les règles, ces 13 passent |
| Mise à jour | 0 demande perdue, pour l'agent et pour un serveur MCP ; 13 perdues dans le témoin sans précautions |
| Retour arrière | une version qui ne démarre pas n'atteint personne (0 perte sur 418) ; une version qui répond mal est retirée en 8 s |
| Panne d'un serveur MCP pendant une demande | une copie sur deux tuée : la demande aboutit. Les deux : erreur claire en 4 s, service rétabli en moins de 3 s |
| Montée en charge | 19, 30 puis 41 demandes par seconde avec 1, 2 et 4 copies |
| Destruction et reconstruction | 7 s et 41 s ; 51 s en retéléchargeant les outils et les images du cluster ; rien ne reste, rien d'autre n'a bougé |
| Vrai modèle | 5 tests de bout en bout réussis, et une question posée dans l'interface |

## Ce qu'un cluster à une machine ne prouve pas

- **La panne de la machine.** Tout est sur un nœud : s'il s'arrête, tout s'arrête. Ni bascule, ni répartition entre nœuds, ni cluster survivant à la perte de son chef.
- **La vraie capacité.** Quatre copies se partagent les mêmes processeurs qu'une seule : le débit est multiplié par 2,2, pas par 4. Et le faux modèle répond en 0,2 s ; en vrai, le modèle central limite tout, quel que soit le nombre de copies.
- **L'étanchéité.** Le nœud est un conteneur privilégié : qui prend le nœud prend la machine. Les pods, eux, n'ont aucun privilège.
- **Ce que l'on n'a pas** : données à conserver, HTTPS, comptes et droits par personne, registre d'images, surveillance, montée automatique, mise à jour de Kubernetes lui-même.

## Deux faiblesses qui restent

1. **Une copie figée fait perdre des demandes** jusqu'à sa mise à l'écart : 38 sur 161 pour l'agent, 68 sur 207 pour un serveur MCP, la plus lente attendant 32 s. Deux copies protègent d'une mort, pas d'un gel. Il faudrait un délai court et un second essai dans le client MCP de l'agent, à ne faire que pour des outils sans effet de bord.
2. **Les sondes ne jugent pas les réponses.** Une version qui démarre mais répond mal est déployée. Seul un test après déploiement l'arrêterait.

## Sources

Versions relevées le 25 décembre 2026 : [k3s](https://github.com/k3s-io/k3s/releases) v1.37.4+k3s1, [kind](https://github.com/kubernetes-sigs/kind/releases) v0.33.0, [k3d](https://github.com/k3d-io/k3d/releases) v5.9.0, fournisseurs OpenTofu [Docker](https://github.com/kreuzwerker/terraform-provider-docker/releases) 4.7.0 et [Kubernetes](https://github.com/hashicorp/terraform-provider-kubernetes/releases) 3.6.0 ; fournisseurs k3d [pvotal-tech](https://github.com/pvotal-tech/terraform-provider-k3d/releases) (juillet 2023) et [SneakyBugs](https://github.com/SneakyBugs/terraform-provider-k3d/releases) (novembre 2022).
