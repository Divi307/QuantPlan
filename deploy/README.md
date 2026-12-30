# Put QuantPlan on Azure

`azure.ps1` builds the Docker image on your computer, pushes it to a private registry on Azure, and runs it with
Azure Container Apps. You get a public `https://` address. Run all commands in PowerShell, in the main folder.

**There is no login on the app. Anyone with the address can use it, and uses your Gemini quota.** Share the address
only with people you trust, and delete or pause the app when you don't need it.

## 1. Prepare (once)

1. Install the Azure CLI, then **open a new terminal**:

   ```powershell
   winget install --exact --id Microsoft.AzureCLI
   ```

2. Sign in with your student account. If you have several subscriptions, choose the student one:

   ```powershell
   az login
   az account set --subscription "Azure for Students"
   ```

3. Start Docker Desktop and wait until the engine is running.
4. Have your Gemini API key in `backend/.env`. If it isn't there, the script asks for it and keeps it hidden.

## 2. Deploy

Look at the steps first. This changes nothing:

```powershell
powershell -ExecutionPolicy Bypass -File deploy\azure.ps1 -DryRun
```

Then deploy:

```powershell
powershell -ExecutionPolicy Bypass -File deploy\azure.ps1
```

At the end it checks `/health` and prints the address. If it stops, read the red text, fix that, and run the same
command again. What was already made is kept.

The script reads which regions your subscription allows and takes the one nearest to India. These options exist:

| Option | Meaning |
|---|---|
| `-Location centralindia` | Choose the region yourself |
| `-ResourceGroup`, `-AppName`, `-RegistryName` | Other names. Use the same ones every time |
| `-Cpu 1.0` | More power: 1 core and 2 GiB of memory. The default is 0.5 core and 1 GiB |
| `-Model gemma-4-31b-it` | Another Gemma model |
| `-EnableThinking true` | Lets Gemma think first, which can be slower |
| `-ChangeKey` | Replaces the Gemini key |
| `-AskKey` | Type the key instead of taking it from `backend/.env` |

Only the key is taken from `backend/.env`. The model and thinking settings in that file are not. `-Cpu` goes back to 0.5
if you leave it out, but the model and thinking settings stay until you change them.

## Update

Run the deploy command again. It builds a new image with a new tag and starts it. The old version answers until the new
one is ready. Readings in progress and the cache are lost, so don't update during a demo.

## Change the key

Put the new key in `backend/.env`, then:

```powershell
powershell -ExecutionPolicy Bypass -File deploy\azure.ps1 -ChangeKey
```

## See the logs

```powershell
az containerapp logs show --name quantplan --resource-group quantplan-app-rg --tail 100 --follow
az containerapp logs show --name quantplan --resource-group quantplan-app-rg --tail 100 --type system
```

The first shows the app, the second shows Azure starting it. Logs are not stored, which keeps the cost down. Gemma's
replies are in the folder `logs` inside the container, and are lost at every restart.

## What it costs

Prices for Central India in US dollars, read on 2026-12-29 from the
[Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices).
The free amounts are from [Billing in Azure Container Apps](https://learn.microsoft.com/en-us/azure/container-apps/billing),
read the same day.

| | Price | 30 days, 0.5 core and 1 GiB |
|---|---|---|
| Processor, idle | $0.000003 per core-second, first 180,000 a month free | $3.35 |
| Memory | $0.000003 per GiB-second, first 360,000 a month free | $6.70 |
| Registry, Basic, 10 GiB included | $0.1666 a day | $5.00 |
| **Total, mostly idle** | | **about $15** |

- While the app is working, the processor costs $0.000024 per core-second. If Azure counted it as busy all month, the
  total would be about $38. Azure decides this from the processor and network use, so check the real cost after a few
  days: portal > **Cost Management** > **Cost analysis**.
- With `-Cpu 1.0` it is about $27 idle, and about $77 if always busy.
- Data sent over the internet is not counted here.
- [Azure for Students](https://learn.microsoft.com/en-us/azure/education-hub/about-azure-for-students) gives $100 for one
  year (read on 2026-12-29). When it is used up, the
  [subscription is disabled](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p).

**Pause between demos.** This lets Azure switch the app off after about 5 minutes without visitors. Then only the
registry costs money:

```powershell
az containerapp update --name quantplan --resource-group quantplan-app-rg --min-replicas 0
```

The next visitor waits while it starts. While paused, a reading is lost if everyone closes the page. **Before a demo,
switch it on again** with `--min-replicas 1` in the same command. Running the script also does that.

## Delete everything

This can't be undone. It removes the app, the registry and all images:

```powershell
az group delete --name quantplan-app-rg
```

Old images stay in the registry until you delete them. Nothing needs deleting until you come near 10 GiB.

## Common errors

| Message | What to do |
|---|---|
| `RequestDisallowedByAzure` | Your subscription does not allow that region. In the portal: **Policy** > **Authoring** > **Assignments** > **Allowed resource deployment regions**, and read **Allowed locations**. Then add `-Location` with one of them |
| `MissingSubscriptionRegistration` | A service is not switched on. The script does it, but it can take minutes. Run it again |
| `cannot have more than 1 Container App Environments` | Student subscriptions are reported to allow only one. Find the old one with `az containerapp env list --output table` and delete it if you don't need it. A deleted one can take a while to disappear |
| `TasksOperationsNotAllowed` | Comes from `az acr build`, which Microsoft has [paused for free credits](https://learn.microsoft.com/en-us/azure/container-registry/container-registry-tasks-overview). The script doesn't use it: it builds on your computer |
| The registry name is taken | Add `-RegistryName` with another name: 5 to 50 small letters and numbers |
| `AuthorizationFailed` at the permission step | Your account must be **Owner** of the subscription. Check that you chose your own student subscription |
| No capacity in the region | Not your fault. Try later, or delete the resource group and use another `-Location` |
| The new version did not start | Look at both logs above. The key may be missing, or the app may need `-Cpu 1.0` |
| Not signed in, or sign-in expired | `az login` |
| Subscription is not `Enabled` | The credit is used up or the year is over. See **Education** in the portal |

The region and environment limits come from answers on Microsoft Q&A, not from the official documentation. Your own
subscription may differ.

## The same in the portal

You still push the image from your computer. In short:

1. **Container registries** > **Create**: plan **Basic**. In PowerShell, with your registry's name for `NAME`:

   ```powershell
   az acr login --name NAME
   docker build --platform linux/amd64 --tag NAME.azurecr.io/quantplan:v1 .
   docker push NAME.azurecr.io/quantplan:v1
   ```

2. **Container Apps** > **Create** > **Container App**. On **Basics**: your resource group, a name, **Container image**, and
   an allowed region. On **Container**: **Use quickstart image**. Then **Review + create**.
3. In the app, under **Secrets**: add `gemini-api-key` with your key.
4. **Containers** > **Edit and deploy**: choose the image from your registry with **Managed identity**. Set 0.5 core and
   1 GiB. Add the environment variable `GEMINI_API_KEY` as a reference to the secret. On the scale tab, set the minimum
   and the maximum to **1**.
5. **Ingress**: accept traffic from anywhere, target port **8000**. Under **Revisions**, keep the mode **Single**.
6. Open the address with `/health` at the end.

**Always one replica.** Jobs, caches and previews are in the app's memory, so a second copy would not know about them.
During its own maintenance Azure may restart or replace the app, and readings in progress are then lost.
