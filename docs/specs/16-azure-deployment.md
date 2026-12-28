# Specification 16: the deployment to Azure

The Terraform files of `infra/azure/terraform` describe every Azure resource of version C of
[azure-stack.md](../azure-stack.md), section 8: the three services that the adapters of
[15-azure-adapters.md](15-azure-adapters.md) use, and the web application. The script
`infra/azure/deploy.sh` runs the files and deploys the code. Guide for an engineer:
[deployment.md](../deployment.md).

| Part | Place |
|---|---|
| Resources | `infra/azure/terraform/main.tf` |
| Settings of an environment | `infra/azure/terraform/variables.tf`; a start: `terraform.tfvars.example` |
| The one command | `infra/azure/deploy.sh` |
| Settings and state of one environment | A private folder outside the checkout: `~/.aia/azure`, or the folder that `AIA_ENV_DIR` names |

## Requirements

### Requirement: The Terraform files create every service of version C

The files SHALL create, in one resource group of the signed-in subscription: one storage account
with the four containers, blob versioning and soft delete, one Foundry resource with the model
deployments, one search service, and one App Service plan with one web application. The names of the storage
account, the search service, the Foundry resources and the web application end with a suffix made
from the subscription, so no file holds the name of an environment. The setting `name` is the
start of every name: another value makes a second environment in the same subscription.

Every resource is in the region `location`. Not every region has the parser and the models. The
setting `models_location` puts the Foundry resource of the models, Prompt Shields and the
personal-data check in another region, and the files SHALL then create a second Foundry resource
in `location` for the parser, with the same sign-in rule and the same role. Without the setting
there is one Foundry resource.

The model of a deployment is a setting of the files, not of the application: the defaults are
models that a new subscription has quota for and that still take a new deployment. Every default
deployment is of the regional kind `Standard`: a request is processed in the region of the
Foundry resource. A deployment of the kind `GlobalStandard` may process a request in any Azure
region, and in the measure of 2026-12-25 the first word of its reply came about one second later
than from the regional kind of the same model: it is not for a role of a question, and for no
role when the content must stay in one geography (choose a regional or a data-zone kind then).
The describer and the summariser have a deployment of their own, `chat-load`: their calls do not
count against the tokens a minute of the questions. Two calls of a load still do: the check of a
generated summary is a support call on `chat-small`, once for each report that gets such a
summary, with up to 40,000 tokens of the text of the report, and the passages of a report are
embedded on `embedding`, the deployment that embeds each question. `chat-small` and `chat-load`
are the same small model, and each takes half of its regional quota. The storage account has one
lifecycle rule: it removes, after one day, what a live test wrote under `test/`. The files own
the lifecycle rules of the account. A deleted blob, version or container can be restored for 7
days, and Azure bills it as storage until then.

The storage account and the search service refuse `terraform destroy`: they hold the reports,
the records and the index.

The platform asks `/healthz` of the web application every minute. There is one instance, so a
failure moves no request elsewhere: after an hour of failures the platform replaces the instance.

#### Scenario: The model deployments stay in the region

- **WHEN** the Terraform files are read
- **THEN** every default model deployment is of the kind `Standard`
- **AND** `chat-small` and `chat-load` together take no more than 200 thousand tokens a minute

#### Scenario: The parser and the models in two regions

- **WHEN** the Terraform files are read
- **THEN** the Foundry resource of the parser exists only when `models_location` is set
- **AND** the application gets its address as `AIA_AZURE_PARSER_URL`, and both identities get its role

#### Scenario: A deleted file and an application that does not answer

- **WHEN** the Terraform files are read
- **THEN** a deleted blob and a deleted container stay for 7 days
- **AND** the health check of the web application asks `/healthz`

### Requirement: Every sign-in is Microsoft Entra ID

The files SHALL turn key sign-in off on the storage account, every Foundry resource and the search
service, and SHALL turn the publishing passwords of the web application off. The web application
has a managed identity. That identity and the signed-in engineer get the same data roles, the
ones that the adapters need: `Storage Blob Data Contributor` on the storage account, `Search
Service Contributor` and `Search Index Data Contributor` on the search service, `Cognitive
Services User` and `Cognitive Services OpenAI User` on the Foundry resource of the models, and
`Cognitive Services User` on the one of the parser when there are two. No Terraform file, setting
or output holds a secret.

#### Scenario: No service takes a key

- **WHEN** the Terraform files are read
- **THEN** key sign-in is off on the storage account, the Foundry resource and the search
  service, and the two publishing passwords of the web application are off

#### Scenario: The web application gets the data roles of the engineer

- **WHEN** the Terraform files are read
- **THEN** the role assignments of the web application and of the engineer are made from one
  list of roles

### Requirement: The web application answers the named addresses only

The web application and its deployment site SHALL refuse every address that the setting
`allowed_ips` does not name. The setting has no default and takes at least one address in CIDR
form: a deployment comes from one. The data services of version C have public endpoints
([azure-stack.md](../azure-stack.md), section 8.5): the address list is the only network limit
of this stack.

#### Scenario: An address that is not named

- **WHEN** the Terraform files are read
- **THEN** the default action of the web application is to deny, and its deployment site uses
  the same rules

### Requirement: One process serves the application

