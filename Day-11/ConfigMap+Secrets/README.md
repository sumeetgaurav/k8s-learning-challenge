# ConfigMaps and Secrets

## Table of Contents

- [Concepts](#concepts)
- [Part A: Cluster Setup](#part-a-cluster-setup)
- [Part B: ConfigMap Walkthrough](#part-b-configmap-walkthrough)
- [Part C: Secret Walkthrough](#part-c-secret-walkthrough)

---

## Concepts

| | ConfigMap | Secret |
|---|---|---|
| Purpose | Non-sensitive configuration data | Sensitive data (passwords, API keys) |
| Storage in etcd | Plain text | Base64 encoded |

### Ways to inject ConfigMaps/Secrets into a Pod

1. **Environment variables** (key-value pairs) — e.g. `app: nginx` → `app: nginx-v1`
2. **Volume mounts** — data becomes actual files on the container's filesystem (e.g. `/etc/config/db.properties`)
3. **Command line arguments** — least preferred

---

## Part A: Cluster Setup

### Step 1: Install kubectl

```bash
sudo apt update -y                                                           # refresh package index

curl -o kubectl https://amazon-eks.s3.us-west-2.amazonaws.com/1.19.6/2021-01-05/bin/linux/amd64/kubectl   # download kubectl binary
chmod +x ./kubectl                                                           # make it executable
sudo mv ./kubectl /usr/local/bin                                            # move it onto the PATH
kubectl version --short --client                                            # confirm install
```

**What each command does:**
- `curl -o kubectl <url>` — downloads the `kubectl` binary from the official Amazon EKS S3 bucket and saves it locally as `kubectl`.
- `chmod +x ./kubectl` — adds execute permission so the file can be run as a program.
- `sudo mv ./kubectl /usr/local/bin` — moves the binary into a directory already on `$PATH`, so `kubectl` can be run from anywhere.
- `kubectl version --short --client` — prints the client version to confirm the install worked (no cluster needed yet).

### Step 2: Install the AWS CLI

```bash
sudo apt install unzip                                                      # needed to extract the installer
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"   # download AWS CLI v2
unzip awscliv2.zip                                                          # extract the installer
sudo ./aws/install                                                          # run the installer
aws --version                                                               # confirm install
```

**What each command does:**
- `sudo apt install unzip` — installs the `unzip` utility, required to extract the AWS CLI installer archive.
- `curl ... -o "awscliv2.zip"` — downloads the official AWS CLI v2 installer package.
- `unzip awscliv2.zip` — extracts the downloaded archive into an `aws/` install folder.
- `sudo ./aws/install` — runs the extracted installer script to install the AWS CLI system-wide.
- `aws --version` — confirms the AWS CLI installed correctly and prints its version.

### Step 3: Install eksctl

```bash
curl --silent --location "https://github.com/weaveworks/eksctl/releases/latest/download/eksctl_$(uname -s)_amd64.tar.gz" | tar xz -C /tmp   # download & extract eksctl
sudo mv /tmp/eksctl /usr/local/bin                                          # move it onto the PATH
eksctl version                                                              # confirm install
```

**What each command does:**
- `curl ... | tar xz -C /tmp` — downloads the `eksctl` release tarball for this OS/architecture and extracts it straight into `/tmp`.
- `sudo mv /tmp/eksctl /usr/local/bin` — moves the `eksctl` binary onto `$PATH`.
- `eksctl version` — confirms `eksctl` installed correctly and prints its version.

### Step 4: Create the EKS cluster

```bash
# creates a 2-AZ EKS cluster with t2.medium worker nodes
eksctl create cluster --name sumeetgaurav-cluster --region ap-south-1 --node-type t2.medium --zones ap-south-1a,ap-south-1b

kubectl get nodes                                                           # confirm the worker nodes joined the cluster
```

**What each command does / key flags:**
- `eksctl create cluster` — provisions a new EKS cluster and its VPC, subnets, and node group in one step.
  - `--name` — the cluster's name (`sumeetgaurav-cluster`).
  - `--region` — the AWS region to create it in (`ap-south-1`).
  - `--node-type` — the EC2 instance type used for worker nodes (`t2.medium`).
  - `--zones` — the Availability Zones to spread nodes/subnets across, for high availability.
- `kubectl get nodes` — lists the cluster's worker nodes, confirming `kubectl` is correctly pointed at the new cluster and the nodes are `Ready`.

---

## Part B: ConfigMap Walkthrough

Files used: [`cm.yaml`](./cm.yaml) · [`deployment.yml`](./deployment.yml)

> **Order to apply the manifests:** `cm.yaml` **must** be applied *before* `deployment.yml`. The Deployment's `envFrom.configMapRef` looks up the ConfigMap by name (`app-config`) at Pod creation time — if it doesn't exist yet, the Pod will fail to start (`CreateContainerConfigError`).
> ```bash
> kubectl apply -f cm.yaml           # 1st — ConfigMap must exist first
> kubectl apply -f deployment.yml    # 2nd — Deployment references it
> ```

### Step 1: Define the ConfigMap

`cm.yaml` creates a ConfigMap named `app-config` with the keys `APP_PORT`, `LOG_LEVEL`, `ENVIRONMENT`, and `MAX_CONNECTIONS`.

```bash
vim cm.yaml                                                                 # create/edit the ConfigMap manifest
```

**What it does:** opens `cm.yaml` in the `vim` editor so you can write/review the ConfigMap definition before applying it.

### Step 2: Apply the ConfigMap

```bash
kubectl get cm                                                              # list ConfigMaps before applying (baseline)
kubectl apply -f cm.yaml                                                    # create the app-config ConfigMap
kubectl get cm                                                              # confirm app-config was created
```

**What each command does:**
- `kubectl get cm` — lists existing ConfigMaps (`cm` is the short name for `configmap`); run first as a baseline, then again to confirm the create worked.
- `kubectl apply -f cm.yaml` — declaratively creates (or updates) the resources defined in `cm.yaml` — here, the `app-config` ConfigMap.

### Step 3: Deploy the app that consumes the ConfigMap

`deployment.yml` runs `web-app-deployment` (3 replicas, `nginx:latest`) and injects every key from `app-config` as environment variables via `envFrom.configMapRef`.

```bash
vi deployment.yml                                                           # create/edit the Deployment manifest
kubectl get deploy                                                          # list Deployments before applying (baseline)
kubectl apply -f deployment.yml                                             # create the web-app-deployment Deployment
kubectl get deploy                                                         # confirm the Deployment was created
kubectl get pods                                                            # get the running pod names (needed below)
```

**What each command does:**
- `vi deployment.yml` — opens the Deployment manifest for editing/review.
- `kubectl get deploy` — lists Deployments (short name `deploy`), run before and after `apply` to confirm the change.
- `kubectl apply -f deployment.yml` — creates the `web-app-deployment` Deployment, which in turn creates the ReplicaSet and Pods. **Requires `app-config` to already exist** (see ordering note above).
- `kubectl get pods` — lists the Pods created by the Deployment; you need an actual pod name from this output for the `exec` commands in the next step.

### Step 4: Verify the ConfigMap values inside the Pod

> Replace `<web-app-pod>` with an actual pod name from `kubectl get pods`.

```bash
kubectl exec -it <web-app-pod> -- env | grep APP_PORT                      # confirm APP_PORT was injected
kubectl exec -it <web-app-pod> -- env | grep LOG_LEVEL                     # confirm LOG_LEVEL was injected
kubectl exec -it <web-app-pod> -- env | grep ENVIRONMENT                   # confirm ENVIRONMENT was injected
kubectl exec -it <web-app-pod> -- env | grep MAX_CONNECTIONS               # confirm MAX_CONNECTIONS was injected
```

**What each command does:**
- `kubectl exec -it <pod> -- env` — runs the `env` command *inside* the container (`-i` keeps stdin open, `-t` allocates a TTY) to print all environment variables actually visible to the app.
- `| grep <KEY>` — filters that output down to just the one key being checked, to confirm the ConfigMap's value made it into the container.

### Step 5: Update the ConfigMap and roll out the change

Editing a ConfigMap does **not** automatically update env vars in already-running Pods — the Deployment must be restarted to pick up the new values.

```bash
kubectl edit cm app-config                                                 # change a value, e.g. APP_PORT
kubectl exec -it <web-app-pod> -- env | grep APP_PORT                      # still shows the OLD value (existing pod, not restarted)
kubectl get pods                                                           # current pods (still old)
kubectl get deploy                                                         # current deployment state

kubectl rollout restart deployment web-app-deployment                      # force pods to recreate and re-read the ConfigMap

kubectl get deploy                                                         # confirm rollout status
kubectl get pods                                                           # get the NEW pod names
```

> Replace `<new-web-app-pod>` with the new pod name from `kubectl get pods` after the restart.

```bash
kubectl exec -it <new-web-app-pod> -- env | grep APP_PORT                  # confirm the NEW value is now present
kubectl exec -it <new-web-app-pod> -- env | grep ENVIRONMENT               # confirm ENVIRONMENT is still present
```

**What each command does:**
- `kubectl edit cm app-config` — opens the live `app-config` ConfigMap in your default editor and applies any changes you save directly to the cluster.
- `kubectl rollout restart deployment web-app-deployment` — triggers a rolling restart: new Pods are created (which read the updated ConfigMap) and old Pods are terminated one by one.
- The repeated `kubectl get pods` / `kubectl get deploy` calls are just checkpoints to watch the old Pods disappear and new ones come up.
- The final two `exec ... grep` commands re-check the env vars, now against a **new** Pod name, to prove the updated value took effect only after the restart.

### Step 6: Clean up

```bash
kubectl delete -f cm.yaml                                                  # delete the app-config ConfigMap
kubectl delete -f deployment.yml                                           # delete the web-app-deployment Deployment
```

**What each command does:**
- `kubectl delete -f <file>` — deletes every resource defined in that manifest file, identified by name/kind (not by re-reading current cluster state). Order doesn't matter for deletion, but deleting the Deployment first avoids Pods briefly erroring while looking for a ConfigMap that's already gone.

---

## Part C: Secret Walkthrough

Files used: [`secret.yml`](./secret.yml) · [`deployment-secret.yml`](./deployment-secret.yml)

> **Order to apply the manifests:** `secret.yml` **must** be applied *before* `deployment-secret.yml`. The Deployment references `db-credentials` via both `envFrom.secretRef` and `env[].valueFrom.secretKeyRef` — if the Secret doesn't exist yet, the Pods will fail to start (`CreateContainerConfigError`).
> ```bash
> kubectl apply -f secret.yml              # 1st — Secret must exist first
> kubectl apply -f deployment-secret.yml    # 2nd — Deployment references it
> ```

### Step 1: Base64-encode the sensitive values

Secret `data` values must be base64 encoded before being put in the manifest.

```bash
kubectl get secret                                                         # list Secrets before creating one (baseline)

echo -n "Sumeet123" | base64                                                # encode the DB password -> paste into DB_PASSWORD
echo -n "Amazon-Key" | base64                                               # encode the API key   -> paste into API_KEY
```

**What each command does:**
- `kubectl get secret` — lists existing Secrets; run first as a baseline before creating a new one.
- `echo -n "<value>" | base64` — `-n` suppresses the trailing newline `echo` would otherwise add (which would corrupt the encoding), then pipes the raw string into `base64` to encode it. Kubernetes requires Secret `data` values to be base64 strings, not plaintext.

### Step 2: Define the Secret

`secret.yml` creates an Opaque Secret named `db-credentials` with the base64-encoded keys `DB_PASSWORD` and `API_KEY`.

```bash
vi secret.yml                                                              # paste the base64 values into the manifest
cat secret.yml                                                             # double-check the manifest content
```

**What each command does:**
- `vi secret.yml` — opens the Secret manifest so the base64 strings from Step 1 can be pasted into `data.DB_PASSWORD` / `data.API_KEY`.
- `cat secret.yml` — prints the file contents to the terminal, as a quick sanity check before applying it.

### Step 3: Apply the Secret

```bash
kubectl apply -f secret.yml                                                # create the db-credentials Secret
kubectl get secret                                                         # confirm db-credentials was created
```

**What each command does:**
- `kubectl apply -f secret.yml` — creates the `db-credentials` Secret in the cluster.
- `kubectl get secret` — lists Secrets again to confirm `db-credentials` now exists.

### Step 4: Deploy the app that consumes the Secret

`deployment-secret.yml` runs `backend-deployment` (3 replicas, `nginx`) and injects the Secret two ways:
- `envFrom.secretRef` — pulls in every key from `db-credentials`
- `env[].valueFrom.secretKeyRef` — explicitly maps `DB_PASSWORD` and `API_KEY` to named env vars

```bash
vi deployment-secret.yml                                                   # create/edit the Deployment manifest
cat deployment-secret.yml                                                  # double-check the manifest content

kubectl apply -f deployment-secret.yml                                     # create the backend-deployment Deployment
kubectl get secret                                                         # confirm the Secret is still present
kubectl get deploy                                                         # confirm the Deployment was created
kubectl get pods                                                           # get the running pod names (needed below)
```

**What each command does:**
- `vi deployment-secret.yml` / `cat deployment-secret.yml` — edit, then review, the Deployment manifest before applying.
- `kubectl apply -f deployment-secret.yml` — creates `backend-deployment`, which creates Pods that mount `db-credentials` as env vars. **Requires `db-credentials` to already exist** (see ordering note above).
- `kubectl get secret` / `kubectl get deploy` / `kubectl get pods` — checkpoints to confirm the Secret is untouched, the Deployment exists, and to grab Pod names for the next step.

### Step 5: Verify the Secret values inside the Pod

> Replace `<backend-pod>` with an actual pod name from `kubectl get pods`.

```bash
kubectl exec -it <backend-pod> -- env | grep API_KEY                       # confirm API_KEY was injected
kubectl exec -it <backend-pod> -- env | grep DB_PASSWORD                   # confirm DB_PASSWORD was injected
```

**What each command does:**
- `kubectl exec -it <pod> -- env | grep <KEY>` — same pattern as Part B: runs `env` inside the container and filters for the key being checked, to confirm the Secret's value (already base64-**decoded** by Kubernetes) reached the container as plaintext.

### Step 6: Decode the Secret directly from the Kubernetes API

```bash
kubectl get secret db-credentials -o jsonpath="{.data.DB_PASSWORD}" | base64 --decode   # read back the plaintext password
kubectl get secret db-credentials -o jsonpath="{.data.API_KEY}" | base64 --decode        # read back the plaintext API key
```

**What each command does:**
- `kubectl get secret db-credentials -o jsonpath="{.data.<KEY>}"` — queries the Secret object's API representation and extracts just one field's value using a JSONPath expression (`-o jsonpath=...`). The value returned is still base64-encoded (that's how Secrets are stored).
- `| base64 --decode` — decodes that base64 string back to the original plaintext, letting you read the real password/API key without exec-ing into a Pod.

### Step 7: Clean up

```bash
kubectl delete -f secret.yml                                               # delete the db-credentials Secret
kubectl get pods                                                           # pods still running (Secret alone doesn't remove them)
kubectl delete -f deployment-secret.yml                                    # delete the backend-deployment Deployment
```

**What each command does:**
- `kubectl delete -f secret.yml` — deletes the `db-credentials` Secret. Existing Pods keep the env vars they already loaded (deleting a Secret doesn't kill running Pods).
- `kubectl get pods` — confirms the Pods are indeed still running after the Secret is gone.
- `kubectl delete -f deployment-secret.yml` — deletes `backend-deployment`, which removes its ReplicaSet and Pods.
