# Kubernetes Volumes on AWS EKS with EBS (Dynamic Provisioning)

A step-by-step guide to keeping pod data safe on Amazon EKS using EBS volumes. No earlier knowledge of Kubernetes storage is needed.

You will first lose data on purpose with a pod that has no volume, then fix the problem with an EBS volume.

## Table of Contents

**Part 1: Concepts**

1. [Ephemeral and persistent storage](#1-ephemeral-and-persistent-storage)
2. [Stateless and stateful applications](#2-stateless-and-stateful-applications)
3. [PV, PVC and StorageClass](#3-pv-pvc-and-storageclass)
4. [Static and dynamic provisioning](#4-static-and-dynamic-provisioning)
5. [The EBS CSI driver](#5-the-ebs-csi-driver)
6. [Access modes](#6-access-modes)
7. [Reclaim policy](#7-reclaim-policy)
8. [Volume binding mode](#8-volume-binding-mode)

**Part 2: Hands-on lab**

- [Prerequisites](#prerequisites)
- [Step 1: Create the EKS cluster](#step-1-create-the-eks-cluster)
- [Step 2: See the problem (a pod without a volume)](#step-2-see-the-problem-a-pod-without-a-volume)
- [Step 3: Give the driver AWS permissions](#step-3-give-the-driver-aws-permissions)
- [Step 4: Install Helm](#step-4-install-helm)
- [Step 5: Install the EBS CSI driver](#step-5-install-the-ebs-csi-driver)
- [Step 6: Create the StorageClass](#step-6-create-the-storageclass)
- [Step 7: Create the PVC](#step-7-create-the-pvc)
- [Step 8: Deploy the application with the volume](#step-8-deploy-the-application-with-the-volume)
- [Step 9: Prove that the data survives](#step-9-prove-that-the-data-survives)
- [Step 10: Clean up](#step-10-clean-up)

**Part 3: Reference**

- [Command reference](#command-reference)
- [Troubleshooting](#troubleshooting)
- [Summary](#summary)
- [Official documentation](#official-documentation)
- [YAML manifest files explained](#yaml-manifest-files-explained)

---

# Part 1: Concepts

## 1. Ephemeral and persistent storage

| Type | What happens when the pod is deleted | Example |
|---|---|---|
| **Ephemeral** | Data written inside the pod is permanently lost | Container filesystem, `emptyDir` |
| **Persistent** | Data stays available, and a new pod can use it | EBS volume, EFS file system |

**In short:** a pod's own storage lives and dies with the pod. Persistent storage lives outside it.

## 2. Stateless and stateful applications

| Type | Meaning | Typical examples |
|---|---|---|
| **Stateless** | Does not need to keep data in the pod. Any pod can be replaced without losing anything important. | Frontend, backend API |
| **Stateful** | Must keep its data across restarts, so it needs persistent storage. | Databases such as MySQL, PostgreSQL, MongoDB |

**In short:** the difference is whether the application *needs* its data to survive, not where the pod runs.

## 3. PV, PVC and StorageClass

| Object | What it is | Simple comparison |
|---|---|---|
| **PersistentVolume (PV)** | A Kubernetes object that represents a real piece of storage, such as an EBS volume | The parking space |
| **PersistentVolumeClaim (PVC)** | A request made **to Kubernetes** for storage of a given size and access mode | The request for a parking space |
| **StorageClass** | A template that says how to create storage: driver, volume type, reclaim policy | The type of parking on offer |

How they connect:

```text
Pod ──uses──> PVC ──bound to──> PV ──represents──> EBS volume in AWS
               │
               └──refers to──> StorageClass ──names──> EBS CSI driver
                                                      (creates the EBS volume and the PV)
```

**In short:** a pod never talks to AWS directly. It uses a PVC, and the CSI driver calls AWS.

## 4. Static and dynamic provisioning

| | Static | Dynamic |
|---|---|---|
| Who creates the EBS volume | You, by hand | The CSI driver, automatically |
| Who creates the PV | You, by hand | The CSI driver, automatically |
| StorageClass needed | Not required | Yes |
| When to use it | Reusing a volume that already exists | New volumes (the usual choice) |

**In short:** use dynamic provisioning for new storage. Static provisioning is still supported and useful for existing volumes. This guide uses dynamic provisioning.

## 5. The EBS CSI driver

**EBS** is Elastic Block Store. **CSI** is Container Storage Interface, the standard way for Kubernetes to work with storage systems.

The driver runs as two kinds of pods in the `kube-system` namespace:

| Pod | Runs on | Job |
|---|---|---|
| `ebs-csi-controller` | A few nodes (Deployment) | Calls AWS to create, attach, detach and delete EBS volumes |
| `ebs-csi-node` | Every node (DaemonSet) | Formats the volume and mounts it into the pod |

**In short:** without this driver, Kubernetes cannot create EBS volumes for you.

## 6. Access modes

An access mode describes how a volume may be mounted.

| Mode | Short name | Meaning | Filesystem volume on EBS? |
|---|---|---|---|
| ReadWriteOnce | RWO | Read-write by **one node**. Several pods on that same node can share it. | Yes |
| ReadWriteOncePod | RWOP | Read-write by **one pod** in the whole cluster | Yes |
| ReadOnlyMany | ROX | Read-only by many nodes | No |
| ReadWriteMany | RWX | Read-write by many nodes | No, use EFS (NFS) |

**In short:** use RWO for EBS. If pods on different nodes must share files, use EFS.

## 7. Reclaim policy

The reclaim policy decides what happens to the PV and the EBS volume after the PVC is deleted.

| Policy | Result | Default for |
|---|---|---|
| **Delete** | The PV and the EBS volume are deleted | Dynamically provisioned volumes |
| **Retain** | The PV and the EBS volume are kept, and you clean them up by hand | Manually created PVs |
| **Recycle** | Deprecated, do not use | Nothing |

> **Warning:** with dynamic provisioning the default is `Delete`. Deleting the PVC also deletes your data. Set `reclaimPolicy: Retain` in the StorageClass for important data.

**In short:** `Delete` suits labs, `Retain` suits production data.

## 8. Volume binding mode

| Mode | When the EBS volume is created |
|---|---|
| `Immediate` (default) | As soon as the PVC is created |
| `WaitForFirstConsumer` | Only when a pod that uses the PVC is being scheduled |

An EBS volume belongs to one Availability Zone and can only be attached to a node in that zone. `WaitForFirstConsumer` waits until Kubernetes has chosen a node, then creates the volume in the same zone.

Until a pod uses it, the **PVC** shows `Pending`. This is expected and is not an error.

**In short:** always use `WaitForFirstConsumer` with EBS.

---

# Part 2: Hands-on lab

## Prerequisites

You need the following before starting:

- An AWS account and an IAM user or role allowed to create EKS, EC2, IAM and CloudFormation resources
- A Linux machine (this guide uses Ubuntu) with these tools installed:

| Tool | Purpose | Check it |
|---|---|---|
| AWS CLI, configured with credentials | Talks to AWS | `aws sts get-caller-identity` |
| `eksctl` | Creates and manages EKS clusters | `eksctl version` |
| `kubectl` | Talks to the Kubernetes cluster | `kubectl version --client` |

Two more requirements are set up during the lab, **before** any EBS volume is created:

1. IAM permissions for the EBS CSI driver ([Step 3](#step-3-give-the-driver-aws-permissions))
2. The EBS CSI driver itself ([Step 5](#step-5-install-the-ebs-csi-driver))

> **Cost:** the EKS cluster, EC2 nodes and EBS volumes are billed while they exist. Finish with [Step 10](#step-10-clean-up).

## Step 1: Create the EKS cluster

Refresh the package list on Ubuntu:

```bash
sudo apt update
```

Create the cluster. This usually takes 15 minutes or more:

```bash
eksctl create cluster --name sumeetg-cluster --region ap-south-1 --node-type t2.medium --zones ap-south-1a,ap-south-1b
```

Check that the worker nodes are `Ready`:

```bash
kubectl get nodes
```

## Step 2: See the problem (a pod without a volume)

Create `1.yml`:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: nginx-no-volumes
spec:
  replicas: 1
  selector:
    matchLabels:
      app: nginx-no-volumes
  template:
    metadata:
      labels:
        app: nginx-no-volumes
    spec:
      containers:
        - name: nginx
          image: nginx:stable
          ports:
            - containerPort: 80
---
apiVersion: v1
kind: Service
metadata:
  name: nginx-no-volumes
spec:
  selector:
    app: nginx-no-volumes
  ports:
    - port: 80
      targetPort: 80
```

Apply it and find the pod name:

```bash
kubectl apply -f 1.yml
kubectl get pods
kubectl get svc
```

Open a shell in the pod. Replace `<pod-name>` with the name from `kubectl get pods`:

```bash
kubectl exec -it <pod-name> -- /bin/bash
```

Inside the pod, change the web page and leave:

```bash
echo "my data" > /usr/share/nginx/html/index.html
cat /usr/share/nginx/html/index.html
exit
```

Delete the pod. The Deployment creates a new one with a **new name**:

```bash
kubectl delete pod <pod-name>
kubectl get pods
```

Open a shell in the new pod and read the same file:

```bash
kubectl exec -it <new-pod-name> -- /bin/bash
cat /usr/share/nginx/html/index.html
exit
```

**Result:** `my data` is gone and the default nginx page is back. The storage was ephemeral.

Remove this example:

```bash
kubectl delete -f 1.yml
```

## Step 3: Give the driver AWS permissions

The driver calls AWS to create and attach volumes, so it needs IAM permissions. Choose **one** option.

| | Option A: node role | Option B: IRSA |
|---|---|---|
| Who gets the permission | Every pod that can use the worker node's role | Only the EBS CSI controller |
| Best for | A quick lab | Shared or production clusters |

### Option A: attach the policy to the worker node role (used in this lab)

In the AWS console:

1. Open **EC2 > Instances** and select any worker node of the cluster.
2. Open the **Security** tab and click the **IAM Role**.
3. Choose **Add permissions > Attach policies**.
4. Search for `AmazonEBSCSIDriverPolicy`, select it and attach it.

All nodes in the same node group share one IAM role, so you do this once per node group. The role name looks like `eksctl-<cluster-name>-nodegroup-<id>-NodeInstanceRole-<random>`.

Continue with [Step 4](#step-4-install-helm).

### Option B: IAM Roles for Service Accounts (recommended)

IRSA lets a Kubernetes service account use an IAM role. It needs an OIDC provider for the cluster:

```bash
eksctl utils associate-iam-oidc-provider --cluster sumeetg-cluster --region ap-south-1 --approve
```

Create an IAM role that only the driver's controller can use. AWS recommends the newer, narrower `AmazonEBSCSIDriverPolicyV2` here:

```bash
eksctl create iamserviceaccount \
  --name ebs-csi-controller-sa \
  --namespace kube-system \
  --cluster sumeetg-cluster \
  --region ap-south-1 \
  --role-name AmazonEKS_EBS_CSI_DriverRole \
  --role-only \
  --attach-policy-arn arn:aws:iam::aws:policy/AmazonEBSCSIDriverPolicyV2 \
  --approve
```

> The OIDC provider is needed only for Option B. Option A works without it.

## Step 4: Install Helm

Helm is a package manager for Kubernetes. Check whether you already have it:

```bash
helm version
```

If the command is not found, install it and check again:

```bash
curl https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
helm version
```

> Helm 3 receives security fixes only until 10 February 2027. For a new setup, you can install Helm 4 by using `get-helm-4` in place of `get-helm-3` in the URL.

## Step 5: Install the EBS CSI driver

Check whether the driver is already running:

```bash
kubectl get pods -n kube-system | grep ebs-csi
```

If pods are listed, go to [Step 6](#step-6-create-the-storageclass). If nothing is listed, add the Helm repository:

```bash
helm repo add aws-ebs-csi-driver https://kubernetes-sigs.github.io/aws-ebs-csi-driver
helm repo update
helm repo list
```

Expected output of `helm repo list`:

```text
NAME                  URL
aws-ebs-csi-driver    https://kubernetes-sigs.github.io/aws-ebs-csi-driver
```

**If you chose Option A in Step 3**, install the driver like this:

```bash
helm install aws-ebs-csi-driver aws-ebs-csi-driver/aws-ebs-csi-driver \
  --namespace kube-system
```

**If you chose Option B in Step 3**, also link the IAM role. Replace `<account-id>` with your AWS account ID:

```bash
helm install aws-ebs-csi-driver aws-ebs-csi-driver/aws-ebs-csi-driver \
  --namespace kube-system \
  --set-string 'controller.serviceAccount.annotations.eks\.amazonaws\.com/role-arn=arn:aws:iam::<account-id>:role/AmazonEKS_EBS_CSI_DriverRole'
```

Verify the installation:

```bash
kubectl get pods -n kube-system | grep ebs-csi
```

You should see `ebs-csi-controller-...` pods and one `ebs-csi-node-...` pod per node, all `Running`.

## Step 6: Create the StorageClass

Create `storageclass.yml`:

```yaml
apiVersion: storage.k8s.io/v1
kind: StorageClass
metadata:
  name: ebs-sc
provisioner: ebs.csi.aws.com
parameters:
  type: gp3
reclaimPolicy: Delete
volumeBindingMode: WaitForFirstConsumer
```

| Field | Meaning |
|---|---|
| `provisioner` | The driver that creates the volume |
| `parameters.type` | The EBS volume type |
| `reclaimPolicy` | What happens after the PVC is deleted |
| `volumeBindingMode` | When the volume is created |

```bash
kubectl apply -f storageclass.yml
kubectl get storageclass
```

`ebs-sc` should appear in the list. You may also see `gp2`, which EKS can create by default.

## Step 7: Create the PVC

Create `pvc.yml`:

```yaml
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: ebs-pvc
spec:
  accessModes:
    - ReadWriteOnce
  storageClassName: ebs-sc
  resources:
    requests:
      storage: 5Gi
```

`storageClassName` must match the StorageClass name from Step 6.

```bash
kubectl apply -f pvc.yml
kubectl get pvc
```

The status is `Pending`. This is correct, because no pod uses the PVC yet ([why](#8-volume-binding-mode)).

## Step 8: Deploy the application with the volume

Create `deployment.yml`:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: nginx-ebs-demo
spec:
  replicas: 1
  strategy:
    type: Recreate
  selector:
    matchLabels:
      app: nginx-ebs-demo
  template:
    metadata:
      labels:
        app: nginx-ebs-demo
    spec:
      containers:
        - name: nginx
          image: nginx:stable
          ports:
            - containerPort: 80
          volumeMounts:
            - name: web-data
              mountPath: /usr/share/nginx/html
      volumes:
        - name: web-data
          persistentVolumeClaim:
            claimName: ebs-pvc
```

| Field | Meaning |
|---|---|
| `claimName` | The PVC to use, from Step 7 |
| `mountPath` | The folder in the container where the volume appears |
| `strategy: Recreate` | Stops the old pod before starting a new one, because an RWO volume cannot attach to two nodes |

Apply it and watch the pod start. Press `Ctrl+C` to stop watching:

```bash
kubectl apply -f deployment.yml
kubectl get deployment
kubectl get pods -w
```

When the pod is `Running`, check the storage:

```bash
kubectl get pvc ebs-pvc
kubectl get pv
```

Both should show `Bound`. The new volume is also visible in the AWS console under **EC2 > Elastic Block Store > Volumes**.

### Optional: add a Service

A Service gives the application one stable address inside the cluster. It is not needed for storage. Create `service.yml`:

```yaml
apiVersion: v1
kind: Service
metadata:
  name: nginx-ebs-demo
spec:
  selector:
    app: nginx-ebs-demo
  ports:
    - port: 80
      targetPort: 80
```

```bash
kubectl apply -f service.yml
kubectl get svc
```

## Step 9: Prove that the data survives

Find the pod name and open a shell in it:

```bash
kubectl get pods
kubectl exec -it <pod-name> -- /bin/bash
```

Inside the pod, write a file to the volume and leave:

```bash
echo "my data on EBS" > /usr/share/nginx/html/index.html
exit
```

Delete the pod and wait for the new one to be `Running`:

```bash
kubectl delete pod <pod-name>
kubectl get pods
```

Open a shell in the new pod and read the file:

```bash
kubectl exec -it <new-pod-name> -- /bin/bash
cat /usr/share/nginx/html/index.html
exit
```

**Result:** `my data on EBS` is still there. The pod is new, but it uses the same EBS volume.

> The volume starts empty, so nginx returns `403 Forbidden` until you create `index.html`.

## Step 10: Clean up

Follow this order. Deleting the cluster first can leave EBS volumes behind, and AWS keeps billing for them.

1. Delete the application, then the PVC. With `reclaimPolicy: Delete`, this also deletes the EBS volume and its data:

   ```bash
   kubectl delete -f deployment.yml
   kubectl delete -f service.yml     # only if you created it
   kubectl delete -f pvc.yml
   ```

2. Wait until the PV is no longer listed, then delete the StorageClass:

   ```bash
   kubectl get pv
   kubectl delete -f storageclass.yml
   ```

3. **Option A only:** detach `AmazonEBSCSIDriverPolicy` from the worker node role in the IAM console. The role cannot be deleted while a manually attached policy is still on it.

4. Delete the cluster:

   ```bash
   eksctl delete cluster --name sumeetg-cluster --region ap-south-1
   ```

---

# Part 3: Reference

## Command reference

### System and cluster

| Command | What it does |
|---|---|
| `sudo apt update` | Refreshes the list of available Ubuntu packages. It does not upgrade anything. |
| `eksctl create cluster --name <cluster> --region <region> --node-type t2.medium --zones <zone1>,<zone2>` | Creates an EKS cluster and its worker nodes. `--node-type` sets the EC2 size, `--zones` sets the Availability Zones. |
| `kubectl get nodes` | Lists the worker nodes and their status |
| `eksctl delete cluster --name <cluster> --region <region>` | Deletes the cluster and the resources eksctl created for it |

### IAM

| Command | What it does |
|---|---|
| `eksctl utils associate-iam-oidc-provider --cluster <cluster> --region <region> --approve` | Creates an IAM OIDC provider for the cluster so service accounts can use IAM roles. `--approve` applies the change; without it, eksctl only shows the plan. |
| `eksctl create iamserviceaccount ... --role-only --approve` | Creates an IAM role that a service account can use. `--role-only` creates the role but not the service account, because Helm creates that. |

### Helm

| Command | What it does |
|---|---|
| `helm version` | Shows the installed Helm version |
| `curl https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 \| bash` | Downloads the official Helm 3 install script and runs it |
| `helm repo add <name> <url>` | Saves a chart repository under a short name |
| `helm repo update` | Downloads the latest chart list from the saved repositories |
| `helm repo list` | Shows the saved repositories |
| `helm install <release> <repo>/<chart> --namespace kube-system` | Installs a chart into the given namespace |

### Creating and deleting resources

| Command | What it does |
|---|---|
| `vim <file>` or `vi <file>` | Opens a file in the editor. Press `i` to type, then `Esc` and `:wq` to save and quit. |
| `kubectl apply -f <file>` | Creates the resources in the file, or updates them if they exist |
| `kubectl delete -f <file>` | Deletes the resources defined in the file |
| `kubectl delete pod <pod-name>` | Deletes one pod. Its Deployment starts a replacement. |

### Viewing resources

| Command | What it does |
|---|---|
| `kubectl get pods` | Lists pods in the current namespace |
| `kubectl get pods -w` | Lists pods and keeps showing changes until you press `Ctrl+C` |
| `kubectl get pods -n kube-system \| grep ebs-csi` | Lists system pods and shows only the EBS CSI driver pods |
| `kubectl get svc` | Lists Services |
| `kubectl get deployment` or `kubectl get deploy` | Lists Deployments. `deploy` is the short form. |
| `kubectl get storageclass` | Lists StorageClasses |
| `kubectl get pvc` | Lists all PVCs and their status |
| `kubectl get pvc ebs-pvc` | Shows only the PVC named `ebs-pvc` |
| `kubectl get pv` | Lists PersistentVolumes |

### Inspecting and debugging

| Command | What it does |
|---|---|
| `kubectl describe pod <pod-name>` | Shows full details of a pod. The **Events** at the end explain most startup problems. |
| `kubectl describe pvc ebs-pvc` | Shows full details of the PVC, including why it is `Pending` |
| `kubectl exec -it <pod-name> -- /bin/bash` | Opens a shell inside the pod. `-i` keeps input open, `-t` gives a terminal, and `--` separates kubectl options from the command to run. |
| `exit` | Leaves the pod shell |

## Troubleshooting

| Problem | Likely cause | What to do |
|---|---|---|
| PVC is `Pending` and no pod uses it | Normal with `WaitForFirstConsumer` | Deploy the pod |
| PVC stays `Pending` after the pod is created | Driver not running, missing IAM permission, or wrong `storageClassName` | Run `kubectl describe pvc ebs-pvc` and read the Events |
| Events show `UnauthorizedOperation` or `AccessDenied` | The driver has no IAM permission | Repeat [Step 3](#step-3-give-the-driver-aws-permissions) |
| Pod shows `Multi-Attach error` | The volume is still attached to another node | Wait for the old pod to stop, and use `strategy: Recreate` |
| Pod shows `volume node affinity conflict` | No usable node in the volume's Availability Zone | Add a node in that zone |
| nginx returns `403 Forbidden` | The new volume is empty | Create `index.html` as in [Step 9](#step-9-prove-that-the-data-survives) |

## Summary

1. Data written inside a pod is lost when the pod is deleted.
2. A PVC asks for storage, a PV represents it, and a StorageClass says how to create it.
3. The EBS CSI driver creates the EBS volume automatically, but needs IAM permissions first.
4. EBS volumes attach to one node at a time and stay in one Availability Zone.
5. The order is: **IAM permissions → CSI driver → StorageClass → PVC → Deployment**.
6. Deleting a pod keeps the data. Deleting the PVC removes it, unless the reclaim policy is `Retain`.

## Official documentation

- [Amazon EKS: EBS CSI driver](https://docs.aws.amazon.com/eks/latest/userguide/ebs-csi.html)
- [EBS CSI driver on GitHub](https://github.com/kubernetes-sigs/aws-ebs-csi-driver)
- [Kubernetes: Persistent Volumes](https://kubernetes.io/docs/concepts/storage/persistent-volumes/)
- [Kubernetes: Storage Classes](https://kubernetes.io/docs/concepts/storage/storage-classes/)

---

## YAML manifest files explained

This folder contains the actual manifest files used in the lab. They apply in this order, each one feeding the next:

```text
storageclass.yml ──> pvc.yml ──> deployment.yml ──> service.yml
   (how to create        (requests         (mounts the volume      (exposes the
    the EBS volume)       the volume)       into the pod)           pod to traffic)
```

> `no-volumes.yml` is not covered here — it is only used in [Step 2](#step-2-see-the-problem-a-pod-without-a-volume) to demonstrate the data-loss problem, before any EBS volume exists.

### `storageclass.yml`

Defines the **StorageClass** named `ebs-sc`, the template the PVC points to when it asks for storage.

| Field | Value | Meaning |
|---|---|---|
| `provisioner` | `ebs.csi.aws.com` | The EBS CSI driver creates the volume |
| `volumeBindingMode` | `WaitForFirstConsumer` | The EBS volume is created only once a pod needing it is scheduled, so it lands in the pod's Availability Zone |
| `reclaimPolicy` | `Delete` | The EBS volume is deleted automatically when the PVC is deleted |
| `allowVolumeExpansion` | `true` | The PVC's requested size can be increased later without recreating it |
| `parameters.type` | `gp3` | The EBS volume type to create |

### `pvc.yml`

Defines the **PersistentVolumeClaim** named `ebs-pvc`, the request for storage that a pod can mount.

| Field | Value | Meaning |
|---|---|---|
| `accessModes` | `ReadWriteOnce` | The resulting volume can be mounted read-write by one node at a time |
| `resources.requests.storage` | `5Gi` | The size of the volume to provision |
| `storageClassName` | `ebs-sc` | Must match the StorageClass name in `storageclass.yml`, so the EBS CSI driver provisions it |

Applying this file alone leaves the PVC in `Pending` status, since `WaitForFirstConsumer` waits for a pod to actually use it ([why](#8-volume-binding-mode)).

### `deployment.yml`

Defines the **Deployment** named `nginx-ebs-demo`, which runs the nginx pod and attaches the EBS-backed volume to it.

| Field | Value | Meaning |
|---|---|---|
| `selector.matchLabels` / `template.metadata.labels` | `app: nginx-ebs` | Must match each other so the Deployment can manage its pods |
| `containers[0].volumeMounts` | `name: ebs-storage`, `mountPath: /usr/share/nginx/html` | Mounts the volume into the container at nginx's web root |
| `volumes[0].persistentVolumeClaim.claimName` | `ebs-pvc` | Links this pod's volume to the PVC in `pvc.yml`, which is what actually attaches the EBS volume |

Applying this file is what triggers the EBS CSI driver to create the EBS volume and bind the PVC, because a pod now needs it.

### `service.yml`

Defines the **Service** named `nginx-ebs-svc`, which gives the nginx pod a stable network address.

| Field | Value | Meaning |
|---|---|---|
| `type` | `LoadBalancer` | Provisions an AWS load balancer to expose nginx outside the cluster |
| `selector` | `app: nginx-ebs` | Must match the pod labels in `deployment.yml` so traffic reaches the right pods |
| `port` / `targetPort` | `80` / `80` | External port 80 is forwarded to container port 80 |

This file is unrelated to storage itself — it only makes the nginx pod reachable. It can be applied or skipped without affecting whether the EBS volume works.