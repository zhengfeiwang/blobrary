#!/usr/bin/env bash
# Provision the blobrary hosting stack: one resource group with a storage
# account that has static website hosting and automatic artifact cleanup.
set -euo pipefail

RESOURCE_GROUP="${RESOURCE_GROUP:-blobrary-rg}"
LOCATION="${LOCATION:-eastasia}"
STORAGE_ACCOUNT="${STORAGE_ACCOUNT:-}"
ARTIFACT_TTL_DAYS="${ARTIFACT_TTL_DAYS:-30}"
ENV_FILE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/blobrary.env"

command -v az >/dev/null 2>&1 || {
  echo "error: azure-cli not found. Install it (brew install azure-cli), then: az login" >&2
  exit 1
}

# Re-running against an existing deployment must never spin up a second
# account: reuse the one recorded in blobrary.env.
if [ -z "$STORAGE_ACCOUNT" ] && [ -f "$ENV_FILE" ]; then
  STORAGE_ACCOUNT=$(grep '^STORAGE_ACCOUNT=' "$ENV_FILE" | cut -d= -f2 || true)
  [ -n "$STORAGE_ACCOUNT" ] && echo "Reusing existing storage account: $STORAGE_ACCOUNT"
fi

echo "Subscription: $(az account show --query '[name, id]' -o tsv | paste -sd' ' -)"

az group create --name "$RESOURCE_GROUP" --location "$LOCATION" --output none
echo "Resource group ready: $RESOURCE_GROUP ($LOCATION)"

if [ -z "$STORAGE_ACCOUNT" ]; then
  for _ in $(seq 1 10); do
    candidate="blobrary$(od -An -tx1 -N4 /dev/urandom | tr -d ' \n')"
    if [ "$(az storage account check-name --name "$candidate" --query nameAvailable -o tsv)" = "true" ]; then
      STORAGE_ACCOUNT="$candidate"
      break
    fi
  done
fi
[ -n "$STORAGE_ACCOUNT" ] || {
  echo "error: could not find a free storage account name; pass STORAGE_ACCOUNT=<name>" >&2
  exit 1
}

az storage account create \
  --name "$STORAGE_ACCOUNT" \
  --resource-group "$RESOURCE_GROUP" \
  --location "$LOCATION" \
  --sku Standard_LRS \
  --kind StorageV2 \
  --min-tls-version TLS1_2 \
  --allow-blob-public-access false \
  --output none
echo "Storage account ready: $STORAGE_ACCOUNT"

# Data-plane access is not implied by resource-management permissions: grant
# the signed-in user blob read/write on this account only (idempotent).
SCOPE="/subscriptions/$(az account show --query id -o tsv)/resourceGroups/$RESOURCE_GROUP/providers/Microsoft.Storage/storageAccounts/$STORAGE_ACCOUNT"
PRINCIPAL_ID=$(az ad signed-in-user show --query id -o tsv)
if ! az role assignment list --assignee "$PRINCIPAL_ID" --scope "$SCOPE" \
    --query "[?roleDefinitionName=='Storage Blob Data Contributor']" -o tsv | grep -q .; then
  az role assignment create \
    --assignee "$PRINCIPAL_ID" \
    --role "Storage Blob Data Contributor" \
    --scope "$SCOPE" \
    --output none
  echo "Granted Storage Blob Data Contributor (Azure may need a few minutes to propagate)"
fi

# Blob-level public access stays disabled; the static website endpoint serves
# the $web container on its own regardless (public-by-obscurity URLs).
az storage blob service-properties update \
  --account-name "$STORAGE_ACCOUNT" \
  --auth-mode login \
  --static-website \
  --index-document index.html \
  --404-document 404.html \
  --output none
echo "Static website enabled"

POLICY=$(cat <<EOF
{
  "rules": [
    {
      "name": "delete-old-artifacts",
      "enabled": true,
      "type": "Lifecycle",
      "definition": {
        "filters": {
          "blobTypes": ["blockBlob"],
          "prefixMatch": ["\$web/a/"]
        },
        "actions": {
          "baseBlob": { "delete": { "daysAfterModificationGreaterThan": $ARTIFACT_TTL_DAYS } }
        }
      }
    }
  ]
}
EOF
)
az storage account management-policy create \
  --account-name "$STORAGE_ACCOUNT" \
  --resource-group "$RESOURCE_GROUP" \
  --policy "$POLICY" \
  --output none
echo "Lifecycle policy set: artifacts under a/ auto-delete after $ARTIFACT_TTL_DAYS days"

ENDPOINT=$(az storage account show \
  --name "$STORAGE_ACCOUNT" \
  --resource-group "$RESOURCE_GROUP" \
  --query primaryEndpoints.web -o tsv)

cat > "$ENV_FILE" <<EOF
STORAGE_ACCOUNT=$STORAGE_ACCOUNT
RESOURCE_GROUP=$RESOURCE_GROUP
ENDPOINT=$ENDPOINT
EOF
chmod 600 "$ENV_FILE"

echo
echo "Done. Artifacts will be served from: ${ENDPOINT}a/<slug>/"
echo "Config written to $ENV_FILE (gitignored)"
