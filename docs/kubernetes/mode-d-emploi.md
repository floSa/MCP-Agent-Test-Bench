# Mode d'emploi : l'agent sur un petit Kubernetes local

Pour quelqu'un qui n'a jamais utilisé Kubernetes. Tout reste sur la machine : aucun compte, aucun hébergeur, aucune dépense, rien d'installé dans le système. Pourquoi ces choix : [la décision](decision.md). En cas de message d'erreur : [les erreurs rencontrées](erreurs.md).

## L'idée en quatre phrases

Docker Compose lance des conteneurs. Kubernetes les **surveille** : on lui écrit l'état voulu (« deux copies de l'agent, 320 Mo chacune »), et il corrige sans arrêt l'écart avec la réalité. OpenTofu fabrique le cluster (la machine Kubernetes) et y envoie ces fichiers. Ici le cluster entier tient dans un conteneur Docker, `essai-k8s-noeud`.

| Mot | Sens ici |
|---|---|
| cluster, nœud | l'ensemble des machines Kubernetes ; ici une seule, qui est un conteneur |
| pod | une copie d'un programme en marche. Jetable : tuée, elle est remplacée par une autre |
| Deployment | la consigne : quelle image, combien de copies, comment en changer |
| Service | un nom fixe (`mcp-maths`) devant des copies qui changent |
| NetworkPolicy | une règle réseau : qui a le droit de parler à qui |
| Secret | une valeur confidentielle donnée à un programme |
| manifeste | un fichier YAML qui décrit un de ces objets |
| espace de noms | le tiroir qui range toute l'application : `essai-k8s` |

## Le schéma

```mermaid
flowchart LR
    toi(["Navigateur<br/>127.0.0.1:18600"])
    subgraph noeud["essai-k8s-noeud : le cluster, réseau essai-k8s-net"]
        ui["ui<br/>1 copie"]
        agent["agent<br/>2 copies"]
        maths["mcp-maths<br/>2 copies"]
        texte["mcp-texte<br/>2 copies"]
        nom["nom llm-central"]
    end
    relais["essai-k8s-relais-llm<br/>HAProxy"]
    llm["llm-central<br/>LLM-Service, réseau llm-net"]
    toi --> ui --> agent
    agent --> maths
    agent --> texte
    agent --> nom --> relais --> llm
```

Chaque flèche est une liaison autorisée. Toutes les autres sont bloquées, Internet compris.

## Créer

**Avec le faux modèle**, pour découvrir (LLM-Service n'est pas nécessaire) :

```bash
infra/creer.sh --faux
```

Il demande toujours l'addition 12 + 30, quelle que soit la question.

**Avec le vrai modèle** : LLM-Service démarré, et une clé propre écrite dans `.env` (une seule fois) :

```bash
~/mes_projets/Projet-IA/LLM-Service/service/scripts/cle.sh creer mcp-agent-k8s \
  --dans "$PWD/.env" --noms LLM_BASE_URL,LLM_API_KEY
```

```bash
infra/creer.sh
```

Le premier passage télécharge environ 650 Mo. À la fin s'affichent les deux adresses : l'interface, <http://127.0.0.1:18600>, et l'agent, <http://127.0.0.1:18601/docs>.

**`creer.sh` est aussi la commande de mise à jour.** Après un changement de code ou de manifeste, la relancer : seul ce qui a changé est refait, sans coupure. Sans changement, elle affiche `0 added, 0 changed`.

## Regarder

`infra/kubectl.sh` parle au cluster d'essai et à lui seul ; `~/.kube/config` n'est ni lu ni modifié.

```bash
infra/kubectl.sh -n essai-k8s get pods                  # les copies : READY 1/1 = prête
infra/kubectl.sh -n essai-k8s logs -l app=agent         # les journaux de toutes les copies de l'agent
infra/kubectl.sh -n essai-k8s describe pod <nom>        # pourquoi une copie ne démarre pas : lire « Events », en bas
infra/kubectl.sh -n essai-k8s get events --sort-by=.lastTimestamp
```

## Les gestes courants

| Je veux | Commande |
|---|---|
| plus de copies | `infra/creer.sh -var copies=3` (ajouter `--faux` avant `-var` si besoin). L'option ne vaut que pour ce passage ; pour la garder, changer `default` dans `infra/application/variables.tf` |
| revenir en arrière, en urgence | `infra/kubectl.sh -n essai-k8s rollout undo deployment/agent`, puis remettre l'ancien code et `infra/creer.sh` |
| revenir en arrière, au calme | `git revert <commit>`, puis `infra/creer.sh` |
| changer la clé du modèle | la remplacer dans `.env`, puis `infra/creer.sh` : l'agent est relancé tout seul |
| ajouter un serveur MCP | copier `manifestes/mcp-texte.yaml` sous un autre nom, l'ajouter à `agent/mcp_servers.json`, puis `infra/creer.sh` |

Une règle : **modifier les fichiers, pas le cluster.** `kubectl` sert à regarder et à parer à l'urgence. Le prochain `creer.sh` remet ce que disent les fichiers.

## Détruire

```bash
infra/detruire.sh             # tout, sauf les outils téléchargés
infra/detruire.sh --outils    # les outils aussi
```

La commande vérifie elle-même qu'il ne reste ni conteneur, ni réseau, ni image `essai-k8s-*`. La clé du modèle, elle, se retire à part : `cle.sh revoquer mcp-agent-k8s`.

## Rejouer les essais

```bash
infra/creer.sh --faux
uv run --no-project infra/essais/essais.py            # tous, une quinzaine de minutes
uv run --no-project infra/essais/essais.py reseau     # un seul
```

Pendant les essais, ne pas modifier `agent/`, `mcp_servers/` ni `infra/application/` : ils y ajoutent des lignes, puis les retirent. Le dernier essai détruit et reconstruit tout. Sorties : [`infra/essais/resultats/`](../../infra/essais/resultats).

## Où est quoi

```
infra/
  creer.sh  detruire.sh  kubectl.sh  tofu.sh  outils.sh
  versions.env            versions d'OpenTofu et de kubectl
  cluster/                étage 1 : réseau, relais, nœud k3s, images
  application/            étage 2 : envoie les manifestes au cluster
    manifestes/*.yaml     l'application, en Kubernetes ordinaire : à lire en premier
  essais/                 les essais, le faux modèle, les résultats
.outils/                  outils et clé d'accès au cluster (ignoré par git)
```

Deux étages parce qu'OpenTofu doit joindre le cluster pour préparer l'application : le cluster doit donc exister avant.

Les fichiers `terraform.tfstate` contiennent la mémoire d'OpenTofu. Ne pas les supprimer tant que le cluster existe : sinon il ne sait plus ce qu'il a créé. La clé du modèle n'y figure pas.
