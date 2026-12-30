<#
.SYNOPSIS
Puts QuantPlan on Azure Container Apps, or publishes a new version of it.

.DESCRIPTION
Builds the Docker image on this computer, pushes it to an Azure Container Registry and runs it as a container app.
Safe to run again: what exists is kept, and every run starts a new version. See deploy/README.md.
Works with Windows PowerShell 5.1.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File deploy\azure.ps1 -DryRun

.EXAMPLE
powershell -ExecutionPolicy Bypass -File deploy\azure.ps1
#>
[CmdletBinding()]
param(
    [ValidatePattern('^[A-Za-z0-9_-]{1,80}$')]
    [string]$ResourceGroup = 'quantplan-app-rg',

    # Also the first part of the web address.
    [ValidatePattern('^(?!.*--)[a-z][a-z0-9-]{0,29}[a-z0-9]$')]
    [string]$AppName = 'quantplan',

    # Such as centralindia. Empty: the first good region that the subscription allows.
    [ValidatePattern('^[a-z0-9]*$')]
    [string]$Location = '',

    # Must be unique in all of Azure. Empty: the registry in the resource group, or a new name.
    [ValidatePattern('^([a-z0-9]{5,50})?$')]
    [string]$RegistryName = '',

    # Processor cores. Azure ties the memory to it: 2 GiB for every core.
    [ValidateSet('0.5', '1.0', '1.5', '2.0')]
    [string]$Cpu = '0.5',

    # GEMMA_MODEL_OVERRIDE, such as gemma-4-31b-it. Not given: stays as it is.
    [ValidatePattern('^(gemma-[a-z0-9.-]+)?$')]
    [string]$Model = '',

    # ENABLE_THINKING. Not given: stays as it is.
    [ValidateSet('', 'true', 'false')]
    [string]$EnableThinking = '',

    # Replace the Gemini key of an app that is already on Azure.
    [switch]$ChangeKey,

    # Type the Gemini key instead of taking it from backend/.env.
    [switch]$AskKey,

    # Only show the steps of a first deployment. Changes nothing and does not contact Azure.
    [switch]$DryRun
)

Set-StrictMode -Version 2.0
# Not 'Stop': PowerShell 5.1 would then treat ordinary messages of az and docker as errors.
# Every native command goes through Invoke-Tool or Read-Az, which check the exit code.
$ErrorActionPreference = 'Continue'

$Root = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $Root 'backend\.env'
$Port = 8000
$SecretName = 'gemini-api-key'
$EnvironmentName = "$AppName-env"
$IdentityName = "$AppName-pull"
$Memory = ([double]::Parse($Cpu, [Globalization.CultureInfo]::InvariantCulture) * 2).ToString('0.0', [Globalization.CultureInfo]::InvariantCulture) + 'Gi'
$Tag = Get-Date -Format 'yyyyMMdd-HHmmss'
$Suffix = "v$Tag"
# Nearest to India first. Only used when no -Location is given.
$PreferredRegions = 'centralindia', 'southindia', 'indiasouthcentral', 'southeastasia', 'japaneast', 'indonesiacentral', 'uaenorth', 'westeurope', 'northeurope', 'eastus'

# Hong Kong. Google refuses Gemini API calls from there: "User location is not supported for the API use."
$BlockedRegions = @('eastasia')

function Write-Step([string]$Text) {
    Write-Host ''
    Write-Host "== $Text" -ForegroundColor Cyan
}

function Write-Note([string]$Text) {
    Write-Host "   $Text" -ForegroundColor Yellow
}

