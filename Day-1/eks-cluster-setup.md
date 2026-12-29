# Date - Dec 10, 2026

## Creation of EKS Cluster

---

### Step 1 : Create EKS Management Host in AWS
- Launch Ubuntu 24.04 VM (t2.micro, 30 GB)

#### Connect to the machine and install kubectl
```bash
curl -o kubectl https://amazon-eks.s3.us-west-2.amazonaws.com/1.19.6/2021-01-05/bin/linux/amd64/kubectl
chmod +x ./kubectl
sudo mv ./kubectl /usr/local/bin
kubectl version --short --client
```

#### Install the latest AWS CLI
```bash
sudo apt install unzip
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"
unzip awscliv2.zip
sudo ./aws/install
aws --version
```

#### Install eksctl
```bash
curl --silent --location "https://github.com/weaveworks/eksctl/releases/latest/download/eksctl_$(uname -s)_amd64.tar.gz" | tar xz -C /tmp
sudo mv /tmp/eksctl /usr/local/bin
eksctl version
```

### Step 2 : Create an IAM role & attach it to the EKS Management Host
- Create a new Role using the IAM service (Select use case - EC2)

Permissions to add to the role:

| Permission      | Access      |
|------------------|-------------|
| IAM              | FullAccess  |
| VPC              | FullAccess  |
| EC2              | FullAccess  |
| CloudFormation   | FullAccess  |
| Administrator    | Access      |

Role name: `eksroleec2`

Attach the created role to the EKS Management Host:
EC2 → Select instance → Security → Modify IAM Role → attach the IAM role created above.

### Step 3 : Create the EKS Cluster using eksctl

**N. Virginia:**
```bash
eksctl create cluster --name sumeetg-cluster --region us-east-1 --node-type t2.medium --zones us-east-1a,us-east-1b
```

**Mumbai:**
```bash
eksctl create cluster --name sumeetgaurav-cluster --region ap-south-1 --node-type t2.medium --zones ap-south-1a,ap-south-1b
```

By default, the above commands create 2 worker nodes.
If more worker nodes are needed, specify the count explicitly using the `--nodes` flag:
```bash
eksctl create cluster --name sumeetg-cluster --region us-east-1 --node-type t2.medium --zones us-east-1a,us-east-1b --nodes 3
```

> Note: Cluster creation takes 15-20 minutes (wait for it to complete).

### Step 4 : After practice, delete the cluster and other AWS resources to avoid billing
```bash
eksctl delete cluster --name sumeetg-cluster --region us-east-1
eksctl delete cluster --name sumeetgaurav-cluster --region ap-south-1
```

---

## kubeconfig
- Location: `~/.kube/config`
- View it: `cat config`

### Switching between clusters
```bash
aws eks update-kubeconfig --region ap-south-1 --name sg-cluster
```

### Useful kubectl / aws commands (history)
```bash
kubectl get nodes
kubectl get node
aws eks list-clusters --region ap-south-1
aws eks list-clusters --region us-east-1
kubectl get node
kubectl get nodes -o wide
kubectl top nodes
kubectl cluster-info
kubectl api-resources
kubectl api-resources --namespaced=true
kubectl api-resources --namespaced=false
kubectl api-versions
kubectl explain pod.spec
kubectl explain deployment
ls -la
pwd
kubectl config get-contexts
kubectl config current-context
```

---

## Pod
- Pod is the smallest deployable unit in K8s
- A pod helps run containers
- A pod can have one or more containers that share storage, network, and lifecycle
- Each pod gets its own IP

### Pod lifecycle

| State   | Description                                              |
|---------|-----------------------------------------------------------|
| Pending | Image pulling or scheduler hasn't assigned a node yet      |
| Running | Pod is scheduled and container(s) inside the pod are running |
| Failed  | Pod got terminated                                         |

### Types

| Type                             | Description                                                                                       |
|-----------------------------------|-----------------------------------------------------------------------------------------------------|
| Single container pod              | The most basic type of pod in a cluster (used in production)                                       |
| Multi-container pod / sidecar pattern | A pod that runs multiple containers                                                             |
| Init-container pod                | Init containers are special containers that run before the main application containers in a pod (exit code must be 0) |
| Static pod                        | A pod created and managed directly by kubelet. Manifest file location on worker node: `/etc/kubernetes/manifests` |

### Notes
- Pods are ephemeral - they can die very easily
- Each pod can communicate with others using their internal IP address - flat networking (Flannel, Calico, WeaveNet...)
- VPC CNI allocates IP addresses to the pods
