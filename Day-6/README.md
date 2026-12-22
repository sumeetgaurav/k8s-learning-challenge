# Kubernetes: Controllers and Deployment Strategies

*Dec 22, 2026 · @Sumeet Gaurav*

Blue-green moves all traffic at once by changing the Service selector. Canary moves it gradually by changing how many pods each version runs.

## Controllers in Kubernetes

A controller keeps the actual state of the cluster matching the state you asked for. If you ask for 3 pods and one dies, the controller creates a replacement.

| Controller | What it does | When to use it |
|---|---|---|
| ReplicationController | Keeps a fixed number of pods running | Legacy; use a Deployment instead |
| ReplicaSet | Same job, with more flexible label selectors | Rarely created directly; a Deployment manages it |
| Deployment | Manages ReplicaSets and adds rolling updates and rollback | Stateless apps such as nginx or an API |
| DaemonSet | Runs one pod on every node, or on selected nodes | Log collectors, monitoring agents, network plugins |

These four are not the full list. Kubernetes also has StatefulSet (databases), Job (run once) and CronJob (run on a schedule).

**Ownership chain:** `Deployment → ReplicaSet → Pods`

## Deployment strategies

Only `RollingUpdate` and `Recreate` are built into the Deployment object, under `spec.strategy.type`. Blue-green and canary are patterns you build yourself with two Deployments and one Service.

| Strategy | How it works | Downtime | Extra pods needed | Rollback |
|---|---|---|---|---|
| Rolling update (default) | Replaces old pods with new ones a few at a time | None, if readiness probes are set | A few | `kubectl rollout undo` |
| Recreate | Stops all old pods, then starts the new ones | Yes | None | `kubectl rollout undo`, with downtime again |
| Blue-green | Runs both versions; the Service points to one | Near zero | Double | Point the Service back to blue |
| Canary | Runs both versions; both receive traffic | Near zero | Some | Scale the new version to 0 |

## Blue-green deployment

Both versions run together, but only one receives traffic at a time.

- **Blue** is the current version, serving users.
- **Green** is the updated version. It is deployed and tested, but gets no user traffic until the switch.
- The URL stays the same. One common Service sits in front of both Deployments, so the load balancer URL and domain do not change.
- The Service finds pods by label. Its selector must match the labels on the pods. Changing `version: blue` to `version: green` in the selector moves the traffic.
- The switch takes about a second or less for new connections. Connections already open to blue may stay there until they close.
- The cost is double the pods while both versions run.

### Steps

1. Deploy blue and create the Service with `version: blue` in its selector.
2. Deploy green, and wait until its pods are `Running` and `Ready`.
3. Test green directly, for example with `kubectl port-forward deploy/nginx-green 8080:80`.
4. Patch the Service selector to `version: green`.
5. If something breaks, patch it back to `version: blue`.
6. Delete blue only once green is stable, because blue is your rollback.

### Example manifests

These are sample files that match the names in the commands. The green file differs in three places: the Deployment name, the version label (in both the selector and the pod template) and the image.

```yaml
# blue-deploy.yml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: nginx-blue          # green file: nginx-green
spec:
  replicas: 3
  selector:
    matchLabels:
      app: nginx
      version: blue         # green file: green
  template:
    metadata:
      labels:
        app: nginx
        version: blue       # green file: green
    spec:
      containers:
        - name: nginx
          image: nginx:1.27 # green file: nginx:1.28
          ports:
            - containerPort: 80
```

```yaml
# service.yml (common to both versions)
apiVersion: v1
kind: Service
metadata:
  name: nginx-lb
spec:
  type: LoadBalancer
  selector:
    app: nginx
    version: blue           # change to green to switch traffic
  ports:
    - port: 80
      targetPort: 80
```

### How traffic is switched

The difference is in the Service selector. Blue-green selects one version; canary selects both.

## Canary deployment

Traffic moves slowly from version 1 to version 2, so a bad release reaches only a few users first. You control the split by changing the replica count of each version.

The Service selector must contain only the shared label, `app: nginx`. If it also contains `version`, only that version gets traffic and there is no split.

With 10 pods in total, the rollout looks like this:

| Stage | v1 pods | v2 pods | Approx. traffic v1 / v2 |
|---|---|---|---|
| Start | 10 | 0 | 100% / 0% |
| 1 | 8 | 2 | 80% / 20% |
| 2 | 5 | 5 | 50% / 50% |
| 3 | 2 | 8 | 20% / 80% |
| Finish | 0 | 10 | 0% / 100% |

The commands in these notes set `nginx-v2` to 4 replicas and `nginx-v1` to 1. That is stage 3 with 5 pods: about 20% v1 and 80% v2.

- The percentages are approximate. A Service spreads connections roughly evenly across Ready pods; it does not enforce an exact share.
- Check before each stage. Look at errors and latency, and scale v2 to 0 if they get worse.
- For an exact split such as 1%, use a tool with weighted routing: Gateway API, Istio or Argo Rollouts.

## Commands

The 27 commands reduce to 12 unique ones. The rest repeat the same command with a different file, name or number.

### Setup and files

| Command | What it does |
|---|---|
| `sudo apt update` | Refreshes the list of available packages on Ubuntu. It does not upgrade anything, so `-y` is not needed. |
| `vim blue-deploy.yml` | Opens the file in the vim editor, creating it on save if it does not exist. Save and quit with `:wq`. |

