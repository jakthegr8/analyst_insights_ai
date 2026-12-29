# Deployment to Azure

One command creates the Azure services of version C and the web application, and deploys the
code of the checkout:

```bash
infra/azure/deploy.sh
```

The Azure resources are Terraform files in `infra/azure/terraform`. The design and the monthly
cost of version C: [azure-stack.md](azure-stack.md), section 8. The rules of this deployment:
[specs/16-azure-deployment.md](specs/16-azure-deployment.md).

Version C is a proof of concept. Its data services have public endpoints. Do not open it to real
users, and do not load content that is not already published to clients.

## 1. What is created

Everything is in one resource group, `rg-<name>`. The default `name` is `aia-poc`. Everything is in
one region, or in two when no region has every service: see section 2, step 3.

| Resource | Size | Use | Cost |
|---|---|---|---|
| Storage account, four containers | Hot, locally redundant, 7 days of soft delete | The reports, the passages, the lists and the records | By use |
| Foundry resource, four model deployments by default | Pay as you go | Models, parser, Prompt Shields, personal-data check | By call |
| Second Foundry resource, only with `models_location` | Pay as you go | The parser alone, in the region of the other services | By call |
| Search service | Basic, 1 replica, 1 partition | The index of the passages | By the hour, from the minute it exists |
| App Service plan | Basic B1, Linux, 1 instance | Runs the web application | By the hour, from the minute it exists |
| Web application | Python 3.12, one process, HTTP/2 | The API and the built front end | In the plan |
| Role assignments | | Data roles for the web application and for the engineer | None |

No resource has a key that is used: every sign-in is Microsoft Entra ID. The web application
signs in with its managed identity. The web application answers only the addresses that you name.

## 2. Before the first run

1. Install the tools: the Azure CLI, Terraform 1.6 or later, `uv`, Node 18, 20 or 22 (see
   `web/.nvmrc`), `zip` and `curl`.
2. Sign in, and check that the subscription is the one that gets the resources:

   ```bash
   az login
   ```

   ```bash
   az account show --query name
   ```

   The sign-in needs the right to create resources and to give roles in the subscription: the
   role `Owner`, or `Contributor` with `User Access Administrator`. Use a subscription that pays
   as you go: a trial stops its services when its credit ends.

   Some directories refuse the sign-in with a device code (error `AADSTS530035`). Sign in with
   the browser and name the directory: `az login --tenant <tenant id>`. To keep the sign-in of
   another account on the same machine, give this one a folder of its own, in every shell that
   you use for it: `export AZURE_CONFIG_DIR=~/.azure-<name>`.
3. Choose the region. It needs the parser, the search service, a quota for the models and a quota
   for the App Service plan. A new subscription can have a quota of 0 for any of them, and the
   quotas of two regions differ.

   The model quotas, in thousands of tokens a minute. The list is empty until
   `Microsoft.CognitiveServices` is registered in the subscription:

   ```bash
   az cognitiveservices usage list --location canadaeast --query "[?limit>\`0\`].[name.value,currentValue,limit]" --output table
   ```

   The quotas of App Service. This needs the provider `Microsoft.Quota`, once
   (`az provider register --namespace Microsoft.Quota`). When the reply says that the provider is
   not registered, and it is, run the command again:

   ```bash
   az rest --method get --url "https://management.azure.com/subscriptions/$(az account show --query id --output tsv)/providers/Microsoft.Web/locations/canadacentral/providers/Microsoft.Quota/quotas?api-version=2023-02-01" --query "value[].[name,properties.limit.value]" --output table
   ```

   With 0 for `B1`, ask for one. Azure answered such a request in two minutes:

   ```bash
   az rest --method put --url "https://management.azure.com/subscriptions/$(az account show --query id --output tsv)/providers/Microsoft.Web/locations/canadacentral/providers/Microsoft.Quota/quotas/B1?api-version=2023-02-01" --body '{"properties":{"limit":{"limitObjectType":"LimitValue","value":1},"name":{"value":"B1"}}}'
   ```

   When one region has the servers and the parser and another one has the models, set both:
   `location` and `models_location` (section 5).