The web application SHALL run on one instance of a Linux plan, size Basic B1 by default, with
Python 3.12, HTTPS only, Always On and HTTP/2: the front end of the platform speaks HTTP/2 to
the browser, and HTTP/1.1 to the application. It starts one `uvicorn` process with no access
log: the sessions, the limits and the lists are in the memory of that process
([03-accounts-and-sessions.md](03-accounts-and-sessions.md)). Its settings are the `AIA_`
settings of the Azure adapters, made from the resources of the files, with the roles of the
model deployments and the price of each deployment. The setting `app_settings` adds more
`AIA_` settings. The output `settings` gives the same values as `export` lines for a run on the
machine of an engineer.

A price holds `input` and `output`, and MAY hold `cached_input`
([08-turns-and-records.md](08-turns-and-records.md)). A price value that is left out SHALL NOT
reach the application: Terraform holds it as null, and the application refuses a null price.

#### Scenario: The web application answers over HTTP/2

- **WHEN** the Terraform files are read
- **THEN** HTTP/2 is on for the web application

#### Scenario: A price that leaves the cached value out

- **WHEN** the Terraform files are read
- **THEN** the price of a deployment takes `cached_input` as an optional value
- **AND** the price setting of the application is made without the values that are null

### Requirement: One command deploys

`infra/azure/deploy.sh` SHALL read the settings of the environment from `terraform.tfvars` in
the private folder of the environment, and SHALL keep the Terraform state in the same folder,
readable by its owner only. With `--plan` it shows what would change and changes nothing. With
no option it:

1. builds the package: the front end, the list of the libraries from `uv.lock` with their
   hashes, `app/` and `contracts/`, and a mark: the file `package-mark.txt` of the front end,
   with a value that no other package holds. A build that fails changes nothing in Azure;
2. shows the changes of the Azure resources, and makes them after the engineer says yes;
3. sends the package with the Azure sign-in of the engineer. The platform installs the libraries.
   It then starts the new package beside the earlier one, which answers until the new one is
   ready. The script does not stop the web application: a stop cancels that start;
4. waits until the web application serves the mark of this package and `/healthz` answers, for
   at most 20 minutes, and ends with an error when it does not. An answer of an earlier package
   does not end the wait. A start reads every list, the index files of the past days and
   the records of today from the storage ([08-turns-and-records.md](08-turns-and-records.md)): the
   platform waits 30 minutes for it.

An option that it does not know stops it before any call. So does a missing settings file.

#### Scenario: A second deployment

- **WHEN** the script has sent the package to a web application that runs an earlier package
- **THEN** it asks for the mark and for `/healthz`, and does not stop the web application
- **AND** the earlier package answers until the new one is ready

#### Scenario: The earlier package still answers

- **WHEN** `/healthz` answers after the start, and the web application does not serve the mark
  of this package yet
- **THEN** the script waits, and it says that the application answers only when the mark is
  served

#### Scenario: A mistyped option of the deploy script

- **WHEN** the script gets the option `--plna`
- **THEN** it ends with status 2 and makes no call

#### Scenario: No settings file

- **WHEN** the private folder of the environment holds no `terraform.tfvars`
- **THEN** the script ends with status 1, names the file and makes no call

## Known limits

- The script does not check a quota. A new subscription can have none for the App Service plan or
  for a model, and Azure then refuses the resource in the middle of a run. The guide says how to
  read the quotas and how to ask for one ([deployment.md](../deployment.md), section 2).
- At a first run the deployment site can end the connection with `504 GatewayTimeout` while it
  still builds the libraries. The script then ends with an error, and does not ask for the
  mark. The build goes on: the guide says how to read its state.
- A change of `location` replaces every resource, and Terraform refuses it for the storage account
  and the search service. An environment moves by a second one and a copy of its files
  ([deployment.md](../deployment.md), section 9). The repository holds no tool for the copy.
- One instance and one process. A second instance or a second worker process would each hold its
  own sessions, its own limits and its own "my names" lists: a list that was saved on one would
  stay old on the other ([11-lookups.md](11-lookups.md)). A restart, and so every deployment, signs everyone out.
  During a deployment the earlier package and the new one run together for less than a minute. A
  turn that the earlier one saves after the new one read the records is kept in the storage, and
  its conversation is listed after the next start.
- The front end of App Service sends every request from one address. The limit of sign-in tries
  for one address ([03-accounts-and-sessions.md](03-accounts-and-sessions.md)) then counts all
  users together.
- At a first run the web application exists some minutes before its code. Its log then shows
  starts that fail with `No module named uvicorn`. The start after the package succeeds.
- The development sign-in route is closed on the web application: the platform sets
  `WEBSITE_SITE_NAME`. A person signs in with an account that the account tool made.
- The state is one file on one machine. A second engineer needs that file, or a Terraform
  backend that both can reach.
- When the address of the engineer changes, the deployment site refuses the package. Change
  `allowed_ips` and run the script again: the Azure resources change before the package is sent.
- `count_tokens` fetches the file of its encoding from a public address at its first use. The
  web application can reach it.
- The application reads a new price or a new setting only at a start. A change of a setting
  restarts it.

## Not in this change

- A container image, a registry and a Kubernetes chart: version C runs the code on App Service.
- A delivery pipeline. The script runs by hand.
- The load job on the App Service plan. A load runs on the machine of an engineer
  ([04-loading.md](04-loading.md)).
- A private network, a web firewall, monitoring and a standby region: the parts that version C
  leaves out.
- A shared Terraform backend.
