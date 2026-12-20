# Kubernetes Day 4: Controllers, ReplicaSets and Deployments

*Dec 20, 2026 · @Sumeet Gaurav*

---

## Index

| # | Section |
|---|---|
| 1 | [Controllers: overview](#1-controllers-overview) |
| 2 | [Labels and selectors](#2-labels-and-selectors) |
| 3 | [ReplicationController and ReplicaSet](#3-replicationcontroller-and-replicaset) |
| 4 | [Deployment](#4-deployment) |
| 5 | [Deployment strategies](#5-deployment-strategies) |
| 6 | [Updating, recording and rolling back a Deployment](#6-updating-recording-and-rolling-back-a-deployment) |
| 7 | [Sample manifests](#7-sample-manifests) |
| 8 | [Command reference](#8-command-reference) |
| 9 | [Corrections made to the notes](#9-corrections-made-to-the-notes) |
| 10 | [Files in this folder](#10-files-in-this-folder) |

---

## 1. Controllers: overview

A controller is a Kubernetes object that keeps the desired number of pods running in the cluster. It runs a control loop: it compares the desired state (what you wrote in YAML, e.g. `replicas: 3`) with the actual state (pods running now) and creates or deletes pods until they match. This is what gives Kubernetes self-healing.

This session covered three controllers that manage pod replicas:

| Controller | API version | Selector support | Rolling update / rollback | Use today? |
|---|---|---|---|---|
| ReplicationController (RC) | `v1` | Equality-based only | No | Legacy, avoid |
| ReplicaSet (RS) | `apps/v1` | Equality-based and set-based | No | Usually created by a Deployment, not directly |
| Deployment | `apps/v1` | Equality-based and set-based (through its ReplicaSet) | Yes | Yes, the standard for stateless apps |

In short: RC is the oldest, RS is its replacement with better selectors, and a Deployment manages ReplicaSets for you and adds rolling updates and rollbacks.

---

## 2. Labels and selectors

A controller finds "its" pods through **labels** (key/value tags on a pod) and a **selector** (a filter on those labels). A pod belongs to the controller only if it carries every label the selector asks for. Extra labels on the pod are fine.

### Equality-based selector

Matches on exact values with `=`, `==` or `!=`. RC supports only this kind. In an RC manifest the selector is a plain map:

```yaml
# ReplicationController
selector:
  app: zomato-app
```

### Set-based selector

Matches a key against a set of values with `In`, `NotIn`, `Exists` and `DoesNotExist`. ReplicaSet and Deployment support both kinds, through two fields:

- `matchLabels` is the equality-based part (every key/value must match).
- `matchExpressions` is the set-based part.

```yaml
# ReplicaSet / Deployment
selector:
  matchLabels:            # equality-based: all three must match
    app: zomato-app
    version: v1
    env: dev
  matchExpressions:       # set-based (optional)
    - key: env
      operator: In
      values: [dev, qa]
```

> Rule to remember: the labels under `spec.template.metadata.labels` must satisfy the selector, otherwise the API server rejects the manifest.

### Checking labels from the command line

| Command | What it does |
|---|---|
| `kubectl get pods --show-labels` | Shows every pod with its labels, so you can confirm all replicas carry the same label |
| `kubectl get pods -l app=zomato-app` | Lists only the pods that match a selector (equality-based) |
| `kubectl get pods -l 'env in (dev,qa)'` | Uses a set-based selector |

---

## 3. ReplicationController and ReplicaSet

Both keep a fixed number of identical pods running. If a pod crashes or is deleted, the controller creates a new one (self-healing). You can scale them up or down at any time.

### What they do well

- **Self-healing:** a deleted or failed pod is replaced automatically, because the controller sees fewer pods than replicas.
- **Scaling:** change the replica count with `kubectl scale rs/<name> --replicas=10` (increase) or `--replicas=2` (decrease).
- **Adopting pods:** an RS adopts any existing pod whose labels match its selector, even one you created by hand. If 1 matching pod already exists and `replicas: 3`, it creates only 2 more.

### Deleting a ReplicaSet

- `kubectl delete rs <name>` (or `kubectl delete -f replicaSet.yml`) deletes the RS and all its pods (cascading delete).
- `kubectl delete rs <name> --cascade=orphan` deletes only the RS; the pods keep running but nothing heals them any more.
- A pod that is not owned by any controller (a "bare" pod) is never self-healed. Self-healing comes from the controller, not from the pod.

### Limitations of RC and RS

The main limitation is that neither supports rolling updates or rollbacks.

- If you change the image in the manifest (or with `kubectl edit rs/<name>`) and apply it, the change is saved in the RS's pod template, but the existing pods are not replaced. They keep running the old image.
- Only pods created after the change (for example after you delete a pod, or scale up) get the new image. So you end up with a mix of old and new versions.
- There is no revision history, so there is no rollout undo to go back to the previous version.
- To actually roll out a new version you would have to delete the old pods yourself, which causes downtime.

To get controlled rollouts and rollbacks, Kubernetes provides the **Deployment** controller.

---

## 4. Deployment

A Deployment does everything an RC or RS does, plus controlled updates. It does not manage pods directly: it creates and manages ReplicaSets, and each ReplicaSet manages the pods. Every time you change the pod template (for example a new image), the Deployment creates a new ReplicaSet and moves pods from the old one to the new one.

### Features

- **Self-healing:** inherited from the ReplicaSet it manages.
- **Scaling:** `kubectl scale deployment/<name> --replicas=10`.
- **Rolling updates:** a new version replaces the old pods gradually, with no downtime.
- **Rollbacks:** old ReplicaSets are kept (scaled to 0) as revisions, so you can go back with `kubectl rollout undo`. By default 10 old revisions are kept (`revisionHistoryLimit`).
- **Version history:** `kubectl rollout history` lists each revision of the app.
- **Pause and resume:** `kubectl rollout pause` / `resume` let you batch several changes into one rollout.
- **Industry standard:** Deployments are what teams use in real projects for stateless apps. You rarely create an RS or RC directly.

> **Note on "multiple versions":** a Deployment keeps the history of versions and can briefly run old and new pods side by side during a rolling update. Running two versions permanently (blue-green, canary) needs extra setup, covered in [section 5](#5-deployment-strategies).

Self-healing happens at the ReplicaSet level; the Deployment's job is to switch traffic-serving pods from one ReplicaSet to the next.

```mermaid
flowchart LR
    D["Deployment"] --> RS1["ReplicaSet v1<br/>(scaled to 0)"]
    D --> RS2["ReplicaSet v2<br/>(active)"]
    RS2 --> P1["Pod"]
    RS2 --> P2["Pod"]
    RS2 --> P3["Pod"]
```

---

## 5. Deployment strategies

Kubernetes Deployments support two strategies natively: `RollingUpdate` (the default) and `Recreate`. Blue-green and canary are release patterns you build on top, with extra objects or tools.

| Strategy | How it works | Downtime | Built into Deployment? |
|---|---|---|---|
| Rolling update | Creates new pods and removes old ones a few at a time | None | Yes, default |
| Recreate | Deletes all old pods first, then creates the new ones | Yes, until new pods are ready | Yes |
| Blue-green | Runs old (blue) and new (green) side by side; traffic switches all at once | None | No, needs two Deployments and a Service switch |
| Canary | Sends a small % of users to the new version, then increases | None | No, needs extra setup (replica ratios, Ingress/service mesh, or Argo Rollouts) |

### Rolling update

New pods are created and old ones deleted step by step, so the app keeps serving traffic. Two settings control the pace:

- `maxSurge`: how many extra pods may exist above `replicas` during the update (default 25%).
- `maxUnavailable`: how many pods may be unavailable during the update (default 25%).

```yaml
spec:
  strategy:
    type: RollingUpdate
    rollingUpdate:
      maxSurge: 1
      maxUnavailable: 0
```

With `maxSurge: 1` and `maxUnavailable: 0` it works exactly "one by one": create one new pod, wait until it is ready, then delete one old pod.

### Recreate

```yaml
spec:
  strategy:
    type: Recreate
```

All old pods are terminated first; new pods start only after that. The app is down in between. Use it when two versions must never run together (for example a database schema change that the old version cannot handle).

### Blue-green

- Blue = version currently live (v1). Green = new version (v2), deployed alongside it.
- Test green while users still use blue. Then switch the Service's selector from `version: v1` to `version: v2` and all traffic moves at once.
- Rollback is instant: switch the selector back. The cost is running double the pods during the release.

### Canary

- Release the new version to a small share of users first (for example 10%), watch errors and metrics, then increase step by step to 100%.
- Simplest form: two Deployments behind one Service, sharing the app label, with replicas in a 9:1 ratio. Exact percentages need an Ingress controller, a service mesh (Istio), or Argo Rollouts.

---

## 6. Updating, recording and rolling back a Deployment

The typical flow is: change the image, watch the rollout, record why, and undo if something breaks.

1. **Check the current image**

   ```bash
   kubectl describe pod -l app=ecommerce | grep -i image
   ```
   `-l app=ecommerce` selects pods by label; `grep -i image` filters the output to the image lines (case-insensitive).

2. **Change the image** (either way works)

   ```bash
   kubectl edit deploy/zomato-deployment                 # edit spec.template.spec.containers[].image in the editor
   kubectl set image deploy/zomato-deployment <container-name>=<new-image>:<tag>   # one-line alternative
   ```
   Saving the edit starts a rolling update straight away.

3. **Watch the rollout**

   ```bash
   kubectl rollout status deploy/zomato-deployment
   kubectl get events
   ```

4. **Record why you changed it** (shown in the `CHANGE-CAUSE` column of the history)

   ```bash
   kubectl annotate deployment zomato-deployment kubernetes.io/change-cause="Updated from zomato to swiggy" --overwrite
   ```
   `--overwrite` is needed because the annotation usually exists already from the previous revision.

5. **See the revision history**

   ```bash
   kubectl rollout history deploy/zomato-deployment
   kubectl rollout history deploy/zomato-deployment --revision=2   # details of one revision
   ```

6. **Roll back**

   ```bash
   kubectl rollout undo deploy/zomato-deployment                   # back to the previous revision
   kubectl rollout undo deploy/zomato-deployment --to-revision=1   # back to a specific revision
   ```

A rollback is itself a rolling update: the old ReplicaSet is scaled up and the current one scaled down to 0.

---

## 7. Sample manifests

These are reference versions of the files used in the lab (`replicaSet.yml`, `deployment.yml`). Replace the image with your own.

### `replicaSet.yml`

```yaml
apiVersion: apps/v1
kind: ReplicaSet
metadata:
  name: ecommerce-replicaset
spec:
  replicas: 3
  selector:
    matchLabels:
      app: ecommerce
  template:
    metadata:
      labels:
        app: ecommerce        # must match the selector
    spec:
      containers:
        - name: ecommerce
          image: <dockerhub-user>/ecommerce-app:v1
          ports:
            - containerPort: 80
```

### `deployment.yml`

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: java-deployment
spec:
  replicas: 3
  revisionHistoryLimit: 10
  strategy:
    type: RollingUpdate
    rollingUpdate:
      maxSurge: 1
      maxUnavailable: 0
  selector:
    matchLabels:
      app: java-app
  template:
    metadata:
      labels:
        app: java-app
    spec:
      containers:
        - name: java-app
          image: <dockerhub-user>/java-app:v1
          ports:
            - containerPort: 8080
```

The only differences from the ReplicaSet are `kind: Deployment` and the optional `strategy` and `revisionHistoryLimit` fields. The pod template is identical.

---

## 8. Command reference

Every command from the lab, in the order it was run, grouped by stage. Duplicate runs are listed once.

### 8.1 Install eksctl and create the EKS cluster

```bash
sudo apt update -y
curl --silent --location "https://github.com/eksctl-io/eksctl/releases/latest/download/eksctl_$(uname -s)_amd64.tar.gz" | tar xz -C /tmp
sudo mv /tmp/eksctl /usr/local/bin
eksctl version
eksctl create cluster --name sumeetg-cluster --region ap-south-1 --node-type t2.medium --zones ap-south-1a,ap-south-1b
kubectl get nodes
```

| Command | What it does |
|---|---|
| `sudo apt update -y` | Refreshes the Ubuntu package list. Needs `sudo` unless you are root |
| `curl --silent --location ".../eksctl_$(uname -s)_amd64.tar.gz" \| tar xz -C /tmp` | Downloads the latest eksctl release for your OS (`uname -s` prints `Linux`) and extracts it into `/tmp`. `--location` follows GitHub's redirect. The project moved from `weaveworks/eksctl` to `eksctl-io/eksctl`; the old URL still redirects |
| `sudo mv /tmp/eksctl /usr/local/bin` | Moves the binary onto your PATH so you can run `eksctl` from anywhere |
| `eksctl version` | Confirms eksctl is installed |
| `eksctl create cluster --name sumeetg-cluster --region ap-south-1 --node-type t2.medium --zones ap-south-1a,ap-south-1b` | Creates an EKS cluster in Mumbai across two availability zones, with a managed node group of t2.medium EC2 nodes (2 nodes by default). Behind the scenes eksctl creates CloudFormation stacks for the VPC, control plane and node group, and writes the kubeconfig so kubectl can talk to the cluster. Takes about 15 to 20 minutes |
| `kubectl get nodes` | Lists the worker nodes; both should show `Ready` |

### 8.2 Delete the cluster and clean up a stuck stack

```bash
eksctl delete cluster --region=ap-south-1 --name=sumeetg-cluster --wait
aws cloudformation list-stacks --region ap-south-1 --query "StackSummaries[?contains(StackName,'sumeetg')].[StackName,StackStatus]" --output table
aws cloudformation delete-stack --stack-name eksctl-sumeetg-cluster-cluster --region ap-south-1
aws cloudformation wait stack-delete-complete --stack-name eksctl-sumeetg-cluster-cluster --region ap-south-1
```

| Command | What it does |
|---|---|
| `eksctl delete cluster --region=ap-south-1 --name=sumeetg-cluster --wait` | Deletes the node group, control plane and VPC stacks. `--wait` blocks until deletion finishes. Always do this after practice to stop AWS charges |
| `aws cloudformation list-stacks ... --query "StackSummaries[?contains(StackName,'sumeetg')]..." --output table` | Lists CloudFormation stacks whose name contains `sumeetg`, with their status, as a table. Used to find a stack left behind (e.g. `ROLLBACK_COMPLETE` or `DELETE_FAILED`) that blocks re-creating a cluster with the same name |
| `aws cloudformation delete-stack --stack-name eksctl-sumeetg-cluster-cluster --region ap-south-1` | Deletes that leftover control-plane stack |
| `aws cloudformation wait stack-delete-complete --stack-name ... --region ap-south-1` | Waits until the stack is fully deleted, so the next `eksctl create cluster` does not fail with "stack already exists" |

### 8.3 ReplicaSet commands

| Command | What it does |
|---|---|
| `vim replicaSet.yml` | Opens the ReplicaSet manifest for editing |
| `kubectl apply -f replicaSet.yml` | Creates the ReplicaSet, or updates it if it already exists |
| `kubectl get pods` | Lists pods in the current namespace with status, restarts and age |
| `kubectl get rc` | Lists ReplicationControllers. Returns "No resources found" here, since only an RS was created |
| `kubectl get rs` | Lists ReplicaSets with `DESIRED`, `CURRENT` and `READY` counts |
| `kubectl get svc` | Lists Services. Only the default `kubernetes` Service exists unless you created one |
| `kubectl get pods -w` | Watches pods live; new lines appear as pods are created or terminated. Stop with Ctrl+C |
| `kubectl get pods -o wide` | Adds the pod IP and the node each pod runs on |
| `kubectl get pods --show-labels` | Adds a `LABELS` column; confirms all replicas carry the selector's labels |
| `kubectl scale rs/ecommerce-replicaset --replicas=10` | Scales the RS up to 10 pods |
| `kubectl scale rs/ecommerce-replicaset --replicas=2` | Scales it down to 2; 8 pods are terminated |
| `kubectl edit rs/ecommerce-replicaset` | Opens the live RS in an editor; saving applies the change at once. A new image here does not replace running pods |
| `cat replicaSet.yml` | Prints the manifest file |
| `kubectl delete -f replicaSet.yml` | Deletes the RS and all its pods |

### 8.4 Deployment commands

| Command | What it does |
|---|---|
| `vim deployment.yml` | Opens the Deployment manifest |
| `kubectl apply -f deployment.yml` | Creates or updates the Deployment. A changed image starts a rolling update |
| `kubectl get deployment` (or `deploy`) | Lists Deployments with `READY`, `UP-TO-DATE` and `AVAILABLE` counts |
| `kubectl get deploy <name>` | Shows one Deployment |
| `kubectl get rs` | Shows the ReplicaSet the Deployment created (name = deployment name + a hash). After an update you see the old RS at 0 and the new one at full size |
| `kubectl scale deployment/java-deployment --replicas=10` | Scales the Deployment to 10 pods |
| `kubectl get events` | Lists recent cluster events (scheduling, image pulls, scaling, errors), useful for following a rollout or debugging |
| `kubectl edit deployment/java-deployment` | Edits the live Deployment; a new image starts a rolling update |
| `kubectl describe pod -l app=ecommerce \| grep -i image` | Shows which image the matching pods are running |
| `kubectl rollout status deploy/<name>` | Waits and reports until the rollout finishes |
| `kubectl rollout history deploy/<name>` | Lists revisions with their change cause |
| `kubectl annotate deployment <name> kubernetes.io/change-cause="..." --overwrite` | Records a reason for the current revision |
| `kubectl rollout undo deploy/<name>` | Rolls back to the previous revision (add `--to-revision=N` for a specific one) |

> **Watch out** when mixing `kubectl edit` and `kubectl apply`: edit changes only the live object, not your YAML file. The next `kubectl apply -f deployment.yml` pushes the file again and silently undoes your edit, including replicas changed with `kubectl scale`. Keep the YAML file as the source of truth.

---

## 9. Corrections made to the notes

| Original note | Correction |
|---|---|
| ReplicaSet supports set-based selectors (implied: only set-based) | RS supports both equality-based (`matchLabels`) and set-based (`matchExpressions`). RC supports only equality-based |
| The RS example with `matchLabels` shown as set-based | `matchLabels` is equality-based. The set-based form is `matchExpressions` with `In` / `NotIn` / `Exists` |
| RS can't be edited on the fly; changes won't reflect after applying the manifest | An RS can be edited (`kubectl edit` or `apply`) and the template is updated. What it can't do is replace the existing pods; only newly created pods get the new image |
| When you delete the RS, manually created pods aren't affected; only pods are self-healed | Deleting an RS deletes all pods it owns, including matching pods it adopted (unless `--cascade=orphan`). Self-healing is done by the controller, not by pods; a bare pod is never recreated |
| Recreate: minimal downtime | Recreate causes real downtime: all old pods are gone before new ones are ready |
| Deployment supports multiple versions of the same app | It keeps a revision history and runs old and new pods together only during a rolling update. Running two versions long-term (blue-green, canary) needs extra setup |
| Blue-green and canary listed as Deployment strategies | Only `RollingUpdate` and `Recreate` are built into the Deployment `strategy` field. Blue-green and canary are patterns built with extra objects or tools |
| eksctl download from `weaveworks/eksctl` | The project now lives at `eksctl-io/eksctl`. The old URL still redirects, but use the new one |
| `apt update -y` | Needs `sudo apt update -y` unless you are logged in as root |

---

## 10. Files in this folder

Short description of the two actual manifest files used in this lab (as opposed to the generic samples in [section 7](#7-sample-manifests)).

### `replicaSet.yml`

Creates a **ReplicaSet** named `ecommerce-replicaset` that keeps 4 replicas of a pod labelled `app: ecommerce-app` running, using the image `sumeetgaurav/e-commerce-python:v1` on container port 80. It also defines a `LoadBalancer` **Service** (`ecommerce-service`) that exposes those pods externally on port 80.

### `deployment.yml`

Creates a **Deployment** named `java-deployment` that keeps 4 replicas of a pod labelled `app: java-app` running, using the image `sumeetgaurav/java-docker-app:v1` on container port 8080. It also defines a `LoadBalancer` **Service** (`java-service`) that exposes those pods externally on port 80, forwarding to container port 8080. Unlike the ReplicaSet above, the Deployment manages its pods through an underlying ReplicaSet, so it supports rolling updates and rollbacks (see [section 4](#4-deployment)).

---

*Sources: Kubernetes Deployments, ReplicaSet, Labels and selectors, eksctl installation.*