4. Make the private folder of the environment, and copy the example settings into it:

   ```bash
   mkdir -p ~/.aia/azure && cp infra/azure/terraform/terraform.tfvars.example ~/.aia/azure/terraform.tfvars
   ```

5. Edit `~/.aia/azure/terraform.tfvars`:
   - `allowed_ips`: the addresses that may open the web application and deploy to it. Put the
     address of your machine in it. Every other address is refused.
   - `model_prices_usd_per_token`: the price of each model deployment. The example holds the
     list prices of the default deployments in Sweden Central. On 2026-12-26 the list prices in
     Canada East were the same.
   - `location` and `models_location`: the regions of step 3. The default is one region, Sweden
     Central.

Terraform registers four resource providers in the subscription when they are not registered:
`Microsoft.Storage`, `Microsoft.CognitiveServices`, `Microsoft.Search` and `Microsoft.Web`. It
registers no other.

## 3. Deploy

See what would change. This changes nothing:

```bash
infra/azure/deploy.sh --plan
```

In a new subscription or a new region, create the models first. They cost nothing until they are
called, and a quota does not prove that Azure takes the deployment. The script creates the rest.
Start with the two commands of section 7, then:

```bash
terraform -chdir=infra/azure/terraform apply -var-file="$HOME/.aia/azure/terraform.tfvars" -target=azurerm_cognitive_deployment.model -target=azurerm_cognitive_account.parser
```

Create the resources and deploy the code:

```bash
infra/azure/deploy.sh
```

The script:

1. builds the package: the front end, the list of the Python libraries and the code;
2. shows the changes of the Azure resources and asks. Type `yes` to make them;
3. sends the package. Azure installs the libraries and starts the new package. The earlier one
   answers until the new one is ready;
4. waits until the application serves this package and answers, and prints its address.

A first run creates the search service and the model deployments, which are slow: allow 15
minutes or more. A run that created only the web application took 7 minutes: 3 for the package
and the Azure resources, 4 for the build of the libraries and the start. A role can take some
minutes to work after it is given.

At a first run the package can fail with `504 GatewayTimeout`, because the build of the libraries
takes longer than the connection stays open. The build goes on in Azure. Do not send the package
again before you read its state: section 6.

A start reads every list from the storage, one index file for each past day with turns, and the
records of the turns of today. The first start of this version reads every record once and writes
the index files: reading the records took up to 3 minutes with 590 of them. Azure waits 30 minutes
for a start.

Run the same command again to deploy a new version of the code, or after a change of a setting.
A run that finds nothing to change in Azure only deploys the code. A deployment restarts the
application, and a restart signs everyone out. The application
answers all the time. A question that is asked in the last minute before the change is saved, but
its conversation can be missing in the list until the next start.

## 4. After the first deployment

The script prints the address of the web application. A new environment holds no account and no
report. Both tools below run on your machine, with your Azure sign-in.

Put the settings of the environment in the shell. This prints them as `export` lines, with no
secret. Run the lines:

```bash
terraform -chdir=infra/azure/terraform output -raw settings
```

Then:

- **Lists.** Put the list files of [specs/01-input.md](specs/01-input.md) in the container
  `facts`, and the reports in the container `raw`.
- **Accounts.** The development sign-in is closed in Azure. Make an account for each person with
  the account tool. It prints a temporary password, once:

  ```bash
  uv run python -m app.cli.accounts create --by "Engineer A" p05 --role analyst --side sell
  ```

- **Agents.** The tools for AI agents at `/mcp` answer nobody until an account has a token:
  [mcp.md](mcp.md), section 1.

- **Reports.** Load the reports ([specs/04-loading.md](specs/04-loading.md)):

  ```bash
  uv run python -m app.cli.load
  ```

  One report is loaded after the other. With `AIA_LOAD_CONCURRENCY=8` a run loaded 12 to 18
  reports a minute. The quota of the models is the ceiling, and a load on the deployment that the
  questions use slows the questions down.
- **Check of the services.** The test set of the adapters on the live services. It writes under a
  prefix and an index of its own, and removes both:

  ```bash
  AIA_LIVE_AZURE=1 uv run pytest tests/ports
  ```

## 5. Settings

