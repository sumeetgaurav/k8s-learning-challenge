# Frontend Coffee Shop — Kubernetes Deployment

## Objective

Deploy the `frontend-coffee-shop` web app (image: `sumeetgaurav/coffee-shop:latest`, a Flask app
listening on port 8000 with a Contact Us form that sends email via SMTP) onto a Kubernetes
cluster, isolated in its own namespace, with:

- **4 replicas** of the app behind a single **LoadBalancer Service** on port 80
- **SMTP/email credentials and the Flask secret key** injected as environment variables from a
  Kubernetes Secret, never hard-coded into the deployment manifest or committed to git

## Project layout

| File                  | Purpose                                                                 |
|------------------------|--------------------------------------------------------------------------|
| `namespace.yml`         | Creates the `frontend-coffee-shop` namespace                             |
| `secrets.yml`           | Template/documentation of the required Secret keys (placeholder values only — safe to commit) |
| `secrets.local.yml`     | Real secret values, used only for local/CI apply. **Git-ignored — never commit.** |
| `deployment.yml`        | Deployment: 4 replicas, container port 8000, env vars loaded from the Secret |
| `service.yml`           | LoadBalancer Service exposing port 80 → container port 8000              |

## Prerequisites

- `kubectl` configured against the target cluster (e.g. an EKS cluster)
- The real SMTP/email values filled into `secrets.local.yml` (copy the keys from `secrets.yml` if
  that file doesn't exist locally)

## Commands to deploy

Apply in this order — the namespace must exist before anything that references it:

```bash
# 1. Create the namespace (either way works — pick one)
kubectl create namespace frontend-coffee-shop
# or, using the manifest:
kubectl apply -f namespace.yml

# list all namespaces to confirm it was created
kubectl get namespaces

# 2. Create the Secret (use the real values in secrets.local.yml, not secrets.yml)
kubectl apply -f secrets.local.yml

# 3. Create the Deployment and Service
kubectl apply -f deployment.yml -f service.yml
```

Alternatively, create the Secret imperatively without keeping any file with real values on disk:

```bash
kubectl create secret generic frontend-coffee-shop-secrets -n frontend-coffee-shop \
  --from-literal=SECRET_KEY='<real-flask-secret-key>' \
  --from-literal=SMTP_HOST=smtp.gmail.com \
  --from-literal=SMTP_PORT=587 \
  --from-literal=SMTP_USER='<real-smtp-user>' \
  --from-literal=SMTP_PASSWORD='<real-smtp-password>' \
  --from-literal=CONTACT_RECEIVER_EMAIL='<real-receiver-email>'
```

## Verifying the deployment

```bash
kubectl get all -n frontend-coffee-shop
kubectl get pods -n frontend-coffee-shop -w
kubectl get svc frontend-coffee-shop-service -n frontend-coffee-shop
```

Once the Service has an external IP/hostname (LoadBalancer), the app is reachable on port 80 at
that address.

## Tearing down

```bash
kubectl delete -f service.yml -f deployment.yml
kubectl delete -f secrets.local.yml
kubectl delete -f namespace.yml
```

## Security notes

- `secrets.yml` holds placeholders only; real credentials live in `secrets.local.yml`, which is
  excluded from git via `.gitignore` (`**/*.local.yml`).
- Kubernetes Secrets are base64-encoded, not encrypted — restrict RBAC `get`/`list` access to
  Secrets in this namespace, and enable etcd envelope encryption (KMS) at the cluster level for
  defense in depth.
