"""Essais rejouables du déploiement Kubernetes local (bibliothèque standard seule).

  uv run --no-project infra/essais/essais.py            tous les essais, dans l'ordre
  uv run --no-project infra/essais/essais.py reseau     un seul essai

Avant : infra/creer.sh --faux (le faux modèle, pour ne pas charger le vrai).
Chaque sortie est aussi écrite dans infra/essais/resultats/<essai>.txt.
"""

import base64
import fcntl
import json
import pathlib
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

RACINE = pathlib.Path(__file__).resolve().parents[2]
RESULTATS = RACINE / "infra/essais/resultats"
NOEUD = "essai-k8s-noeud"
AGENT = "http://127.0.0.1:18601"
echecs: list[str] = []
sortie: list[str] = []


# --- outils ----------------------------------------------------------------------------------------------

def dire(texte=""):
    print(texte, flush=True)
    sortie.append(str(texte))


def verifier(nom, vrai, detail=""):
    dire(f"  {'OK   ' if vrai else 'ÉCHEC'} {nom}" + (f" : {detail}" if detail else ""))
    if not vrai:
        echecs.append(nom)


def lancer(*commande, entree=None, delai=400):
    r = subprocess.run(commande, input=entree, capture_output=True, text=True, timeout=delai, cwd=RACINE)
    return r.returncode, (r.stdout + r.stderr).strip()


def k(*args, entree=None, delai=400):
    return lancer("infra/kubectl.sh", "-n", "essai-k8s", *args, entree=entree, delai=delai)


def creer(*options):
    return lancer("infra/creer.sh", "--faux", *options)


def pods(app):
    """Copies en service de ce programme (celles qui s'arrêtent sont ignorées)."""
    liste = json.loads(k("get", "pods", "-l", f"app={app}", "-o", "json")[1])["items"]
    return [p for p in liste if "deletionTimestamp" not in p["metadata"]]


def pret(pod):
    return any(c["type"] == "Ready" and c["status"] == "True" for c in pod["status"].get("conditions", []))


def relances(pod):
    return pod["status"]["containerStatuses"][0]["restartCount"]


def attendre(condition, limite=120):
    debut = time.monotonic()
    while time.monotonic() - debut < limite:
        if condition():
            return time.monotonic() - debut
        time.sleep(0.3)
    raise TimeoutError(f"condition non remplie en {limite} s")


def stable():
    """Attend que chaque programme ait toutes ses copies prêtes et aucune en trop."""
    for d in ("mcp-maths", "mcp-texte", "agent", "ui"):
        k("rollout", "status", f"deployment/{d}", "--timeout=120s")
    attendre(lambda: "Terminating" not in k("get", "pods")[1], 180)