The settings of an environment are in its `terraform.tfvars`. Every setting and its default:
`infra/azure/terraform/variables.tf`.

| Setting | Use |
|---|---|
| `allowed_ips` | The addresses that reach the web application. No default |
| `model_prices_usd_per_token` | The price of each model deployment. No default. A changed kind or region of a deployment changes its price |
| `name` | The start of every resource name. Another name makes a second environment |
| `location` | The Azure region. A change on an environment that exists replaces its resources: see section 9 |
| `models_location` | Another region for the models, Prompt Shields and the personal-data check, when `location` does not have the models. The parser then gets its own Foundry resource in `location`, and the application reads its address from `AIA_AZURE_PARSER_URL`. Without it, one Foundry resource in `location` holds them all |
| `app_size` | The size of the App Service plan: `B1` or larger |
| `model_deployments` | The model, the version, the kind and the capacity of each deployment. `chat-small` and `chat-load` share one regional quota, and the defaults take all of it: a second environment in the same region needs smaller values in both environments, or another `location`. When a change gives quota of one to the other, apply first the one that gives it up (`terraform apply -target='azurerm_cognitive_deployment.model["chat-load"]'`, with the start of section 7 and the `-var-file` of section 8). A changed kind replaces the deployment: its roles get no reply until the new one exists |
| `deployment_of_role` | The deployment that each role of the application calls |
| `app_settings` | More settings of the application: a value of `app/settings.py` as `AIA_<NAME>` |

The running proof of concept has these values since 2026-12-26: `location` Canada Central,
`models_location` Canada East, and three regional deployments. `chat-load` (`gpt-4.1-mini`) has the
whole quota of 200 and serves every role but the writer. `chat-writer` (`gpt-4o`) has 50, and
`embedding` has 350. There is no `chat-small`, so a load takes tokens from the questions.

A second environment has a folder of its own, with its own `terraform.tfvars` and another `name`:

```bash
AIA_ENV_DIR=~/.aia/azure-test infra/azure/deploy.sh --plan
```

For such an environment, put its folder in the place of `~/.aia/azure` in every command of this
guide. Terraform also remembers in the checkout which state it used last. Give each environment its
own memory, so that a command cannot reach the state of the other one:
`export TF_DATA_DIR=~/.aia/azure-test/.terraform`.

## 6. Check and repair

The application answers:

```bash
curl -s "$(terraform -chdir=infra/azure/terraform output -raw app_url)/healthz"
```

The lines that the application prints, for the default `name`:

```bash
az webapp log tail --resource-group rg-aia-poc --name "$(terraform -chdir=infra/azure/terraform output -raw app_name)"
```

| What you see | Cause | Repair |
|---|---|---|
| `403` in the browser | Your address is not in `allowed_ips` | Add it, and run the script again |
| The package is refused with `403` | The same: the deployment site has the same rule | The same |
| A start that fails with a `RuntimeError` on a price | A deployment has no price | Give it in `model_prices_usd_per_token` |
| `401` or `403` from a data service in the log | A role is new | Wait some minutes, then restart the web application |
| `403` and "This web app is stopped" | Someone stopped the web application | Start it with `az webapp start` |
| `504 GatewayTimeout` when the package is sent | The build of the libraries takes longer than the connection stays open. The build goes on | Read the state of the build with the command below. At status 4 the build is done: wait until `/healthz` answers. At status 3 it failed: run the script again |
| `Failed to validate policies for model` | Azure refuses to make or to change a deployment of that model, with quota left. The cause is not known | Do not apply a plan that deletes or replaces a deployment that works. Try the new one first, under another name or in another region |
| The App Service plan is refused for its quota | The subscription has a limit of 0 for `B1` in the region | Section 2, step 3 |
| Starts that fail with `No module named uvicorn`, at a first run | The web application exists some minutes before its code | None. The start after the package succeeds |

The state of the last build:

```bash
curl -s -H "Authorization: Bearer $(az account get-access-token --query accessToken --output tsv)" "https://$(terraform -chdir=infra/azure/terraform output -raw app_name).scm.azurewebsites.net/api/deployments/latest"
```

The memory of the App Service plan, for the default `name`. With 275 reports one B1 instance used
77% on average and 84% at most on 2026-12-26. Take a larger `app_size` before the set grows much:

