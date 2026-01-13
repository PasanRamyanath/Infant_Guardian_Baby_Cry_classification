# Azure Functions Deployment - Quick Start

This document shows exactly how to deploy this project to Azure Functions (no Docker), using the South India region and the resource group `BabyCryRG`.

Important assumptions:
+- You want a standard Linux Function App (Python 3.11, Functions v4) deployed via the Azure CLI and `func` (remote build).
+- The resource group `BabyCryRG` will be used (the commands below create it if missing).

Prerequisites
+- Azure CLI (az) installed and logged in: `az login`
+- Azure Functions Core Tools installed (`func`)
+- You have the model file available locally (e.g. `model_tf_efficientnetv2_s_fold4.pth`) or you'll upload it to Blob Storage (recommended for large models)

High-level steps
1. Create or validate Resource Group (South India).
2. Create a Storage Account (required by Functions).
3. Create (or reuse) Cosmos DB account + database + container and collect keys.
4. Create the Function App (Linux, Python 3.11).
5. Configure Function App settings (COSMOS_* and MODEL_*).
6. Publish with `func azure functionapp publish --build remote`.

FCM (Firebase Cloud Messaging) integration
This project can send a push notification from the Azure Function after each inference using FCM HTTP v1.

What you need
- A Firebase project (you already have one if you have `google-services.json`).
- A Firebase service account key JSON (download from Firebase Console -> Project Settings -> Service Accounts).
- A target to send to:
  - Preferred: a topic (multi-device). Set `FCM_TOPIC` (example: `infantguardian`).
  - Or: a single device registration token. Set `FCM_TARGET_TOKEN`.

Required Function App settings
- `FCM_ENABLED` = `true` (or `false` to disable sending)
- `FCM_SERVICE_ACCOUNT_B64` = base64 of the entire service-account JSON (recommended)
  - Alternative: `FCM_SERVICE_ACCOUNT_JSON` = raw JSON string
- `FCM_TOPIC` or `FCM_TARGET_TOKEN`

Optional settings
- `FCM_PROJECT_ID` (only needed if your service-account JSON doesn't include `project_id`)
- `FCM_NOTIFICATION_TITLE` (default `InfantGuardian`)
- `FCM_NOTIFICATION_BODY` (leave unset for dynamic body like "Baby is hungry (87% confidence)")
- `AUDIO_DURATION_SEC` (default `10`)

**IMPORTANT: Topic name must match exactly**
The test project in `New folder` uses topic `infantguardian-alerts` as default. Make sure your:
1. Azure Function `FCM_TOPIC` setting
2. React Native app `subscribeToTopic()` call
...use the **exact same topic name** (case-sensitive). Mismatched topic names = messages never arrive.

Setting FCM_SERVICE_ACCOUNT_B64 (PowerShell)
Run this locally (do NOT commit the JSON file or paste it into source files):
```powershell
$jsonPath = "./<your-service-account>.json"
$b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes((Get-Content $jsonPath -Raw)))
az functionapp config appsettings set -g $RG -n $APP_NAME --settings FCM_SERVICE_ACCOUNT_B64=$b64
```

Set the target (topic recommended)
```bash
az functionapp config appsettings set -g $RG -n $APP_NAME --settings FCM_TOPIC=infantguardian
```

React Native app note (topic)
- Subscribe the app to the same topic (e.g. `infantguardian`) so every device gets updates.
- If you use tokens instead, you must manage token refresh and update `FCM_TARGET_TOKEN`.

Commands (replace placeholders)

1) Set defaults and login
```bash
az login
az account set --subscription <YOUR_SUBSCRIPTION_ID_OR_NAME>
LOCATION=southindia
RG=BabyCryRG
```

2) Create the resource group (if it doesn't exist)
```bash
az group create -n $RG -l $LOCATION
```

3) Create a storage account for Functions (must be globally unique name)
```bash
STORAGE_NAME=<pick-unique-storage-name> # e.g. babycrystorage<unique>
az storage account create -n $STORAGE_NAME -g $RG -l $LOCATION --sku Standard_LRS
```

4) (Optional) Create an App Service plan if you want a dedicated plan. For consumption (cheaper) skip this.
```bash
# Optional: create a basic plan (Linux) if you prefer not to use Consumption
az functionapp plan create -g $RG -n babycry-plan --number-of-workers 1 --sku Y1 --is-linux
```

5) Create the Function App (Linux, Python 3.11, Functions v4)
```bash
APP_NAME=<your-unique-app-name>   # e.g. babycry-classifier-<yourid>
az functionapp create --resource-group $RG --consumption-plan-location $LOCATION \
  --name $APP_NAME --storage-account $STORAGE_NAME --runtime python --runtime-version 3.11 \
  --functions-version 4 --os-type Linux
```

6) Configure core app settings (set COSMOS values after you create Cosmos)
```bash
az functionapp config appsettings set -g $RG -n $APP_NAME --settings \
  FUNCTIONS_WORKER_RUNTIME=python \
  PYTHON_VERSION=3.11 \
  SCM_DO_BUILD_DURING_DEPLOYMENT=true
```

