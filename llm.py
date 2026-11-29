import json, sys, anthropic, subprocess
from analyse import parser_json, pods_en_erreur, pods_instables
from dotenv import load_dotenv


load_dotenv()
client = anthropic.Anthropic()

PRIX_ENTREE = 0.10   # $ par million de tokens en entrée (prompt < 100k tokens)
PRIX_SORTIE = 0.50   # $ par million de tokens en sortie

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

def afficher_consommation(usage):
    if usage is None:
        return
    token_entree = usage.input_tokens
    token_sortie = usage.output_tokens
    prix = token_entree * PRIX_ENTREE / 1_000_000 + token_sortie * PRIX_SORTIE / 1_000_000
    print("Entrée :", token_entree)
    print("Sortie :", token_sortie)
    print(f"Prix : {prix:.6f} $")
    

if __name__ == "__main__":
    datas = recuperer_pods("demo")
    if datas is None:
        sys.exit(1)
    pods = parser_json(datas)
    #print(construire_description(pods))
    texte, usage = diagnostiquer(pods)
    print(texte)
    afficher_consommation(usage)
   
