# Day - 7 | Kubernetes — Pod Scheduling Strategies

If we want to control the placement of Pods on specific worker nodes, we use a concept called **Pod Scheduling Strategies**.

## Table of Contents
- [Types of Pod Scheduling Strategies](#types-of-pod-scheduling-strategies)
- [1. Node Selector](#1-node-selector)
- [2. Node Affinity](#2-node-affinity)
  - [Hard Rule vs Soft Rule](#hard-rule-vs-soft-rule)
  - [Node Affinity Operators](#node-affinity-operators)
- [3. Pod Affinity / Pod Anti-Affinity](#3-pod-affinity--pod-anti-affinity)
- [YAML Manifests — Objective of Each File](#yaml-manifests--objective-of-each-file)
- [Commands Used](#commands-used)

---

## Types of Pod Scheduling Strategies

1. **Node Selector** (simple)
2. **Node Affinity**
3. **Pod Affinity / Pod Anti-Affinity**

---

## 1. Node Selector

`nodeSelector` is the simplest way to constrain a Pod to run on specific nodes. It works by labelling worker nodes with a key-value pair, and the Pod spec selects nodes that carry a matching label.

> Limitation: the Pod cannot express "preferences" — if no node matches the label, the Pod stays `Pending`.

**Example node labels used in this exercise:**

| Node | Label |
|---|---|
| `ip-192-168-47-38.ap-south-1.compute.internal` | `env=dev` |
| `ip-192-168-5-254.ap-south-1.compute.internal` | `env=test` |

---

## 2. Node Affinity

Node Affinity is a more advanced and expressive version of `nodeSelector`.

### Hard Rule vs Soft Rule

| Rule Type | Field | Behavior |
|---|---|---|
| **Hard rule** | `requiredDuringSchedulingIgnoredDuringExecution` | Acts like `nodeSelector`. If no node matches, the Pod remains `Pending`. |
| **Soft rule** | `preferredDuringSchedulingIgnoredDuringExecution` | Scheduler *tries* to honor the label match, but if no node matches, the Pod is still scheduled on any available node instead of staying `Pending`. |

*("IgnoredDuringExecution" means that once a Pod is already running, the rule is not re-checked — if the node's labels change later, the Pod is not evicted.)*

### Node Affinity Operators

| Operator | Meaning | Example | Result |
|---|---|---|---|
| `In` | Node must have the label key, **and** its value must match one of the given values | `key: env, operator: In, values: [dev, test]` | Pods can run on nodes labelled `env=dev` or `env=test` |
| `NotIn` | Node must have the label key, but its value must **not** be in the given values | `key: env, operator: NotIn, values: [prod]` | Pods will **not** schedule on nodes labelled `env=prod` |
| `Exists` | Node must have the label key, regardless of its value | `key: env, operator: Exists` | Pod can run on nodes with any value for `env` (`dev`, `test`, `prod`, etc.) |
| `DoesNotExist` | Node must **not** have the label key at all | `key: env, operator: DoesNotExist` | Pod only schedules on nodes without the `env` key |
| `Gt` | Node label value (must be an integer) must be **greater than** the given value | `key: cpu_count, operator: Gt, values: ["4"]` | Pod schedules only on nodes where `cpu_count > 4` |
| `Lt` | Node label value (must be an integer) must be **less than** the given value | `key: cpu_count, operator: Lt, values: ["2"]` | Pod schedules only on nodes where `cpu_count < 2` |

---

## 3. Pod Affinity / Pod Anti-Affinity

Instead of looking at **worker node labels**, this strategy looks at **Pod labels** already running in the cluster.

- **Pod Affinity** — schedule a Pod *close to* other Pods, i.e. on the same node/zone as Pods matching a given label.
- **Pod Anti-Affinity** — schedule a Pod *away from* other Pods matching a given label.

**Use-case example used to understand this concept — two independent apps sharing a cluster:**

| App | Component | Placement |
|---|---|---|
| Netflix App | Frontend Pods | Worker Node 1 — zone `ap-south-1a` |
| Netflix App | Backend Pods | Worker Node 1 |
| Netflix App | DB Pods | Worker Node 1 |
| Hotstar App | Frontend Pods | Worker Node 2 |
| Hotstar App | Backend Pods | Worker Node 2 |
| Hotstar App | DB Pods | Worker Node 2 |

The idea: Pod Affinity keeps an app's own tiers (frontend/backend/db) co-located, while Pod Anti-Affinity can be used to keep replicas of the same component spread apart for high availability.

---

## YAML Manifests — Objective of Each File

| File | Objective |
|---|---|
| [`node-selector.yml`](./node-selector.yml) | Deploys 4 replicas of Nginx using `nodeSelector: env=dev`. Demonstrates the simplest scheduling constraint — the Pod is scheduled **only** on nodes carrying the exact label `env=dev`; if no such node exists, the Pod stays `Pending`. |
| [`node-affinity-required.yml`](./node-affinity-required.yml) | Deploys 6 replicas of Nginx using **hard** Node Affinity (`requiredDuringSchedulingIgnoredDuringExecution`) with operator `In` matching `env: [test]`. Behaves like `nodeSelector` but with richer matching (`matchExpressions`) — Pods only schedule on nodes labelled `env=test`; otherwise they remain `Pending`. |
| [`node-affinity-preferred.yml`](./node-affinity-preferred.yml) | Deploys 6 replicas of Nginx using **soft** Node Affinity (`preferredDuringSchedulingIgnoredDuringExecution`) with `weight: 1` and operator `In` matching `env: [test]`. The scheduler prefers nodes labelled `env=test`, but if none are available, Pods are still scheduled on any other node instead of staying `Pending`. |
| [`frontend-pod-affinity.yml`](./frontend-pod-affinity.yml) | Deploys 1 replica of the `frontend` app. Acts as the **anchor** Pod — it carries the label `app: frontend`, which the backend and database manifests later target with Pod Affinity / Anti-Affinity rules. |
| [`backend-pod-affinity.yml`](./backend-pod-affinity.yml) | Deploys 3 replicas of the `backend` app using **Pod Affinity** (`preferredDuringSchedulingIgnoredDuringExecution`, `weight: 90`). It prefers to be co-located with Pods labelled `app: frontend`, using `topologyKey: kubernetes.io/hostname` — meaning the scheduler tries to place backend Pods on the **same node** as the frontend Pod. |
| [`database-pod-anti-affinity.yml`](./database-pod-anti-affinity.yml) | Deploys 5 replicas of the `database` app using **Pod Anti-Affinity** (`preferredDuringSchedulingIgnoredDuringExecution`, `weight: 90`). It prefers to **avoid** nodes running Pods labelled `app: frontend`, using `topologyKey: kubernetes.io/hostname`. |

> **Note on `database-pod-anti-affinity.yml`:** the anti-affinity rule in this file matches `app: frontend`, so database Pods are kept away from the frontend node. A common real-world pattern instead self-matches on `app: database`, so that the 5 database replicas get spread across different nodes/zones for high availability (rather than avoiding the frontend specifically). Worth experimenting with both versions to see the difference in `kubectl get pods -o wide` output.

---

## Commands Used

### Cluster bootstrap (EKS via `eksctl`)

```bash
sudo su                                    # Switch to the root user
apt update -y                              # Refresh the package index
```

```bash
curl -o kubectl https://amazon-eks.s3.us-west-2.amazonaws.com/1.19.6/2021-01-05/bin/linux/amd64/kubectl
                                            # Download the kubectl binary (EKS-tested version)
chmod +x ./kubectl                         # Make the downloaded binary executable
sudo mv ./kubectl /usr/local/bin           # Move kubectl into the PATH so it can be run globally
kubectl version --short --client           # Confirm the kubectl client installed correctly
```

```bash
sudo apt install unzip                     # Install unzip, needed to extract the AWS CLI package
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"
                                            # Download the AWS CLI v2 installer
unzip awscliv2.zip                         # Extract the installer
sudo ./aws/install                         # Install the AWS CLI
aws --version                              # Confirm the AWS CLI installed correctly
```

```bash
curl --silent --location "https://github.com/weaveworks/eksctl/releases/latest/download/eksctl_$(uname -s)_amd64.tar.gz" | tar xz -C /tmp
                                            # Download and extract the latest eksctl release into /tmp
sudo mv /tmp/eksctl /usr/local/bin         # Move eksctl into the PATH
eksctl version                             # Confirm eksctl installed correctly
```

```bash
eksctl create cluster --name sumeetg-cluster --region ap-south-1 --node-type t2.medium --zones ap-south-1a,ap-south-1b
                                            # Provision a new EKS cluster named "sumeetg-cluster" in ap-south-1,
                                            # using t2.medium worker nodes spread across two availability zones
kubectl get nodes                          # List the worker nodes that joined the cluster
```

### Labelling nodes for Node Selector / Node Affinity

```bash
kubectl get nodes --show-labels            # List nodes along with all their current labels
kubectl label node ip-192-168-47-38.ap-south-1.compute.internal env=dev --overwrite
                                            # Label this node as the "dev" environment node
                                            # (--overwrite lets the command update the label if it already exists)
kubectl label node ip-192-168-5-254.ap-south-1.compute.internal env=test --overwrite
                                            # Label this node as the "test" environment node
kubectl get nodes --show-labels            # Re-check the labels to confirm they were applied
```

### Node Selector demo

```bash
vi node-selector.yml                       # Create/edit the nodeSelector Deployment manifest
kubectl apply -f node-selector.yml         # Create the Deployment — Pods should land only on the env=dev node
kubectl get nodes                          # Check node status
kubectl get pods                           # Check that the Pods were created
kubectl get pods -o wide                   # Check which specific node each Pod landed on
kubectl delete -f node-selector.yml        # Clean up — remove the Deployment created above
```

```bash
kubectl label node ip-192-168-47-38.ap-south-1.compute.internal env=prod --overwrite
                                            # Relabel the node to "prod" to test how scheduling reacts
                                            # when the previously-matching label no longer exists
kubectl get pods                           # Observe Pod state after the relabel
kubectl get nodes --show-labels            # Confirm the new label
kubectl get nodes -o json | jq '.items[] | {name: .metadata.name, labels: .metadata.labels}'
                                            # Pretty-print just the node name and labels from the full JSON output,
                                            # useful for quickly auditing all node labels at once
```

### Node Affinity demo (hard rule)

```bash
vim node-affinity-required.yml             # Create/edit the "required" (hard rule) Node Affinity manifest
kubectl apply -f node-affinity-required.yml
                                            # Create the Deployment — Pods must land on a node labelled env=test,
                                            # otherwise they stay Pending
kube get pods -o wide                      # (typo for `kubectl`) Intended to check Pod-to-node placement
kubectl delete -f node-affinity-required.yml
                                            # Clean up the Deployment
kubectl apply -f node-affinity-required.yml
                                            # Re-apply to observe scheduling behavior again
```

### Node Affinity demo (soft rule)

```bash
vim node-affinity-preferred.yml            # Create/edit the "preferred" (soft rule) Node Affinity manifest
kubectl apply -f node-affinity-preferred.yml
                                            # Create the Deployment — scheduler prefers env=test nodes
                                            # but will still schedule elsewhere if none are available
vim node-affinity-preferred.yml            # Edit the manifest again (e.g. to tweak weight/values) and re-apply
```

### Pod Affinity demo (frontend + backend)

```bash
vim frontend-pod-affinity.yml              # Create/edit the frontend Deployment (the "anchor" Pod)
kubectl apply -f frontend-pod-affinity.yml # Deploy the frontend Pod
kubectl get pods -o wide                   # Check which node the frontend Pod landed on
kubectl get nodes -o json | jq '.items[] | {name: .metadata.name, labels: .metadata.labels}'
                                            # Audit node labels again before deploying the dependent workloads
kubectl get pods -o wide                   # Re-check Pod placement
```

```bash
vim backend-pod-affinity.yml               # Create/edit the backend Deployment with a Pod Affinity rule
kubectl apply -f backend-pod-affinity.yml  # Deploy backend Pods — they should prefer the frontend Pod's node
kubectl get pods -o wide                   # Verify backend Pods co-located with the frontend Pod
kubectl delete -f backend-pod-affinity.yml # Remove the backend Deployment
kubectl apply -f backend-pod-affinity.yml  # Re-apply to re-test the affinity behavior
kubectl get pods -o wide                   # Verify placement again
```

### Pod Anti-Affinity demo (database)

```bash
vim database-pod-anti-affinity.yml         # Create/edit the database Deployment with a Pod Anti-Affinity rule
vim backend-pod-affinity.yml               # Revisit/tweak the backend manifest
kubectl delete -f backend-pod-affinity.yml # Remove the backend Deployment
kubectl apply -f backend-pod-affinity.yml  # Re-apply the backend Deployment
kubectl get pods -o wide                   # Check current Pod-to-node placement
kubectl apply -f backend-pod-affinity.yml  # Re-apply (idempotent — no changes if already matching desired state)
kubectl apply -f database-pod-anti-affinity.yml
                                            # Deploy database Pods — they should avoid nodes matching the anti-affinity rule
vim database-pod-anti-affinity.yml         # Edit the manifest further (e.g. tweak weight/labels)
kubectl apply -f database-pod-anti-affinity.yml
                                            # Re-apply with the updated rule
vim database-pod-anti-affinity.yml         # Edit again
kubectl apply -f database-pod-anti-affinity.yml
                                            # Re-apply final version and observe database Pod placement
```
