# Azure version: Function + Azure SQL + static website

Use this when a client needs the data in Azure SQL (for their own apps or Power BI) and wants
it all in their tenant. For a public map only, the GitHub version in the repo root is simpler.

Files:
```
function_app.py, district_offices.py   timer function: load SQL nightly, then publish the page
site/index.html                        page the function uploads ($web container)
requirements.txt, host.json            Functions project files
local.settings.sample.json             copy to local.settings.json for `func start`
district_offices.sql                   tables, stage tables, MERGE procs, read proc
web/                                   Razor Pages handler + Leaflet layer for an ASP.NET site
```

## Deploy from Azure Cloud Shell (PowerShell)

Upload this `azure` folder to Cloud Shell (or `git clone` the repo), then run the blocks in order.
Skip any resource you already have and set its name in step 1.

```powershell
# 1. names (storage + SQL names must be globally unique, lowercase)
$loc="centralus"; $rg="rg-congress"; $db="congress"
$sql="congress-sql-$(Get-Random -Max 9999)"; $fnSa="congressfn$(Get-Random -Max 9999)"
$webSa="congressweb$(Get-Random -Max 9999)"; $fn="congress-func-$(Get-Random -Max 9999)"
$me=az ad signed-in-user show --query id -o tsv; $meUpn=az ad signed-in-user show --query userPrincipalName -o tsv
"$sql $fnSa $webSa $fn"    # write these down

# 2. resource group
az group create -n $rg -l $loc

# 3. Azure SQL, Entra-only auth, serverless
az sql server create -n $sql -g $rg -l $loc --enable-ad-only-auth --external-admin-principal-type User --external-admin-name $meUpn --external-admin-sid $me
az sql db create -n $db -s $sql -g $rg --edition GeneralPurpose --compute-model Serverless --family Gen5 --capacity 1 --auto-pause-delay 60 --backup-storage-redundancy Local
az sql server firewall-rule create -s $sql -g $rg -n AllowAzure --start-ip-address 0.0.0.0 --end-ip-address 0.0.0.0
$ip=(Invoke-RestMethod https://api.ipify.org); az sql server firewall-rule create -s $sql -g $rg -n CloudShell --start-ip-address $ip --end-ip-address $ip

# 4. Function App (Flex Consumption) with a managed identity
az storage account create -n $fnSa -g $rg -l $loc --sku Standard_LRS --allow-blob-public-access false
az functionapp create -n $fn -g $rg --storage-account $fnSa --flexconsumption-location $loc --runtime python --runtime-version 3.11
az functionapp identity assign -n $fn -g $rg
$mi=az functionapp identity show -n $fn -g $rg --query principalId -o tsv

# 5. public website storage, Function can write to it
az storage account create -n $webSa -g $rg -l $loc --sku Standard_LRS --kind StorageV2 --allow-blob-public-access false
az storage blob service-properties update --account-name $webSa --static-website --index-document index.html
$webId=az storage account show -n $webSa -g $rg --query id -o tsv
az role assignment create --assignee-object-id $mi --assignee-principal-type ServicePrincipal --role "Storage Blob Data Contributor" --scope $webId

# 6. SQL objects + Function's database user
$tok=az account get-access-token --resource https://database.windows.net/ --query accessToken -o tsv; $srv="$sql.database.windows.net"
Invoke-Sqlcmd -ServerInstance $srv -Database $db -AccessToken $tok -InputFile ./district_offices.sql
Invoke-Sqlcmd -ServerInstance $srv -Database $db -AccessToken $tok -Query @"
CREATE USER [$fn] FROM EXTERNAL PROVIDER;
ALTER ROLE db_datareader ADD MEMBER [$fn]; ALTER ROLE db_datawriter ADD MEMBER [$fn];
GRANT EXECUTE ON SCHEMA::dbo TO [$fn];
GRANT ALTER ON dbo.DistrictOffice_Stage TO [$fn]; GRANT ALTER ON dbo.LegislatorCurrent_Stage TO [$fn];
"@

# 7. settings (no passwords: the Function signs in as its managed identity)
$conn="Driver={ODBC Driver 18 for SQL Server};Server=tcp:$srv,1433;Database=$db;Encrypt=yes;TrustServerCertificate=no;Authentication=ActiveDirectoryMsi"
az functionapp config appsettings set -n $fn -g $rg --settings "SQL_CONNECTION_STRING=$conn" "PUBLIC_SITE_ACCOUNT_URL=https://$webSa.blob.core.windows.net"

# 8. deploy the code (from this folder)
func azure functionapp publish $fn --python

# 9. run once now
$h=az functionapp show -n $fn -g $rg --query defaultHostName -o tsv; $k=az functionapp keys list -n $fn -g $rg --query masterKey -o tsv
Invoke-RestMethod -Method Post -Uri "https://$h/admin/functions/load_district_offices" -Headers @{"x-functions-key"=$k} -ContentType "application/json" -Body "{}"

# 10. check
Invoke-Sqlcmd -ServerInstance $srv -Database $db -AccessToken $tok -Query "select count(*) offices from dbo.DistrictOffice"
az storage account show -n $webSa -g $rg --query primaryEndpoints.web -o tsv   # public URL
```

| Error contains | Likely cause | Fix |
|---|---|---|
| `403` / `AuthorizationPermissionMismatch` | storage role not applied yet | wait 5 minutes, rerun step 9 |
| `Login failed for user '<token-identified principal>'` | step 6 user missing or name mismatch | rerun the CREATE USER block |
| `Cannot open server` | firewall | rerun the AllowAzure rule |
| `Can't open lib 'ODBC Driver 18'` | driver not on the image | switch to a driver-free SQL client |

The commands follow current Azure CLI docs but haven't been run end to end yet: expect a fix or two on the first pass.
