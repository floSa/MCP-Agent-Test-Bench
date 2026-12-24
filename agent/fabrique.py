"""Fabrique de l'agent : branche le LLM et les serveurs MCP sur le graphe.

C'est le SEUL endroit qui connaît à la fois la config, le client LLM et le
client MCP. Les outils sont découverts à chaque appel : ajouter un serveur dans
mcp_servers.json suffit, sans toucher au code.
"""

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI

from agent import config
from agent.evenements import iter_evenements
from agent.graphe import construire_graphe


def creer_modele() -> ChatOpenAI:
    """Client LLM : service central LLM-Service (API OpenAI)."""
    return ChatOpenAI(
        base_url=config.LLM_BASE_URL,
        api_key=config.LLM_API_KEY or "inutile",
        model=config.LLM_MODEL,
        temperature=0,
        timeout=300,
        extra_body=config.LLM_EXTRA_BODY or None,
    )


async def charger_outils() -> list:
    """Se connecte à tous les serveurs MCP et renvoie leurs outils fusionnés."""
    serveurs = config.charger_serveurs_mcp()
    client = MultiServerMCPClient(serveurs)
    outils = []
    for nom, serveur in serveurs.items():
        try:
            outils += await client.get_tools(server_name=nom)
        except Exception as erreur:
            raise ConnectionError(f"serveur MCP « {nom} » injoignable "
                                  f"({serveur.get('url', 'stdio')})") from erreur
    return outils


async def creer_graphe():
    """Graphe prêt à l'emploi : vrai LLM + outils MCP découverts."""
    return construire_graphe(creer_modele(), await charger_outils())


async def repondre(question: str):
    """Événements d'une question, de la découverte des outils à « fin ».

    Une panne (serveur MCP, LLM) devient un événement « erreur », jamais une
    exception : l'API, la CLI et l'interface l'affichent toutes de la même façon.
    """
    try:
        graphe = await creer_graphe()
    except ConnectionError as erreur:
        yield {"type": "erreur", "detail": str(erreur)}
        yield {"type": "fin", "reponse": "", "etapes": 0}
        return
    async for evenement in iter_evenements(graphe, question, config.LIMITE_ETAPES):
        yield evenement
