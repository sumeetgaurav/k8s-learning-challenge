# ☸️🗄️ StatefulSet Project (Not Production-Grade) — Enquiry Form with MySQL on Dynamically Provisioned EBS Volumes

A Flask-based "Course Enquiry" web app backed by a MySQL **StatefulSet**, demonstrating stable
pod identity, stable DNS, and persistent storage via dynamically provisioned AWS EBS volumes.
Non-sensitive configuration lives in a **ConfigMap**, and all credentials (DB + SMTP) live in
**Secrets** — nothing is hardcoded in the manifests or the app's defaults.

## Table of Contents

- [Architecture Overview](#architecture-overview)
- [Repository Files](#repository-files)
- [Implementation Steps](#implementation-steps)
  1. [Install Helm](#step-1--install-helm)
  2. [Attach IAM Policy to Worker Node Role](#step-2--attach-iam-policy-to-worker-node-role)
  3. [Install AWS EBS CSI Driver](#step-3--install-aws-ebs-csi-driver)
  4. [Create Custom StorageClass](#step-4--create-custom-storageclass-retain-policy)
  5. [Create Headless Service for MySQL](#step-5--headless-service-for-mysql)
  6. [Deploy MySQL StatefulSet](#step-6--mysql-statefulset-5gi-persistent-volume)
  7. [ConfigMap & Secrets (App Configuration)](#step-6b--configmap--secrets-app-configuration)
  8. [Flask Application](#step-7--python-flask-application)
  9. [Dockerfile](#step-8--dockerfile)
  10. [Build & Push the Image](#step-9--build--push-image)
  11. [Deploy the App (2 Replicas)](#step-10--deployment-2-app-pods)
  12. [Expose the App](#step-11--service-for-app)
  13. [Email Notification on Submission](#step-11b--email-notification-on-submission)
  14. [Verify Persistence](#step-12--persistence-verification)
  15. [Critical Test — Pod Deletion](#step-13--critical-test-statefulset-magic)
- [StatefulSet Replica Behavior](#statefulset-replica-behavior)
- [Manifest Apply Order (Quick Reference)](#manifest-apply-order-quick-reference)
- [Command Reference](#command-reference)
- [Known Limitations (Not Production-Grade)](#known-limitations-not-production-grade)

---

## Architecture Overview

```
                         ┌───────────────────────┐
  Client ──> NodePort ──>│   flask-service (Svc)  │
   :30007                └───────────┬───────────┘
                                      │
                        ┌─────────────┴─────────────┐
                        │                            │
                 ┌──────▼──────┐            ┌────────▼────┐
                 │ flask pod-1 │            │ flask pod-2 │   (Deployment, 2 replicas)
                 └──────┬──────┘            └──────┬──────┘
                        │        DB_HOST=mysql-0.mysql-headless
                        │        config from ConfigMap + Secret (below)
                        └─────────────┬──────────────┘
                                      │
                         ┌────────────▼────────────┐
                         │  mysql-headless (Svc)    │  clusterIP: None
                         └────────────┬────────────┘
                                      │
                              ┌───────▼───────┐
                              │   mysql-0      │   (StatefulSet, 1 replica)
                              │   (Pod)        │
                              └───────┬───────┘
                                      │
                           ┌──────────▼──────────┐
                           │ PVC: mysql-data-mysql-0│
                           └──────────┬──────────┘
                                      │
                           ┌──────────▼──────────┐
                           │  AWS EBS Volume (gp3) │
                           │  StorageClass: retain-gp3
                           └───────────────────────┘

        ┌─────────────────────┐        ┌─────────────────────┐
        │ configmap.yml        │        │ secret.yml           │
        │ flask-app-config      │        │ mysql-credentials     │
        │ (non-sensitive)        │        │ smtp-credentials       │
        └──────────┬────────────┘        └──────────┬────────────┘
                   consumed by both the Flask Deployment and the MySQL StatefulSet
```

## Repository Files

| File | Purpose |
|---|---|
| `storageclass.yml` | Defines the `retain-gp3` StorageClass used for dynamic EBS provisioning |
| `mysql-headless.yml` | Headless Service providing stable DNS for the MySQL StatefulSet |
| `configmap.yml` | `flask-app-config` ConfigMap — non-sensitive settings shared by the Flask app and MySQL |
| `secret.yml` | `mysql-credentials` + `smtp-credentials` Secrets — DB and Gmail SMTP credentials |
| `mysql-statefulset.yml` | MySQL StatefulSet with a 5Gi `volumeClaimTemplate`, reading creds from the Secret/ConfigMap |
| `app.py` | Flask enquiry-form application (form validation + MySQL persistence + email notification) |
| `requirements.txt` | Python dependencies for `app.py` — lives next to every `Dockerfile` that builds it |
| `Dockerfile` | Container image build definition for the Flask app |
| `deployment.yml` | Deployment running 2 replicas of the Flask app, wired to the ConfigMap/Secret |
| `service.yml` | NodePort Service exposing the Flask app on `30007` |

---

## Implementation Steps

### Step 1 – Install Helm

Helm is required to install the AWS EBS CSI driver in Step 3.

```bash
curl https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
helm version
```

### Step 2 – Attach IAM Policy to Worker Node Role

**Policy:** `AmazonEBSCSIDriverPolicy`

**Why:** Grants the EBS CSI driver running on worker nodes permission to create and attach EBS
volumes on behalf of Kubernetes PersistentVolumeClaims.

> Attach this policy to the IAM role used by your EKS worker nodes via the AWS Console/CLI
> before continuing.

### Step 3 – Install AWS EBS CSI Driver

The CSI driver lets Kubernetes dynamically provision AWS EBS volumes for PVCs.

```bash
helm repo add aws-ebs-csi-driver https://kubernetes-sigs.github.io/aws-ebs-csi-driver
helm repo update

helm install aws-ebs-csi-driver aws-ebs-csi-driver/aws-ebs-csi-driver \
  --namespace kube-system
```

**Verify:**

```bash
kubectl get pods -n kube-system | grep ebs
```

### Step 4 – Create Custom StorageClass (Retain Policy)

File: [`storageclass.yml`](./storageclass.yml)

Defines how EBS volumes get provisioned — `gp3` volume type, `WaitForFirstConsumer` binding
(so the volume is created in the same AZ as the pod that needs it).

```bash
kubectl apply -f storageclass.yml
kubectl get sc
```

### Step 5 – Headless Service for MySQL

File: [`mysql-headless.yml`](./mysql-headless.yml)

Required so the StatefulSet gets a **stable, predictable DNS name** per pod
(`<pod-name>.<service-name>`) instead of a load-balanced ClusterIP.

```bash
kubectl apply -f mysql-headless.yml
kubectl get svc
```

### Step 6 – MySQL StatefulSet (5Gi Persistent Volume)

File: [`mysql-statefulset.yml`](./mysql-statefulset.yml)

Creates the MySQL pod with a `volumeClaimTemplate` requesting a 5Gi PVC from `retain-gp3`.
`MYSQL_ROOT_PASSWORD` is **not** hardcoded — it comes from the `mysql-credentials` Secret
(`secretKeyRef`), and `MYSQL_DATABASE` comes from the `flask-app-config` ConfigMap
(`configMapKeyRef`). This means **Step 6b must be applied before this manifest**, or the pod
will fail to start (`CreateContainerConfigError`, missing key reference).

```bash
kubectl apply -f mysql-statefulset.yml
```

**Check:**

```bash
kubectl get statefulset
kubectl get pods
kubectl get pvc
```

**Result:**

| Property | Value |
|---|---|
| Pod name | always `mysql-0` |
| DNS name | `mysql-0.mysql-headless` (stable forever) |

### Step 6b – ConfigMap & Secrets (App Configuration)

Files: [`configmap.yml`](./configmap.yml) · [`secret.yml`](./secret.yml)

All configuration previously hardcoded in the manifests/`app.py` defaults now comes from two
Kubernetes objects, split by sensitivity:

| Object | Kind | Keys | Consumed by |
|---|---|---|---|
| `flask-app-config` | ConfigMap | `DB_HOST`, `DB_NAME`, `NOTIFY_EMAIL`, `SMTP_HOST`, `SMTP_PORT`, `DEFAULT_PHONE_REGION`, `CITY_MIN_POPULATION` | Flask Deployment (`envFrom`), MySQL StatefulSet (`DB_NAME` → `configMapKeyRef`) |
| `mysql-credentials` | Secret | `db-user`, `db-pass` | Flask Deployment (`DB_USER`/`DB_PASS`), MySQL StatefulSet (`MYSQL_ROOT_PASSWORD`) |
| `smtp-credentials` | Secret | `smtp-user`, `smtp-pass` | Flask Deployment (`SMTP_USER`/`SMTP_PASS`) |

**Why split a ConfigMap from a Secret** instead of putting everything in one object:
non-sensitive values (hostnames, ports, feature flags) are readable in plain text and safe to
diff/review in Git, while credentials are base64-encoded, can be access-controlled separately
via RBAC, and are excluded from version control (`.gitignore`).

`secret.yml` ships with placeholder values (`CHANGE_ME@gmail.com`, `CHANGE_ME_APP_PASSWORD`,
`CHANGE_ME_DB_PASSWORD`) — **fill in the real values before applying**, and never commit the
filled-in file.

```bash
kubectl apply -f configmap.yml
kubectl apply -f secret.yml
```

**Verify (keys only, not values):**

```bash
kubectl get configmap flask-app-config -o yaml
kubectl describe secret mysql-credentials
kubectl describe secret smtp-credentials
```

### Step 7 – Python Flask Application

File: [`app.py`](./app.py)

A Flask app serving a course-enquiry form with:

- **Validation** for name, email, phone (via `phonenumbers`), and city (via `geonamescache`,
  filtered by `CITY_MIN_POPULATION`)
- **`/validate`** — AJAX endpoint for live, per-field validation
- **`/cities`** — autocomplete endpoint for the city field
- **MySQL persistence** — `save_enquiry()` creates the `enquiries` table if missing and inserts
  each submission
- **Email notification** — `send_enquiry_email()` sends a best-effort notification on each
  submission (see [Step 11b](#step-11b--email-notification-on-submission))

**How the app connects to MySQL (all overridable via env vars — see Step 6b):**

```python
DB_HOST = os.getenv("DB_HOST", "mysql-0.mysql")   # StatefulSet DNS
DB_USER = os.getenv("DB_USER", "root")
DB_PASS = os.getenv("DB_PASS", "rootpass")
DB_NAME = os.getenv("DB_NAME", "appdb")
```

- `mysql-0` → stable pod name
- `.mysql-headless` → headless service name
- Kubernetes DNS resolves this directly to the pod's IP — no hardcoded IPs required
- In the cluster, `DB_HOST`/`DB_NAME` come from the `flask-app-config` ConfigMap and
  `DB_USER`/`DB_PASS` come from the `mysql-credentials` Secret (`deployment.yml`); the
  hardcoded defaults above only apply when running `app.py` outside Kubernetes

### Step 8 – Dockerfile

File: [`Dockerfile`](./Dockerfile) · File: [`requirements.txt`](./requirements.txt)

- Base image: `python:3.13-slim`
- **`requirements.txt` must sit next to the `Dockerfile`** it's built from — the build does
  `COPY requirements.txt .` before copying any app code, so this file is required wherever a
  `Dockerfile` exists in this repo
- Installs `requirements.txt` in its own layer (cached unless dependencies change)
- Runs as a non-root user (`uid 10001`) so Kubernetes `runAsNonRoot` can be enforced
- Serves the app with `gunicorn` (1 worker, 8 threads) on port `5000`

**Install Docker & enable the service** (only needed once, on a host that doesn't have Docker
yet — e.g. a fresh EC2 instance):

```bash
sudo apt update -y
sudo apt install docker.io -y
sudo systemctl enable docker     # start Docker automatically on every boot
sudo systemctl start docker      # start Docker now
sudo usermod -aG docker $USER    # optional: run docker without sudo (re-login to take effect)
docker --version
```

### Step 9 – Build & Push Image

```bash
# Build
docker build -t sumeetgaurav/statefulset-enquiry-form:latest .

# Push
docker push sumeetgaurav/statefulset-enquiry-form:latest
```

### Step 10 – Deployment (2 App Pods)

File: [`deployment.yml`](./deployment.yml)

Runs 2 stateless Flask replicas — both connect to the **same** `mysql-0.mysql-headless`
backend, since the app itself holds no state. Configuration is injected entirely from
Step 6b: `envFrom.configMapRef: flask-app-config` for the non-sensitive settings, plus
`secretKeyRef` entries for `DB_USER`, `DB_PASS`, `SMTP_USER`, `SMTP_PASS`. This means
**`configmap.yml` and `secret.yml` must already exist** before this manifest is applied.

```bash
kubectl apply -f deployment.yml
```

### Step 11 – Service for App

File: [`service.yml`](./service.yml)

Exposes the Flask Deployment via `NodePort 30007`.

```bash
kubectl apply -f service.yml
```

**Access:**

```
http://<node-ip>:30007
```

### Step 11b – Email Notification on Submission

File: [`secret.yml`](./secret.yml) (the `smtp-credentials` Secret — see Step 6b)

In addition to saving each enquiry to MySQL, the app sends a notification email (via Gmail
SMTP) to `NOTIFY_EMAIL` for every successful submission. Email sending is **best-effort** —
if SMTP fails (bad credentials, network blip), the enquiry is still saved and the user still
sees a success message; only the email is skipped (logged as a warning/exception).

**Config (env vars, see `app.py` / Step 6b):**

| Variable | Source | Purpose |
|---|---|---|
| `SMTP_HOST` | ConfigMap | SMTP server (`smtp.gmail.com`) |
| `SMTP_PORT` | ConfigMap | STARTTLS port (`587`) |
| `SMTP_USER` | Secret (`smtp-credentials`) | Sending Gmail address |
| `SMTP_PASS` | Secret (`smtp-credentials`) | Gmail **App Password** for that account |
| `NOTIFY_EMAIL` | ConfigMap | Where the notification is sent |

**Setup:**

1. On the sending Gmail account, enable 2-Step Verification, then generate an App Password at
   <https://myaccount.google.com/apppasswords>.
2. Edit `secret.yml`, filling in `smtp-user` (the Gmail address) and `smtp-pass` (the App
   Password) under `smtp-credentials` — do not commit real values.
3. Apply the Secret and redeploy:

```bash
kubectl apply -f secret.yml
kubectl rollout restart deployment python-flask-app
```

> If the app logs show no SMTP error at all and the email still doesn't arrive, Gmail accepted
> and queued the message — check Spam, run a `smtplib` debug send (`set_debuglevel(1)`) from
> inside the pod to see Gmail's raw SMTP response, and confirm `NOTIFY_EMAIL` is the exact
> mailbox you're checking.

### Step 12 – Persistence Verification

1. Submit an enquiry through the UI.
2. Connect to MySQL and confirm the row was written (use the real password from
   `mysql-credentials`, not a hardcoded one):

```bash
kubectl exec -it mysql-0 -- mysql -uroot -p
```

```sql
USE appdb;
SELECT * FROM enquiries;
```

### Step 13 – Critical Test (StatefulSet Magic)

Proves that storage survives pod recreation.

```bash
# Delete the pod
kubectl delete pod mysql-0

# Wait for Kubernetes to recreate it with the same name
kubectl get pods -w
```

Re-enter the recreated pod and check the data is still there:

```bash
kubectl exec -it mysql-0 -- mysql -uroot -p
```

```sql
USE appdb;
SELECT * FROM enquiries;
```

**✅ Data still exists**, because:

- The PVC is **not** deleted when the pod is deleted
- The underlying EBS volume is retained
- The same volume is reattached to the new `mysql-0` pod

---

## StatefulSet Replica Behavior

### `replicas: 1` (current setup)

- Only `mysql-0`, one PVC, one EBS volume
- Simple, single database, data persists across restarts
- ✔️ Correct setup for small/basic apps

### `replicas: 2` (if changed)

Creates two independent StatefulSet pods: `mysql-0` and `mysql-1`.

**Each pod gets its own volume:**

| Pod | PVC | EBS Volume |
|---|---|---|
| `mysql-0` | `mysql-data-mysql-0` | `vol-aaa` |
| `mysql-1` | `mysql-data-mysql-1` | `vol-bbb` |

**❌ Data is NOT shared between them**, because:

- `storageClassName: retain-gp3` uses `ReadWriteOnce` access mode
- An EBS volume can only attach to a single node at a time
- There is no replication or sync between the two MySQL instances

👉 This results in **two completely independent databases** — not a real MySQL cluster. This
is acceptable for learning the StatefulSet mechanics, but **wrong for production** (a real
multi-replica DB needs a replication/clustering solution, e.g. MySQL Group Replication,
Galera, or a managed service like Amazon RDS/Aurora).

---

## Manifest Apply Order (Quick Reference)

Apply in this order — each step depends on something created by the step before it:

| # | Manifest | Why it must come at this point |
|---|---|---|
| 1 | `storageclass.yml` | Defines the StorageClass the MySQL PVC will request; must exist before the StatefulSet is created |
| 2 | `mysql-headless.yml` | Gives MySQL its stable DNS name before any pod needs to resolve it |
| 3 | `configmap.yml` | `flask-app-config` is read by both the MySQL StatefulSet and the Flask Deployment — must exist first |
| 4 | `secret.yml` | `mysql-credentials`/`smtp-credentials` are read by both workloads too — must exist first |
| 5 | `mysql-statefulset.yml` | Creates `mysql-0`, which needs the StorageClass, headless Service, ConfigMap and Secret already in place |
| 6 | `deployment.yml` | Starts the Flask app pods, which need the ConfigMap/Secret and (functionally) a reachable `mysql-0` |
| 7 | `service.yml` | Exposes the already-running Flask Deployment to the outside world via NodePort |

```bash
kubectl apply -f storageclass.yml
kubectl apply -f mysql-headless.yml
kubectl apply -f configmap.yml
kubectl apply -f secret.yml
kubectl apply -f mysql-statefulset.yml
kubectl apply -f deployment.yml
kubectl apply -f service.yml
```

---

## Command Reference

Full list of commands used while building this project, grouped by purpose and explained.

### Helm & EBS CSI Driver Setup

```bash
curl https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
```
Downloads and runs Helm's official install script — installs the `helm` CLI.

```bash
helm version
```
Confirms Helm installed correctly and prints its version.

```bash
helm repo add aws-ebs-csi-driver https://kubernetes-sigs.github.io/aws-ebs-csi-driver
```
Registers the AWS EBS CSI driver's Helm chart repository locally under the alias
`aws-ebs-csi-driver`.

```bash
helm repo update
```
Refreshes Helm's local cache of chart repositories to pull the latest chart versions.

```bash
helm repo ls
```
Lists all Helm repositories currently registered locally — used here to confirm the EBS
repo was added.

```bash
helm install aws-ebs-csi-driver aws-ebs-csi-driver/aws-ebs-csi-driver --namespace kube-system
```
Installs the EBS CSI driver chart into the `kube-system` namespace, naming the Helm release
`aws-ebs-csi-driver`. This deploys the controller + node plugin pods that talk to the AWS EBS
API to create/attach/detach volumes.

```bash
kubectl get pods -n kube-system | grep ebs
```
Filters pods in `kube-system` to confirm the EBS CSI driver's controller and node pods are
`Running`.

### StorageClass

```bash
kubectl get sc
```
Lists all StorageClasses in the cluster (run both before and after applying `storageclass.yml`
to confirm `retain-gp3` was created).

```bash
vi storageclass.yml
```
Opens the StorageClass manifest in the `vi` editor for inspection/editing.

```bash
kubectl apply -f storageclass.yml
```
Creates (or updates) the `retain-gp3` StorageClass from the manifest.

### Headless Service

```bash
vi mysql-headless.yml
```
Opens the headless Service manifest for editing.

```bash
kubectl get svc
```
Lists Services in the current namespace — used to confirm `mysql-headless` was created with
`CLUSTER-IP: None`.

```bash
kubectl apply -f mysql-headless.yml
```
Applies the headless Service manifest.

### ConfigMap & Secrets

```bash
vi configmap.yml
vi secret.yml
```
Opens the ConfigMap and Secret manifests for editing — fill in real SMTP/DB credentials in
`secret.yml` before applying.

```bash
kubectl apply -f configmap.yml
kubectl apply -f secret.yml
```
Creates the `flask-app-config` ConfigMap and the `mysql-credentials`/`smtp-credentials`
Secrets — must run before the StatefulSet or Deployment, since both reference these objects.

```bash
kubectl get configmap flask-app-config -o yaml
kubectl get secret mysql-credentials -o jsonpath='{.data}'
```
Confirms the ConfigMap's values and lists the Secret's keys (values are base64-encoded, not
printed in plain text by `get`/`describe`).

### MySQL StatefulSet

```bash
vi mysql-statefulset.yml
vim mysql-statefulset.yml
```
Opens the StatefulSet manifest for editing (`vi`/`vim` are the same editor here; it was reopened
after making further changes).

```bash
kubectl apply -f mysql-statefulset.yml
```
Creates/updates the MySQL StatefulSet — run twice during development, once for the initial
manifest and again after edits.

```bash
kubectl get statefulset
```
Lists StatefulSets and their ready/current replica counts.

```bash
kubectl get pods
```
Lists pods — used repeatedly to watch `mysql-0` come up (and later `mysql-0` get recreated).

```bash
kubectl delete pod mysql-0
```
Deletes the MySQL pod directly. The StatefulSet controller immediately recreates a pod with the
**same name** (`mysql-0`) and reattaches the **same PVC/EBS volume** — this is the core proof
of StatefulSet persistence (see [Step 13](#step-13--critical-test-statefulset-magic)).

### Application Code

```bash
vi app.py
vi Dockerfile
vi requirements.txt
```
Opens each application source file for editing: the Flask app, its container build definition,
and its Python dependency list — `requirements.txt` always lives next to the `Dockerfile` that
installs it.

### Docker Install, Build & Push

```bash
sudo apt update -y
sudo apt install docker.io -y
```
Installs Docker Engine on a Debian/Ubuntu host (only needed if Docker isn't already installed).

```bash
sudo systemctl enable docker
sudo systemctl start docker
```
Enables Docker to start automatically on every boot, and starts the daemon now.

```bash
docker login
```
Authenticates the local Docker CLI against Docker Hub so images can be pushed to your account
(`sumeetgaurav`).

```bash
sudo docker build -t sumeetgaurav/statefulset-enquiry-form:latest .
```
Builds the Flask app image from the `Dockerfile` in the current directory, tagging it
`sumeetgaurav/statefulset-enquiry-form:latest`.

```bash
sudo docker images
```
Lists local images — used to confirm the build succeeded and check the image size.

```bash
sudo docker push sumeetgaurav/statefulset-enquiry-form:latest
```
Pushes the built image to Docker Hub, making it pullable by the cluster's `deployment.yml`.

---

## Known Limitations (Not Production-Grade)

This demo intentionally simplifies a few things to focus on StatefulSet mechanics:

- **Single MySQL replica** — no high availability or replication for the database tier.
- **IAM policy attached directly to the worker node role** — in production, use
  [IRSA](https://docs.aws.amazon.com/eks/latest/userguide/iam-roles-for-service-accounts.html)
  (IAM Roles for Service Accounts) to scope permissions to the EBS CSI driver's service account
  only, rather than granting them to every pod on the node.
- **Secrets are plain Kubernetes Secrets, not a secrets manager** — `secret.yml` is a template
  committed with `CHANGE_ME` placeholders that must be filled in manually before `kubectl apply`
  (and never committed with real values). In production, use a managed secret store (e.g. AWS
  Secrets Manager + External Secrets Operator, or Sealed Secrets) instead of plaintext
  `stringData` in a file on disk.
