# k8s-pod-analyzer

A Python tool that analyzes Kubernetes pod health and uses an LLM (Claude) to diagnose failing pods.

## Features

- Parses `kubectl get pods` output (text or JSON format)
- Counts pods by status and by namespace
- Detects failing pods (not Running) and unstable pods (more than 5 restarts)
- Fetches pods and logs from a live cluster through the official Kubernetes Python client
- AI-powered diagnosis of failing pods (Claude API)
- Enriches the AI context with termination reasons, exit codes, scheduling failures, pod owner, container commands and previous logs
- Tracks token usage and estimated cost per diagnosis (CSV history)
- Command-line options: `--namespace`, `--sans-ia`
- Clear error messages when the cluster is unreachable or the API returns an error
- Handles edge cases (empty namespace, missing container statuses, unavailable logs)
- Runs as a Kubernetes CronJob with least-privilege RBAC and a hardened security context

## Installation

Requires Python 3.10+.

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
```

## Configuration

The AI diagnosis requires an Anthropic API key.

```bash
cp .env.example .env
```

Then edit `.env` and set `ANTHROPIC_API_KEY`. Never commit this file.

## Usage

### Health report from a file

```bash
kubectl get pods -A -o json > pods.json
python analyse.py
```

### AI diagnosis on a live cluster

Requires a kubeconfig pointing to a cluster (`~/.kube/config`). To try it locally with [kind](https://kind.sigs.k8s.io/):

```bash
kind create cluster --name formation
kubectl apply -f demo.yaml          # creates 3 failing pods in the "demo" namespace

python llm.py                       # AI diagnosis of the "demo" namespace
python llm.py -n my-namespace       # analyze another namespace
python llm.py --sans-ia             # describe failing pods without calling the AI
```

### Run in the cluster as a CronJob

The analyzer can run inside the cluster with a read-only ServiceAccount, a hardened container (non-root, read-only filesystem, no capabilities) and a persistent volume for the cost history.

```bash
docker build -t k8s-pod-analyzer:0.3 .
kind load docker-image k8s-pod-analyzer:0.3 --name formation

kubectl apply -f cronjob.yaml
kubectl create secret generic anthropic -n analyzer --from-env-file=anthropic.env   # file containing only ANTHROPIC_API_KEY=...

kubectl create job test-1 --from=cronjob/pod-analyzer -n analyzer   # run once without waiting
kubectl logs -n analyzer job/test-1
```

## Example output

### Health report (`analyse.py`)

```
=== Rapport du cluster ===
Total : 4 pods
=== Par statut ===
Running : 3
Pending : 1
=== Par namespace ===
prod : 2
batch : 2
Pods en erreur : worker-1
Pods instables (> 5 restarts) : api-2, worker-2
```

### AI diagnosis (`llm.py`), excerpt

> #### worker-crash
>
> **Cause probable :** la commande `sh -c "echo démarrage; exit 1"` se termine immédiatement avec le code 1. Le pod étant nu avec `restartPolicy: Always` par défaut, kubelet le relance en boucle.
>
> #### worker-pending
>
> **Cause probable :** la requête CPU du pod dépasse la capacité allouable du seul nœud kind. Le scheduler ne peut pas le placer et la préemption ne sert à rien.

```
Entrée : 474
Sortie : 1305
Prix : 0.000700 $
```

## Roadmap

- [x] Add an AI-generated diagnosis for failing pods
- [x] Fetch pod data from a live cluster (kubectl)
- [x] Enrich AI context with termination reason, exit code and scheduling failures
- [x] Track token usage and cost
- [x] Read the namespace from command-line arguments
- [x] Send previous container logs to the AI diagnosis
- [x] Fetch pod data with the official Kubernetes Python client
- [x] Run as a Kubernetes CronJob with in-cluster configuration
- [ ] Compare diagnosis quality and cost across several LLMs
- [ ] Turn the analyzer into an agent using Claude tool use