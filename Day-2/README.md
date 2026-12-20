# Day 2 — Pods, Services and NodePort on EKS

## Index

- [Session overview](#session-overview)
- [Pods](#pods)
  - [Key facts about Pods](#key-facts-about-pods)
  - [Two ways to create a Pod](#two-ways-to-create-a-pod)
  - [Example Pod manifest (declarative)](#example-pod-manifest-declarative)
  - [Checking Pods](#checking-pods)
- [Pod networking](#pod-networking)
  - [Pod-to-Pod communication (class demo)](#pod-to-pod-communication-class-demo)
  - [Accessing the app from inside the cluster](#accessing-the-app-from-inside-the-cluster)
  - [Deleting resources](#deleting-resources)
- [Services](#services)
  - [Service types](#service-types)
  - [How a Service finds its Pods: labels and selectors](#how-a-service-finds-its-pods-labels-and-selectors)
  - [Multiple labels on one Pod](#multiple-labels-on-one-pod)
- [NodePort Service](#nodeport-service)
  - [Port range and allocation](#port-range-and-allocation)
  - [The three ports](#the-three-ports)
  - [Example pod-service.yml](#example-pod-serviceyml)
  - [Accessing the app](#accessing-the-app)
- [Commands explained](#commands-explained)
  - [1. Install kubectl](#1-install-kubectl)
  - [2. Install AWS CLI v2](#2-install-aws-cli-v2)
  - [3. Install eksctl and create the EKS cluster](#3-install-eksctl-and-create-the-eks-cluster)
  - [4. Create, inspect and delete Pods](#4-create-inspect-and-delete-pods)
  - [5. Create and check the Service](#5-create-and-check-the-service)
- [Mistakes in the history and the fix](#mistakes-in-the-history-and-the-fix)
- [Version notes](#version-notes)
- [Quick revision](#quick-revision)
- [The 4 YAML files in this folder](#the-4-yaml-files-in-this-folder)

## Session overview

This session built an AWS EKS cluster with `eksctl`, ran Pods on it, and exposed a Pod outside the cluster with a NodePort Service.

| Topic | What was covered |
|---|---|
| Lab setup | `kubectl`, AWS CLI and `eksctl` installed on an Ubuntu EC2 host; cluster `sumeetg-cluster` created in `us-east-1` |
| Pods | What a Pod is, Pod IPs, the CNI plugin, imperative vs declarative creation |
| Pod networking | Flat networking model, reaching an app from inside the cluster with `curl` |
| Services | Why Services exist, the five Service types, kube-proxy, labels and selectors |
| NodePort | Exposing an app outside the cluster on port range 30000–32767 |

Two Pods were created in the lab:

| Pod | Pod IP |
|---|---|
| `apache-container-pod` | 192.168.9.47 |
| `single-container-pod` | 192.168.30.156 |

The two IPs sit in different ranges because EKS gives each Pod an IP from the VPC subnet of the worker node it runs on, and the nodes are in different zones (`us-east-1a` and `us-east-1b`).

## Pods

A Pod is the smallest deployable unit in Kubernetes, and it wraps one or more containers. Kubernetes never runs a bare container; it always runs a Pod.

### Key facts about Pods

- Every Pod gets its own unique IP address. All containers inside one Pod share that IP.
- The CNI plugin assigns the IP. CNI (Container Network Interface) is the networking plugin of the cluster. On EKS this is the Amazon VPC CNI, so Pod IPs come from your VPC subnets.
- The Pod manifest file holds the Pod's information: its name, labels, container image and container port.

### Two ways to create a Pod

| Approach | How | When to use |
|---|---|---|
| Imperative | Give a direct command: `kubectl run nginx-pod --image=nginx --port=80` | Quick tests and practice |
| Declarative | Write a YAML manifest and apply it: `kubectl apply -f pod.yml` | Real projects; the file can be stored in Git and re-applied |

In the imperative command, `nginx-pod` is the Pod name and `--image=nginx` is the image. The image must exist in a registry the cluster can pull from, such as Docker Hub.

Even with the imperative approach, Kubernetes writes a default manifest in the backend. You can see it with:

```bash
kubectl get pod nginx-pod -o yaml
```

### Example Pod manifest (declarative)

The exact `pod.yml` from class is not in the notes. This is a typical single-container Pod written the same way:

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: single-container-pod
  labels:
    app: nginx
spec:
  containers:
    - name: nginx-container
      image: nginx
      ports:
        - containerPort: 80
```

| Field | Meaning |
|---|---|
| `apiVersion: v1` | API version that defines Pods |
| `kind: Pod` | The type of object to create |
| `metadata.name` | The Pod name shown in `kubectl get pods` |
| `metadata.labels` | Key-value tags; a Service uses them to find this Pod |
| `spec.containers` | List of containers in the Pod: name, image, ports |
| `containerPort` | Port the app listens on inside the container |

### Checking Pods

- `kubectl get pods`, `kubectl get pod` and `kubectl get po` all list Pods in the default namespace.
- `kubectl get pods -o wide` adds the Pod IP and the worker node the Pod is scheduled on.

## Pod networking

Kubernetes uses a flat networking model: every Pod can reach every other Pod directly by its IP, on any node, with no NAT in between. The cluster networking model (through the CNI plugin) makes this possible.

### Pod-to-Pod communication (class demo)

The class ran an nginx Pod and an apache Pod. From inside the nginx container you could reach the apache Pod, and the reverse also worked.

Steps used in the demo:

1. Go inside the nginx Pod: `kubectl exec -it <pod-name> -- /bin/bash`
2. Update the package index: `apt update -y`
3. Hit the other Pod by its IP: `curl <ip-of-apache-pod>`
4. Leave the Pod: `exit` or `Ctrl+D`

### Accessing the app from inside the cluster

| Command (inside a Pod) | What it hits |
|---|---|
| `curl localhost` | The app running in the same Pod |
| `curl <pod-ip>` | The app in any Pod in the cluster |

`curl` is the package used to hit the app. A Pod IP works only inside the cluster. To reach the app from a browser outside the cluster, you need a Service (next section).

### Deleting resources

`kubectl delete -f <filename>` deletes every object defined in that manifest file.

## Services

A Kubernetes Service exposes the application running in a Pod, giving it a stable address inside the cluster or reaching it from the outside world. Pod IPs change whenever a Pod is recreated; a Service gives one fixed entry point.

- Pod manifest file = Pod information (name, labels, containers).
- Service manifest file = Pod exposure information (which Pods, which ports, which type).
- `kube-proxy` runs on every node and is responsible for Kubernetes Services. It sets up the network rules that forward Service traffic to the right Pods.

### Service types

| # | Type | What it does |
|---|---|---|
| 1 | ClusterIP (default) | Gives an internal IP reachable only inside the cluster. Used when no type is set. |
| 2 | NodePort | Opens a port (30000–32767) on every worker node, so the app is reachable at `NodeIP:NodePort` from outside. |
| 3 | LoadBalancer | Asks the cloud provider (on EKS, an AWS load balancer) for an external load balancer in front of the Service. |
| 4 | ExternalName | Maps the Service name to an external DNS name (for example a managed database). No Pods behind it. |
| 5 | Headless Service | A Service with `clusterIP: None`; DNS returns the individual Pod IPs instead of one Service IP. Used with StatefulSets. |

### How a Service finds its Pods: labels and selectors

A Service identifies its Pods using Pod labels.

- A label is a key-value pair attached to Kubernetes objects (Pods, Services, Deployments and others).
- A selector in the Service lists the labels it looks for. The Service sends traffic to every Pod whose labels match.

```yaml
# In the Pod
metadata:
  labels:
    app: nginx

# In the Service
spec:
  selector:
    app: nginx
```

The Service above forwards traffic to every Pod labelled `app: nginx`.

### Multiple labels on one Pod

The class note says a Pod can have multiple labels but it is not preferred. In practice, several labels are common (for example `app: nginx`, `tier: frontend`, `env: dev`). The point to remember: a Pod matches a selector only if it carries every label the selector lists, so keep selectors simple and consistent.

## NodePort Service

NodePort is the Service type used to expose an application outside the cluster. Kubernetes opens the same port on every worker node, and you reach the app in a browser at `NodePublicIP:NodePort`.

> A request on port 31000 of any worker node goes to the Service, which forwards it to the matching Pod on port 80.

### Port range and allocation

- NodePort range: 30000 to 32767.
- If you set `nodePort: 31000`, Kubernetes allocates that port to the app.
- If you leave `nodePort` out of the Service manifest, Kubernetes assigns a free port from the range automatically.

### The three ports

| Field | Where it lives | Meaning |
|---|---|---|
| `nodePort` | Every worker node | Port opened on the node for outside traffic (30000–32767) |
| `port` | The Service | Port the Service listens on inside the cluster |
| `targetPort` | The container | The container port, where the app actually listens |

### Example pod-service.yml

The class file is not in the notes; this example puts a Pod and its NodePort Service in one file, separated by `---`:

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: single-container-pod
  labels:
    app: nginx
spec:
  containers:
    - name: nginx-container
      image: nginx
      ports:
        - containerPort: 80
---
apiVersion: v1
kind: Service
metadata:
  name: nginx-service
spec:
  type: NodePort
  selector:
    app: nginx
  ports:
    - port: 80
      targetPort: 80
      nodePort: 31000
```

### Accessing the app

1. `kubectl get svc` shows the Service with `80:31000/TCP`.
2. `kubectl get pod -o wide` shows which node runs the Pod; get that node's public IP from the EC2 console.
3. Open `http://<NodePublicIP>:31000` in the browser.

On EKS, the worker nodes' security group must allow inbound traffic on the NodePort (31000 here), or the browser request times out.

## Commands explained

These are the 59 commands from the lab history, grouped by what they do. Numbers in the first column match the history lines.

### 1. Install kubectl

| # | Command | What it does |
|---|---|---|
| 1 | `apt update -y` | Refreshes the Ubuntu package list; `-y` answers yes to prompts. Needs `sudo` if you are not root. |
| 2 | `curl -o kubectl https://amazon-eks.s3.us-west-2.amazonaws.com/1.19.6/2021-01-05/bin/linux/amd64/kubectl` | Downloads the kubectl binary (version 1.19.6) from Amazon's S3 bucket; `-o kubectl` saves it as a file named `kubectl`. |
| 3 | `chmod +x ./kubectl` | Makes the file executable. |
| 4 | `sudo mv ./kubectl /usr/local/bin` | Moves it into a folder on the PATH so `kubectl` runs from anywhere. |
| 5 | `kubectl version --short --client` | Prints only the client version, in short form. |

### 2. Install AWS CLI v2

| # | Command | What it does |
|---|---|---|
| 6 | `sudo apt install unzip` | Installs unzip, needed to extract the AWS CLI package. |
| 7 | `curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"` | Downloads the AWS CLI v2 installer. |
| 8 | `unzip awscliv2.zip` | Extracts it into an `aws/` folder. |
| 9 | `sudo ./aws/install` | Runs the installer. |
| 10 | `aws --version` | Confirms the AWS CLI is installed. |

### 3. Install eksctl and create the EKS cluster

| # | Command | What it does |
|---|---|---|
| 11 | `curl --silent --location "https://github.com/weaveworks/eksctl/releases/latest/download/eksctl_$(uname -s)_amd64.tar.gz" \| tar xz -C /tmp` | Downloads the latest eksctl release for this OS (`uname -s` gives `Linux`) and extracts it into `/tmp`. `--location` follows redirects. |
| 12 | `sudo mv /tmp/eksctl /usr/local/bin` | Puts eksctl on the PATH. |
| 13 | `eksctl version` | Confirms eksctl is installed. |
| 14 | `eksctl create cluster --name sumeetg-cluster --region us-east-1 --node-type t2.medium --zones us-east-1a,us-east-1b` | Creates an EKS cluster named `sumeetg-cluster` in `us-east-1`, with t2.medium worker nodes spread over two availability zones. eksctl builds the VPC, control plane and node group through CloudFormation, and writes the kubeconfig so kubectl can talk to the cluster. |
| 15–16 | `kubectl get pods` / `kubectl get nodes` | First check after creation: no Pods yet; the worker nodes should show `Ready`. |

### 4. Create, inspect and delete Pods

| # | History lines | Command | What it does |
|---|---|---|---|
| 1 | 17, 28 | `vim pod.yml`, `vim apache.yml` | Writes the Pod manifests (`vi` and `vim` are the same editor). |
| 2 | 18 | `cat pod.yml` | Prints the file to check it. |
| 3 | 19, 30, 32 | `kubectl apply -f pod.yml` / `apache.yml` | Creates the objects in the file, or updates them if they already exist. |
| 4 | 20 | `kubectl get pods` | Lists Pods with status (`ContainerCreating`, `Running` and so on). |
| 5 | 21, 34 | `kubectl get pod -o wide` | Adds Pod IP and the node each Pod is scheduled on. |
| 6 | 22 | `kubectl exec -it single-container-pod /bin/bash` | Opens a shell inside the Pod. This old form without `--` is deprecated (see the mistakes table). |
| 7 | 35 | `kubectl exec -it single-container-pod -- bin/bash` | Same, correct form: everything after `--` is the command to run in the container. `-i` keeps input open, `-t` gives a terminal. |
| 8 | 26 | `kubectl delete pod single-container-pod` | Deletes a Pod by name. |
| 9 | 38, 42 | `kubectl delete -f pod.yml` / `apache.yml` | Deletes everything defined in that file. |
| 10 | 27, 36, 44 | `ls` | Lists files in the current folder to see which manifests exist. |

### 5. Create and check the Service

| # | Command | What it does |
|---|---|---|
| 1 | `vi pod-service.yml` / `vim pod-service.yml` | Writes and fixes the manifest holding the Pod and its NodePort Service. |
| 2 | `kubectl apply -f pod-service.yml` | Creates or updates the Pod and Service. Re-applied after each fix. |
| 3 | `kubectl delete -f pod-service.yml` | Deletes both objects, used before a clean re-apply. Some Pod fields (such as container ports) cannot be changed in place, so delete-then-apply is the fix. |
| 4 | `kubectl get pod` | Checks the Pod is `Running`. |
| 5 | `kubectl get pod -o wide` | Shows the Pod IP and node. |
| 6 | `kubectl get svc` | Lists Services (`svc` is short for service). The `PORT(S)` column shows `80:31000/TCP` style output: service port, then NodePort. |

## Mistakes in the history and the fix

| # | Typed | What happened | Correct command |
|---|---|---|---|
| 1 | `kubectl exec -it <pod> /bin/bash` | Deprecated syntax; newer kubectl versions reject it. | `kubectl exec -it <pod> -- /bin/bash` |
| 2 | `kubectl delete pod pod.yml` | Looks for a Pod literally named `pod.yml`, so it fails with `NotFound`. | `kubectl delete -f pod.yml` or `kubectl delete pod single-container-pod` |
| 3 | `kebectl`, `kubect`, `kubctl` | Typos: command not found. | `kubectl` |
| 4 | `kubectl delete -f pod.yml apache.yml` | The second file name is read as a resource argument, which is not allowed with `-f`, so it errors. | `kubectl delete -f pod.yml -f apache.yml` |

## Version notes

- `kubectl` 1.19.6 (line 2) is a very old release. Install a kubectl within one minor version of your EKS cluster version.
- `--short` (line 5) was removed in kubectl 1.28. On new versions use `kubectl version --client`.
- When the lab is over, delete the cluster to stop AWS charges: `eksctl delete cluster --name sumeetg-cluster --region us-east-1`.

## Quick revision

1. A Pod is the smallest deployable unit in Kubernetes and holds one or more containers.
2. Every Pod has a unique IP, assigned by the CNI plugin.
3. Pods can be created imperatively (`kubectl run`) or declaratively (`kubectl apply -f`).
4. Kubernetes uses a flat network: any Pod can reach any other Pod by IP.
5. A Service exposes Pods; the Service manifest holds Pod exposure information.
6. Service types: ClusterIP (default), NodePort, LoadBalancer, ExternalName, Headless.
7. `kube-proxy` is responsible for making Services work on each node.
8. A Service finds Pods through labels (key-value pairs) and its selector.
9. NodePort exposes the app outside the cluster on a port from 30000 to 32767, reached at `NodePublicIP:NodePort`.
10. `targetPort` is the container port; if `nodePort` is left out, Kubernetes picks one from the range.

## The 4 YAML files in this folder

| File | Objective |
|---|---|
| `single-container-pod-nginx.yml` | Creates a standalone Pod (`single-container-pod`) running `nginx:latest` on container port 80. No Service attached — used to show plain Pod creation and Pod-to-Pod networking. |
| `single-container-pod-apache.yml` | Creates a standalone Pod (`apache-container-pod`) running `httpd:2.4` on container port 80. Paired with the nginx Pod above to demonstrate that two Pods can `curl` each other directly by Pod IP. |
| `pod-service.yml` | Creates a Pod (`nginx-pod`, image `nginx:latest`) plus a **ClusterIP** Service (`nginx-service`) selecting it via the `app: nginx-app` label. Exposes the app only inside the cluster, on Service port 80 → container port 80. |
| `pod-NodePortservice.yml` | Creates a Pod (`starbucks-pod`, image `sumeetgaurav/starbucks:v1.1.0`) listening on container port 3000, plus a **NodePort** Service (`starbucks-service`) selecting it via the `app: starbucks-app` label. Exposes the app outside the cluster at `NodePublicIP:30080`, forwarding Service port 80 → container port 3000.
