# Day 12 — Kubernetes Resource Governance & Autoscaling (ResourceQuota, LimitRange & HPA)

## Table of Contents

- [Manifest Apply Order & Why](#manifest-apply-order--why)
- [Part A: Cluster Setup](#part-a-cluster-setup)
- [Concepts: Resource Quotas](#concepts-resource-quotas)
- [Part B: Resource Quota Demo](#part-b-resource-quota-demo)
- [Concepts: Autoscaling in Kubernetes](#concepts-autoscaling-in-kubernetes)
- [Part C: Metrics Server Setup](#part-c-metrics-server-setup)
- [Part D: HPA Demo — CPU Based Scaling](#part-d-hpa-demo--cpu-based-scaling)
- [Command Reference (Ubuntu EC2 session)](#command-reference-ubuntu-ec2-session)
- [Pending / Next Steps](#pending--next-steps)

---

## Manifest Apply Order & Why

Applying manifests in the wrong order either gets them rejected outright (a reference to an object that doesn't exist yet) or silently defeats the point of the demo (a control plane object created *after* the thing it's supposed to govern). The two demos below each have a required sequence.

### Part B — Resource Quota Demo

| Order | File | Why it must come at this point |
|---|---|---|
| 1 | *(imperative)* `kubectl create ns dev` | The namespace is the scope every object below lives in — it has to exist before anything can be created inside it. |
| 2 | [`dev-rq.yml`](./ResourceQuotas+LimitRanges/dev-rq.yml) (ResourceQuota) | **Must be applied before any workload.** A ResourceQuota is enforced at *pod-admission time* — it only checks requests as they come in, it doesn't retroactively evict pods that are already running. Applying it first guarantees every Deployment that follows is actually tested against the cap; applying it after would let earlier pods slip through unchecked and make the demo misleading. |
| 3 | [`deploy.yml`](./ResourceQuotas+LimitRanges/deploy.yml) → [`deploy_.yml`](./ResourceQuotas+LimitRanges/deploy_.yml) → [`deploy___.yml`](./ResourceQuotas+LimitRanges/deploy___.yml) (Deployment) | Applied last, and in this specific sequence, so each attempt's pod-level CPU/memory request is tested against the quota from step 2 — `deploy.yml` (1 CPU/pod) is deliberately over budget and gets throttled by the quota, `deploy_.yml` (0.3 CPU/pod) partially fits, and `deploy___.yml` (0.3 CPU / 300Mi) fits entirely, proving the quota works before vs. after a fix. |

### Part D — HPA Demo (CPU Based Scaling)

| Order | File | Why it must come at this point |
|---|---|---|
| 1 | Metrics Server (`components.yaml`, see [Part C](#part-c-metrics-server-setup)) | HPA reads live CPU utilization from the **Metrics API**, which only exists once Metrics Server is running. Installing it first means the HPA has real numbers to act on as soon as it's created, instead of sitting at `<unknown>` until Metrics Server catches up. |
| 2 | [`cpu-coffee-shop_deployment.yaml`](./Autoscaling%20in%20K8s-HPA+Resource%20Quota/cpu-coffee-shop_deployment.yaml) (Deployment) | This is the **scaling target**. The HPA manifest references it by name via `scaleTargetRef`, so the Deployment has to exist first or the HPA has nothing valid to point at. |
| 3 | [`cpu-coffee-shop_service.yaml`](./Autoscaling%20in%20K8s-HPA+Resource%20Quota/cpu-coffee-shop_service.yaml) (Service) | Exposes the Deployment's pods behind a stable DNS name. It's needed before the load-generator step, since that's what actually drives the CPU usage the HPA reacts to — but it has no dependency on the HPA itself, so it can be created any time after the Deployment. |
| 4 | [`cpu-hpa.yml`](./Autoscaling%20in%20K8s-HPA+Resource%20Quota/cpu-hpa.yml) (HorizontalPodAutoscaler) | Applied last: its `scaleTargetRef` must resolve to the already-existing Deployment (step 2), and it needs Metrics Server (step 1) already serving CPU data — otherwise `kubectl get hpa` just shows `<unknown>` for the current metric instead of a usable percentage. |

---

## Part A: Cluster Setup

> Reference: same cluster bootstrap steps as [Day 11 — ConfigMaps and Secrets](../Day-11/ConfigMap+Secrets/README.md#part-a-cluster-setup). Skip this part if the cluster from that session is still up and `kubectl`/`eksctl`/`aws` are already configured.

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

## Concepts: Resource Quotas

A cluster's total capacity (e.g. **80 GB**) is shared across many **namespaces**. A **ResourceQuota (RQ)** limits the total amount of compute resources a single namespace is allowed to consume — CPU, Memory, and object counts (pods, services, secrets, etc.).

| Term | Meaning |
|---|---|
| **Requests** | The minimum amount of a resource (CPU/Memory) a container is *guaranteed* to get |
| **Limits** | The *maximum* amount of a resource a container is allowed to use |

Example: a Deployment with 3 replicas, each requesting `1Gi` and limited to `~1.6Gi`, needs `3Gi` requested and `5Gi` limited in total across the namespace.

**CPU units** — measured in millicores: `1 CPU = 1000m`, so `0.2 CPU = 200m`.
**Memory units** — measured in `Ki`, `Mi`, `Gi`.

### Types of Resource Quotas

**1. Compute Resource Quotas** — caps total CPU/Memory requests & limits in a namespace:
```yaml
spec:
  hard:
    requests.cpu: "2"
    requests.memory: 4Gi
    limits.cpu: "4"
    limits.memory: 8Gi
```

**2. Object Count Quotas** — caps how many objects of a given kind can exist in a namespace:
```yaml
spec:
  hard:
    pods: "10"
    services: "5"
    secrets: "20"
    configmaps: "15"
```

**3. Storage Resource Quotas** — caps storage requests and the number of PVCs:
```yaml
spec:
  hard:
    requests.storage: 100Gi
    persistentvolumeclaims: "10"
```

Quotas prevent one team/project from over-provisioning resources and starving other namespaces sharing the same cluster.

---

## Part B: Resource Quota Demo

Files used: [`dev-rq.yml`](./ResourceQuotas+LimitRanges/dev-rq.yml) · [`deploy.yml`](./ResourceQuotas+LimitRanges/deploy.yml) · [`deploy_.yml`](./ResourceQuotas+LimitRanges/deploy_.yml) · [`deploy___.yml`](./ResourceQuotas+LimitRanges/deploy___.yml)

### Step 1: Create and switch to the `dev` namespace

```bash
kubectl create ns dev                                                       # create a new namespace named "dev"
kubectl get ns                                                              # confirm it exists

kubectl config set-context --current --namespace=dev                       # make "dev" the default namespace for this kubeconfig context
kubectl config view --minify | grep namespace                              # confirm the current context now points at "dev"
```

**What each command does:**
- `kubectl create ns dev` — creates an isolated namespace to scope the demo's quota and deployments.
- `kubectl config set-context --current --namespace=dev` — updates the active kubeconfig context so every subsequent `kubectl` command defaults to the `dev` namespace (no need to pass `-n dev` each time).
- `kubectl config view --minify | grep namespace` — prints only the active context's config and filters for the `namespace:` line, confirming the switch worked.

### Step 2: Define and apply the ResourceQuota

`dev-rq.yml` caps the `dev` namespace to **5 pods total, 1 CPU, and 1GiB memory** — this restricts over-provisioning within the team/project.

```bash
kubectl apply -f dev-rq.yml                                                # create the ResourceQuota object
kubectl get resourcequota                                                  # or: kubectl get quota
kubectl get resourcequota -n dev                                          # explicitly scoped to dev (useful if not in dev context)
kubectl describe resourcequota dev-quota -n dev                           # see used vs hard limits in detail
```

**What each command does:**
- `kubectl apply -f dev-rq.yml` — declaratively creates the `dev-quota` ResourceQuota in the `dev` namespace.
- `kubectl get resourcequota` (alias `quota`) — lists ResourceQuota objects and their current usage vs hard limits at a glance.
- `kubectl describe resourcequota <name> -n dev` — shows a detailed breakdown (`Used` vs `Hard` per resource), useful for debugging why a Pod was rejected.

### Step 3: Deploy and observe the quota in action

**Case 1 — `deploy.yml`:** 3 replicas requested, each container limited to **1 CPU / 512Mi**.

```bash
kubectl apply -f deploy.yml                                                # attempt to create 3 replicas
kubectl get pods                                                           # only 1 pod is Running
kubectl describe deployment coffee-shop-deployment -n dev                 # check Events at the bottom for the reason
```

**What happens:** only **1 pod** comes up and stays `Running`. Each pod needs 1 CPU, and the namespace quota caps total CPU at `1`. The first pod consumes the entire CPU budget, so the other two replicas can't be scheduled — `kubectl describe deployment` shows this as a quota violation in its `Events`.
> We requested 3 pods, each requiring 1 CPU, but the quota only allows 1 CPU total → **violates quota**.

**Case 2 — `deploy_.yml`:** same 3 replicas, but each container now requests only **0.3 CPU**.

```bash
kubectl delete -f deploy.yml                                              # clean up the old deployment first
kubectl apply -f deploy_.yml                                              # apply the reduced-CPU deployment
kubectl get resourcequota                                                 # check how much of the quota is now used
kubectl get pods                                                          # only 2 of 3 pods fit (2 x 0.3 = 0.6 CPU ≤ 1, but the 3rd still hits other limits)
```

**Case 3 — `deploy___.yml`:** each container limited to **0.3 CPU / 300Mi** — total across 3 replicas = `0.9 CPU`, `900Mi` memory, both within the `1 CPU / 1Gi` quota.

```bash
kubectl apply -f deploy___.yml                                           # apply the deployment that fits the quota
kubectl get pods                                                         # wait ~2-3 minutes — all 3 pods should now be Running
kubectl get resourcequota                                                # confirm usage is within the hard limits
kubectl top pods                                                         # live CPU/memory usage per pod (requires metrics-server)
```

**Expected result:** all 3 pods run, because their combined requests/limits respect the namespace quota.

### Step 4: Clean up

```bash
kubectl delete -f deploy___.yml                                          # remove the deployment
kubectl delete -f dev-rq.yml                                             # remove the ResourceQuota
kubectl delete ns dev                                                    # remove the namespace entirely
```

**What each command does:** `kubectl delete -f <file>` removes every resource defined in that manifest by name/kind; deleting the namespace last cascades and removes anything left behind inside it.

### ResourceQuota + LimitRange scenarios to explore

- **Scenario 1:** Pod creation *without* a ResourceQuota but *with* a LimitRange — the LimitRange supplies default requests/limits per container even though nothing caps the namespace as a whole.
- **Scenario 2:** Pod creation *with both* a ResourceQuota *and* a LimitRange — the LimitRange sets sane per-container defaults, while the ResourceQuota still caps the namespace-wide total.

---

## Concepts: Autoscaling in Kubernetes

**Autoscaling** is the automatic adjustment of the number of Kubernetes resources (pods/nodes) based on real-time metrics such as CPU, Memory, or custom metrics.

> Example: if CPU usage exceeds 50%, HPA increases the pod count; if load decreases, HPA reduces pods to save resources.

In this demo, CPU is used as the scaling metric:
- CPU > 80% → add 1 pod
- CPU < 20% → remove 1 pod

### Types of autoscaling

| Type | Scales | Based on | Scope |
|---|---|---|---|
| **HPA** (Horizontal Pod Autoscaler) ⭐ | Number of Pods | CPU / Memory / Custom Metrics | Pod level |
| **VPA** (Vertical Pod Autoscaler) | CPU / Memory *per pod* | Historical & live usage | Pod level |
| **CA** (Cluster Autoscaler) | Number of Nodes | Pending pods, underused nodes | Cluster level |

- **HPA** requires the **Metrics Server** (or Heapster, deprecated) to be installed.
- **VPA** requires installing its own **Custom Resource Definitions (CRDs)**.
- On managed cloud clusters (e.g. EKS), the Metrics Server often needs to be installed manually — it isn't bundled by default.

---

## Part C: Metrics Server Setup

```bash
kubectl get pods -n kube-system | grep metrics-server                     # check if metrics-server pod is running
kubectl get deployment metrics-server -n kube-system                      # check if the metrics-server Deployment exists

kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml   # install metrics-server
kubectl delete -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml  # uninstall metrics-server

kubectl top nodes                                                         # live CPU/memory usage per node
kubectl top pods                                                          # live CPU/memory usage per pod
```

**What each command does:**
- `kubectl get pods -n kube-system | grep metrics-server` — lists system-namespace pods and filters for the metrics-server pod to check it's running.
- `kubectl get deployment metrics-server -n kube-system` — checks specifically whether the metrics-server Deployment object exists.
- `kubectl apply -f <components.yaml URL>` — installs the Metrics Server directly from its official GitHub release manifest (aggregates resource usage from kubelets, exposed via the Metrics API that `kubectl top` and HPA both read from).
- `kubectl top nodes` / `kubectl top pods` — query the Metrics API for real-time resource consumption; these commands return empty/error until the Metrics Server is installed and has scraped at least once.

### Verify the cluster and AWS region (EKS-specific)

```bash
kubectl get all                                                           # quick overview of default-namespace resources
eksctl get cluster                                                        # list EKS clusters eksctl knows about
```

If `eksctl get cluster` errors out (commonly due to region mismatch):

```bash
export AWS_DEFAULT_REGION=us-east-1                                      # set the AWS region explicitly (match your worker nodes' region)
echo $AWS_DEFAULT_REGION                                                 # confirm it was set
eksctl get cluster                                                       # retry — should now return the cluster list
```

**What each command does:**
- `kubectl get all` — lists the common resource types (pods, services, deployments, replicasets) in the current namespace as a sanity check that `kubectl` is talking to the right cluster.
- `eksctl get cluster` — asks AWS for EKS clusters in the currently-configured region; fails if the CLI's region doesn't match where the cluster actually lives.
- `export AWS_DEFAULT_REGION=us-east-1` — sets the region environment variable the AWS SDK/CLI (and `eksctl`) read by default, fixing the mismatch.

---

## Part D: HPA Demo — CPU Based Scaling

Files used: [`cpu-coffee-shop_deployment.yaml`](./Autoscaling%20in%20K8s-HPA+Resource%20Quota/cpu-coffee-shop_deployment.yaml) · [`cpu-coffee-shop_service.yaml`](./Autoscaling%20in%20K8s-HPA+Resource%20Quota/cpu-coffee-shop_service.yaml) · [`cpu-hpa.yml`](./Autoscaling%20in%20K8s-HPA+Resource%20Quota/cpu-hpa.yml)

### Step 1: Deploy the coffee-shop-frontend application

```bash
kubectl apply -f cpu-coffee-shop_deployment.yaml                         # create the Deployment
kubectl apply -f cpu-coffee-shop_service.yaml                            # create the Service in front of it

kubectl describe svc coffee-shop-frontend                                # confirm the Service's endpoints/selector
kubectl describe deployment coffee-shop-frontend                         # confirm replicas, image, resource limits
```

**What each command does:**
- `kubectl apply -f cpu-coffee-shop_deployment.yaml` — creates the `coffee-shop-frontend` Deployment that will be the scaling target.
- `kubectl apply -f cpu-coffee-shop_service.yaml` — exposes the Deployment's pods behind a stable ClusterIP/DNS name (`coffee-shop-frontend`), which the load generator in Step 4 sends traffic to.
- `kubectl describe svc/deployment ...` — inspects the created objects to confirm they're wired correctly before layering the HPA on top.

### Step 2: Enable the Horizontal Pod Autoscaler

`cpu-hpa.yml` targets the `coffee-shop-frontend` Deployment, scaling between **1 and 10 pods** once average CPU utilization crosses the configured threshold (set low, at **10%**, for demo purposes — in real environments this is typically 50-80%).

```bash
kubectl apply -f cpu-hpa.yml                                             # create the HPA object
kubectl get hpa                                                          # confirm it was created and see current metrics
```

Equivalent one-line alternative (imperative, without a YAML file):

```bash
kubectl autoscale deployment coffee-shop-frontend --cpu-percent=50 --min=1 --max=10
```

**What each command/flag does:**
- `kubectl apply -f cpu-hpa.yml` — creates a `HorizontalPodAutoscaler` object that watches the Deployment's average CPU utilization via the Metrics API and adjusts its replica count to match the target.
- `kubectl autoscale deployment <name>` — imperative shortcut that creates the same kind of HPA object without writing YAML.
  - `--cpu-percent=50` — target average CPU utilization (%) across all pods.
  - `--min=1` / `--max=10` — the replica count floor and ceiling the HPA will scale within.
- `kubectl get hpa` — shows the HPA's target vs current metric value and its current replica count.

### Step 3: Generate load and watch it scale

```bash
kubectl run -i --tty load-generator --rm --image=busybox:1.28 --restart=Never -- /bin/sh -c "while sleep 0.01; do wget -q -O- http://coffee-shop-frontend; done"
```

**What this command does:** runs a temporary, throwaway Pod (`--rm` deletes it on exit) from the lightweight `busybox` image, attached to your terminal (`-i --tty`). Its shell command loops forever, firing an HTTP request at the `coffee-shop-frontend` Service roughly every 10ms (`sleep 0.01`) — `wget -q -O-` fetches quietly and writes the response to stdout (discarded here). This simulates sustained traffic so the Deployment's CPU usage rises and the HPA has something to react to.

```bash
kubectl get hpa coffee-shop-frontend --watch                            # live-watch the HPA scaling replicas up/down
kubectl get deployment coffee-shop-frontend                             # confirm the replica count actually changed
kubectl get pods -w                                                     # watch new pods get scheduled in real time
```

**What each command does:**
- `kubectl get hpa ... --watch` — streams updates to the HPA's current CPU % and replica count instead of a single snapshot, so you can see it scale up live as load increases.
- `kubectl get pods -w` — streams Pod status changes (`-w`/`--watch`), showing new Pods transition from `Pending` → `ContainerCreating` → `Running` as the HPA scales out.

Stop the load generator with **Ctrl+C** in its terminal once you've observed scale-up — the HPA will scale back down automatically after a cool-down period once CPU usage drops.

### Step 4: Re-verify metrics server and final state

```bash
kubectl get deployment metrics-server -n kube-system                    # confirm metrics-server is present
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml   # install if missing

kubectl get hpa                                                         # final HPA state
kubectl top pods                                                        # final per-pod CPU/memory snapshot
```

---

## Command Reference (Ubuntu EC2 session)

Raw sequence of commands run during the hands-on session on an Ubuntu EC2 box (kept here as a session log / cheat sheet — see the walkthroughs above for the *why* behind each):

| Command | Usage & Objective |
|---|---|
| `kubectl get nodes` | Lists cluster worker nodes — confirms `kubectl` is connected to the right cluster. |
| `kubectl create ns dev` | Creates the `dev` namespace used to scope the quota demo. |
| `kubectl get ns` | Lists all namespaces to confirm `dev` was created. |
| `kubectl config set-context --current --namespace=dev` | Sets `dev` as the default namespace for the current context, so `-n dev` isn't needed on every command. |
| `kubectl get pods` | Lists pods in the current namespace — used repeatedly as a state checkpoint. |
| `kubectl config view --minify \| grep namespace` | Confirms which namespace the active context is currently pointed at. |
| `vi dev-rq.yml` | Opens the ResourceQuota manifest for editing. |
| `kubectl get resourcequota` | Lists ResourceQuota objects and their usage vs hard limits. |
| `kubectl apply -f dev-rq.yml` | Creates the `dev-quota` ResourceQuota in the `dev` namespace. |
| `kubectl get deploy` | Lists Deployments — checkpoint before/after applying one. |
| `kubectl apply -f deploy.yml` | Creates the first deployment attempt (1 CPU/pod) — demonstrates a quota violation. |
| `vim deploy.yml` | Edits the deployment manifest (e.g. to change CPU/memory values between test cases). |
| `kubectl describe pod <pod-name>` | Shows detailed pod status/events — used to debug why a pod is stuck `Pending` or crashing. |
| `kubectl logs <pod-name> -n dev --previous` | Fetches logs from a pod's **previous** (crashed/restarted) container instance — used for debugging failures. |
| `kubectl describe deploy <name> -n dev` | Shows Deployment details and Events — surfaces quota-rejection reasons. |
| `kubectl delete -f deploy.yml` | Deletes all resources defined in that manifest (here, the over-provisioned deployment). |
| `rm -f deploy.yml` | Removes the local manifest file after it's been superseded by the next test case (`deploy_.yml`). |
| `kubectl top pods` | Shows live CPU/memory usage per pod (requires metrics-server). |
| `kubectl config set-context --current --namespace=default` | Switches the active namespace back to `default` before moving on to the HPA demo. |
| `vi cpu-coffee-shop_deployment.yaml` / `vi cpu-coffee-shop_service.yaml` | Create/edit the Deployment and Service manifests for the HPA demo app. |
| `kubectl get svc` | Lists Services — confirms `coffee-shop-frontend` Service was created and has a ClusterIP. |
| `vi cpu-hpa.yml` | Creates/edits the HorizontalPodAutoscaler manifest. |
| `kubectl apply -f cpu-hpa.yml` | Creates the HPA targeting `coffee-shop-frontend`. |
| `kubectl get hpa` | Shows current HPA state — target vs actual CPU %, current replica count. |
| `kubectl run -i --tty load-generator --rm --image=busybox:1.28 --restart=Never -- /bin/sh -c "while sleep 0.01; do wget -q -O- http://coffee-shop-frontend; done"` | Spins up a disposable pod that continuously hits the Service to generate CPU load, triggering the HPA to scale up. |

---

## Pending / Next Steps

- **Memory Based Scaling** — HPA using memory utilization as the scaling metric (CPU-based scaling covered above; memory-based is *to be covered*).
- **Capstone Project:** a real-world Kubernetes lab combining **Namespace + LimitRange + ResourceQuota + Deployment + Service + HPA** into a single end-to-end scenario.