### View resources

| Command | What it does |
|---|---|
| `kubectl get nodes` | Lists the cluster nodes with status, role and version. Run it first to confirm the cluster is reachable. |
| `kubectl get deploy` | Lists Deployments and how many of their pods are ready. |
| `kubectl get pods` | Lists pods with status, restarts and age. Add `--show-labels` to see the version label. |
| `kubectl get svc` | Lists Services with their type, IPs and ports. The load balancer address is under `EXTERNAL-IP`. |

### Create and change

| Command | What it does |
|---|---|
| `kubectl apply -f blue-deploy.yml` | Creates the resources in the file, or updates them if they already exist. |
| `kubectl scale deploy/nginx-v2 --replicas=4` | Sets the Deployment to 4 pods. This is how the canary split is changed. |
| `kubectl patch svc nginx-lb -p '…'` | Changes part of a live Service without editing its file. Here it changes the selector. |

The full patch command for the blue-green switch is below. Use `"version":"blue"` to roll back.

```bash
kubectl patch svc nginx-lb -p '{"spec":{"selector":{"app":"nginx","version":"green"}}}'
```

`scale` and `patch` change only the live cluster. Applying the old YAML file again can undo them, so update the file too.

### Delete

| Command | What it does |
|---|---|
| `kubectl delete -f blue-deploy.yml` | Deletes every resource defined in the file. |
| `kubectl delete deploy nginx-green` | Deletes the Deployment by name, along with its ReplicaSets and pods. |
| `kubectl delete svc nginx-lb` | Deletes the Service. The pods keep running, but the load balancer URL stops working. |

## Corrections made

The sections above already include these fixes.

### Notes

| Original note | Correction |
|---|---|
| There are 4 controllers in Kubernetes | There are more, including StatefulSet, Job and CronJob. ReplicationController is legacy. |
| A Deployment has four strategies | Two are built in: RollingUpdate and Recreate. Blue-green and canary are patterns. |
| In blue-green, only the image changes | The Deployment name and version label must differ too, and the switch itself is a Service selector change. |
| Green is "yet to be deployed" | Green is already deployed and running; it is just not receiving traffic yet. |
| Changing the pod count switches traffic | True only for canary, and only if the Service selector matches both versions. |

### Commands

| Issue | Fix |
|---|---|
| `blue-deployment.yml` is deleted, but the file created was `blue-deploy.yml` | Use one name. The wrong name fails with a "path does not exist" error. |
| `nginx-v2` is deleted and then scaled | Scaling a deleted Deployment fails with `NotFound`. Run `kubectl apply -f v02.yml` again first. |
| `nginx-lb` is deleted before the canary steps, and no later command recreates it | Unless `v01.yml` or `v02.yml` defines a Service, create one with only `app: nginx` in its selector. |

---

## Explanation: Blue-Green vs Canary Deployment (based on the .yml files in this folder)

The notes above are general background. This section explains the two strategies **specifically** against the actual manifests sitting in this folder, and the exact commands used to operate them.

### Blue-Green — `blue-deployment.yml`, `green-deployment.yml`, `service.yml`

- `blue-deployment.yml` defines Deployment `nginx-blue`: `replicas: 3`, pod label `version: blue`.
- `green-deployment.yml` defines Deployment `nginx-green`: `replicas: 3`, pod label `version: green` (its own comment says `# fully available but not serving traffic yet`).
- `service.yml` defines the `nginx-lb` Service, whose selector decides who gets traffic:
  ```yaml
  selector:
    app: nginx
    version: blue   # ← Switch this later to "green" for release
  ```

Both Deployments already run at full capacity (3/3 pods each) — nothing needs to scale. The release is purely a Service selector flip:

```bash
# Cut traffic from blue to green
kubectl patch svc nginx-lb -p '{"spec":{"selector":{"app":"nginx","version":"green"}}}'
```

```bash
# Roll back from green to blue
kubectl patch svc nginx-lb -p '{"spec":{"selector":{"app":"nginx","version":"blue"}}}'
```

Because `nginx-blue` and `nginx-green` are both already healthy and running, `kubectl patch` just repoints the Service's Endpoints to the other label set — the cutover and the rollback are both effectively instant.

### Canary — `v1-canary.yml`, `v2-canary.yml`, `common-service.yml`

- `v1-canary.yml` defines Deployment `nginx-v1`: starts at `replicas: 4` (comment: `# 100% traffic initial`), pod label `version: v1`.
- `v2-canary.yml` defines Deployment `nginx-v2`: starts at `replicas: 1` (comment: `# Start with 25% traffic`), pod label `version: v2`.
- `common-service.yml` defines the `nginx-lb` Service with a selector that matches **only** `app: nginx` (comment: `# matches both v1 + v2`) — it has no `version` key, so it load-balances across every pod from both Deployments at once.

Since this Service's selector never changes, traffic share is controlled purely by relative replica counts:

```bash
# Grow the canary (v2) pool
kubectl scale deploy/nginx-v2 --replicas=4
```

```bash
# Shrink the stable (v1) pool as confidence in v2 grows
kubectl scale deploy/nginx-v1 --replicas=1
```

After both commands, `nginx-lb` is balancing across 4 `v2` pods and 1 `v1` pod — roughly 80% of traffic now goes to the canary, the reverse of the starting 80/20 split between `v1` and `v2`. No Service object is touched at any point; only the two Deployments' replica counts move.
