"""Faux modèle, API compatible OpenAI, pour les essais de panne et de charge (bibliothèque standard seule).

Il demande toujours l'outil additionner(12, 30), puis répond avec le résultat reçu.
« attendre N » dans la question : N secondes de réflexion avant de demander l'outil,
le temps de provoquer une panne entre la découverte des outils et leur appel.
"""

import json
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FauxModele(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        demande = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        dernier = demande["messages"][-1]
        if dernier["role"] == "tool":
            contenu = dernier["content"]
            if isinstance(contenu, list):
                contenu = "".join(b.get("text", "") for b in contenu)
            message = {"role": "assistant", "content": f"Le résultat est {contenu}."}
        else:
            attente = re.search(r"attendre (\d+)", str(dernier["content"]))
            time.sleep(int(attente[1]) if attente else 0.2)
            message = {"role": "assistant", "content": None, "tool_calls": [{
                "id": "appel_1", "type": "function",
                "function": {"name": "additionner", "arguments": '{"a": 12, "b": 30}'}}]}
        corps = json.dumps({
            "id": "faux", "object": "chat.completion", "created": 0, "model": "faux",
            "choices": [{"index": 0, "message": message,
                         "finish_reason": "tool_calls" if message.get("tool_calls") else "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *args):
        pass


class Serveur(ThreadingHTTPServer):
    request_queue_size = 256


Serveur(("0.0.0.0", 8080), FauxModele).serve_forever()
