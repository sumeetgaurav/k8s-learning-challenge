# Kubernetes architecture: refined notes
Day 19, K8s class 1. Rewritten from handwritten notes and class slides. Anything that was wrong in the notes or slides is fixed and marked **✏️ Corrected**.

## 1. What is Kubernetes?
Kubernetes (K8s) is a **container orchestration platform**. It automates:
- **Deployment** of containerized applications
- **Scaling**: more or fewer Pods, by hand or automatically
- **Load balancing**: spreading traffic across Pods (through Services)
- **Self-healing**: restarting failed containers and replacing Pods when a node dies
- **Management** of containerized applications as a whole

## 2. The cluster
A **cluster** is a group of machines, called **nodes**, that work together to run containerized applications.

**✏️ Corrected:** nodes don't have to be virtual machines. A node can be a VM (for example an EC2 instance) or a physical server.

A cluster has two parts:

| Part | Also called | What it does |
|---|---|---|
| Control plane | Master node | The brain. Stores the cluster's state, decides where Pods run, and keeps the actual state matching the desired state. By default it does not run your app containers. |
| Worker nodes | Data plane | The muscle. Run your Pods and containers and report their status back. |

"Master" is the older name; current docs say **control plane**. In production the control plane usually runs on 3 machines for high availability.

### Architecture diagram — control plane + 2 worker nodes
```
                         CONTROL PLANE (MASTER NODE)
  ┌───────────────────────────────────────────────────────────────────┐
  │   Scheduler        Controller mgr        etcd                    │
  │   picks a node      desired = actual     cluster state            │
  │       ↕                   ↕                   ↕                  │
  │  ───────────────────────────────────────────────────────────────  │
  │              API server — front door: authN → authZ (RBAC) →      │
  │                admission → validate → saves to etcd               │
  └───────────────────────────────┬───────────────────────────────────┘
                                   ↕
   kubectl / GUI  ─────────────────┘      kubelet ↔ API server (HTTPS):
   (you or a CI job)                      watch Pods · report status

  ┌───────────────────────────┐      ┌───────────────────────────┐
  │       WORKER NODE 1       │      │       WORKER NODE 2       │
  │  kubelet     kube-proxy   │      │  kubelet     kube-proxy   │
  │  (node agent) (Service    │      │  (node agent) (Service    │
  │               networking) │      │               networking) │
  │  ─────────────────────────│      │ ────────────────────────  │
  │  Container runtime        │      │  Container runtime        │
  │  (containerd)              │      │  (containerd)              │
  │  ─────────────────────────│      │ ────────────────────────  │
  │    Pod 1        Pod 2     │      │    Pod 1        Pod 2     │
  └───────────────────────────┘      └───────────────────────────┘
```
kubectl, the scheduler, the controllers and every kubelet talk only to the API server, and only the API server reads and writes etcd.

## 3. Control plane components

### API server (kube-apiserver)
- The **front door** of the cluster. Every request goes through it: from kubectl, the dashboard/GUI and CI pipelines, and also from the other components (scheduler, controllers, kubelets).
- For each request it runs: **authentication** (who are you?) → **authorization / RBAC** (are you allowed?) → **admission control** (policies, defaults) → **validation** → saves the object to etcd.
- It is the **only component that talks to etcd directly**.

### etcd
- A distributed **key-value store**, and the cluster's single source of truth. It holds the desired and current state of every object: Deployments, Pods, Nodes, Services, Secrets, ConfigMaps and so on.
- Back it up. If etcd is lost, the cluster's state is lost.

### Scheduler (kube-scheduler)
- Watches the API server for **Pods that have no node assigned yet**.
- Picks the best node in two phases:
  1. **Filtering**: drops nodes that can't run the Pod (not enough allocatable CPU/memory for the Pod's requests, nodeSelector or affinity mismatch, taints without a matching toleration, port conflicts, volume or zone constraints).
  2. **Scoring**: ranks the nodes that are left (spreading, balanced resource use, preferred affinity) and picks the highest.
- Writes its decision back to the API server (a **binding**). It does **not** start the Pod itself.
- **✏️ Corrected:** it decides using the Pod's resource **requests** against each node's **allocatable** capacity, not the node's live usage.

### Controller manager (kube-controller-manager)
- Runs many **control loops** (controllers). Each one compares desired state with actual state and fixes any difference:
  - **Deployment controller**: creates and updates ReplicaSets, runs rolling updates
  - **ReplicaSet controller**: keeps N Pods running and creates a replacement when one dies
  - **Node controller**: marks unresponsive nodes NotReady and evicts their Pods
  - Job, EndpointSlice, ServiceAccount controllers and more
- This is where Kubernetes' **self-healing** comes from.
- **✏️ Corrected:** it does not place Pods onto nodes. The scheduler assigns the node and the kubelet starts the Pod.

### Cloud controller manager (cloud clusters only)
- Present on EKS, AKS, GKE and other cloud clusters; missing from the class slide. It talks to the cloud provider: creates cloud load balancers for `type: LoadBalancer` Services, adds and removes nodes, sets up routes.

## 4. Worker node components

### kubelet
- The **node agent** on every worker, running as a system service. It is installed when the node is set up (by kubeadm, an EKS node AMI, and so on) and then **registers the node with the API server**.
- Watches the API server for Pods assigned to its node, tells the container runtime to pull images and start containers, runs liveness/readiness probes and mounts volumes.
- Reports **node status** (capacity, allocatable CPU/memory, conditions such as Ready or DiskPressure, running Pods) and **Pod status** to the **API server**, which stores it in etcd. The scheduler reads node information from there.
- **✏️ Corrected:** the kubelet never talks to the scheduler directly.

