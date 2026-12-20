# Kubernetes Day 3 Notes: Services, Namespaces and Controllers

*Dec 20, 2026 · Prepared by @Sumeet Gaurav*

Day 3 covered three ideas: **Services** expose Pods to traffic, **Namespaces** split one cluster into logical rooms, and **Controllers** keep the desired number of Pods running. The lab ran on an AWS EKS cluster (`sumeetg-cluster`, `ap-south-1`) with the Starbucks and e-commerce images. Points in the handwritten notes that were inaccurate have been corrected in place, so everything below is safe to revise from.

## Index

1. [Kubernetes Services](#1-kubernetes-services)
   - [Service types](#service-types)
   - [NodePort](#nodeport)
   - [LoadBalancer](#loadbalancer)
   - [AWS load balancer types](#aws-load-balancer-types)
2. [Namespaces](#2-namespaces)
   - [The 4 default namespaces](#the-4-default-namespaces)
   - [Namespaced vs cluster-wide resources](#namespaced-vs-cluster-wide-resources)
   - [Which namespace does a resource land in?](#which-namespace-does-a-resource-land-in)
3. [Kubernetes Controllers](#3-kubernetes-controllers)
   - [Types of controllers](#types-of-controllers)
   - [Replication Controller (RC)](#replication-controller-rc)
4. [Manifest files](#4-manifest-files)
   - [4.1 Namespace + Pod + Service](#41-namespace--pod--service-namespaceyml)
   - [4.2 Pod + Service](#42-pod--service-pod-serviceyml)
   - [4.3 ReplicationController + Service](#43-replicationcontroller--service-rcyml)
5. [Commands](#5-commands)
   - [5.1 Set up the EC2 workstation](#51-set-up-the-ec2-workstation-ubuntu)
   - [5.2 Create and delete the EKS cluster](#52-create-and-delete-the-eks-cluster)
   - [5.3 Explore the cluster](#53-explore-the-cluster)
   - [5.4 Pods and Services](#54-pods-and-services)
   - [5.5 Namespaces](#55-namespaces)
   - [5.6 ReplicationController](#56-replicationcontroller)
   - [5.7 Lab flow recap](#57-lab-flow-recap)

---

## 1. Kubernetes Services

A Service gives a set of Pods one stable name, IP and port, and load-balancer traffic across the Pods whose labels match its selector. Pods come and go with new IPs; the Service address stays the same.

### Service types

| Type | Reachable from | How it works | Typical use |
|---|---|---|---|
| **ClusterIP** (default) | Inside the cluster only | Gets an internal virtual IP; not exposed to the outside world | Backend-to-backend traffic (e.g. app to database) |
| **NodePort** | Outside, via `<NodeIP>:<NodePort>` | Opens the same port on every node; also creates a ClusterIP | Quick testing, labs |
| **LoadBalancer** | Outside, via a cloud load balancer URL | Asks the cloud (AWS) for a load balancer; also creates a NodePort and a ClusterIP | Exposing an app publicly on EKS/AKS/GKE |
| **ExternalName** | Inside the cluster | Returns a DNS CNAME to an outside name (e.g. `db.example.com`); no Pods, no proxying | Pointing in-cluster apps at an external service |

> If you do not set `type`, Kubernetes creates a ClusterIP Service, so a newly deployed app is not reachable from outside the cluster.

### NodePort

- NodePort uses a fixed port range: `30000–32767` (not an IP range). You can pick a port in that range or let Kubernetes assign one.
- Users reach the app at `<any-node-public-IP>:<nodePort>`, for example `123.45.67.89:30000` or `321.54.76.98:30000`.
- Limitations of NodePort:
  - There is no single entry point. Each user must know and use one node's IP directly, so traffic is not spread across nodes.
  - If that node goes down or its IP changes, users who were using it lose access.
  - High, non-standard ports (30000+) instead of 80/443, and you must open them in the node security group.
- **Note:** once traffic reaches a node, `kube-proxy` still spreads it across the matching Pods. The missing piece is balancing across nodes.

### LoadBalancer

- A LoadBalancer Service fixes the NodePort limitation: the cloud creates one load balancer with one URL, and it distributes traffic across all worker nodes in the cluster.
- Behind the scenes it is built on top of NodePort: Kubernetes opens a NodePort on every node, and AWS registers those node ports as the load balancer's targets.
- **Flow:** `www.zomato.com` → DNS record (e.g. Route 53 CNAME/alias) → Load Balancer URL → NodePort on each worker node → Service → Pods.
- `kubectl get svc` shows the load balancer DNS name in the `EXTERNAL-IP` column once AWS has created it (it can take 1–3 minutes).

### AWS load balancer types

| Type | Layer | Notes |
|---|---|---|
| **Classic Load Balancer (CLB)** | L4/L7 (legacy) | Created by default for `type: LoadBalancer` on EKS when only the built-in (in-tree) cloud provider is used |
| **Network Load Balancer (NLB)** | L4 (TCP/UDP) | Created for `type: LoadBalancer` when the AWS Load Balancer Controller is installed and the Service is annotated for it; very fast, static IPs |
| **Application Load Balancer (ALB)** | L7 (HTTP/HTTPS) | Path- and host-based routing; created through an Ingress resource with the AWS Load Balancer Controller (an ingress controller), not by a Service |
| **Gateway Load Balancer (GWLB)** | L3 | For third-party network appliances such as firewalls; not used for normal app traffic |

One LoadBalancer Service = one cloud load balancer, which gets costly with many apps. An Ingress controller lets many apps share one ALB, which is the next topic after Services.

> A LoadBalancer Service stacks three layers: the cloud load balancer, a NodePort on every node, and the ClusterIP Service that picks the Pod.

```mermaid
flowchart LR
    U["User<br/>www.zomato.com"] --> DNS["DNS record<br/>(Route 53)"]
    DNS --> LB["Cloud Load Balancer<br/>(CLB / NLB / ALB)"]
    LB --> NP1["NodePort<br/>Node 1"]
    LB --> NP2["NodePort<br/>Node 2"]
    NP1 --> SVC["ClusterIP Service<br/>(selector: app=...)"]
    NP2 --> SVC
    SVC --> P1["Pod"]
    SVC --> P2["Pod"]
    SVC --> P3["Pod"]
```

---

## 2. Namespaces

Namespaces are rooms inside one cluster: each team or app (e.g. `dev-namespace`, `qa-namespace`, `network-namespace`) gets its own room.

Same Pod name (`web`) can exist in every namespace because names only need to be unique *within* a namespace. There is no network wall between the rooms by default — a Pod in `dev` can still reach a Pod in `qa` unless a `NetworkPolicy` says otherwise.

- They logically isolate the resources and applications of the different teams working on a project.
- They divide cluster resources between teams. To actually cap CPU/memory per namespace you add a `ResourceQuota` (and `LimitRange`).
- Names only need to be unique inside a namespace, so two teams can each have a Pod called `web`.
- Namespaces do not block network traffic by default: a Pod in `dev` can still call a Pod in `qa`. Use a `NetworkPolicy` for network isolation, and RBAC to control who can access which namespace.

### The 4 default namespaces

| Namespace | What lives there |
|---|---|
| `default` | Where your resources go when you give no namespace and haven't switched context |
| `kube-system` | Kubernetes' own system components running in the background: CoreDNS, kube-proxy, on EKS the `aws-node` (VPC CNI) Pods, metrics-server if installed |
| `kube-public` | Readable by everyone, including unauthenticated users. Mostly empty; holds the `cluster-info` ConfigMap used when nodes join (bootstrapping) |
| `kube-node-lease` | One Lease object per node. Each kubelet renews its lease every few seconds as a heartbeat, so the control plane knows the node is alive. It holds heartbeats only, not full node details |

### Namespaced vs cluster-wide resources

- `kubectl api-resources` lists every resource type. The `NAMESPACED` column tells you the scope.
- `NAMESPACED = true`: lives inside a namespace (Pods, Services, Deployments, ReplicationControllers, ConfigMaps, Secrets).
- `NAMESPACED = false`: cluster-wide, available to the entire cluster (Nodes, Namespaces themselves, PersistentVolumes, StorageClasses, ClusterRoles).

### Which namespace does a resource land in?

1. The `-n <namespace>` flag on the command, if given.
2. Otherwise `metadata.namespace` in the manifest, if set.
3. Otherwise the namespace of your current kubeconfig context. This is `default` unless you changed it with `kubectl config set-context --current --namespace=<ns>`.

So "no namespace in the manifest → default" is only true while your context still points to `default`.

- `kubectl config view` shows your kubeconfig. If the current context has no `namespace:` line, you are working in `default`.
- Deleting a namespace (`kubectl delete ns dev`) deletes everything inside it: Pods, Services, ConfigMaps and so on. The namespace stays in `Terminating` until that cleanup finishes.
- A namespace can be created with a command (`kubectl create ns dev`) or with a manifest file (`kind: Namespace`, see [section 4](#4-manifest-files)).

---

## 3. Kubernetes Controllers

A controller is a closed loop that watches the cluster's current state and keeps changing it until it matches the desired state written in the manifest (for example, "4 replicas"). This watch-compare-fix process is called **reconciliation**.

```mermaid
flowchart LR
    A["Watch current state<br/>(e.g. 3 Pods running)"] --> B{"Current == Desired?<br/>(e.g. 4 replicas)"}
    B -- "No, short by 1" --> C["Create/delete Pods<br/>to close the gap"]
    C --> A
    B -- "Yes" --> A
```

- **Self-healing / high availability:** if a Pod managed by a controller crashes or is deleted, the controller creates a replacement within seconds.
- A standalone Pod (created with `kind: Pod` or `kubectl run`) has no controller, so if you delete it, it is gone for good. That is why real workloads use controllers.
- To run more copies of a Pod, set `replicas` in the controller's manifest.

### Types of controllers

| Controller | What it guarantees |
|---|---|
| **ReplicationController (RC)** | N identical Pods always running. Legacy |
| **ReplicaSet (RS)** | Same as RC, plus set-based selectors. Normally created for you by a Deployment |
| **Deployment** | Manages ReplicaSets; adds rolling updates and rollbacks. The standard choice for stateless apps |
| **DaemonSet** | Exactly one Pod on every (or every selected) node, e.g. log or monitoring agents |
| **StatefulSet** | Pods with stable names, order and their own storage, e.g. databases |

*(Job and CronJob are also controllers, for run-to-completion and scheduled tasks.)*

### Replication Controller (RC)

- It ensures that a specified number of Pod replicas are running at any given time. If a Pod fails or is deleted, the RC creates a new one to match the count in the manifest.
- You can scale the Pods up or down with an RC, but scaling is manual (`kubectl scale`, or edit `replicas` and re-apply).
- It is legacy: no rolling updates. Use a **Deployment** (which uses a ReplicaSet) for new work.
- `kubectl get rc` lists RCs with their `DESIRED`, `CURRENT` and `READY` counts.
- Deleting the RC (`kubectl delete -f rc.yml`) deletes the RC and all the Pods it manages (cascading delete). Add `--cascade=orphan` to keep the Pods.
- Increase the Pod count: `kubectl scale rc <rc-name> --replicas=7`.
- On scale-down, the RC removes Pods that are not yet scheduled, pending or not ready first; among healthy Pods it generally removes the newest ones first.
- **Selectors:** an RC supports only equality-based selectors (`key = value`). You can give one or more labels, and a Pod must match all of them. A ReplicaSet also supports set-based selectors (`matchExpressions` with `In`, `NotIn`, `Exists`).
- The RC's selector labels must match the labels in its Pod template, otherwise the API rejects it. If you leave `selector` out of an RC, it defaults to the template's labels.

---

## 4. Manifest files

All three files use `---` to put several Kubernetes objects in one YAML file; `kubectl apply -f <file>` creates them all and `kubectl delete -f <file>` removes them all. The Service finds its Pods by matching its selector to the Pod's labels.

| File | Objects | Objective |
|---|---|---|
| **4.1** `namespace.yml` | Namespace + Pod + Service | Isolate the app in its own namespace (`starbucks-namespace`) and expose it on port 3000 via a cloud load balancer |
| **4.2** `pod-service.yml` | Pod + Service | Run the same app in the `default` namespace, hiding its real port (3000) behind the standard HTTP port (80) |
| **4.3** `rc.yml` | ReplicationController + Service | Keep 4 replicas of the app always running (self-healing) and load-balance traffic across all of them |

### 4.1 Namespace + Pod + Service (`namespace.yml`)

Creates a custom namespace and runs the Starbucks app inside it, exposed through an AWS load balancer on port 3000.

```yaml
# Namespace
apiVersion: v1
kind: Namespace
metadata:
  name: starbucks-namespace        # namespace name
---
# Pod
apiVersion: v1
kind: Pod
metadata:
  name: starbucks-pod
  namespace: starbucks-namespace   # Pod is created in this namespace
  labels:
    app: starbucks-app             # label the Service uses to find this Pod
spec:
  containers:
  - name: starbucks-container
    image: sumeetgaurav/starbucks:v1.1.0
    ports:
    - containerPort: 3000          # port the app listens on (informational)
---
# Service
apiVersion: v1
kind: Service
metadata:
  name: starbucks-service
  namespace: starbucks-namespace   # must be in the same namespace as the Pod
spec:
  type: LoadBalancer               # AWS creates a load balancer
  selector:
    app: starbucks-app             # sends traffic to Pods with this label
  ports:
  - port: 3000                     # port the Service / load balancer listens on
    targetPort: 3000               # container port traffic is forwarded to (optional: defaults to the value of port)
```

- `targetPort` is optional: if left out it defaults to the same value as `port`. Set it when the two differ.
- A Service only selects Pods in its own namespace.
- **Access:** `http://<load-balancer-DNS>:3000`.

### 4.2 Pod + Service (`pod-service.yml`)

Same app in the `default` namespace, but users hit port 80 and the Service forwards to container port 3000.

```yaml
# Pod
apiVersion: v1
kind: Pod
metadata:
  name: starbucks-pod
  labels:
    app: starbucks-app
spec:
  containers:
  - name: starbucks-container
    image: sumeetgaurav/starbucks:v1.1.0
    ports:
    - containerPort: 3000
---
# Service
apiVersion: v1
kind: Service
metadata:
  name: starbucks-service
spec:
  type: LoadBalancer
  selector:
    app: starbucks-app
  ports:
  - port: 80            # users open http://<load-balancer-DNS> (port 80)
    targetPort: 3000    # forwarded to the app on container port 3000
```

- No `namespace` field, so it lands in your current context's namespace (`default` here).
- `port: 80` → `targetPort: 3000` is how you hide the app's real port behind the standard HTTP port.

### 4.3 ReplicationController + Service (`rc.yml`)

Runs 4 copies of the Python e-commerce app and load-balancer across them.

```yaml
# ReplicationController
apiVersion: v1
kind: ReplicationController
metadata:
  name: ecommerce-rc
spec:
  replicas: 4                 # always keep 4 Pods running
  selector:                   # equality-based: Pods must have ALL these labels
    app: ecommerce-app        # must match the template labels below
  template:                   # blueprint for every Pod the RC creates
    metadata:
      labels:
        app: ecommerce-app    # label on each Pod; matched by RC and Service
    spec:
      containers:
      - name: ecommerce-container
        image: sumeetgaurav/e-commerce-python:v1
        ports:
        - containerPort: 80
---
# Service
apiVersion: v1
kind: Service
metadata:
  name: ecommerce-service
spec:
  type: LoadBalancer
  selector:
    app: ecommerce-app
  ports:
  - port: 80
    targetPort: 80
```

- A `name` inside `template.metadata` is ignored: the RC always names Pods `<rc-name>-<random suffix>` (e.g. `ecommerce-rc-2fgsv`), so it has been left out above.
- If `selector` and template labels don't match, `kubectl apply` is rejected.
- One Service in front of 4 Pods: the load balancer spreads traffic over nodes, and `kube-proxy` spreads it over the 4 Pods.

---

## 5. Commands

Every command from the lab, in working form, grouped by what it does. Placeholders are in `<angle brackets>`.

### 5.1 Set up the EC2 workstation (Ubuntu)

| Command | What it does |
|---|---|
| `sudo apt update -y` | Refreshes the package list |
| `curl -LO "https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl"` | Downloads the current stable kubectl. Keep kubectl within one minor version of your EKS cluster |
| `chmod +x ./kubectl` | Makes the binary executable |
| `sudo mv ./kubectl /usr/local/bin` | Puts kubectl on the PATH |
| `kubectl version --client` | Shows the kubectl version (`--short` was removed in kubectl 1.28) |
| `sudo apt install unzip -y` | Installs unzip, needed for the AWS CLI package |
| `curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"` | Downloads AWS CLI v2 |
| `unzip awscliv2.zip` | Extracts it |
| `sudo ./aws/install` | Installs the AWS CLI |
| `aws --version` | Confirms the install |
| `aws configure` | Sets access key, secret, region. Skip if the EC2 instance has an IAM role with EKS permissions (preferred) |
| `curl --silent --location "https://github.com/eksctl-io/eksctl/releases/latest/download/eksctl_$(uname -s)_amd64.tar.gz" \| tar xz -C /tmp` | Downloads and extracts eksctl (the project moved from weaveworks to eksctl-io) |
| `sudo mv /tmp/eksctl /usr/local/bin` | Puts eksctl on the PATH |
| `eksctl version` | Confirms the install |

### 5.2 Create and delete the EKS cluster

| Command | What it does |
|---|---|
| `eksctl create cluster --name sumeetg-cluster --region ap-south-1 --node-type t2.medium --zones ap-south-1a,ap-south-1b` | Creates the EKS control plane, a VPC and a node group of 2 t2.medium worker nodes across two AZs using CloudFormation, and writes the access details to `~/.kube/config`. Takes about 15–20 minutes |
| `eksctl delete cluster --name sumeetg-cluster --region ap-south-1` | Deletes the cluster, nodes and CloudFormation stacks. Run it after practice: EKS bills hourly for the control plane, nodes and load balancers. Delete LoadBalancer Services first so AWS removes their load balancers cleanly |

### 5.3 Explore the cluster

| Command | What it does |
|---|---|
| `kubectl get nodes` | Lists worker nodes and their status (`Ready`) |
| `kubectl api-resources` | Lists all resource types, short names (`po`, `svc`, `ns`, `rc`) and whether each is namespaced |
| `kubectl get pods -n kube-system` | Shows system Pods (CoreDNS, kube-proxy, aws-node) |
| `kubectl get svc -n kube-system` | Shows system Services, e.g. `kube-dns` |
| `kubectl top pods` | Shows CPU and memory per Pod. Needs metrics-server, which EKS does not install by default; without it you get "Metrics API not available" |
| `kubectl config view` | Prints your kubeconfig: clusters, users, contexts, and the context's namespace if set |

### 5.4 Pods and Services

| Command | What it does |
|---|---|
| `vi pod-service.yml` | Creates or edits the manifest |
| `kubectl apply -f pod-service.yml` | Creates or updates every object in the file |
| `kubectl get pods` | Lists Pods in the current namespace |
| `kubectl get pods -w` | Watches Pods live as their status changes (Ctrl+C to stop) |
| `kubectl get pods -o wide` | Adds Pod IP and the node each Pod runs on |
| `kubectl get svc` | Lists Services; `EXTERNAL-IP` shows the load balancer DNS name |
| `kubectl describe pod <pod-name>` | Full details plus Events; the first place to look when a Pod is stuck (`ImagePullBackOff`, `CrashLoopBackOff`, `Pending`) |
| `kubectl run dev-pod1 --image nginx` | Creates a single standalone nginx Pod (no controller) in the current namespace |
| `kubectl delete pod <pod-name>` | Deletes one Pod |
| `kubectl delete -f pod-service.yml` | Deletes every object defined in the file |

### 5.5 Namespaces

| Command | What it does |
|---|---|
| `kubectl get ns` | Lists namespaces |
| `kubectl create ns dev` | Creates namespace `dev` |
| `kubectl apply -f namespace.yml` | Creates the namespace (and anything else) defined in the file |
| `kubectl config set-context --current --namespace=dev` | Makes `dev` the default namespace for every following command |
| `kubectl config set-context --current --namespace=default` | Switches back to `default` |
| `kubectl config view --minify \| grep namespace` | Shows which namespace you are currently in |
| `kubectl run dev-pod1 --image nginx -n dev` | Creates a Pod in `dev` without switching context |
| `kubectl get pods -n dev` | Lists Pods in `dev` from any context |
| `kubectl get pods -A` | Lists Pods in all namespaces |
| `kubectl delete pod dev-pod1 -n dev` | Deletes one Pod in `dev` (the Pod name is required) |
| `kubectl delete pod --all -n dev` | Deletes only the Pods in `dev` |
| `kubectl delete pods,svc --all -n dev` | Deletes all Pods and Services in `dev` |
| `kubectl delete all --all -n dev` | Deletes Pods, Services, Deployments, ReplicaSets, RCs, DaemonSets, StatefulSets, Jobs in `dev`. Does not delete ConfigMaps, Secrets or PVCs |
| `kubectl delete ns dev` | Deletes the namespace and everything in it |
| `kubectl delete -f namespace.yml` | Deletes the namespace and the objects defined in the file |

### 5.6 ReplicationController

| Command | What it does |
|---|---|
| `kubectl apply -f rc.yml` | Creates the RC (4 Pods) and its Service |
| `kubectl get rc` | Shows desired, current and ready replica counts |
| `kubectl delete pod <pod-name>` | Deletes one RC Pod; watch the RC create a replacement immediately (self-healing demo) |
| `kubectl scale rc ecommerce-rc --replicas=7` | Scales to 7 Pods (the resource type `rc` is required) |
| `kubectl describe rc ecommerce-rc` | Shows the selector, replica status and events of the RC |
| `kubectl delete -f rc.yml` | Deletes the RC, all its Pods and the Service |

### 5.7 Lab flow recap

1. Install kubectl, AWS CLI and eksctl on EC2, then create the EKS cluster.
2. Deploy the Starbucks Pod + LoadBalancer Service in `default`, open it via the load balancer URL, then delete it.
3. Create namespace `dev`, switch into it, run three nginx Pods, delete them and the namespace, switch back to `default`.
4. Deploy the Starbucks app into `starbucks-namespace` from a manifest, then delete it.
5. Deploy the e-commerce RC with 4 replicas, delete a Pod to see self-healing, scale to 7, then delete the RC.
6. Delete the cluster with `eksctl delete cluster` to stop AWS charges.
