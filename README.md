# Azure Functions Deployment - Baby Cry Classifier

This folder contains a complete Azure Functions deployment for the Baby Cry Classifier with web interface.

## 📁 Structure

```
azure-deployment/
├── function_app.py              # Main Azure Functions code
├── requirements.txt             # Python dependencies
├── host.json                    # Function app configuration
├── local.settings.json          # Local development settings
├── static/
│   └── index.html              # Web UI (auto-detects API URL)
├── model_tf_efficientnetv2_s_fold4.pth  # Your trained model (COPY THIS!)
└── README.md                   # This file
```

## 🚀 Quick Deployment Guide

### Prerequisites

1. **Azure Account** - [Sign up for free](https://azure.microsoft.com/free/)
2. **Azure CLI** - [Install](https://docs.microsoft.com/cli/azure/install-azure-cli)
3. **Azure Functions Core Tools** - [Install](https://docs.microsoft.com/azure/azure-functions/functions-run-local)
4. **Python 3.9-3.11** installed locally

### Step 1: Copy Your Model

```powershell
# Copy the model file to this folder
Copy-Item "..\model_tf_efficientnetv2_s_fold4.pth" -Destination "."
```

Verify the model file is in the `azure-deployment` folder!

### Step 2: Test Locally (Optional but Recommended)

```powershell
# Navigate to azure-deployment folder
cd azure-deployment

# Create virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Start local Functions runtime
func start
```


Open http://localhost:7071 in your browser to test locally.

### Step 3: Deploy to Azure

```powershell
# Login to Azure
az login

# Create a resource group (one-time)
az group create --name BabyCryRG --location eastus

# Create a storage account (required for Functions)
az storage account create --name babycrystore123 --resource-group BabyCryRG --location eastus --sku Standard_LRS

# Create Function App (Linux, Python 3.11)
az functionapp create `
  --resource-group BabyCryRG `
  --consumption-plan-location southindia `
  --runtime python `
  --runtime-version 3.11 `
  --functions-version 4 `
  --name babycry-classifier `
  --storage-account babycrystore123 `
  --os-type Linux

# Deploy the function
func azure functionapp publish babycry-classifier
```

**Important**: Replace `babycry-classifier` and `babycrystore123` with unique names.

### Step 4: Configure Function App Settings

After deployment, increase timeout and memory:

```powershell
# Set longer timeout (max 10 min on Consumption plan)
az functionapp config appsettings set `
  --name babycry-classifier `
  --resource-group BabyCryRG `
  --settings "FUNCTIONS_WORKER_RUNTIME_VERSION=3.11" "WEBSITE_TIME_ZONE=UTC"
```

For better performance, upgrade to **Premium Plan** (recommended for ML models):

```powershell
# Create Premium Plan
az functionapp plan create `
  --resource-group BabyCryRG `
  --name BabyCryPremium `
  --location eastus `
  --sku EP1 `
  --is-linux

# Update Function App to use Premium Plan
az functionapp update `
  --name babycry-classifier `
  --resource-group BabyCryRG `
  --plan BabyCryPremium
```

### Step 5: Access Your Deployed App

Your app will be available at:
```
https://babycry-classifier.azurewebsites.net
```

The web interface auto-detects the API URL, so it works both locally and on Azure!

## 📊 Monitoring

View logs in Azure Portal:
1. Go to your Function App
2. Click "Functions" → "predict"
3. Click "Monitor" to see execution logs

Or use Azure CLI:
```powershell
func azure functionapp logstream babycry-classifier
```

## 🔧 Troubleshooting

### Issue: Model file too large (> 250MB)

**Solution 1: Use Azure Blob Storage** (Recommended)

1. Upload model to Azure Blob Storage
2. Get SAS URL
3. Update `function_app.py` model loading code to download from blob

**Solution 2: Use Premium or Dedicated Plan**

Premium plans support larger files and better performance for ML workloads.

### Issue: Cold start timeout

**Solution**: Use Premium Plan with "Always On" or pre-warmed instances:
```powershell
az functionapp config appsettings set `
  --name babycry-classifier `
  --resource-group BabyCryRG `
  --settings "WEBSITE_ENABLE_SYNC_UPDATE_SITE=true"
```

### Issue: Out of memory

**Solution**: Upgrade to Premium Plan (EP2 or EP3) with more memory:
```powershell
az functionapp plan update `
  --name BabyCryPremium `
  --resource-group BabyCryRG `
  --sku EP2
```

## 💰 Cost Estimates

- **Consumption Plan**: ~$0.20/million executions + compute time (FREE tier: 1M free)
- **Premium EP1**: ~$150/month (better for ML, includes "Always On")
- **Storage**: ~$0.02/GB/month

## 🔐 Security (Optional)

Add authentication:

```powershell
# Enable App Service Authentication
az functionapp auth update `
  --name babycry-classifier `
  --resource-group BabyCryRG `
  --enabled true `
  --action LoginWithAzureActiveDirectory
```

Or use Function Keys:
- In Azure Portal → Function App → "Function Keys"
- Add `?code=YOUR_KEY` to API requests

## 📝 Local Development

```powershell
# Install dependencies
pip install -r requirements.txt

# Run locally
func start

# Test with curl
curl -X POST http://localhost:7071/api/predict -F "file=@test.wav"
```

## 🌐 Custom Domain (Optional)

Add custom domain in Azure Portal:
1. Go to Function App → "Custom domains"
2. Add your domain
3. Configure DNS CNAME record

## 📚 Additional Resources

- [Azure Functions Python Guide](https://docs.microsoft.com/azure/azure-functions/functions-reference-python)
- [Deploy with VS Code](https://docs.microsoft.com/azure/azure-functions/create-first-function-vs-code-python)
- [Best Practices](https://docs.microsoft.com/azure/azure-functions/functions-best-practices)
