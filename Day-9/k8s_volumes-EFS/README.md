# K8s Volumes: EFS (Elastic File System)

## 1. EFS vs EBS

| Feature | EBS | EFS | Example |
|---|---|---|---|
| Availability Zone | Zone-specific (single AZ) | Works across multiple AZs | An EBS volume created in `ap-south-1a` can only attach to nodes in `ap-south-1a`; if the pod is rescheduled to a node in `ap-south-1b`, the volume can't follow. An EFS filesystem has mount targets in both `ap-south-1a` and `ap-south-1b`, so a pod can mount it from either. |
| Access Mode | `ReadWriteOnce` (RWO) only | Supports `ReadWriteMany` (RWX) | A MySQL pod using an EBS-backed PVC — only that one pod can mount the volume read-write at a time. An EFS-backed PVC can be mounted RWX by all 4 nginx replicas in [Section 4](#4-kubernetes-manifests--apply-order) simultaneously. |
| Pod Sharing | One pod (one node) at a time | Multiple pods across nodes can share the same volume | With EBS, a second pod trying to mount the same volume on a different node fails to schedule (`multi-attach error`). With EFS, all 4 `efs-deployment` replicas mount `efs-pvc` and write to the same `/usr/share/nginx/html` at once (see [Section 6.6](#66-verifying-shared-storage--pod-lifecycle)). |
| Storage Scaling | Manual resize (5Gi → 10Gi → 20Gi) | Scales automatically (expand & shrink) | An EBS volume provisioned at 10Gi needs an explicit `kubectl edit pvc` (or console resize) to grow to 20Gi. An EFS filesystem has no fixed capacity — it grows automatically as files are added, with no resize step. |

**Why it matters:** EBS is tied to a single AZ and a single writer, so it's good for per-pod persistent storage (e.g., databases). EFS is a shared, elastic, multi-AZ NFS filesystem, so it's suited for workloads where many pods need to read/write the same data concurrently (e.g., shared static content, logs, uploads).

---

## 2. EFS Static Provisioning — Step by Step

Static provisioning means you create the EFS filesystem and its Kubernetes `PersistentVolume` manually (as opposed to dynamic provisioning, where the CSI driver creates it for you).

### Step 1: Get the VPC ID of the Worker Nodes

```bash
VPC_ID=$(aws ec2 describe-subnets --subnet-ids <Node1-SubnetID> --query "Subnets[0].VpcId" --output text)
```

- `aws ec2 describe-subnets --subnet-ids <id>` — looks up a subnet and returns its details.
- `--query "Subnets[0].VpcId"` — extracts just the `VpcId` field from the JSON response.
- `--output text` — returns plain text instead of JSON, so it can be captured directly into a shell variable.
- Replace `<Node1-SubnetID>` with an actual subnet ID (e.g., `subnet-07cdaaa9373948995`).

> Since both worker-node subnets belong to the same VPC, you only need **one** node's subnet ID to resolve the VPC ID.

### Step 2: Create a Security Group for EFS

```bash
aws ec2 create-security-group \
  --group-name efs-sg \
  --description "Security group for EFS" \
  --vpc-id $VPC_ID
```

- Creates a new security group named `efs-sg` inside the worker nodes' VPC.
- Save the returned `GroupId` (e.g., `sg-0194076113055fcd2`) — it's needed in the next steps.

Allow inbound NFS traffic on port 2049 (the protocol EFS uses):

```bash
aws ec2 authorize-security-group-ingress \
  --group-id <GroupID-From-Above-Step> \
  --protocol tcp \
  --port 2049 \
  --cidr 0.0.0.0/0
```

- `--protocol tcp --port 2049` — NFS (used by EFS) communicates over TCP port 2049.
- `--cidr 0.0.0.0/0` — opens the port to all traffic. **For production**, replace this with your worker-node security group ID instead, so only EKS nodes can reach EFS. ❗

### Step 3: Create the EFS File System

```bash
aws efs create-file-system \
  --creation-token kastro-efs \
  --performance-mode generalPurpose \
  --throughput-mode bursting
```

- `--creation-token` — a unique idempotency token/name for the filesystem (prevents accidental duplicate creation on retries).
- `--performance-mode generalPurpose` — lower-latency mode, suitable for most workloads (the alternative is `maxIO` for highly parallel workloads).
- `--throughput-mode bursting` — throughput scales with the amount of data stored; no manual provisioning needed.
- The output JSON includes a `FileSystemId` (e.g., `fs-03e917586b79c8118`) — save it.

### Step 4: Create Mount Targets (one per AZ/subnet)

A mount target is the network entry point into EFS from a subnet. Since worker nodes live in multiple AZs, you need one mount target per subnet/AZ.

```bash
aws efs create-mount-target \
  --file-system-id <FileSystemID> \
  --subnet-id <Subnet-ID-of-Node1> \
  --security-groups <Security-GroupId-From-Step2>

aws efs create-mount-target \
  --file-system-id <FileSystemID> \
  --subnet-id <Subnet-ID-of-Node2> \
  --security-groups <Security-GroupId-From-Step2>
```

### Step 5: Verify Mount Targets

```bash
aws efs describe-mount-targets --file-system-id <FileSystemID>
```

- Lists all mount targets for the filesystem. You should see **2 mount targets**, one for each subnet/AZ (e.g., `us-east-1a` and `us-east-1b`).

### 🧠 What's Happening Behind the Scenes

- The security group (`efs-sg`) ensures only EKS nodes can talk to EFS over port 2049.
- Mount targets act as "entry points" into EFS from each AZ — since nodes span multiple AZs, each AZ needs its own mount target.
- Data path: **Pods → Nodes → Mount Target → EFS**.

---

## 3. Install the Amazon EFS CSI Driver

The CSI (Container Storage Interface) driver lets Kubernetes provision and mount EFS volumes. Install Helm before this step — on an Ubuntu 24.04 EC2 instance, install it via [Section 6.1 Tooling Setup → Helm](#61-tooling-setup-kubectl-aws-cli-eksctl-helm):

```bash
curl -O https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3
bash ./get-helm-3
helm version
```

Then install the CSI driver itself:

```bash
helm repo add aws-efs-csi-driver https://kubernetes-sigs.github.io/aws-efs-csi-driver/
helm repo update

helm install aws-efs-csi-driver aws-efs-csi-driver/aws-efs-csi-driver \
  --namespace kube-system \
  --create-namespace
```

- `helm repo add` — registers the EFS CSI driver's Helm chart repository.
- `helm repo update` — refreshes local chart metadata from added repos.
- `helm install ... --namespace kube-system --create-namespace` — installs the CSI driver into the `kube-system` namespace (creating it if it doesn't already exist).

Verify the driver pods are running:

```bash
kubectl get pods -n kube-system | grep efs-csi
```

---

## 4. Kubernetes Manifests — Apply Order

```
storageclass → pv → pvc → deployment → service
```

### `storageclass.yml`

```yaml
kind: StorageClass
apiVersion: storage.k8s.io/v1
metadata:
  name: efs-sc
provisioner: efs.csi.aws.com
volumeBindingMode: Immediate
```

- `provisioner: efs.csi.aws.com` — tells Kubernetes to use the EFS CSI driver for volumes referencing this class.
- `volumeBindingMode: Immediate` — the PVC binds to a PV as soon as it's created, rather than waiting for a pod to be scheduled.

### `pv.yml` (PersistentVolume)

```yaml
kind: PersistentVolume
apiVersion: v1
metadata:
  name: efs-pv
spec:
  capacity:
    storage: 5Gi
  volumeMode: Filesystem
  persistentVolumeReclaimPolicy: Retain
  accessModes:
    - ReadWriteMany
  storageClassName: efs-sc
  csi:
    driver: efs.csi.aws.com
    volumeHandle: fs-00d520562ccc69800
```

- `capacity.storage` — nominal size field (EFS itself doesn't enforce quotas this way, but Kubernetes requires a value for binding).
- `persistentVolumeReclaimPolicy: Retain` — keeps the underlying EFS filesystem intact even if the PVC/PV is deleted (no auto-delete of data).
- `accessModes: ReadWriteMany` — allows multiple pods/nodes to read and write concurrently — the key EFS advantage over EBS.
- `csi.volumeHandle` — the actual EFS `FileSystemId` this PV maps to.

### `pvc.yml` (PersistentVolumeClaim)

```yaml
kind: PersistentVolumeClaim
apiVersion: v1
metadata:
  name: efs-pvc
spec:
  accessModes:
    - ReadWriteMany
  storageClassName: efs-sc
  resources:
    requests:
      storage: 5Gi
```

- A request for storage that matches/binds to the `efs-pv` PV via the same `storageClassName` and access mode.
- `requests.storage` should match the PV's declared capacity for a clean bind.

### `deployment.yml`

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: efs-deployment
spec:
  replicas: 4
  selector:
    matchLabels:
      app: efs-app
  template:
    metadata:
      labels:
        app: efs-app
    spec:
      containers:
        - name: efs-container
          image: nginx
          ports:
            - containerPort: 80
          volumeMounts:
            - name: efs-shared-volume
              mountPath: /usr/share/nginx/html
      volumes:
        - name: efs-shared-volume
          persistentVolumeClaim:
            claimName: efs-pvc
```

- `replicas: 4` — runs 4 nginx pods, all mounting the **same** EFS-backed PVC (`efs-pvc`) at `/usr/share/nginx/html`.
- Because EFS supports `ReadWriteMany`, all 4 pods can mount and use the volume simultaneously (not possible with EBS).

> ⚠️ **Note:** All pods share the same EFS volume. If you see a `403 Forbidden` from nginx, it usually means there's no `index.html` (or any content) in `/usr/share/nginx/html` yet — add a file to the shared volume to fix it.

### `services.yml`

```yaml
apiVersion: v1
kind: Service
metadata:
  name: efs-service
spec:
  type: LoadBalancer
  selector:
    app: efs-app
  ports:
    - protocol: TCP
      port: 80
      targetPort: 80
```

- `type: LoadBalancer` — provisions an external AWS load balancer to expose the nginx pods.
- `selector: app: efs-app` — routes traffic to all pods carrying that label (i.e., all 4 deployment replicas).

---

## 5. StatefulSet Concepts (for shared/identity-based workloads)

A `StatefulSet` gives each pod a **stable, unique identity**, unlike a Deployment where pods are interchangeable.

- **Same name** — pods get predictable, ordinal names (`kastro-0`, `kastro-1`, `kastro-2`, ...) instead of random suffixes.
- **Same storage** — each pod can be bound to its own persistent volume that follows it across rescheduling.
- **Same network identity (DNS)** — each pod gets a stable DNS hostname.

```
kastro-0 ----> kastro-0 -----> micro-service 1
kastro-1
kastro-2
```

### Headless Service

StatefulSets are paired with a **headless service** (`ClusterIP: None`) so that each pod gets its own resolvable DNS record instead of load-balancing across a single virtual IP.

---

## 6. Full Command Reference (Categorized)

### 6.1 Tooling Setup (kubectl, AWS CLI, eksctl, Helm)

```bash
# kubectl
sudo apt update -y
curl -o kubectl https://amazon-eks.s3.us-west-2.amazonaws.com/1.19.6/2021-01-05/bin/linux/amd64/kubectl
chmod +x ./kubectl
sudo mv ./kubectl /usr/local/bin
kubectl version --short --client

# AWS CLI v2
sudo apt install unzip
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"
unzip awscliv2.zip
sudo ./aws/install
aws --version

# eksctl
curl --silent --location "https://github.com/weaveworks/eksctl/releases/latest/download/eksctl_$(uname -s)_amd64.tar.gz" | tar xz -C /tmp
sudo mv /tmp/eksctl /usr/local/bin
eksctl version

# Helm (two alternative install methods)
curl -O https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3
bash ./get-helm-3
helm version

sudo apt update
sudo apt install snapd
sudo snap install helm --classic
helm version
```

| Command | Purpose |
|---|---|
| `kubectl version --short --client` | Confirms the kubectl client binary installed correctly |
| `aws --version` | Confirms AWS CLI installed correctly |
| `eksctl version` | Confirms eksctl installed correctly |
| `helm version` | Confirms Helm installed correctly |

### 6.2 EKS Cluster Creation

```bash
eksctl create cluster --name sumeetg-cluster --region ap-south-1 --node-type t2.medium --zones ap-south-1a,ap-south-1b
kubectl get nodes
kubectl get nodes -L topology.kubernetes.io/zone -L topology.kubernetes.io/region
```

- `eksctl create cluster` — provisions a full EKS cluster plus a managed node group (`t2.medium` nodes) spread across two AZs (`ap-south-1a`, `ap-south-1b`).
- `kubectl get nodes` — lists the worker nodes once the cluster is ready.
- `kubectl get nodes -L <label>` — adds extra columns showing each node's topology labels (zone/region), useful for confirming multi-AZ spread.

### 6.3 EFS Infrastructure Setup (AWS CLI)

```bash
VPC_ID=$(aws ec2 describe-subnets --subnet-ids subnet-07cdaaa9373948995 --query "Subnets[0].VpcId" --output text)
aws ec2 create-security-group --group-name efs-sg --description "Security group for EFS" --vpc-id $VPC_ID
aws ec2 authorize-security-group-ingress --group-id sg-0194076113055fcd2 --protocol tcp --port 2049 --cidr 0.0.0.0/0
aws efs create-file-system --creation-token sumeetg-efs --performance-mode generalPurpose --throughput-mode bursting
aws efs create-mount-target --file-system-id fs-00d520562ccc69800 --subnet-id subnet-07cdaaa9373948995 --security-groups sg-0194076113055fcd2
aws efs create-mount-target --file-system-id fs-00d520562ccc69800 --subnet-id subnet-05c82d6987df6076c --security-groups sg-0194076113055fcd2
aws efs describe-mount-targets --file-system-id fs-00d520562ccc69800
```

This is the same sequence as [Section 2](#2-efs-static-provisioning--step-by-step), run here with real/sample IDs: resolve the VPC → create a security group → open NFS port 2049 → create the EFS filesystem → attach a mount target per subnet → verify both mount targets exist.

### 6.4 EFS CSI Driver Installation

```bash
helm repo add aws-efs-csi-driver https://kubernetes-sigs.github.io/aws-efs-csi-driver/
helm repo update
helm install aws-efs-csi-driver aws-efs-csi-driver/aws-efs-csi-driver --namespace kube-system --create-namespace
kubectl get pods -n kube-system | grep efs-csi
```

See [Section 3](#3-install-the-amazon-efs-csi-driver) for a breakdown of each command.

### 6.5 Applying Manifests

```bash
vim storageclass.yml
kubectl apply -f storageclass.yml
kubectl get sc

vim pv.yml
vim pvc.yml
kubectl apply -f pv.yml
kubectl apply -f pvc.yml
kubectl get pv
kubectl get pvc

vim deployment.yml
kubectl apply -f deployment.yml
kubectl get deploy
kubectl get pods -o wide

vim services.yml
kubectl apply -f services.yml
kubectl get service
```

| Command | Purpose |
|---|---|
| `kubectl apply -f <file>` | Creates/updates the resource defined in the manifest |
| `kubectl get sc` | Lists StorageClasses — confirms `efs-sc` was created |
| `kubectl get pv` / `kubectl get pvc` | Confirms the PV and PVC exist and their `STATUS` is `Bound` |
| `kubectl get deploy` | Shows deployment status (desired vs. available replicas) |
| `kubectl get pods -o wide` | Lists pods with extra info (node, IP) — useful to confirm pods are spread across nodes |
| `kubectl get service` | Shows the service, including the external LoadBalancer address |

### 6.6 Verifying Shared Storage & Pod Lifecycle

```bash
kubectl get pods
kubectl exec -it efs-deployment-6bd89d6df-9z6gh bash
kubectl get pods -o wide
kubectl delete pods efs-deployment-6bd89d6df-cc7fr
kubectl get pods
kubectl exec -it efs-deployment-6bd89d6df-jsvrh bash
```

- `kubectl exec -it <pod> bash` — opens an interactive shell inside a pod, used here to inspect/create files under `/usr/share/nginx/html` and prove the EFS volume is **shared** (a file created from one pod is visible from another).
- `kubectl delete pods <pod>` — deletes a pod; since it's managed by a Deployment, a replacement pod is automatically created. Exec'ing into the new pod and seeing the same shared data confirms the data survives pod restarts/rescheduling (because it lives on EFS, not on the pod's local disk).

---

## 7. Key Takeaways

- EFS provides **multi-AZ, multi-pod, auto-scaling** shared storage — ideal where `ReadWriteMany` is required.
- Static provisioning requires manually creating the security group, EFS filesystem, and one mount target per AZ/subnet before Kubernetes ever gets involved.
- The **EFS CSI driver** is what lets Kubernetes PVs/PVCs reference the EFS filesystem via `efs.csi.aws.com`.
- Manifests must be applied in dependency order: `StorageClass → PV → PVC → Deployment → Service`.
- `StatefulSet` + a **headless service** (`ClusterIP: None`) is the pattern to use when pods need stable identity (name, storage, DNS) instead of the shared/interchangeable model used by a plain Deployment.
