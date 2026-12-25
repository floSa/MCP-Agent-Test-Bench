# MCP Agent Test Bench : le squelette agent LangGraph + MCP

Un squelette **pédagogique et réutilisable** pour brancher un ou plusieurs
serveurs **MCP** (Model Context Protocol) sur un **agent LangGraph**, avec un
LLM servi à part (service central LLM-Service).

Ce dépôt répond à une question : *comment permettre à un agent d'utiliser de
nouveaux outils (calculer, chercher, lire un fichier…) sans modifier le code de
l'agent à chaque ajout ?*

La réponse : les outils vivent dans des **serveurs MCP** que l'agent découvre
tout seul. Ajouter un outil revient à ajouter une ligne dans une liste. Trois
éléments à connaître : le graphe de l'agent, la liste des serveurs MCP, l'URL
du LLM.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1.3-1C3C3C)
![FastMCP](https://img.shields.io/badge/FastMCP-3.4-000000)
![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688?logo=fastapi&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.69-FF4B4B?logo=streamlit&logoColor=white)

## Les deux branches

| Branche | Contenu |
|---|---|
| **`main`** | Le squelette générique et son tutoriel : agent LangGraph, deux serveurs MCP d'exemple, LLM externe. |
| [`exemple/calculatrice`](https://github.com/floSa/MCP-Agent-Test-Bench/tree/exemple/calculatrice) | Un cas concret : un petit LLM qui calcule uniquement via des outils MCP. |

## Démarrage rapide

Prérequis : Docker, et le service LLM central **LLM-Service** démarré
(`LLM-Service/service/scripts/demarrer.sh` : il ne démarre jamais seul).
Voir [brancher un LLM](docs/03-brancher-un-llm.md).

```bash
cp .env.example .env     # puis clé propre (jamais la clé maîtresse) écrite dans .env par :
~/mes_projets/Projet-IA/LLM-Service/service/scripts/cle.sh creer mcp-agent-test-bench \
  --dans "$PWD/.env" --noms LLM_BASE_URL,LLM_API_KEY
make up                  # branche l'agent sur le service LLM central
make demo                # une question, avec la trace des appels MCP
```

Les ports ne sont ouverts que sur la machine (`127.0.0.1`) : ni l'agent ni MCPJam n'ont de
mot de passe.

| Interface | Adresse |
|---|---|
| Chat (Streamlit) | <http://localhost:8501> |
| API de l'agent | <http://localhost:8090/docs> |
| Outils découverts | <http://localhost:8090/outils> |
| Inspecteur MCPJam | <http://localhost:6274> |

## Comment ça marche

```mermaid
flowchart LR
    user(["Utilisateur"])

    subgraph stack["docker compose"]
        direction LR
        ui["ui - Streamlit<br/>:8501"]
        mcpjam["mcpjam<br/>:6274<br/>inspecteur MCP"]

        subgraph agent["agent - FastAPI + LangGraph"]
            llm["nœud llm"]
            outils["nœud outils"]
            llm -->|"appel d'outil"| outils
            outils -->|résultat| llm
        end

        maths["mcp-maths<br/>additionner, multiplier"]
        texte["mcp-texte<br/>majuscules, compter_mots"]
    end

    ext["LLM-Service<br/>modèle chat<br/>(API OpenAI /v1)"]

    user --> ui
    ui -->|"POST /chat/stream"| agent
    llm <-->|messages + outils| ext
    outils -->|MCP| maths
    outils -->|MCP| texte
    mcpjam -.->|teste à la main| maths

    classDef boite fill:#1e293b,stroke:#475569,color:#e2e8f0
    classDef externe fill:#14532d,stroke:#22c55e,color:#dcfce7
    class ui,mcpjam,maths,texte,llm,outils boite
    class ext externe
```

Trois idées à retenir :

1. **Le LLM est externe.** Aucun modèle dans ce projet : un seul service
   (LLM-Service) sert tous les projets. Adresse, modèle et clé se règlent dans `.env`.
2. **Les outils viennent de serveurs MCP.** L'agent ne connaît aucun outil à
   l'avance : il les découvre dans les serveurs listés dans
   [`agent/mcp_servers.json`](agent/mcp_servers.json).
3. **L'agent est un graphe.** Deux nœuds (`llm`, `outils`) et une condition :
   la boucle *penser, agir, observer*, rendue visible.

## Tutoriel

À lire dans l'ordre :

1. [Le principe : un agent, des outils, un LLM](docs/01-principe.md)
2. [Le StateGraph de LangGraph](docs/02-state-graph.md)
3. [Brancher le LLM central](docs/03-brancher-un-llm.md)
4. [Brancher un ou plusieurs serveurs MCP](docs/04-brancher-un-mcp.md)
5. [Aller plus loin (`create_agent`, Deep Agents, bonnes pratiques)](docs/05-aller-plus-loin.md)

Et aussi : [les choix d'architecture](docs/choix-architecture.md) (pourquoi MCP, LangGraph, HTTP) et
[MCPJam, l'inspecteur de serveurs MCP](docs/mcpjam.md).

**La même application sur un petit Kubernetes local**, décrite par OpenTofu : `infra/creer.sh --faux`
crée tout, `infra/detruire.sh` détruit tout. [La décision et les mesures](docs/kubernetes/decision.md)
(en bref : Compose suffit ici), [le mode d'emploi](docs/kubernetes/mode-d-emploi.md),
[les erreurs rencontrées](docs/kubernetes/erreurs.md).

## Structure du dépôt

```
agent/
  graphe.py          le StateGraph (le cœur à lire en premier)
  fabrique.py        branche le LLM et les serveurs MCP sur le graphe
  evenements.py      transforme le flux LangGraph en événements simples
  config.py          LLM_BASE_URL, LLM_MODEL, LLM_API_KEY, liste des serveurs MCP
  mcp_servers.json   les serveurs MCP à brancher
  app.py / cli.py    API HTTP (FastAPI) et ligne de commande
mcp_servers/         deux serveurs MCP d'exemple (FastMCP)
ui/                  interface de chat Streamlit
tests/               tests avec faux LLM, et bout en bout avec le vrai
infra/               déploiement Kubernetes local (OpenTofu, manifestes, essais)
docker-compose.yml               la stack, sans LLM
docker-compose.llm-central.yml   override : rattache l'agent au réseau llm-net (externe)
```

## Tests

```bash
make test        # unitaires + intégration, faux LLM, quelques secondes
make test-e2e    # bout en bout avec le vrai LLM (stack démarrée)
make verrou      # refige les dépendances et cherche les failles connues
```

Les tests rapides remplacent le LLM par un modèle scripté
([`tests/faux_llm.py`](tests/faux_llm.py)) : ils vérifient le graphe et le
câblage MCP de façon déterministe, sans GPU. Ils couvrent aussi les
pannes : outil en erreur, serveur MCP arrêté, LLM arrêté.

## Limites connues

- **Pas de mémoire** : chaque question repart de zéro, l'interface ne renvoie pas l'historique.
- **Un serveur MCP arrêté bloque l'agent** : il répond par une erreur qui nomme le serveur,
  plutôt que de répondre avec une partie de ses outils.
- **Contexte de 16 384 jetons** côté LLM-Service : une question plus longue est refusée.
