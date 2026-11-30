# k8s-pod-analyzer

A small Python tool that analyzes Kubernetes pod status and generates a health report.

## Features

- Parses `kubectl get pods` output (text or JSON format)
- Counts pods by status and by namespace
- Detects failing pods (not Running)
- Detects unstable pods (more than 5 restarts)
- Handles missing files and edge cases (empty cluster, missing container statuses)
- AI-powered diagnosis of failing pods (Claude API)
- Tracks token usage and estimated cost per diagnosis (CSV history)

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

Requires `kubectl` configured on a cluster. To try it locally with [kind](https://kind.sigs.k8s.io/):

```bash
kind create cluster --name formation
kubectl apply -f demo.yaml      # creates 3 failing pods in the "demo" namespace
python llm.py

python llm.py -n my-namespace       # analyze another namespace
python llm.py --sans-ia             # describe failing pods without calling the AI

```

## Example output

### Health report (`analyse`.py)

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

> #### worker-pending
>
> **Cause probable :** la requête CPU du pod dépasse la capacité allouable du seul nœud kind. Le scheduler ne peut pas le placer et la préemption ne sert à rien.
>
> **Commandes :** `kubectl describe pod worker-pending -n demo`, `kubectl describe nodes`…

```
Entrée : 425
Sortie : 1358
Prix : 0.000722 $
```

## Roadmap

- [x] Add an AI-generated diagnosis for failing pods
- [x] Fetch pod data from a live cluster (kubectl)
- [x] Enrich AI context with termination reason, exit code and scheduling failures
- [x] Track token usage and cost
- [x] Read the namespace from command-line arguments
- [x] Send previous container logs to the AI diagnosis
- [ ] Fetch pod data with the official Kubernetes Python client