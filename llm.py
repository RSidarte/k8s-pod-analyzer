import json, sys, anthropic, subprocess, csv, os, argparse
from kubernetes import client as k8s_client, config as k8s_config
from analyse import parser_json, pods_en_erreur, pods_instables
from dotenv import load_dotenv
from datetime import datetime
from urllib3.exceptions import MaxRetryError,  NewConnectionError
from kubernetes.client.rest import ApiException

load_dotenv()

client = anthropic.Anthropic()


PRIX_ENTREE = 0.10  # $ par million de tokens en entrée (prompt < 100k tokens)
PRIX_SORTIE = 0.50  # $ par million de tokens en sortie

SYSTEME = (
    "Tu es un expert SRE Kubernetes. "
    "Le cluster est un cluster kind local, sans metrics-server. "
    "Les commandes seront lancées dans PowerShell sous Windows : "
    "n'utilise pas de syntaxe bash comme $(...), grep ou les pipes Unix. "
    "Pour filtrer, utilise les options de kubectl (-o jsonpath, --field-selector). "
    "Pour chaque pod, donne la cause probable et les commandes kubectl à lancer. "
    "Sois concis."
    "Au maximum 3 commandes par pod. Pas de section de synthèse."
)


def recuperer_pods(namespace):
    resultat = subprocess.run(
        ["kubectl", "get", "pods", "-n", namespace, "-o", "json"],
        capture_output=True,
        text=True,
    )
    if resultat.returncode != 0:
        print(f"❌ Erreur kubectl : {resultat.stderr}")
        return None
    return json.loads(resultat.stdout)

def recuperer_logs(nom, namespace):
    resultat = subprocess.run(
        ["kubectl", "logs", nom, "-n", namespace, "--previous", "--tail=20"],
        capture_output=True,
        text=True,
    )
    if resultat.returncode != 0:
        return None
    logs = resultat.stdout.strip()
    if not logs or logs.startswith("unable to retrieve container logs"):
        return None
    return logs


def construire_description(pods):
    lignes = []
    noms_a_verifier = pods_en_erreur(pods) + pods_instables(pods)
    for pod in pods:
        if pod["nom"] in noms_a_verifier:
            ligne = (
                f"{pod['nom']} : statut {pod['statut']}, "
                f"restarts: {pod['restarts']}, namespace: {pod['namespace']}"
            )
            if pod["kind"]:
                ligne += f", géré par: {pod['kind']}"
            else:
                ligne += ", pod nu (sans contrôleur)"
            if pod["derniere_erreur"]:
                ligne += f", dernière erreur: {pod['derniere_erreur']}, code sortie: {pod['code_sortie']}"
            if pod["raison_pending"]:
                ligne += f", raison pending: {pod['raison_pending']}"
            if pod["commande"]:
                ligne += f", commande: {pod['commande']}"
            logs = pod.get("logs")
            if logs:
                ligne += f"\n  Logs précédents :\n{logs}"
            lignes.append(ligne)
    return "\n".join(lignes)


def diagnostiquer(pods):
    description = construire_description(pods)
    if not description:
        return "✅ Aucun pod à diagnostiquer", None
    message = client.messages.create(
        model="claude-haiku-5-5",
        max_tokens=2000,
        system=SYSTEME,
        messages=[
            {"role": "user", "content": f"Voici les pods à problème :\n{description}"}
        ],
    )
    textes = []
    for bloc in message.content:
        if bloc.type == "text":
            textes.append(bloc.text)
    if message.stop_reason == "max_tokens":
        textes.append("⚠️ Réponse tronquée")
    return "\n".join(textes), message.usage


def calculer_cout(usage):
    if usage is None:
        return
    return (
        usage.input_tokens * PRIX_ENTREE / 1_000_000
        + usage.output_tokens * PRIX_SORTIE / 1_000_000
    )


def afficher_consommation(usage):
    if usage is None:
        return
    print("Entrée :", usage.input_tokens)
    print("Sortie :", usage.output_tokens)
    print(f"Prix : {calculer_cout(usage):.6f} $")


def enregistrer_consommation(usage):
    if usage is None:
        return
    maintenant = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    fichier_existe = os.path.exists("consommation.csv")
    with open("consommation.csv", "a", newline="") as fichier:
        writer = csv.writer(fichier)
        if not fichier_existe:
            writer.writerow(["date", "tokens_entree", "tokens_sortie", "cout_usd"])
        writer.writerow(
            [
                maintenant,
                usage.input_tokens,
                usage.output_tokens,
                round(calculer_cout(usage), 6),
            ]
        )


def recuperer_pods_api(namespace):
    try:
        k8s_config.load_kube_config()
        api = k8s_client.CoreV1Api()
        reponse = api.list_namespaced_pod(namespace, _request_timeout=10)
    except MaxRetryError as erreur:
        if isinstance(erreur.reason, NewConnectionError):
            print("❌ Connexion refusée : le cluster est arrêté.")
        else:
            print("❌ Le cluster ne répond pas (délai dépassé).")
        return None
    except ApiException as erreur:
        print(f"❌ Erreur de l'API Kubernetes : {erreur.status} {erreur.reason}")
        return None
    return api.api_client.sanitize_for_serialization(reponse)

if __name__ == "__main__":
    arg_parser = argparse.ArgumentParser(description="Diagnostic IA des pods Kubernetes")
    arg_parser.add_argument(
        "-n", "--namespace", default="demo", help="namespace à analyser"
    )
    arg_parser.add_argument(
        "--sans-ia",
        action="store_true",
        help="affichage de la description sans appel à IA",
    )

    args = arg_parser.parse_args()


    datas = recuperer_pods_api(args.namespace)
    if datas is None:
        sys.exit(1)
    pods = parser_json(datas)

    for pod in pods:
        if pod["derniere_erreur"]:
            pod["logs"] = recuperer_logs(pod["nom"], pod["namespace"])
    if args.sans_ia:
        print(construire_description(pods) or "✅ Aucun pod à diagnostiquer")
    else:
        texte, usage = diagnostiquer(pods)
        print(texte)
        afficher_consommation(usage)
        enregistrer_consommation(usage)