# Runs a command that changes something. In a dry run it is only shown.
function Invoke-Tool([string]$Tool, [string[]]$Arguments, [string]$Problem) {
    if ($DryRun) {
        $shown = $Arguments | ForEach-Object { if ($_ -match '\s') { "`"$_`"" } else { $_ } }
        Write-Host "   $Tool $($shown -join ' ')"
        return
    }
    & $Tool @Arguments | Out-Host
    if ($LASTEXITCODE -ne 0) { throw $Problem }
}

# Asks Azure something, and returns the answer as objects. Never used in a dry run.
function Read-Az([string[]]$Arguments, [string]$Problem) {
    $text = & az @Arguments --output json
    if ($LASTEXITCODE -ne 0) { throw $Problem }
    # The second pipe is needed: PowerShell 5.1 passes a JSON list on as one object.
    if ($text) { ($text -join "`n") | ConvertFrom-Json | ForEach-Object { $_ } }
}

# A property that may be missing, without an error in strict mode.
function Get-Value($Object, [string]$Path) {
    foreach ($name in $Path.Split('.')) {
        if ($null -eq $Object -or -not $Object.PSObject.Properties[$name]) { return $null }
        $Object = $Object.$name
    }
    return $Object
}

function Assert-Ready {
    Write-Step 'Checking this computer'
    $missing = @()

    if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
        $missing += 'The Azure CLI (az) is not installed. Run: winget install --exact --id Microsoft.AzureCLI   Then open a new terminal.'
    }
    elseif (-not $DryRun) {
        & az account get-access-token --output none 2>$null
        if ($LASTEXITCODE -ne 0) { $missing += 'You are not signed in to Azure, or the sign-in has expired. Run: az login' }
    }

    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        $missing += 'Docker is not installed. Install Docker Desktop: https://docs.docker.com/desktop/setup/install/windows-install/'
    }
    else {
        & docker info --format '{{.ServerVersion}}' 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) { $missing += 'Docker is not running. Start Docker Desktop and wait until it says that the engine is running.' }
    }

    if ($missing.Count -eq 0) { Write-Host '   Everything is ready.'; return }
    if ($DryRun) {
        $missing | ForEach-Object { Write-Note "To do before the real run: $_" }
        return
    }
    throw ($missing -join [Environment]::NewLine)
}

function Register-Providers {
    Write-Step 'Switching on the Azure services (only slow the first time)'
    foreach ($namespace in 'Microsoft.App', 'Microsoft.ContainerRegistry', 'Microsoft.ManagedIdentity') {
        if (-not $DryRun) {
            $provider = Read-Az @('provider', 'show', '--namespace', $namespace) "Azure could not look up $namespace."
            if ($provider.registrationState -eq 'Registered') { Write-Host "   $namespace is on."; continue }
        }
        Invoke-Tool az @('provider', 'register', '--namespace', $namespace, '--wait') "$namespace could not be registered."
    }
}

# The regions that a policy on the subscription allows. Empty when there is no such policy, or it can't be read.
function Get-AllowedRegions {
    try { $assignments = @(Read-Az @('policy', 'assignment', 'list', '--disable-scope-strict-match') 'no answer') }
    catch { Write-Note 'The region policy could not be read. If a step fails with RequestDisallowedByAzure, see deploy/README.md.'; return }
    $allowed = $null
    foreach ($assignment in $assignments) {
        foreach ($name in 'listOfAllowedLocations', 'allowedLocations') {
            $list = Get-Value $assignment "parameters.$name.value"
            if (-not $list) { continue }
            $list = @($list | ForEach-Object { $_.ToLowerInvariant().Replace(' ', '') })
            if ($null -eq $allowed) { $allowed = $list } else { $allowed = @($allowed | Where-Object { $list -contains $_ }) }
        }
    }
    return $allowed
}

function Select-Region([string]$GroupRegion) {
    $allowed = @(Get-AllowedRegions | Where-Object { $_ })
    if ($allowed.Count) { Write-Host "   Your subscription allows: $($allowed -join ', ')" }

    $app = Read-Az @('provider', 'show', '--namespace', 'Microsoft.App') 'Azure could not look up Microsoft.App.'
    $type = $app.resourceTypes | Where-Object { $_.resourceType -eq 'managedEnvironments' }
    $offered = @($type.locations | ForEach-Object { $_.ToLowerInvariant().Replace(' ', '') })
    $usable = @($offered | Where-Object { $BlockedRegions -notcontains $_ -and (-not $allowed.Count -or $allowed -contains $_) })
    if (-not $usable.Count) { throw 'Container Apps is not offered in any region that your subscription allows and Gemini supports. See deploy/README.md.' }

    if ($Location) {
        if ($usable -notcontains $Location) { throw "You can't use $Location. Choose one of these with -Location: $($usable -join ', ')" }
        return $Location
    }
    foreach ($region in @($GroupRegion) + $PreferredRegions + $usable) {
        if ($region -and $usable -contains $region) { return $region }
    }
}

