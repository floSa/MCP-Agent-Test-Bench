# Les erreurs rencontrées, et ce qu'elles apprennent

Les cinq premières sont arrivées pendant la construction, le 25 décembre 2026. Les corrections sont dans les fichiers ; chaque cas dit ce qu'on verrait sans elles.

## Dès deux copies, presque toutes les demandes échouaient

**Vu** : 10 demandes ratées sur 11, `Session terminated` ou « serveur MCP injoignable », alors que tout s'affichait prêt.

**Cause** : par défaut, un serveur FastMCP garde une session dans sa mémoire. Une demande ouvre la session sur la copie A, la suite arrive sur la copie B, qui ne la connaît pas. Avec une seule copie, donc avec Docker Compose, le défaut est invisible.

**Correction** : `FASTMCP_STATELESS_HTTP=true` dans les manifestes des serveurs MCP. Ensuite, 40 demandes réussies sur 40.

**À retenir** : passer à plusieurs copies n'est pas un réglage de Kubernetes, c'est une propriété du programme. L'interface Streamlit garde elle aussi la conversation en mémoire : elle reste à une copie.

## Un programme figé restait en place deux minutes et demie

**Vu** : agent suspendu exprès ; la sonde de vie échoue, mais la copie n'est pas relancée en deux minutes.

**Cause** : l'agent a 120 secondes pour finir ses réponses avant un arrêt (`terminationGracePeriodSeconds`). Ce délai s'applique aussi à l'arrêt décidé par la sonde, et un programme figé n'écoute pas la demande d'arrêt.

**Correction** : un délai propre à la sonde, `livenessProbe.terminationGracePeriodSeconds: 5`. La copie est de nouveau prête en une demi-minute environ.

## `Provider produced inconsistent result after apply`

**Vu** : à partir de la deuxième mise à jour, OpenTofu s'arrête en erreur alors que la mise à jour a réussi.

**Cause** : Kubernetes écrit un numéro de révision dans les annotations du Deployment ; le fournisseur `hashicorp/kubernetes` 3.6.0 ne s'attend à voir bouger les annotations que si le fichier les change aussi.

**Correction** : une annotation `empreinte`, calculée depuis le manifeste, qui change avec lui (`infra/application/main.tf`).

**Même message après `kubectl rollout restart`**, et cette fois à chaque passage : la commande ajoute une annotation au modèle de pod, qui en avait déjà une. L'annotation a été remplacée par une variable d'environnement.

## Un réglage changé à la main n'était pas remis

**Vu** : stratégie passée de `RollingUpdate` à `Recreate` avec `kubectl patch`. `creer.sh` échoue ensuite sur `API response status: Failure`.

**Cause** : OpenTofu ne remet que ce qui est écrit. Le manifeste donnait `maxSurge` mais pas `type`, valeur par défaut ; l'API recevait donc un mélange des deux stratégies.

**Correction** : écrire `type: RollingUpdate`. Règle générale : écrire tout réglage auquel on tient, même s'il est déjà la valeur par défaut.

## L'interface répondait, l'agent refusait tout

**Vu** : `127.0.0.1:18600` fonctionne, `127.0.0.1:18601` refuse la connexion.

**Cause** : les règles réseau s'appliquent aussi à ce qui arrive de la machine, vu du cluster comme `10.77.77.1`. L'agent n'acceptait que l'interface.

**Correction** : autoriser cette seule adresse, pour l'agent comme pour l'interface. Après une création, la règle met une à deux secondes à s'appliquer : une première demande immédiate peut être refusée.

## Évitées d'avance

Les deux premiers messages ont été provoqués pour vérifier.

| Piège | Ce qu'on verrait | Parade dans les fichiers |
|---|---|---|
| `USER app` dans l'image, `runAsNonRoot` dans le manifeste | `container has runAsNonRoot and image has non-numeric user (app), cannot verify user is non-root` | `runAsUser: 1000` |
| réseau Docker en `172.30.x.x` | `Pool overlaps with other one` : la plage est déjà prise | `10.77.77.0/24`, hors des plages que Docker distribue |
| le modèle désigné par son adresse | tout casse quand LLM-Service redémarre avec une autre adresse | le relais retrouve `llm-central` par son nom |
| `docker compose down` ou `docker system prune` pour « nettoyer » | touche aux autres projets | `infra/detruire.sh`, qui ne connaît que ses propres objets |

## Lire une panne

1. `infra/kubectl.sh -n essai-k8s get pods` : quelle copie n'est pas `1/1 Running` ?
2. `describe pod <nom>`, section « Events » en bas : image absente, sonde en échec, mémoire dépassée (`OOMKilled`).
3. `logs <nom> --previous` : les dernières lignes avant la relance.
4. Le cluster lui-même ne répond pas : `docker logs --tail 50 essai-k8s-noeud`.
5. Rien n'est clair : `infra/detruire.sh`, puis `infra/creer.sh`. Moins de deux minutes, et rien à perdre : l'application ne garde aucune donnée.