7) Cosmos DB (create or use existing)
+- If you already have a Cosmos account, get endpoint & key and set settings below.
+- To create a new Cosmos DB account (NoSQL):
```bash
COSMOS_ACCOUNT_NAME=<unique-cosmos-name>
az cosmosdb create -n $COSMOS_ACCOUNT_NAME -g $RG --locations regionName=$LOCATION isZoneRedundant=False --kind MongoDB
```
Note: if you prefer the SQL (Core) API use `--kind GlobalDocumentDB`.

Create database & container (SQL/Core example):
```bash
az cosmosdb sql database create -g $RG -a $COSMOS_ACCOUNT_NAME -n babycry
az cosmosdb sql container create -g $RG -a $COSMOS_ACCOUNT_NAME -d babycry -n babycry --partition-key-path /storage
```
Get endpoint & primary key:
```bash
COSMOS_ENDPOINT=$(az cosmosdb show -n $COSMOS_ACCOUNT_NAME -g $RG --query documentEndpoint -o tsv)
COSMOS_KEY=$(az cosmosdb keys list -n $COSMOS_ACCOUNT_NAME -g $RG --query primaryMasterKey -o tsv)
```

Set these on the Function App:
```bash
az functionapp config appsettings set -g $RG -n $APP_NAME --settings \
  COSMOS_ENDPOINT="$COSMOS_ENDPOINT" \
  COSMOS_KEY="$COSMOS_KEY" \
  COSMOS_DATABASE="babycry" \
  COSMOS_CONTAINER="babycry"
```

8) Model handling (recommended: upload to Blob Storage and let function download on cold start)

+- Create a blob container and upload the model (example below assumes the storage account created earlier):
```bash
az storage container create --account-name $STORAGE_NAME -n models
az storage blob upload --account-name $STORAGE_NAME -c models -f "./model_tf_efficientnetv2_s_fold4.pth" -n model_tf_efficientnetv2_s_fold4.pth
```

+- Generate a SAS (or use a managed identity to download securely). Short example: generate an account-level SAS valid 1 day (replace with safer approach for production):
```bash
EXPIRY=$(date -u -d "+1 day" '+%Y-%m-%dT%H:%MZ')  # on Windows use PowerShell Get-Date
SAS=$(az storage blob generate-sas --account-name $STORAGE_NAME -c models -n model_tf_efficientnetv2_s_fold4.pth --permissions r --expiry $EXPIRY -o tsv)
MODEL_BLOB_URL="https://${STORAGE_NAME}.blob.core.windows.net/models/model_tf_efficientnetv2_s_fold4.pth?$SAS"
```

Set `MODEL_BLOB_URL` as an app setting so `function_app.py` can download it at startup:
```bash
az functionapp config appsettings set -g $RG -n $APP_NAME --settings MODEL_BLOB_URL="$MODEL_BLOB_URL"
```

9) Deploy (push code and let Azure build dependencies remotely)

From repo root (`azure-deployment`):
```bash
func azure functionapp publish $APP_NAME --build remote
```

This will:
+- Upload your app to Azure
+- Kudu will run a remote build that installs packages from `requirements.txt` into the Function App

Troubleshooting builds with PyTorch
+- PyTorch wheels are large; the `requirements.txt` uses the CPU wheel via the `--find-links` line. If remote build fails to fetch/install the wheel, two options:
  - Use the Azure CLI to upload a prebuilt package (zip) that already contains the wheel in `.python_packages` (advanced).
  - Use a Premium App Service plan or deployment from a Linux machine that can install the wheel, or use the container option (not requested).

10) Post-deploy verification
```bash
# Check functions
az functionapp show -n $APP_NAME -g $RG --query defaultHostName -o tsv
# Test endpoints
curl -X POST "https://$APP_NAME.azurewebsites.net/api/publish" -H "Content-Type: application/json" -d '{"key":"test","payload":{"hello":"world"}}'
curl "https://$APP_NAME.azurewebsites.net/api/inbox?key=test"
curl "https://$APP_NAME.azurewebsites.net/api/consume?key=test"
```

Security & production notes
+- Move secrets to Key Vault or use Managed Identity for storage access where feasible.
+- For production latency and high memory/CPU needs (PyTorch inference), use a Premium plan (Linux) with more memory and "Always On".

Local testing notes
+- Use `func start` to run functions locally and `python -m http.server` from the `static` folder to serve the UI for testing.
+- Keep `local.settings.json` for local testing only; do NOT commit it with real keys.

If you want, I can also:
+- Add a small startup helper in `function_app.py` to download `MODEL_BLOB_URL` during cold start when the model file is missing, or
+- Add an automated `deploy.ps1` that runs the exact commands above (I can update or create it for you).

See also: `azure-deployment/README.md` for more developer notes.
