# Quick Deploy Script for Azure Functions
# Run this after copying your model file to azure-deployment folder

Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "Baby Cry Classifier - Azure Functions Deployment" -ForegroundColor Cyan
Write-Host "======================================================================" -ForegroundColor Cyan

# Check if model exists
if (-not (Test-Path "model_tf_efficientnetv2_s_fold4.pth")) {
    Write-Host "`nError: Model file not found!" -ForegroundColor Red
    Write-Host "Please copy the model file to this directory first:" -ForegroundColor Yellow
    Write-Host "  Copy-Item '..\model_tf_efficientnetv2_s_fold4.pth' -Destination '.'" -ForegroundColor Yellow
    exit 1
}

Write-Host "`n✓ Model file found" -ForegroundColor Green

# Prompt for Function App name
$appName = Read-Host "`nEnter a unique name for your Function App (lowercase, no spaces)"
if ([string]::IsNullOrWhiteSpace($appName)) {
    Write-Host "Error: App name is required" -ForegroundColor Red
    exit 1
}

$resourceGroup = "BabyCryRG"
$storageAccount = "${appName}store"
$location = "southindia"

Write-Host "`nConfiguration:" -ForegroundColor Cyan
Write-Host "  App Name: $appName"
Write-Host "  Resource Group: $resourceGroup"
Write-Host "  Storage: $storageAccount"
Write-Host "  Location: $location"
Write-Host ""

$confirm = Read-Host "Continue with deployment? (y/n)"
if ($confirm -ne 'y') {
    Write-Host "Deployment cancelled" -ForegroundColor Yellow
    exit 0
}

Write-Host "`n[1/5] Logging in to Azure..." -ForegroundColor Cyan
az login

Write-Host "`n[2/5] Creating resource group..." -ForegroundColor Cyan
az group create --name $resourceGroup --location $location

Write-Host "`n[3/5] Creating storage account..." -ForegroundColor Cyan
az storage account create `
  --name $storageAccount `
  --resource-group $resourceGroup `
  --location $location `
  --sku Standard_LRS

Write-Host "`n[4/5] Creating Function App..." -ForegroundColor Cyan
az functionapp create `
  --resource-group $resourceGroup `
  --consumption-plan-location $location `
  --runtime python `
  --runtime-version 3.11 `
  --functions-version 4 `
  --name $appName `
  --storage-account $storageAccount `
  --os-type Linux

Write-Host "Setting recommended app settings (build on deploy)..." -ForegroundColor Cyan
az functionapp config appsettings set --resource-group $resourceGroup --name $appName --settings SCM_DO_BUILD_DURING_DEPLOYMENT=true FUNCTIONS_WORKER_RUNTIME=python PYTHON_VERSION=3.11

Write-Host "`n[5/5] Deploying function code..." -ForegroundColor Cyan
func azure functionapp publish $appName

# Optional: configure FCM after deploy
Write-Host "`nFCM configuration (optional but recommended)" -ForegroundColor Cyan
$configureFcm = Read-Host "Configure Firebase Cloud Messaging settings now? (y/n)"
if ($configureFcm -eq 'y') {
  $saPath = Read-Host "Path to Firebase service-account JSON (leave blank to skip)"
  if (-not [string]::IsNullOrWhiteSpace($saPath)) {
    if (-not (Test-Path $saPath)) {
      Write-Host "Service account file not found: $saPath" -ForegroundColor Red
    }
    else {
      $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes((Get-Content $saPath -Raw)))
      az functionapp config appsettings set --resource-group $resourceGroup --name $appName --settings FCM_SERVICE_ACCOUNT_B64=$b64
      Write-Host "✓ Set FCM_SERVICE_ACCOUNT_B64" -ForegroundColor Green
    }
  }

  $topic = Read-Host "FCM topic name to broadcast to (recommended) (leave blank to skip)"
  if (-not [string]::IsNullOrWhiteSpace($topic)) {
    az functionapp config appsettings set --resource-group $resourceGroup --name $appName --settings FCM_TOPIC=$topic FCM_ENABLED=true
    Write-Host "✓ Set FCM_TOPIC=$topic" -ForegroundColor Green
  }

  $audioSec = Read-Host "Audio duration seconds (default 10; leave blank to keep default)"
  if (-not [string]::IsNullOrWhiteSpace($audioSec)) {
    az functionapp config appsettings set --resource-group $resourceGroup --name $appName --settings AUDIO_DURATION_SEC=$audioSec
    Write-Host "✓ Set AUDIO_DURATION_SEC=$audioSec" -ForegroundColor Green
  }
}

Write-Host "`n======================================================================" -ForegroundColor Green
Write-Host "DEPLOYMENT COMPLETE!" -ForegroundColor Green
Write-Host "======================================================================" -ForegroundColor Green
Write-Host "`nYour app is available at:" -ForegroundColor Cyan
Write-Host "  https://${appName}.azurewebsites.net" -ForegroundColor Yellow
Write-Host "`nAPI endpoint:" -ForegroundColor Cyan
Write-Host "  POST https://${appName}.azurewebsites.net/api/predict" -ForegroundColor Yellow
Write-Host "`nNote: First request may take 30-60 seconds (cold start)" -ForegroundColor Yellow
Write-Host "For better performance, consider upgrading to Premium Plan" -ForegroundColor Yellow
Write-Host "======================================================================`n" -ForegroundColor Green
