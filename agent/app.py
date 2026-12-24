"""API HTTP de l'agent (FastAPI).

Endpoints :
  GET  /sante         healthcheck Docker
  GET  /outils        outils découverts sur les serveurs MCP (utile pour vérifier)
  POST /chat          réponse complète en une fois (JSON)
  POST /chat/stream   événements en direct (SSE) : c'est ce que consomme Streamlit

Les deux endpoints de chat s'appuient sur le MÊME générateur d'événements
(repondre, dans agent/fabrique.py) : /chat l'épuise, /chat/stream le relaie.
En cas de panne, /chat répond 502 et /chat/stream émet un événement « erreur ».
"""

import json

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from agent import config
from agent.fabrique import charger_outils, repondre

app = FastAPI(
    title="Agent LangGraph + MCP",
    description="Un agent LangGraph qui utilise les outils de serveurs MCP.",
)


class Question(BaseModel):
    question: str


@app.get("/sante")
async def sante():
    return {"statut": "ok", "service": "agent", "modele": config.LLM_MODEL,
            "llm": config.LLM_BASE_URL}


@app.get("/outils")
async def outils():
    try:
        return [{"nom": o.name, "description": o.description}
                for o in await charger_outils()]
    except ConnectionError as erreur:
        raise HTTPException(502, str(erreur)) from erreur


@app.post("/chat")
async def chat(q: Question):
    evenements = [e async for e in repondre(q.question)]
    en_erreur = any(e["type"] == "erreur" for e in evenements)
    return JSONResponse({"reponse": evenements[-1]["reponse"], "etapes": evenements[:-1]},
                        status_code=502 if en_erreur else 200)


@app.post("/chat/stream")
async def chat_stream(q: Question):
    async def flux():
        async for evenement in repondre(q.question):
            yield f"data: {json.dumps(evenement, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        flux(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
