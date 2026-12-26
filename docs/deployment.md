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

Everything is in one resource group, `rg-<name>`. The default `name` is `aia-poc`.

| Resource | Size | Use | Cost |
|---|---|---|---|
| Storage account, four containers | Hot, locally redundant, 7 days of soft delete | The reports, the passages, the lists and the records | By use |
| Foundry resource, four model deployments | Pay as you go | Models, parser, Prompt Shields, personal-data check | By call |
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
   role `Owner`, or `Contributor` with `User Access Administrator`.
3. Make the private folder of the environment, and copy the example settings into it:

   ```bash
   mkdir -p ~/.aia/azure && cp infra/azure/terraform/terraform.tfvars.example ~/.aia/azure/terraform.tfvars
   ```

4. Edit `~/.aia/azure/terraform.tfvars`:
   - `allowed_ips`: the addresses that may open the web application and deploy to it. Put the
     address of your machine in it. Every other address is refused.
   - `model_prices_usd_per_token`: the price of each model deployment. The example holds the
     list prices of the default deployments in Sweden Central.

Terraform registers four resource providers in the subscription when they are not registered:
`Microsoft.Storage`, `Microsoft.CognitiveServices`, `Microsoft.Search` and `Microsoft.Web`. It
registers no other.

## 3. Deploy

See what would change. This changes nothing:

```bash
infra/azure/deploy.sh --plan
```

Create the resources and deploy the code:

```bash
infra/azure/deploy.sh
```

The script:

1. builds the package: the front end, the list of the Python libraries and the code;
2. shows the changes of the Azure resources and asks. Type `yes` to make them;
3. sends the package. Azure installs the libraries. The script then stops the application and
   starts it again;
4. waits until the application serves this package and answers, and prints its address.

A first run creates the search service and the model deployments, which are slow: allow 15
minutes or more. A run that created only the web application took 7 minutes: 3 for the package
and the Azure resources, 4 for the build of the libraries and the start. A role can take some
minutes to work after it is given.

A start reads every list and every record of a turn from the storage. It took 30 seconds with
the records of the first tests, and it grows with use: Azure waits 30 minutes for a start.

Run the same command again to deploy a new version of the code, or after a change of a setting.
A run that finds nothing to change in Azure only deploys the code. A deployment restarts the
application, and a restart signs everyone out. The application is stopped for the time of
one start.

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

- **Reports.** Load the reports ([specs/04-loading.md](specs/04-loading.md)):

  ```bash
  uv run python -m app.cli.load
  ```

## 5. Settings

The settings of an environment are in its `terraform.tfvars`. Every setting and its default:
`infra/azure/terraform/variables.tf`.

| Setting | Use |
|---|---|
| `allowed_ips` | The addresses that reach the web application. No default |
| `model_prices_usd_per_token` | The price of each model deployment. No default. A changed kind or region of a deployment changes its price |
| `name` | The start of every resource name. Another name makes a second environment |
| `location` | The Azure region |
| `models_location` | Another region for the models, when `location` does not have them. The parser then gets its own Foundry resource in `location` |
| `app_size` | The size of the App Service plan: `B1` or larger |
| `model_deployments` | The model, the version, the kind and the capacity of each deployment. `chat-small` and `chat-load` share one regional quota, and the defaults take all of it: a second environment in the same region needs smaller values in both environments, or another `location`. When a change gives quota of one to the other, apply first the one that gives it up (`terraform apply -target='azurerm_cognitive_deployment.model["chat-load"]'`, with the start of section 7 and the `-var-file` of section 8). A changed kind replaces the deployment: its roles get no reply until the new one exists |
| `deployment_of_role` | The deployment that each role of the application calls |
| `app_settings` | More settings of the application: a value of `app/settings.py` as `AIA_<NAME>` |

A second environment has a folder of its own, with its own `terraform.tfvars` and another `name`:

```bash
AIA_ENV_DIR=~/.aia/azure-test infra/azure/deploy.sh --plan
```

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
| `403` and "This web app is stopped" | A run of the script ended between its stop and its start | Run the script again |
| Starts that fail with `No module named uvicorn`, at a first run | The web application exists some minutes before its code | None. The start after the package succeeds |

## 7. The state

Terraform keeps what it created in a state file: `terraform.tfstate`, in the private folder of
the environment. Keep this file, and keep it private: it can hold keys that Azure makes for a
resource. Without it, Terraform does not know the resources and tries to create them again.
A second engineer needs the same file, or a Terraform backend that both can reach.

To run Terraform by hand, start it as the script does:

```bash
export ARM_SUBSCRIPTION_ID="$(az account show --query id --output tsv)"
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
soft-deleted state for 48 hours: purge it before you create it again with the same name.

## 9. Why Terraform, and no Helm chart

A Helm chart describes an application on Kubernetes. Version C has no cluster: the application
runs as code on App Service, which costs less and needs no image and no registry. Terraform
describes the Azure resources themselves, so one tool covers the data services, the web
application and the roles. The production design ([architecture.md](architecture.md)) runs a
container image on Azure Container Apps: that step needs an image, not a chart.

## 10. Not verified

- A first run on a subscription that holds none of the resources. The one run so far was on a
  subscription that already held the three data services: it created the web application, and
  a plan after it showed no change.
- A Terraform version before 1.15, and an operating system other than macOS for the script.
- A question on the deployed application. Nobody was signed in there. Checked from outside:
  the health route, the front end, the reply `401` with no session, the closed development
  sign-in, the redirect to HTTPS, and a start that read the lists with the managed identity.
  The same package was started on a macOS machine with the sign-in of an engineer: the
  signed-in screens opened. No question was asked with the package.
- The memory of the application on one B1 instance, and the time of a load
  ([azure-stack.md](azure-stack.md), section 8.6).
- The stream of a turn over HTTP/2. The deployed web application answered over HTTP/1.1 only:
  check the stream after the next deployment.
