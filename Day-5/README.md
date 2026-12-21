# Kubernetes notes: controllers, deployment strategies, DaemonSets and commands

*Dec 21, 2026 · @Sumeet Gaurav*

Controllers keep the right pods running. A Deployment does this for applications, and a DaemonSet does it for per-node agents such as log collectors.

## Index

1. [Controllers](#controllers)
2. [Deployment strategies](#deployment-strategies)
3. [DaemonSet](#daemonset)
4. [Commands](#commands)
   - [Install kubectl](#install-kubectl)
   - [Install the AWS CLI](#install-the-aws-cli)
   - [Install eksctl and create the cluster](#install-eksctl-and-create-the-cluster)
   - [Create, change and delete resources](#create-change-and-delete-resources)
   - [View resources](#view-resources)
5. [Corrections](#corrections)
   - [Notes](#notes)
   - [Commands](#commands-1)
6. [YAML files in this folder](#yaml-files-in-this-folder)

---

## Controllers

A controller is a control loop that keeps the actual state of the cluster matching the desired state in your manifest.

- **Self-healing**: if a pod it manages fails or is deleted, the controller creates a replacement. The replacement is a new pod with a new name and IP, not the old one restarted.
- **Scope**: a controller manages only the pods that match its label selector, not every pod in the cluster.
- **Bare pods**: a pod created directly, without a controller, is not recreated if it is deleted or its node fails.

| Controller | What it keeps running | Typical use |
|---|---|---|
| ReplicationController | A fixed number of identical pods | Legacy; replaced by ReplicaSet |
| ReplicaSet | A fixed number of identical pods | Normally created for you by a Deployment |
| Deployment | ReplicaSets, with rolling updates and rollback | Stateless applications |
| DaemonSet | One pod on each eligible node | Log and monitoring agents |

## Deployment strategies

The strategy decides how a Deployment replaces old pods with new ones when its pod template changes, for example when you update the image. If the manifest names no strategy, Kubernetes uses `RollingUpdate` (Kubernetes docs).

| | RollingUpdate (default) | Recreate |
|---|---|---|
| How it works | Replaces pods gradually, a few at a time | Stops all old pods, then creates all new ones |
| Downtime | None expected, if you run enough replicas and have readiness probes | Yes, until the new pods are ready |
| Old and new versions together | Yes, during the rollout | No |
| Use it when | The app can run two versions side by side | Two versions must never run together |

Two settings control the pace of a RollingUpdate. Both default to 25% of the replicas:

- `maxSurge`: how many extra pods may exist above the replica count.
- `maxUnavailable`: how many pods may be unavailable during the update.

To always start a new pod before removing an old one, set `maxSurge: 1` and `maxUnavailable: 0`.

## DaemonSet

A DaemonSet runs one copy of a pod on every eligible node (Kubernetes docs).

- **Follows the nodes**: when a node joins the cluster, it gets the pod automatically. When a node leaves, its pod is removed.
- **No replica count**: you don't set `replicas`. The number of pods follows the number of eligible nodes.
- **Typical uses**: log collection (server and application logs), node monitoring, networking and storage agents.
- **Pod placement**: the DaemonSet controller creates one pod for each node and pins it there. The default scheduler then normally binds the pod to that node.
- **Only some nodes**: set a `nodeSelector` or node affinity to limit which nodes get the pod. Tainted nodes are skipped unless the pod tolerates the taint.

Don't use a DaemonSet for normal application deployment. Real projects use a Deployment for stateless applications, because you choose the replica count and it doesn't matter which node each pod runs on.

## Commands

Duplicates are removed and outdated commands are updated. The setup commands are for Ubuntu on a 64-bit Intel or AMD machine.

### Install kubectl

```bash
sudo apt update
curl -O https://s3.us-west-2.amazonaws.com/amazon-eks/1.36.2/2026-07-05/bin/linux/amd64/kubectl
chmod +x ./kubectl
sudo mv ./kubectl /usr/local/bin
kubectl version --client
```

- `sudo apt update` refreshes the list of available packages. It doesn't upgrade anything.
- `curl -O …/kubectl` downloads kubectl, the Kubernetes command-line tool, from the AWS download page.
- `chmod +x` makes the downloaded file executable.
- `sudo mv … /usr/local/bin` moves it to a folder on the PATH, so you can run kubectl from anywhere.
- `kubectl version --client` prints the installed kubectl version without contacting a cluster.

### Install the AWS CLI

```bash
sudo apt install unzip
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"
unzip awscliv2.zip
sudo ./aws/install
aws --version
aws configure
```

- `sudo apt install unzip` installs the tool that extracts zip files.
- `curl … -o "awscliv2.zip"` downloads the AWS CLI installer and saves it under that name.
- `unzip awscliv2.zip` extracts the installer into a folder named `aws`.
- `sudo ./aws/install` installs the AWS CLI for all users.
- `aws --version` confirms that the installation worked.
- `aws configure` saves your access key and region. Skip it if the EC2 instance has an IAM role with the required permissions.

### Install eksctl and create the cluster

```bash
curl --silent --location "https://github.com/eksctl-io/eksctl/releases/latest/download/eksctl_$(uname -s)_amd64.tar.gz" | tar xz -C /tmp
sudo mv /tmp/eksctl /usr/local/bin
eksctl version
eksctl create cluster --name sumeetg-cluster --version 1.36 --region us-east-1 --node-type t2.medium --zones us-east-1a,us-east-1b
```

- `curl … | tar xz -C /tmp` downloads the latest eksctl and extracts it into `/tmp`. `$(uname -s)` fills in the operating system name, Linux.
- `sudo mv /tmp/eksctl /usr/local/bin` puts eksctl on the PATH.
- `eksctl version` confirms that the installation worked.
- `eksctl create cluster` creates the EKS control plane, networking and worker nodes, and points kubectl at the new cluster. Without a node count, it creates 2 nodes.

The cluster costs money every hour until you delete it. When you finish practising, run:

```bash
eksctl delete cluster --name sumeetg-cluster --region us-east-1
```

### Create, change and delete resources

| Command | What it does |
|---|---|
| `vim deployment.yml` | Opens the manifest in the vim editor, creating the file when you save if it doesn't exist |
| `kubectl apply -f deployment.yml` | Creates the resources in the file, or updates them if they already exist |
| `kubectl edit deploy/nginx-deployment` | Opens the live Deployment in an editor and applies your changes when you save. Your YAML file is not changed |
| `kubectl delete -f deployment.yml` | Deletes the resources defined in the file |

The vim and apply commands work the same way for `dep-svc.yml`, `ds.yml`, `deployment-service.yml` and `s.yml`.

### View resources

| Command | What it does |
|---|---|
| `kubectl get nodes` | Lists the cluster's nodes and whether they are Ready |
| `kubectl get pods` | Lists pods in the current namespace with status and restart count |
| `kubectl get pods -o wide` | Adds each pod's IP and node. Use it to check that a DaemonSet has one pod per node |
| `kubectl get deployment` | Lists Deployments and how many replicas are ready |
| `kubectl get rs` | Lists ReplicaSets. A Deployment has one for each revision it keeps |
| `kubectl get rc` | Lists ReplicationControllers, the legacy type. Pods from a Deployment don't appear here |
| `kubectl get ds` | Lists DaemonSets with desired, current and ready pod counts |
| `kubectl get svc` | Lists Services with their type, cluster IP, external address and ports |
| `kubectl describe deployment nginx-deployment` | Shows full details, including strategy, image, conditions and recent events |
| `kubectl rollout history deployment/nginx-deployment` | Lists the Deployment's revisions. Only pod template changes create one; scaling does not |

## Corrections

The sections above already include these corrections.

### Notes

| Original note | Correction |
|---|---|
| A controller manages all the pods running for our application | It manages only the pods that match its label selector |
| RollingUpdate first creates the new pod, then deletes the old one | It replaces pods in small batches. With the default settings, old pods can stop before their replacements are ready |
| A DaemonSet always monitors the worker nodes | The DaemonSet controller watches for nodes joining or leaving. Monitoring node health is the job of the agent you run in the pod |
| Until DaemonSets, we had no control over pod placement | nodeSelector, node affinity, taints and tolerations also control placement, for any pod |
| Exactly one pod on each worker node | One pod on each eligible node. Selectors and taints can exclude some nodes |
| Deployment is used in "real time" | The right phrase is "in real projects" or "in production" |

### Commands

| Original command | Correction |
|---|---|
| `apt update -y` | Needs sudo unless you are root. `-y` is unnecessary because update asks no questions |
| `kubectl 1.19.6` download | Too old. kubectl must be within one minor version of the cluster, and the oldest version EKS lists is 1.32 |
| `kubectl version --short --client` | Newer kubectl versions removed `--short`, so the command fails. Use `kubectl version --client` |
| eksctl from weaveworks/eksctl | The project moved to eksctl-io/eksctl |
| `eksctl create cluster` without a version | `--version 1.36` added so the cluster matches the kubectl download |
| No AWS credentials step | `aws configure` added. eksctl can't create a cluster without credentials or an IAM role |
| No clean-up step | `eksctl delete cluster` added to stop the charges |

> `kubectl edit` followed by `kubectl apply` can undo your edit, because apply resets any field that the YAML file sets. For a lasting change, edit the file and apply it.

---

## YAML files in this folder

- **`daemonSet.yml`** — DaemonSet manifest named `zomato-daemonset`. Runs one `kastrov/zomato` pod (port 3000) on every eligible node, matched via the `name: zomato` selector/label.
- **`deployment_annotations.yml`** — Deployment + Service for `nginx`. Uses the default `RollingUpdate` strategy with `maxUnavailable: 0` and `maxSurge: 1` (always start a new pod before removing an old one), and adds a `kubernetes.io/change-cause` annotation to record the reason for the rollout. The Service is a `LoadBalancer` exposing port 80.
- **`deployment_recreate.yml`** — Deployment + Service for the `zomato` app, using the `Recreate` strategy: all old pods are terminated before any new ones are created (causes downtime, no old/new overlap). The Service is a `LoadBalancer` forwarding port 80 to container port 3000.
