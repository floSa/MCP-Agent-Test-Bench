"""Les pannes : un outil, un serveur MCP ou le LLM qui échoue ne coupe pas la réponse."""

import json
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
from langchain_core.messages import AIMessage
from langchain_mcp_adapters.client import MultiServerMCPClient

from agent import app, config
from agent.evenements import iter_evenements
from agent.graphe import construire_graphe
from conftest import RACINE
from faux_llm import FauxLLM, appel_outil

INJOIGNABLE = "http://127.0.0.1:9/"  # port 9 : personne n'écoute


@pytest.fixture
async def api():
    """L'API de l'agent, appelée en mémoire."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app.app),
                                 base_url="http://agent") as client:
        yield client


@pytest.fixture
def serveurs(monkeypatch):
    """Remplace la liste des serveurs MCP lue par l'agent."""
    def remplacer(liste: dict):
        monkeypatch.setattr(config, "charger_serveurs_mcp", lambda: liste)
    return remplacer


async def test_erreur_d_outil_rendue_au_modele(tmp_path):
    """ToolError côté serveur MCP : le message revient au modèle, le graphe continue."""
    serveur = tmp_path / "meteo.py"
    serveur.write_text(
        "from fastmcp import FastMCP\n"
        "from fastmcp.exceptions import ToolError\n"
        "mcp = FastMCP(name='meteo')\n"
        "@mcp.tool\n"
        "def temperature(ville: str) -> float:\n"
        "    raise ToolError(f'ville inconnue : {ville}')\n"
        "mcp.run()\n")
    outils = await MultiServerMCPClient({"meteo": {
        "transport": "stdio", "command": sys.executable, "args": [str(serveur)]}}).get_tools()
    graphe = construire_graphe(FauxLLM(reponses=[
        appel_outil("temperature", ville="Lyyon"), AIMessage("Je ne connais pas cette ville.")]), outils)
    evenements = [e async for e in iter_evenements(graphe, "Quel temps à Lyyon ?")]
    assert [e["type"] for e in evenements] == ["appel_outil", "resultat_outil", "reponse", "fin"]
    assert evenements[1]["erreur"] and "ville inconnue : Lyyon" in evenements[1]["contenu"]


async def test_serveur_mcp_arrete_nomme_dans_l_erreur(api, serveurs):
    serveurs({"maths": {"transport": "streamable_http", "url": INJOIGNABLE + "mcp/"}})
    for chemin in ("/chat", "/outils"):
        reponse = await (api.post(chemin, json={"question": "?"}) if chemin == "/chat"
                         else api.get(chemin))
        assert reponse.status_code == 502
        assert "maths" in reponse.text


async def test_llm_arrete_donne_une_erreur_puis_fin(api, serveurs, monkeypatch):
    serveurs({})
    monkeypatch.setattr(config, "LLM_BASE_URL", INJOIGNABLE + "v1")
    reponse = await api.post("/chat/stream", json={"question": "Bonjour"})
    evenements = [json.loads(l[6:]) for l in reponse.text.splitlines() if l.startswith("data: ")]
    assert [e["type"] for e in evenements] == ["erreur", "fin"]
    assert "Connection" in evenements[0]["detail"]


async def test_serveur_mcp_arrete_pendant_la_demande():
    """Arrêt entre la découverte des outils et leur appel : l'événement dit la cause, pas « ExceptionGroup »."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    serveur = subprocess.Popen([sys.executable, str(RACINE / "mcp_servers" / "maths.py")],
                               env={**os.environ, "PORT": str(port)},
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                httpx.get(f"http://127.0.0.1:{port}/sante", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        outils = await MultiServerMCPClient({"maths": {
            "transport": "streamable_http", "url": f"http://127.0.0.1:{port}/mcp"}}).get_tools()
    finally:
        serveur.kill()
        serveur.wait()
    graphe = construire_graphe(FauxLLM(reponses=[appel_outil("additionner", a=1, b=2)]), outils)
    evenements = [e async for e in iter_evenements(graphe, "1 + 2 ?")]
    assert [e["type"] for e in evenements] == ["appel_outil", "erreur", "fin"]
    assert "ConnectError" in evenements[1]["detail"]