# A registry name must be unique in all of Azure. The same subscription always gets the same name.
function Get-DefaultRegistryName {
    $account = Read-Az @('account', 'show') 'The subscription could not be read. Run: az login'
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $hash = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes("$($account.id)/$ResourceGroup")) } finally { $sha.Dispose() }
    return 'quantplan' + ([BitConverter]::ToString($hash, 0, 4).Replace('-', '').ToLowerInvariant())
}

# The key, never shown: from backend/.env, or typed.
function Get-GeminiKey {
    $key = ''
    if (-not $AskKey -and (Test-Path -LiteralPath $EnvFile)) {
        foreach ($line in [IO.File]::ReadAllLines($EnvFile)) {
            if ($line -match '^\s*(?:export\s+)?GEMINI_API_KEY\s*=\s*(.*)$') {
                $key = ($Matches[1] -replace '\s+#.*$', '').Trim().Trim('"', "'")
            }
        }
        if ($key -eq 'your-key-here') { $key = '' }
        if ($key) { Write-Host '   Using the key from backend/.env. It is not shown.' }
    }
    if (-not $key) {
        $typed = Read-Host '   Paste your Gemini API key (it stays hidden)' -AsSecureString
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($typed)
        try { $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer).Trim() }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
    }
    if ($key -notmatch '^[A-Za-z0-9_.-]{20,}$') { throw 'That does not look like a Gemini API key. Nothing was sent. Copy it again from https://aistudio.google.com/apikey' }
    return $key
}

# Gives the script block an argument for --secrets. az reads the key from a temporary file outside the project, so it
# is never part of a command line. The file is deleted straight away.
function Use-Secret([scriptblock]$Action) {
    if ($DryRun) { & $Action "$SecretName=<hidden>"; return }
    $key = Get-GeminiKey
    $file = Join-Path ([IO.Path]::GetTempPath()) ([IO.Path]::GetRandomFileName())
    try {
        [IO.File]::WriteAllText($file, "$SecretName=$key", (New-Object Text.UTF8Encoding $false))
        & $Action "@$file"
    }
    finally {
        $key = $null
        if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file -Force -Confirm:$false }
    }
}

function Wait-Ready([string]$Image) {
    Write-Step 'Waiting until the new version runs'
    $deadline = (Get-Date).AddMinutes(6)
    do {
        $app = Read-Az @('containerapp', 'show', '--name', $AppName, '--resource-group', $ResourceGroup) 'The app could not be read.'
        # Azure can name the first version itself and leave "latest ready" empty, so look for the version with this image.
        $revisions = @(Read-Az @('containerapp', 'revision', 'list', '--name', $AppName, '--resource-group', $ResourceGroup) 'The versions could not be read.')
        $running = $revisions | Where-Object {
            $_.properties.active -and $_.properties.healthState -eq 'Healthy' -and "$($_.properties.runningState)" -like 'Running*' -and
            $_.properties.template.containers[0].image -eq $Image
        }
        if ($running) {
            $scale = $app.properties.template.scale
            if ($scale.minReplicas -ne 1 -or $scale.maxReplicas -ne 1 -or $app.properties.configuration.activeRevisionsMode -ne 'Single') {
                throw 'The app runs, but not as exactly one copy. Drawings can get lost. Run this script again.'
            }
            return $app.properties.configuration.ingress.fqdn
        }
        Start-Sleep -Seconds 10
    } while ((Get-Date) -lt $deadline)
    throw "The new version did not start. If there was an earlier version, it keeps running. See why with:
  az containerapp logs show --name $AppName --resource-group $ResourceGroup --type system --tail 100
  az containerapp logs show --name $AppName --resource-group $ResourceGroup --tail 100"
}

function Test-Health([string]$Url) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    for ($attempt = 1; $attempt -le 12; $attempt++) {
        try {
            $answer = Invoke-RestMethod -Uri "$Url/health" -TimeoutSec 15 -ErrorAction Stop
            if ($answer.ok) { return $answer.model }
        }
        catch { Write-Host "   No answer yet: $($_.Exception.Message)" }
        Start-Sleep -Seconds 10
    }
    throw "$Url/health does not answer. See deploy/README.md, 'See the logs'."
}

