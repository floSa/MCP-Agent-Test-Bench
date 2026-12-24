# Choix d'architecture

Pourquoi le squelette est construit ainsi, ce qui a été écarté, ce qui ferait changer d'avis. Sources relues le 24 décembre 2026.

**Le besoin** : montrer, sur un exemple qui tourne en local, comment un agent reçoit de nouveaux outils sans que son code change. Le lecteur doit pouvoir tout lire en une heure.

| Question | Options | Choix | Pourquoi | Ce qui ferait changer |
|---|---|---|---|---|
| Où vivent les outils ? | fonctions Python dans l'agent ; serveurs MCP | **serveurs MCP** | un outil s'ajoute par une ligne dans [`mcp_servers.json`](../agent/mcp_servers.json) et sert à tout agent qui parle MCP | un seul agent, deux ou trois outils à lui : des fonctions Python suffisent, sans réseau ni conteneur |
| Comment parler aux serveurs MCP ? | `stdio` (programme lancé par l'agent) ; HTTP | **HTTP** (`streamable_http`) | chaque serveur a son conteneur, se teste seul et peut servir plusieurs agents [1] | un outil qui lit des fichiers du poste : `stdio` est plus simple |
| Comment écrire l'agent ? | boucle `while` ; `create_agent` ; `StateGraph` | **`StateGraph`** | la boucle penser, agir, observer se voit et se modifie. LangGraph se présente lui-même comme la couche à prendre quand on veut ce contrôle [2] | un agent standard en production : `create_agent` fait la même chose en une ligne |
| D'où vient le modèle ? | un Ollama par projet ; API en ligne ; service commun | **LLM-Service** | un seul exemplaire du modèle sur la carte de 16 Go, une clé par projet | une question trop difficile pour un modèle de 4 milliards de paramètres : changer `LLM_BASE_URL` et `LLM_MODEL` suffit |
| Quand découvrir les outils ? | au démarrage ; à chaque question | **à chaque question** | un serveur ajouté ou relancé est vu tout de suite | des dizaines de serveurs : garder la liste en mémoire |
| Que faire si un serveur MCP est arrêté ? | continuer sans lui ; s'arrêter | **s'arrêter en le nommant** | un agent privé d'un outil sans le dire inventerait la réponse | des outils facultatifs, à signaler comme tels au modèle |

## Sécurité

La spécification MCP impose de contrôler l'origine des requêtes, et recommande de n'écouter que sur la machine et d'authentifier les clients [1]. Ici :

- une page web étrangère est refusée par les serveurs MCP (`host_origin_protection`, [`maths.py`](../mcp_servers/maths.py)) ;
- tous les ports sont publiés sur `127.0.0.1` ; entre conteneurs, le réseau est celui du projet ;
- **aucune authentification** sur les serveurs MCP, l'agent et l'interface : acceptable pour deux outils sans danger, à ajouter avant tout outil qui écrit, supprime ou dépense ;
- MCPJam est figé en 3.18.0. Les versions jusqu'à la 1.4.2 permettaient d'exécuter des commandes à distance sans mot de passe [3] : c'est la raison de ne jamais l'ouvrir au réseau.

## Limite principale

Deux nœuds et quatre outils ne disent rien du comportement avec vingt outils ou une longue conversation. Ce dépôt montre un branchement, il ne mesure pas la qualité d'un agent.

## Sources

1. Spécification MCP 2026-07-28, [Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http) et [stdio](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio)
2. [LangGraph, présentation](https://docs.langchain.com/oss/python/langgraph/overview)
3. MCPJam, [GHSA-232v-j27c-5pp6 (CVE-2026-23744)](https://github.com/MCPJam/inspector/security/advisories/GHSA-232v-j27c-5pp6)