```bash
az monitor metrics list --resource "$(az appservice plan list --resource-group rg-aia-poc --query "[0].id" --output tsv)" --metrics MemoryPercentage --interval PT1H --aggregation Average Maximum --output table
```

## 7. The state

Terraform keeps what it created in a state file: `terraform.tfstate`, in the private folder of
the environment. Keep this file, and keep it private: it can hold keys that Azure makes for a
resource. Without it, Terraform does not know the resources and tries to create them again.
A second engineer needs the same file, or a Terraform backend that both can reach.

To run Terraform by hand, start it as the script does. `umask 077` keeps the state readable by you
only:

```bash
umask 077; export ARM_SUBSCRIPTION_ID="$(az account show --query id --output tsv)"
```

```bash
terraform -chdir=infra/azure/terraform init -reconfigure -backend-config="path=$HOME/.aia/azure/terraform.tfstate"
```

## 8. Remove

The web application and its plan, when the proof of concept waits. The data stays:

```bash
terraform -chdir=infra/azure/terraform destroy -var-file="$HOME/.aia/azure/terraform.tfvars" -target=azurerm_service_plan.app
```

The search service has the larger cost by the hour. Terraform refuses to remove it and the
storage account: they hold the index, the reports and the records. To remove everything, delete
the resource group in Azure, then delete the state file. A deleted Foundry resource stays in a
soft-deleted state for 48 hours and keeps its quota. Purge it to free the quota, or before you
create it again with the same name. With `models_location` there are two of them, in two regions:

```bash
az cognitiveservices account purge --location <region> --resource-group rg-aia-poc --name <name of the resource>
```

## 9. Move to another region or subscription

A resource cannot change its region: a plan with another `location` would replace every resource,
and Terraform stops at the storage account and the search service. Make a second environment, copy
the data, then remove the first one. The proof of concept moved this way on 2026-12-26.

1. Make the new environment: section 2, with a new `name`, a new folder (`AIA_ENV_DIR`) and its
   own `TF_DATA_DIR`. For another account, also its own `AZURE_CONFIG_DIR`. Create the models
   first, then the rest: section 3.
2. Copy the four containers `raw`, `passages`, `facts` and `records`, with every blob name as it
   is. Compare the size and the checksum of each file. The repository holds no tool for this copy.
   The accounts and the conversations are in these files, so they move too.
3. Put the settings of the new environment in the shell (section 4), then fill the new index from
   the passage files. This calls no parser and no model:

   ```bash
   uv run python -m app.cli.load --rebuild-index
   ```

   It took 13 minutes for 275 reports with 7,910 passages. Compare the number of passages in both
   indexes.
4. Check the new environment: the test set of section 4, then some questions that the old one has
   answered.
5. Tell the users to stop, and copy once more what changed since step 2. Do not copy an old
   `facts` file over one that was changed in the new environment, such as the accounts.
6. Give the users the new address. The name of the web application is new, so its address is too.
7. Remove the old environment: section 8.

## 10. Why Terraform, and no Helm chart

A Helm chart describes an application on Kubernetes. Version C has no cluster: the application
runs as code on App Service, which costs less and needs no image and no registry. Terraform
describes the Azure resources themselves, so one tool covers the data services, the web
application and the roles. The production design ([architecture.md](architecture.md)) runs a
container image on Azure Container Apps: that step needs an image, not a chart.

## 11. Not verified

- A Terraform version before 1.15, and an operating system other than macOS for the script.
- The memory of one B1 instance with more than 275 reports, and while a load runs on it. Every load
  so far ran on the machine of an engineer ([azure-stack.md](azure-stack.md), section 8.6).
- A change of `models_location` on an environment that exists.

Verified on the deployed application on 25 and 26 December 2026:

- A first run on a subscription that held none of the resources, in two regions. A plan after it
  showed no change.
- The health route over HTTP/2, the reply `401` with no session, the closed development sign-in
  and the redirect to HTTPS.
- Questions of a signed-in user from start to end, with the stream of the turn over HTTP/2 and
  the report opened at the cited text. The figures: [azure-stack.md](azure-stack.md), section 8.7.
