from kubernetes import client as k8s_client
from kubernetes.client.rest import ApiException
from llm import (
    charger_config,
    recuperer_pods_api,
    construire_description,
    client,
    recuperer_logs,
    afficher_consommation,
    enregistrer_consommation,
)
from analyse import parser_json
from types import SimpleNamespace

OUTILS = [
    {
        "name": "lister_pods_en_erreur",
        "description": "Liste les pods en erreur ou instables d'un namespace Kubernetes, avec leur statut, leur dernière erreur et leur commande.",
        "input_schema": {
            "type": "object",
            "properties": {
                "namespace": {
                    "type": "string",
                    "description": "Le namespace à analyser",
                }
            },
            "required": ["namespace"],
        },
    },
    {
        "name": "lire_logs",
        "description": "Lit les 20 dernières lignes de logs du conteneur précédent d'un pod, utile pour comprendre pourquoi il a redémarré ou planté.",
        "input_schema": {
            "type": "object",
            "properties": {
                "nom": {
                    "type": "string",
                    "description": "Le nom du pod à lire",
                },
                "namespace": {
                    "type": "string",
                    "description": "Le namespace à lire",
                },
            },
            "required": ["nom", "namespace"],
        },
    },
    {
        "name": "lire_evenements",
        "description": "Lit les événements d'un pod qui expliquent les problèmes de planification, de téléchargement d'image ou les redémarrages.",
        "input_schema": {
            "type": "object",
            "properties": {
                "nom": {
                    "type": "string",
                    "description": "Le nom du pod à lire",
                },
                "namespace": {
                    "type": "string",
                    "description": "Le namespace à lire",
                },
            },
            "required": ["nom", "namespace"],
        },
    },
    {
        "name": "decrire_ressources",
        "description": (
            "Décrit les ressources demandées (requests) et les limites (limits) de chaque "
            "conteneur d'un pod, ainsi que la capacité allouable (allocatable) des nœuds du "
            "cluster. Utile pour un pod Pending par manque de ressources ou un conteneur OOMKilled."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "nom": {
                    "type": "string",
                    "description": "Le nom du pod à lire",
                },
                "namespace": {
                    "type": "string",
                    "description": "Le namespace à lire",
                },
            },
            "required": ["nom", "namespace"],
        },
    },
]

SYSTEME_AGENT = (
    "Tu es un agent SRE Kubernetes en lecture seule. "
    "Utilise les outils pour enquêter avant de conclure. "
    "Réponds uniquement à la question posée, de façon concise. "
    "Si une information manque, dis-le au lieu de supposer."
)


def lister_pods_en_erreur(api, namespace):
    datas = recuperer_pods_api(api, namespace)
    if datas is None:
        return "Erreur : impossible de récupérer les pods de ce namespace."
    pods = parser_json(datas)
    description = construire_description(pods)
    return description or "Aucun pod en erreur dans ce namespace."


def lire_logs(api, nom, namespace):
    logs = recuperer_logs(api, nom, namespace)
    return logs or f"Aucun log précédent disponible pour le pod {nom}."


def lire_evenements(api, nom, namespace):
    try:
        reponse = api.list_namespaced_event(
            namespace,
            field_selector=f"involvedObject.name={nom}",
            _request_timeout=10,
        )
    except ApiException:
        return None
    lignes = []
    for evenement in reponse.items:
        lignes.append(
            f"{evenement.type} {evenement.reason} (x{evenement.count}) : {evenement.message}"
        )
    return "\n".join(lignes) or "Aucun événement pour ce pod."


def decrire_ressources(api, nom, namespace):
    try:
        pod = api.read_namespaced_pod(nom, namespace, _request_timeout=10)
        noeuds = api.list_node(_request_timeout=10)
    except ApiException:
        return "Erreur : impossible de lire les ressources du pod ou des nœuds."
    lignes = [f"Pod {nom} (nœud : {pod.spec.node_name or 'aucun, non planifié'})"]
    for conteneur in pod.spec.containers:
        lignes.append(
            f"  Conteneur {conteneur.name} : "
            f"requests={conteneur.resources.requests}, limits={conteneur.resources.limits}"
        )

    for noeud in noeuds.items:
        lignes.append(
            f"Nœud {noeud.metadata.name} : allocatable={noeud.status.allocatable}"
        )

    return "\n".join(lignes)


def executer_outil(api, nom, parametres):
    if nom == "lister_pods_en_erreur":
        return lister_pods_en_erreur(api, parametres["namespace"])
    elif nom == "lire_logs":
        return lire_logs(api, parametres["nom"], parametres["namespace"])
    elif nom == "lire_evenements":
        return lire_evenements(api, parametres["nom"], parametres["namespace"])
    elif nom == "decrire_ressources":
        return decrire_ressources(api, parametres["nom"], parametres["namespace"])
    return f"Erreur : outil inconnu {nom}"


def lancer_agent(api, question):
    messages = [{"role": "user", "content": question}]
    total = SimpleNamespace(input_tokens=0, output_tokens=0)
    for tour in range(10):  # sécurité : 10 tours maximum
        message = client.messages.create(
            model="claude-haiku-5-5",
            max_tokens=2000,
            tools=OUTILS,
            system=SYSTEME_AGENT,
            messages=messages,
        )
        total.input_tokens += message.usage.input_tokens
        total.output_tokens += message.usage.output_tokens
        messages.append({"role": "assistant", "content": message.content})

        if message.stop_reason != "tool_use":  # Claude a terminé
            texte = "\n".join(b.text for b in message.content if b.type == "text")
            return texte, total
        resultats = []
        for bloc in message.content:
            if bloc.type == "tool_use":
                print(f"🔧 {bloc.name}({bloc.input})")
                resultat = executer_outil(api, bloc.name, bloc.input)
                resultats.append(
                    {"type": "tool_result", "tool_use_id": bloc.id, "content": resultat}
                )
        messages.append({"role": "user", "content": resultats})

    return "⚠️ L'agent a atteint la limite de tours sans conclure."


if __name__ == "__main__":
    charger_config()
    api = k8s_client.CoreV1Api()
    texte, total = lancer_agent(
        api, "Pourquoi le pod worker-pending du namespace demo est en pending ?"
    )
    print(texte)
    afficher_consommation(total)
    enregistrer_consommation(total)