function Publish-App {
    if ($DryRun) { Write-Note 'DRY RUN: nothing is changed. These are the steps of a first deployment.' }
    Assert-Ready

    if (-not $DryRun) {
        $account = Read-Az @('account', 'show') 'The subscription could not be read. Run: az login'
        Write-Host "   Subscription: $($account.name)"
        if ($account.state -ne 'Enabled') { throw "This subscription is '$($account.state)'. The student credit may be used up. Check it in the portal, under Education." }
    }

    Register-Providers

    Write-Step 'Choosing the region and the resource group'
    $groupRegion = ''
    if ($DryRun) {
        $region = $(if ($Location) { $Location } else { 'centralindia' })
        if (-not $Location) { Write-Note 'The real run looks up which regions your subscription allows, and may choose another one.' }
    }
    else {
        $group = Read-Az @('group', 'list') 'The resource groups could not be read.' | Where-Object { $_.name -eq $ResourceGroup }
        if ($group) { $groupRegion = $group.location }
        $region = Select-Region $groupRegion
        Write-Host "   Region: $region"
    }
    if (-not $groupRegion) {
        Invoke-Tool az @('group', 'create', '--name', $ResourceGroup, '--location', $region, '--output', 'none') 'The resource group could not be created.'
    }

    Write-Step 'Registry for the image'
    $registry = $null
    $registryName = $RegistryName
    if ($DryRun) {
        if (-not $registryName) { $registryName = 'quantplan00000000'; Write-Note 'The real run makes a name that is unique to your subscription.' }
    }
    else {
        $registries = @(Read-Az @('acr', 'list', '--resource-group', $ResourceGroup) 'The registries could not be read.')
        if (-not $registryName -and $registries.Count) { $registryName = $registries[0].name }
        if (-not $registryName) { $registryName = Get-DefaultRegistryName }
        $registry = $registries | Where-Object { $_.name -eq $registryName }
    }
    if (-not $registry) {
        Invoke-Tool az @('acr', 'create', '--name', $registryName, '--resource-group', $ResourceGroup, '--location', $region, '--sku', 'Basic', '--output', 'none') "The registry $registryName could not be created. If the name is taken, choose another with -RegistryName."
        if (-not $DryRun) {
            $registry = Read-Az @('acr', 'show', '--name', $registryName, '--resource-group', $ResourceGroup) 'The registry could not be read.'
        }
    }
    $server = $(if ($DryRun) { "$registryName.azurecr.io" } else { $registry.loginServer })
    $image = "$server/quantplan:$Tag"
    Write-Host "   Image: $image"

    Write-Step 'Building the image on this computer and pushing it'
    # linux/amd64 is the only kind that Container Apps runs.
    Invoke-Tool docker @('build', '--platform', 'linux/amd64', '--tag', $image, $Root) 'The image could not be built. The reason is in the lines above.'
    Invoke-Tool az @('acr', 'login', '--name', $registryName) 'Docker could not sign in to the registry.'
    Invoke-Tool docker @('push', $image) 'The image could not be pushed. Check the internet connection and run the script again.'

    Write-Step 'Permission for the app to fetch the image'
    $identity = $null
    if (-not $DryRun) {
        $identity = Read-Az @('identity', 'list', '--resource-group', $ResourceGroup) 'The identities could not be read.' | Where-Object { $_.name -eq $IdentityName }
    }
    $newIdentity = -not $identity
    if ($newIdentity) {
        Invoke-Tool az @('identity', 'create', '--name', $IdentityName, '--resource-group', $ResourceGroup, '--location', $region, '--output', 'none') 'The identity could not be created.'
        if (-not $DryRun) {
            $identity = Read-Az @('identity', 'show', '--name', $IdentityName, '--resource-group', $ResourceGroup) 'The identity could not be read.'
        }
    }
    $identityId = $(if ($DryRun) { '<identity id>' } else { $identity.id })
    $principalId = $(if ($DryRun) { '<identity principal id>' } else { $identity.principalId })
    $registryId = $(if ($DryRun) { '<registry id>' } else { $registry.id })
    # Azure CLI answers with the existing assignment when there is one.
    Invoke-Tool az @('role', 'assignment', 'create', '--assignee-object-id', $principalId, '--assignee-principal-type', 'ServicePrincipal', '--role', 'AcrPull', '--scope', $registryId, '--output', 'none') 'The app could not be given permission to fetch the image. You need the Owner role on the subscription.'
    if ($newIdentity -and -not $DryRun) {
        Write-Host '   Waiting a minute until Azure knows the new permission everywhere.'
        Start-Sleep -Seconds 60
    }

    Write-Step 'Container Apps environment'
    $environment = $null
    if (-not $DryRun) {
        $environments = @(Read-Az @('containerapp', 'env', 'list') 'The environments could not be read.')
        $environment = $environments | Where-Object { $_.name -eq $EnvironmentName -and $_.resourceGroup -eq $ResourceGroup }
        if (-not $environment -and $environments.Count) {
            Write-Note "There is already an environment: $(($environments | ForEach-Object { $_.name }) -join ', '). Student subscriptions often allow only one."
        }
    }
    if ($environment) {
        $state = $environment.properties.provisioningState
        if ($state -ne 'Succeeded') { throw "$EnvironmentName is not usable: its state is '$state'. Wait a few minutes, or delete it: az containerapp env delete --name $EnvironmentName --resource-group $ResourceGroup" }
        Write-Host "   $EnvironmentName exists."
    }
    else {
        Invoke-Tool az @('containerapp', 'env', 'create', '--name', $EnvironmentName, '--resource-group', $ResourceGroup, '--location', $region, '--logs-destination', 'none', '--output', 'none') 'The environment could not be created. See "Common errors" in deploy/README.md.'
    }

    $app = $null
    if (-not $DryRun) {
        $app = Read-Az @('containerapp', 'list', '--resource-group', $ResourceGroup) 'The apps could not be read.' | Where-Object { $_.name -eq $AppName }
    }
    $settings = @("GEMINI_API_KEY=secretref:$SecretName")
    if ($Model) { $settings += "GEMMA_MODEL_OVERRIDE=$Model" }
    if ($EnableThinking) { $settings += "ENABLE_THINKING=$EnableThinking" }
    # Exactly one copy, always on: jobs, caches and previews are in its memory.
    $size = @('--cpu', $Cpu, '--memory', $Memory, '--min-replicas', '1', '--max-replicas', '1', '--revision-suffix', $Suffix, '--output', 'none')
    $target = @('--name', $AppName, '--resource-group', $ResourceGroup)

    if (-not $app) {
        Write-Step 'Creating the app'
        Use-Secret {
            param($Secret)
            Invoke-Tool az (@('containerapp', 'create') + $target + @(
                '--environment', $EnvironmentName, '--image', $image,
                '--user-assigned', $identityId, '--registry-server', $server, '--registry-identity', $identityId,
                '--ingress', 'external', '--target-port', "$Port", '--revisions-mode', 'single',
                '--secrets', $Secret, '--env-vars') + $settings + $size) 'The app could not be created. See "Common errors" in deploy/README.md.'
        }
    }
    else {
        Write-Step 'Publishing the new version'
        if ($ChangeKey -or $AskKey) {
            Use-Secret {
                param($Secret)
                Invoke-Tool az (@('containerapp', 'secret', 'set') + $target + @('--secrets', $Secret, '--output', 'none')) 'The key could not be changed.'
            }
        }
        if ($app.properties.configuration.activeRevisionsMode -ne 'Single') {
            Invoke-Tool az (@('containerapp', 'revision', 'set-mode') + $target + @('--mode', 'single', '--output', 'none')) 'The app could not be set to one version at a time.'
        }
        Invoke-Tool az (@('containerapp', 'update') + $target + @('--image', $image, '--set-env-vars') + $settings + $size) 'The new version could not be published. The earlier one keeps running.'
    }

    if ($DryRun) {
        Write-Step 'Then the script waits for the new version, checks /health and shows the address'
        Write-Host ''
        Write-Note 'For an app that exists, the last command is "az containerapp update" instead. Nothing was changed.'
        return
    }

    $url = 'https://' + (Wait-Ready $image)
    $answeringModel = Test-Health $url
    Write-Host ''
    Write-Host "QuantPlan is online: $url" -ForegroundColor Green
    Write-Host "Model: $answeringModel   Version: $Tag"
    Write-Note 'There is no login. Anyone with this address can use your Gemini quota.'
}

try { Publish-App }
catch {
    Write-Host ''
    Write-Host 'STOPPED' -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
exit 0