def demander(question="12+30", delai=60, agent=AGENT):
    """Une demande complète sur une connexion neuve : (réussie, durée, détail)."""
    debut = time.monotonic()
    try:
        r = urllib.request.Request(f"{agent}/chat", json.dumps({"question": question}).encode(),
                                   {"Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=delai) as reponse:
            texte = reponse.read().decode()
        bon = "42" in json.loads(texte)["reponse"]
    except urllib.error.HTTPError as e:
        bon, texte = False, f"HTTP {e.code} {e.read().decode()[:300]}"
    except Exception as e:  # noqa: BLE001
        bon, texte = False, f"{type(e).__name__} {e}"
    return bon, time.monotonic() - debut, texte


class Charge:
    """Des demandes pendant un événement ; compte les échecs et la plus longue coupure.

    Sans argument : quatre demandes par seconde, quoi qu'il arrive aux précédentes, comme de vrais utilisateurs.
    Charge(32) : 32 demandes simultanées en permanence, pour mesurer un débit.
    """

    def __init__(self, simultanees=0, agent=AGENT):
        self.agent = agent
        self.fini, self.mesures = threading.Event(), []
        boucle = self._boucle if simultanees else self._cadence
        self.fils = [threading.Thread(target=boucle) for _ in range(simultanees or 1)]

    def _une(self):
        bon, duree, texte = demander(agent=self.agent)
        self.mesures.append((time.monotonic(), bon, duree, texte))

    def _boucle(self):
        while not self.fini.is_set():
            self._une()

    def _cadence(self):
        lancees = []
        while not self.fini.is_set():
            lancees.append(threading.Thread(target=self._une))
            lancees[-1].start()
            time.sleep(0.25)
        for f in lancees:
            f.join()

    def __enter__(self):
        self.debut = time.monotonic()
        for f in self.fils:
            f.start()
        time.sleep(3)
        return self

    def __exit__(self, *_):
        time.sleep(3)
        self.fini.set()
        for f in self.fils:
            f.join()
        self.duree = time.monotonic() - self.debut

    def bilan(self):
        rates = [m for m in self.mesures if not m[1]]
        reussites = sorted(m[0] for m in self.mesures if m[1])
        trou = max((b - a for a, b in zip(reussites, reussites[1:])), default=0)
        durees = sorted(m[2] for m in self.mesures if m[1])
        p95 = durees[int(len(durees) * 0.95)] if durees else 0
        dire(f"  {len(self.mesures)} demandes en {self.duree:.0f} s, {len(rates)} ratées, "
             f"plus long silence {trou:.1f} s, 95 % en moins de {p95:.2f} s")
        for t in sorted({re.sub(r"\s+", " ", m[3])[:160] for m in rates})[:3]:
            dire(f"    exemple d'échec : {t}")
        return len(rates), trou


class Modifier:
    """Modifie un fichier du projet le temps d'un essai, et le remet toujours tel qu'il était."""

    def __init__(self, chemin, changer):
        self.chemin, self.changer = RACINE / chemin, changer

    def __enter__(self):
        self.avant = self.chemin.read_text(encoding="utf-8")
        apres = self.changer(self.avant)
        assert apres != self.avant, f"{self.chemin} : rien n'a été modifié"
        self.chemin.write_text(apres, encoding="utf-8")

    def __exit__(self, *_):
        self.chemin.write_text(self.avant, encoding="utf-8")


def ajouter(chemin, ligne="# version d'essai"):
    """Nouvelle version d'un programme : une ligne de plus à la fin de son code."""
    return Modifier(chemin, lambda texte: texte + ligne + "\n")


def signal_au_programme(pod, signal):
    """Envoie un signal au processus d'un conteneur, depuis le nœud (depuis le conteneur, le n° 1 est protégé)."""
    ident = pod["status"]["containerStatuses"][0]["containerID"].split("//")[1]
    pid = json.loads(lancer("docker", "exec", NOEUD, "crictl", "inspect", ident)[1])["info"]["pid"]
    lancer("docker", "exec", NOEUD, "kill", f"-{signal}", str(pid))


# --- essais ----------------------------------------------------------------------------------------------

def sante():
    """Un agent figé (processus suspendu) est mis à l'écart, puis relancé, sans intervention."""
    victime = pods("agent")[0]
    nom, avant = victime["metadata"]["name"], relances(victime)
    lire = lambda: next(p for p in pods("agent") if p["metadata"]["name"] == nom)  # noqa: E731
    with Charge() as c:
        signal_au_programme(victime, "STOP")
        ecarte = attendre(lambda: not pret(lire()))
        relance = attendre(lambda: relances(lire()) > avant and pret(lire()))
    dire(f"  mise à l'écart après {ecarte:.0f} s, relancé et prêt après {ecarte + relance:.0f} s")
    rates, _ = c.bilan()
    verifier("relancé tout seul", relances(lire()) == avant + 1)
    dire(f"  à savoir : {rates} demande(s) perdue(s), envoyées à la copie figée avant sa mise à l'écart")


def memoire():
    """Un programme qui dépasse sa limite est tué et relancé, sans gêner les autres."""
    victime = pods("mcp-maths")[0]
    nom, avant = victime["metadata"]["name"], relances(victime)
    lire = lambda: next(p for p in pods("mcp-maths") if p["metadata"]["name"] == nom)  # noqa: E731
    dire(f"  limite : {victime['spec']['containers'][0]['resources']['limits']['memory']}")
    code, _ = k("exec", nom, "--", "python", "-c", "x = b'x' * 100_000_000; x += b'y' * 200_000_000")
    dire(f"  300 Mo demandés dans le conteneur : code de sortie {code} (137 = tué)")
    attendre(lambda: relances(lire()) > avant and pret(lire()))
    raison = lire()["status"]["containerStatuses"][0]["lastState"]["terminated"]["reason"]
    verifier("tué pour dépassement", raison == "OOMKilled", raison)
    verifier("les autres copies n'ont pas bougé",
             all(relances(p) == 0 for p in pods("mcp-texte")))
    verifier("le service répond", demander()[0])


def secrets():
    """La clé n'est ni dans git, ni dans l'état OpenTofu, ni en clair dans la base du cluster."""
    cle = base64.b64decode(k("get", "secret", "cle-modele", "-o", "jsonpath={.data.LLM_API_KEY}")[1]).decode()
    verifier("la clé est arrivée dans le cluster", len(cle) > 8, f"{len(cle)} caractères")
    # creer.sh contient le nom de la fausse clé : on le retire de la recherche dans git.
    code, ou = lancer("git", "grep", "-lF", cle)
    verifier("absente des fichiers suivis par git", code == 1 or ou == "infra/creer.sh", ou or "aucun fichier")
    etats = list((RACINE / "infra").glob("*/terraform.tfstate*"))
    verifier("absente de l'état OpenTofu", not any(cle in e.read_text() for e in etats), f"{len(etats)} fichiers lus")
    # Preuve par le témoin : un ConfigMap (non chiffré) est retrouvé dans la base, le secret non.
    k("create", "configmap", "temoin", "--from-literal=valeur=temoin-en-clair-0042")
    base = "/var/lib/rancher/k3s/server/db/state.db"
    cherche = lambda t: lancer("docker", "exec", NOEUD, "sh", "-c", f"cat {base}* | grep -acF '{t}'")[1]  # noqa: E731
    temoin, trouve = cherche("temoin-en-clair-0042"), cherche(cle)
    k("delete", "configmap", "temoin")
    verifier("témoin non chiffré retrouvé dans la base", int(temoin) > 0, temoin)
    verifier("clé introuvable en clair dans la base", int(trouve) == 0, trouve)
    ailleurs = k("exec", pods("mcp-maths")[0]["metadata"]["name"], "--", "env")[1]
    verifier("les serveurs MCP ne reçoivent pas la clé", cle not in ailleurs)
    dire("  à savoir : qui possède .outils/kubeconfig peut lire la clé. C'est l'administrateur du cluster.")


def privileges():
    """Aucun privilège dans les conteneurs, et le cluster refuse ceux qui en demandent."""
    for app in ("agent", "mcp-maths", "ui"):
        nom = pods(app)[0]["metadata"]["name"]
        _, statut = k("exec", nom, "--", "python", "-c",
                      "import os;print(os.getuid());print(open('/proc/1/status').read())")
        droits = re.search(r"CapEff:\s*(\w+)", statut)[1]
        verifier(f"{app} : pas root, aucun droit spécial, aucun gain possible",
                 statut[:4] == "1000" and int(droits, 16) == 0 and re.search(r"NoNewPrivs:\s*1", statut) is not None,
                 f"utilisateur {statut[:4]}, droits {droits}")
        _, ecrit = k("exec", nom, "--", "python", "-c", "open('/app/x','w')")
        verifier(f"{app} : fichiers du programme en lecture seule", "Read-only file system" in ecrit)
        code, _ = k("exec", nom, "--", "ls", "/var/run/secrets/kubernetes.io")
        verifier(f"{app} : aucune clé d'accès au cluster dans le conteneur", code != 0)
    for nom, contexte in (("root", '{"runAsUser": 0}'), ("privilegie", '{"privileged": true}')):
        code, message = k("apply", "-f", "-", entree=json.dumps({
            "apiVersion": "v1", "kind": "Pod", "metadata": {"name": f"essai-{nom}"},
            "spec": {"containers": [{"name": "c", "image": "x", "securityContext": json.loads(contexte)}]}}))
        verifier(f"conteneur {nom} refusé par le cluster", code != 0 and "PodSecurity" in message, message[:110])


JOINDRE = """
import socket, sys
for cible in sys.argv[1:]:
    hote, port = cible.rsplit(':', 1)
    try:
        socket.create_connection((hote, int(port)), 3).close(); print(cible, 'passe')
    except Exception as e: print(cible, 'bloque', type(e).__name__)
"""


def reseau():
    """Seules les liaisons prévues passent. Témoin : sans les règles, les mêmes liaisons interdites passent."""
    ip = lambda app: pods(app)[0]["status"]["podIP"]  # noqa: E731
    maths, texte, agent, ui = ip("mcp-maths"), ip("mcp-texte"), ip("agent"), ip("ui")
    relais, internet, api = "10.77.77.3:8080", "1.1.1.1:443", "10.43.0.1:443"
    prevu = {
        "ui": {f"{agent}:8080": True, f"{maths}:8000": False, relais: False, internet: False, api: False},
        "agent": {f"{maths}:8000": True, f"{texte}:8000": True, relais: True, f"{ui}:8501": False,
                  "10.77.77.4:8080": False, internet: False, api: False},
        "mcp-maths": {f"{texte}:8000": False, f"{agent}:8080": False, relais: False, internet: False, api: False},
    }

    def mesurer():
        vu = {}
        for app, cibles in prevu.items():
            nom = pods(app)[0]["metadata"]["name"]
            for ligne in k("exec", nom, "--", "python", "-c", JOINDRE, *cibles)[1].splitlines():
                cible, etat = ligne.split()[:2]
                vu[app, cible] = etat == "passe"
        return vu

    noms = {maths: "mcp-maths", texte: "mcp-texte", agent: "agent", ui: "ui", "10.77.77.3": "relais du modèle",
            "10.77.77.4": "faux modèle en direct", "1.1.1.1": "Internet",
            "10.43.0.1": "API du cluster"}
    avec = mesurer()
    for app, cibles in prevu.items():
        for cible, attendu in cibles.items():
            hote, port = cible.split(":")
            verifier(f"{app} -> {noms[hote]}:{port}", avec[app, cible] == attendu,
                     ("passe" if avec[app, cible] else "bloqué"))
    dire("  Témoin : règles supprimées")
    k("delete", "networkpolicy", "--all")
    time.sleep(5)
    sans = mesurer()
    ouvertes = [(a, c) for (a, c), passe in sans.items() if passe and not prevu[a][c]]
    interdites = sum(not v for c in prevu.values() for v in c.values())
    verifier("sans les règles, les liaisons interdites passent", len(ouvertes) == interdites,
             f"{len(ouvertes)} sur {interdites}")
    code, _ = creer()
    time.sleep(3)
    verifier("creer.sh remet les règles effacées à la main", code == 0 and mesurer() == avec)


def mise_a_jour():
    """Une nouvelle version de l'agent, puis des serveurs MCP, pendant que des demandes arrivent."""
    stable()
    for quoi, fichier in (("l'agent", "agent/app.py"), ("les serveurs MCP", "mcp_servers/maths.py")):
        dire(f"Nouvelle version pour {quoi} (image reconstruite, copiée, déployée par creer.sh)")
        with ajouter(fichier), Charge() as c:
            debut = time.monotonic()
            code, _ = creer()
            duree = time.monotonic() - debut
            stable()
        rates, _ = c.bilan()
        dire(f"  creer.sh : {duree:.0f} s")
        verifier(f"mise à jour pour {quoi} sans perdre une demande", code == 0 and rates == 0, f"{rates} ratées")
        creer()
        stable()
    dire("Témoin : même mise à jour de l'agent sans les précautions (ni attente avant arrêt, ni copie neuve d'abord)")

    def sans_precautions(texte):
        texte = re.sub(r"    type: RollingUpdate\n    rollingUpdate:.*\n", "    type: Recreate\n", texte)
        return re.sub(r"          lifecycle:\n.*\n", "", texte)

    with Modifier("infra/application/manifestes/agent.yaml", sans_precautions):
        code, _ = creer()
        stable()
        with ajouter("agent/app.py"), Charge() as c:
            creer()
            stable()
    rates, _ = c.bilan()
    verifier("la mesure voit bien une coupure quand il y en a une", code == 0 and rates > 0, f"{rates} ratées")
    code, _ = creer()
    verifier("creer.sh remet les réglages d'origine", code == 0)
    stable()


def retour_arriere():
    """Une version qui ne démarre pas n'atteint jamais l'utilisateur ; retour à la précédente."""
    stable()
    with Charge() as c:
        with ajouter("agent/app.py", "raise RuntimeError('version cassée')"):
            debut = time.monotonic()
            code, message = creer()
            dire(f"  creer.sh s'arrête en erreur après {time.monotonic() - debut:.0f} s")
            verifier("la version cassée est signalée", code != 0,
                     next((l for l in message.splitlines() if "Error" in l), "")[:120])
        etats = [pret(p) for p in pods("agent")]
        dire(f"  copies de l'agent : {sum(etats)} anciennes en service, {len(etats) - sum(etats)} neuve(s) jamais prête(s)")
        debut = time.monotonic()
        k("rollout", "undo", "deployment/agent")
        k("rollout", "status", "deployment/agent", "--timeout=120s")
        dire(f"  retour immédiat (kubectl rollout undo) : {time.monotonic() - debut:.1f} s")
        debut = time.monotonic()
        code, _ = creer()
        dire(f"  retour par les fichiers (code d'avant, puis creer.sh) : {time.monotonic() - debut:.0f} s")
        verifier("creer.sh repasse au vert", code == 0)
    rates, _ = c.bilan()
    verifier("aucune demande perdue pendant tout l'épisode", rates == 0, f"{rates} ratées")
    stable()
    dire("Retour arrière depuis une version qui démarre mais répond mal (la vraie urgence)")
    mauvaise = "app.router.routes = [r for r in app.router.routes if getattr(r, 'path', '') != '/chat']"
    with ajouter("agent/app.py", mauvaise):
        code, _ = creer()
    verifier("la mauvaise version est en service : les sondes ne la voient pas", code == 0 and not demander()[0],
             demander()[2][:60])
    debut = time.monotonic()
    k("rollout", "undo", "deployment/agent")
    attendre(lambda: all(demander()[0] for _ in range(6)))
    dire(f"  service rétabli par kubectl rollout undo en {time.monotonic() - debut:.0f} s")
    creer()
    stable()


def panne_mcp():
    """Un serveur MCP s'arrête pendant une demande, entre la découverte des outils et leur appel."""
    stable()

    def pendant(action, question="attendre 6"):
        resultat = {}
        fil = threading.Thread(target=lambda: resultat.update(r=demander(question, 400)))
        fil.start()
        time.sleep(3)
        action()
        fil.join()
        return resultat["r"]

    tuer = lambda *noms: k("delete", "pod", "--grace-period=0", "--force", *noms)  # noqa: E731
    dire("Une copie sur deux tuée brutalement")
    r = pendant(lambda: tuer(pods("mcp-maths")[0]["metadata"]["name"]))
    verifier("la demande aboutit", r[0], f"{r[1]:.1f} s")
    stable()

    dire("Les deux copies tuées ensemble")
    debut = time.monotonic()
    r = pendant(lambda: tuer(*[p["metadata"]["name"] for p in pods("mcp-maths")]), "attendre 4")
    dire(f"  demande en cours : {'aboutit' if r[0] else 'échoue'} en {r[1]:.1f} s : {r[2][:200]}")
    attendre(lambda: demander()[0])
    dire(f"  service rétabli tout seul au plus tard {time.monotonic() - debut - 3:.0f} s après la panne")
    stable()

    dire("Serveur retiré pour de bon (zéro copie)")
    r = pendant(lambda: (k("scale", "deployment/mcp-maths", "--replicas=0"),
                         k("wait", "--for=delete", "pod", "-l", "app=mcp-maths", "--timeout=60s")), "attendre 15")
    dire(f"  demande en cours : {r[2][:200]}")
    verifier("la demande en cours échoue en le disant, sans rester bloquée", not r[0] and r[1] < 60, f"{r[1]:.0f} s")
    r = demander()
    verifier("la demande suivante nomme le serveur absent", "maths" in r[2], r[2][:140])
    creer()
    stable()
    verifier("creer.sh remet le nombre de copies", demander()[0])

    dire("Une copie figée (elle accepte les connexions mais ne répond plus)")
    victime = pods("mcp-maths")[0]
    with Charge() as c:
        signal_au_programme(victime, "STOP")
        time.sleep(45)
    rates, _ = c.bilan()
    pire = max(m[2] for m in c.mesures)
    dire(f"  demande la plus lente : {pire:.0f} s ; {rates} ratée(s) : le cas que deux copies ne couvrent pas")
    stable()


def copies():
    """Débit avec 1, 2 puis 4 copies, sous 32 demandes simultanées."""
    debits = {}
    for n in (1, 2, 4):
        code, _ = creer("-var", f"copies={n}")
        stable()
        with Charge(32) as c:
            time.sleep(20)
        dire(f"{n} copie(s) de l'agent et de chaque serveur MCP")
        rates, _ = c.bilan()
        debits[n] = sum(m[1] for m in c.mesures) / c.duree
        dire(f"  débit : {debits[n]:.1f} demandes par seconde")
        verifier(f"{n} copie(s) : aucune demande ratée", code == 0 and rates == 0, f"{rates} ratées")
    verifier("quatre copies servent plus qu'une", debits[4] > debits[1] * 1.3, f"x {debits[4] / debits[1]:.1f}")
    creer()
    stable()


def compose():
    """La même application avec Docker Compose : mémoire, démarrage, coupure pendant une mise à jour."""
    agent = "http://127.0.0.1:18611"
    base = ("docker", "compose", "-p", "essai-k8s-compose", "-f", "docker-compose.yml",
            "-f", "infra/essais/docker-compose.comparaison.yml")
    services = ("faux", "mcp-maths", "mcp-texte", "agent", "ui")

    def mo(*noms):
        """Mémoire réellement tenue par des conteneurs Docker (sans le cache de fichiers), en Mo."""
        total = 0
        for nom in noms:
            ident = lancer("docker", "inspect", "-f", "{{.Id}}", nom)[1]
            stat = pathlib.Path(f"/sys/fs/cgroup/system.slice/docker-{ident}.scope/memory.stat")
            v = dict(l.split() for l in stat.read_text().splitlines())
            total += int(v["anon"]) + int(v["kernel"]) + int(v["shmem"])
        return total / 2**20

    try:
        lancer(*base, "build", *services[1:])
        debut = time.monotonic()
        code, message = lancer(*base, "up", "-d", "--wait", *services)
        verifier("Compose démarre", code == 0 and demander(agent=agent)[0], message[-120:] if code else "")
        dire(f"  démarrage, images déjà construites : {time.monotonic() - debut:.0f} s")
        time.sleep(20)
        quatre = [f"essai-k8s-compose-{s}-1" for s in services[1:]]
        dire(f"  mémoire, Compose, 4 programmes : {mo(*quatre):.0f} Mo")
        creer("-var", "copies=1")
        stable()
        [demander() for _ in range(5)]
        dire(f"  mémoire, Kubernetes, les 4 mêmes programmes : {mo(NOEUD) + mo('essai-k8s-relais-llm'):.0f} Mo")
        creer()
        stable()
        [demander() for _ in range(5)]
        dire(f"  mémoire, Kubernetes, 7 copies : {mo(NOEUD) + mo('essai-k8s-relais-llm'):.0f} Mo")
        dire("  Nouvelle version de l'agent avec Compose")
        with ajouter("agent/app.py"), Charge(agent=agent) as c:
            lancer(*base, "up", "-d", "--build", "--wait", *services)
        rates, _ = c.bilan()
        dire(f"  demandes ratées pendant la mise à jour : {rates}")
    finally:
        lancer(*base, "down", "--rmi", "local", "--volumes")


def reconstruction():
    """Tout détruire, vérifier qu'il ne reste rien et que rien d'autre n'a bougé, tout recréer."""
    def inventaire():
        images = set(lancer("docker", "images", "-a", "--format", "{{.Repository}}:{{.Tag}} {{.ID}}")[1].splitlines())
        return {
            "conteneurs": set(lancer("docker", "ps", "-aq", "--no-trunc")[1].split()),
            "volumes": set(lancer("docker", "volume", "ls", "-q")[1].split()),
            "réseaux": set(lancer("docker", "network", "ls", "-q", "--no-trunc")[1].split()),
            "images": images}

    avant = inventaire()
    debut = time.monotonic()
    code, message = lancer("infra/detruire.sh")
    dire(f"  destruction : {time.monotonic() - debut:.0f} s")
    verifier("detruire.sh réussit", code == 0, message.splitlines()[-1])
    apres = inventaire()
    for quoi in avant:
        dire(f"  {quoi} : {len(avant[quoi])} -> {len(apres[quoi])} (retirés {len(avant[quoi] - apres[quoi])}, "
             f"ajoutés {len(apres[quoi] - avant[quoi])})")
    dire(f"  images retirées : {', '.join(sorted(avant['images'] - apres['images']))}")
    verifier("plus aucun port 1860x", "1860" not in lancer("ss", "-ltn")[1])
    verifier("plus de clé d'accès ni d'état", not (RACINE / ".outils/kubeconfig").exists()
             and not list((RACINE / "infra").glob("*/terraform.tfstate*")))
    debut = time.monotonic()
    code, _ = creer()
    dire(f"  reconstruction complète : {time.monotonic() - debut:.0f} s (images Docker de base déjà en cache)")
    verifier("le service répond aussitôt", code == 0 and demander()[0])


ESSAIS = [sante, memoire, secrets, privileges, reseau, mise_a_jour, retour_arriere, panne_mcp, copies, compose,
          reconstruction]

if __name__ == "__main__":
    verrou = open(RACINE / ".outils/essais.verrou", "w")  # deux séries à la fois se fausseraient l'une l'autre
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("Des essais tournent déjà.")
    voulus = sys.argv[1:] or [e.__name__ for e in ESSAIS]
    for essai in ESSAIS:
        if essai.__name__ in voulus:
            sortie.clear()
            dire(f"== {essai.__name__} : {essai.__doc__}")
            try:
                essai()
            except Exception as e:  # noqa: BLE001
                verifier("essai mené à son terme", False, f"{type(e).__name__} : {e}")
            RESULTATS.mkdir(exist_ok=True)
            (RESULTATS / f"{essai.__name__}.txt").write_text("\n".join(sortie) + "\n", encoding="utf-8")
    print(f"\n{'TOUT EST VERT' if not echecs else f'{len(echecs)} ÉCHEC(S) : ' + ', '.join(echecs)}")
    sys.exit(bool(echecs))