### kube-proxy
- Runs on every node. Watches Services and their endpoints through the API server and writes **iptables/IPVS rules**, so traffic sent to a Service's ClusterIP or NodePort is load-balanced to healthy Pods.
- **✏️ Corrected:** kube-proxy does not carry control plane ↔ worker communication (that is kubelet ↔ API server over HTTPS), and it is not responsible for all communication in the cluster. **Pod-to-Pod networking** (giving each Pod an IP and routing between nodes) comes from the **CNI plugin**: Calico, Flannel, Cilium, AWS VPC CNI. Some CNIs, like Cilium, can replace kube-proxy entirely.

### Container runtime
- The software that actually pulls images and runs containers, through the **Container Runtime Interface (CRI)**. Common ones: **containerd**, **CRI-O**.
- **✏️ Corrected (the slide shows Docker):** Kubernetes removed direct Docker Engine support (dockershim) in **v1.24**. Images built with Docker still run fine because they are standard OCI images, but the runtime on nodes is usually containerd.

### Pods
- The **smallest deployable unit** in Kubernetes. A Pod wraps one or more containers that share one network identity (one IP) and can share storage. All containers of a Pod run on the same node.

## 5. How a deployment happens
1. You run `kubectl apply -f deployment.yaml`. kubectl sends a REST request to the **API server**.
2. The API server authenticates, authorizes and validates it, then stores the **Deployment** object in **etcd**.
3. The **Deployment controller** (inside the controller manager) is watching the API server, sees the new Deployment and creates a **ReplicaSet**.
4. The **ReplicaSet controller** creates the required number of **Pod** objects. They are saved with status **Pending** and no node.
5. The **scheduler** sees the unscheduled Pods, filters and scores the nodes, and **binds** each Pod to a node. The API server saves the node name on the Pod.
6. The **kubelet** on that node sees a Pod assigned to it and asks the **container runtime** to pull the image and start the containers. The CNI plugin gives the Pod an IP.
7. The kubelet reports the Pod's status (Running / Ready) to the API server, which stores it in etcd. Now `kubectl get pods` shows it running.
8. From then on the controllers keep it that way. If a Pod or a node dies, the ReplicaSet controller creates a new Pod and the cycle repeats from step 5.

**Key rule (refined from my note):** all control communication goes through the API server. Components never talk to each other directly, and nothing except the API server touches etcd.

**✏️ Corrected:** this applies to *management* traffic only. Your application's traffic (users opening your app) never passes through the control plane; it reaches Pods on the worker nodes through Services, Ingress/Gateway or a cloud load balancer.

## 6. Corrections to my handwritten notes

| What my notes said | Correct version |
|---|---|
| A cluster is a group of virtual machines | A group of machines (nodes), which can be VMs or physical servers |
| The master node allocates duties to worker nodes | Roughly right. More precisely, the control plane stores desired state and decides; the kubelet on each worker picks up its assigned Pods by watching the API server |
| The worker node agent (kubelet) is created automatically as soon as a worker node is created | The kubelet is installed and started as part of node setup (managed node groups do this for you), then it registers the node with the API server |
| The kubelet passes node information to the scheduler | The kubelet reports to the API server, which stores it in etcd; the scheduler reads it from the API server |
| The scheduler always monitors etcd for pending requests | The scheduler watches the API server for Pods without a node; only the API server talks to etcd |
| The scheduler decides based on capacity, volume and instance type | It decides on resource requests vs allocatable capacity, node selectors/affinity, taints/tolerations and volume/zone constraints. Instance type only matters if you select on it as a node label |
| The controller manager makes sure Pods are sitting on that worker node | The scheduler assigns the node and the kubelet starts the Pod. The controller manager makes sure the right number of Pods exists (desired = actual) |
| kube-proxy handles control plane ↔ worker communication and all communication in the cluster | kube-proxy handles Service networking only. Control plane ↔ node is kubelet ↔ API server; Pod-to-Pod networking is the CNI plugin |
| Every command is received by the API server, which stores it in etcd | ✅ Correct (after authentication, authorization and validation) |

## 7. Corrections to the class slides
- **Docker as the runtime:** since Kubernetes v1.24 nodes use a CRI runtime such as containerd or CRI-O.
- **"How deployment happens" arrows:** the slide draws the scheduler connecting straight to the worker nodes, and the worker nodes connecting straight to etcd. In reality all of those arrows go through the API server.
- **Missing component:** the cloud controller manager, which matters on EKS and other managed clusters.

## 8. Quick interview questions
- **What happens when you run `kubectl apply`?** API server → etcd → Deployment/ReplicaSet controllers create Pods → scheduler binds them to nodes → kubelet starts them through the container runtime → status reported back.
- **Which component talks to etcd?** Only the API server.
- **What happens if the scheduler goes down?** Running Pods keep running; new Pods stay Pending until it is back.
- **What happens if the whole control plane goes down?** Workloads already running on the workers keep running, but there is no new scheduling, scaling, self-healing or kubectl access.
- **A Pod is stuck in Pending. Where do you look?** `kubectl describe pod <name>` → Events: insufficient CPU/memory, untolerated taints, nodeSelector mismatch, or an unbound PersistentVolumeClaim.
- **kubelet vs kube-proxy?** The kubelet runs and reports Pods on its node; kube-proxy programs the rules that route Service traffic to Pods.
- **Where does self-healing come from?** Controller-manager loops recreate missing Pods, and the kubelet restarts failed containers (restart policy and liveness probes).
