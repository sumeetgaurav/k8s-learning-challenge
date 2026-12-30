The below is more production grade approach compared to the above

now we’ll turn our current demo into a real production-grade Kubernetes deployment with:
✅ IRSA (proper IAM, no node role dependency)
✅ ConfigMap + Secret (secure + flexible config)
✅ MySQL PRIMARY + REPLICA (real architecture, not fake multi-pod DB)
✅ Correct Services (no random routing issue)
✅ ALB Ingress (production traffic handling)
✅ Improved Flask app + Dockerfile
✅ Fully explained WHY before EACH step

🚀 FINAL PRODUCTION FLOW
✅ STEP 1 – IRSA (CRITICAL)
🔥 WHY?
Earlier:
👉 You attached IAM policy to node role ❌
Problem:
All pods get same permissions (security risk)

✔️ IRSA SOLVES:
Pod-level IAM
Least privilege access
Required for EBS CSI & ALB controller

🔹 Enable OIDC
eksctl utils associate-iam-oidc-provider \
  --cluster kastro-cluster \
  --region ap-south-1 \
  --approve

🔹 Create IAM SA for EBS CSI
eksctl create iamserviceaccount \
  --name ebs-csi-controller-sa \
  --namespace kube-system \
  --cluster kastro-cluster \
  --region ap-south-1 \
  --attach-policy-arn arn:aws:iam::aws:policy/service-role/AmazonEBSCSIDriverPolicy \
  --approve

✅ STEP 2 – Install EBS CSI (WITH IRSA)
🔥 WHY?
👉 Enables dynamic provisioning of EBS volumes

helm repo add aws-ebs-csi-driver https://kubernetes-sigs.github.io/aws-ebs-csi-driver
helm repo update

helm upgrade --install aws-ebs-csi-driver \
  aws-ebs-csi-driver/aws-ebs-csi-driver \
  -n kube-system \
  --set controller.serviceAccount.create=false \
  --set controller.serviceAccount.name=ebs-csi-controller-sa

✅ STEP 3 – StorageClass (Production)
🔥 WHY?
Controls EBS type (gp3)
Retention policy
AZ-aware scheduling

apiVersion: storage.k8s.io/v1
kind: StorageClass
metadata:
  name: gp3-prod
provisioner: ebs.csi.aws.com
# Waits until pod is scheduled → avoids wrong AZ issue
volumeBindingMode: WaitForFirstConsumer
# Prevent accidental data deletion
reclaimPolicy: Retain
parameters:
  type: gp3
  fsType: ext4

✅ STEP 4 – ConfigMap (DB CONFIG)
🔥 WHY?
Avoid hardcoding configs
Reusable & clean

apiVersion: v1
kind: ConfigMap
metadata:
  name: mysql-config
data:
  MYSQL_DATABASE: appdb
  MYSQL_USER: appuser

✅ STEP 5 – Secret (CREDENTIALS)
🔥 WHY?
Secure sensitive data
Base64 encoded

apiVersion: v1
kind: Secret
metadata:
  name: mysql-secret
type: Opaque
data:
  MYSQL_ROOT_PASSWORD: cm9vdHBhc3M=   # rootpass
  MYSQL_PASSWORD: YXBwcGFzcw==        # apppass

✅ STEP 6 – MySQL Services (FIXED ARCHITECTURE)
🔹 Headless (for StatefulSet DNS)
apiVersion: v1
kind: Service
metadata:
  name: mysql-headless
spec:
  clusterIP: None
  selector:
    app: mysql
  ports:
    - port: 3306

🔹 PRIMARY Service
apiVersion: v1
kind: Service
metadata:
  name: mysql-primary
spec:
  selector:
    statefulset.kubernetes.io/pod-name: mysql-0
  ports:
    - port: 3306

🔹 REPLICA Service
apiVersion: v1
kind: Service
metadata:
  name: mysql-replica
spec:
  selector:
    app: mysql
  ports:
    - port: 3306

✅ STEP 7 – MySQL StatefulSet (PRIMARY + REPLICA)
🔥 WHY THIS DESIGN?
mysql-0 → PRIMARY
mysql-1 → REPLICA
Separate volumes
AZ distribution

apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: mysql
spec:
  serviceName: mysql-headless
  replicas: 2

  selector:
    matchLabels:
      app: mysql

  template:
    metadata:
      labels:
        app: mysql
    spec:

      # Spread across AZs
      affinity:
        podAntiAffinity:
          requiredDuringSchedulingIgnoredDuringExecution:
            - labelSelector:
                matchLabels:
                  app: mysql
              topologyKey: topology.kubernetes.io/zone

      containers:
        - name: mysql
          image: mysql:8

          env:
            - name: MYSQL_ROOT_PASSWORD
              valueFrom:
                secretKeyRef:
                  name: mysql-secret
                  key: MYSQL_ROOT_PASSWORD

            - name: MYSQL_DATABASE
              valueFrom:
                configMapKeyRef:
                  name: mysql-config
                  key: MYSQL_DATABASE

          ports:
            - containerPort: 3306

          resources:
            requests:
              cpu: "500m"
              memory: "1Gi"
            limits:
              cpu: "1"
              memory: "2Gi"

          volumeMounts:
            - name: mysql-data
              mountPath: /var/lib/mysql

  volumeClaimTemplates:
    - metadata:
        name: mysql-data
      spec:
        accessModes: ["ReadWriteOnce"]
        storageClassName: gp3-prod
        resources:
          requests:
            storage: 20Gi

🚨 CRITICAL: REPLICATION SETUP (MANUAL STEP)
👉 Kubernetes DOES NOT auto-configure MySQL replication

Step inside mysql-0:
CREATE USER 'repl'@'%' IDENTIFIED BY 'replpass';
GRANT REPLICATION SLAVE ON *.* TO 'repl'@'%';
FLUSH PRIVILEGES;

Get master status:
SHOW MASTER STATUS;

In mysql-1:
CHANGE MASTER TO
  MASTER_HOST='mysql-0.mysql-headless',
  MASTER_USER='repl',
  MASTER_PASSWORD='replpass',
  MASTER_LOG_FILE='binlog.000001',
  MASTER_LOG_POS=123;

START SLAVE;

✅ STEP 8 – Flask App (UPDATED)
🔥 WHY CHANGE?
👉 Previously:
mysql-0.mysql
❌ Hardcoded to one pod

✔️ FIX
import os

DB_HOST = os.getenv("DB_HOST")
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_NAME = os.getenv("DB_NAME")

✅ STEP 9 – Dockerfile (PRODUCTION)
FROM python:3.11-slim
WORKDIR /app
COPY app.py .
RUN pip install --no-cache-dir flask mysql-connector-python
EXPOSE 5000
CMD ["python", "app.py"]

✅ STEP 10 – Deployment (PRODUCTION)
apiVersion: apps/v1
kind: Deployment
metadata:
  name: flask-app
spec:
  replicas: 3

  selector:
    matchLabels:
      app: flask

  template:
    metadata:
      labels:
        app: flask
    spec:
      containers:
        - name: flask
          image: kastrov/stateful-demo:v2

          env:
            - name: DB_HOST
              value: mysql-primary

            - name: DB_USER
              valueFrom:
                configMapKeyRef:
                  name: mysql-config
                  key: MYSQL_USER

            - name: DB_PASS
              valueFrom:
                secretKeyRef:
                  name: mysql-secret
                  key: MYSQL_PASSWORD

            - name: DB_NAME
              valueFrom:
                configMapKeyRef:
                  name: mysql-config
                  key: MYSQL_DATABASE

          ports:
            - containerPort: 5000

          resources:
            requests:
              cpu: "200m"
              memory: "256Mi"
            limits:
              cpu: "500m"
              memory: "512Mi"

✅ STEP 11 – Service (ClusterIP)
apiVersion: v1
kind: Service
metadata:
  name: flask-service
spec:
  type: ClusterIP
  selector:
    app: flask
  ports:
    - port: 5000
      targetPort: 5000

✅ STEP 12 – AWS LOAD BALANCER CONTROLLER (IRSA)
🔥 WHY?
Needed for Ingress → ALB creation
eksctl create iamserviceaccount \
  --cluster kastro-cluster \
  --namespace kube-system \
  --name aws-load-balancer-controller \
  --attach-policy-arn arn:aws:iam::aws:policy/ElasticLoadBalancingFullAccess \
  --approve
helm install aws-load-balancer-controller eks/aws-load-balancer-controller \
  -n kube-system \
  --set clusterName=kastro-cluster \
  --set serviceAccount.create=false \
  --set serviceAccount.name=aws-load-balancer-controller

✅ STEP 13 – Ingress (PRODUCTION ENTRY)
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: flask-ingress
  annotations:
    kubernetes.io/ingress.class: alb
spec:
  rules:
    - http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: flask-service
                port:
                  number: 5000

🔥 FINAL ARCHITECTURE BEHAVIOR
✔️ DB Layer
mysql-0 → PRIMARY (writes)
mysql-1 → REPLICA (reads)
✔️ App Layer
3 pods → stateless
connect → mysql-primary
✔️ Storage
Dynamic provisioning ✔️
Separate EBS volumes ✔️
✔️ Traffic
ALB → Ingress → Service → Pods
🚨 FINAL TRUTH (IMPORTANT)

Even now:

✔️ Infra = Production-grade
❌ MySQL HA = manual
❌ Failover = not automatic








