"""The Terraform files and the deploy script (docs/specs/16-azure-deployment.md).

The files are read as text: a run of Terraform needs the Azure sign-in.
"""

import re
import subprocess
from pathlib import Path

AZURE = Path(__file__).resolve().parents[2] / "infra" / "azure"
MAIN = (AZURE / "terraform" / "main.tf").read_text()


def _resource(kind: str, name: str) -> str:
    """The text of one resource of `main.tf`, up to the next resource."""
    start = MAIN.index(f'resource "{kind}" "{name}" {{')
    end = MAIN.find("\nresource ", start + 1)
    return MAIN[start : end if end != -1 else None]


def _off(setting: str, text: str) -> bool:
    return re.search(rf"\b{setting}\s*=\s*false\b", text) is not None


def test_no_service_takes_a_key() -> None:
    assert _off("shared_access_key_enabled", _resource("azurerm_storage_account", "main"))
    assert _off("local_auth_enabled", _resource("azurerm_cognitive_account", "ai"))
    assert _off("local_authentication_enabled", _resource("azurerm_search_service", "main"))
    app = _resource("azurerm_linux_web_app", "app")
    assert _off("ftp_publish_basic_authentication_enabled", app)
    assert _off("webdeploy_publish_basic_authentication_enabled", app)
    assert re.search(r'type\s*=\s*"SystemAssigned"', app)


def test_the_parser_and_the_models_in_two_regions() -> None:
    parser = _resource("azurerm_cognitive_account", "parser")
    assert re.search(r"count\s*=\s*var\.models_location == null \? 0 : 1", parser)
    assert re.search(r"location\s*=\s*local\.place\n", parser)
    assert _off("local_auth_enabled", parser)
    models = _resource("azurerm_cognitive_account", "ai")
    assert "coalesce(var.models_location, local.place)" in models
    shared = MAIN[: MAIN.index("\nresource ")]
    each = r"for account in azurerm_cognitive_account\.parser :\s+"
    assert re.search(each + r'"parser" => \["Cognitive Services User", account\.id\]', shared)
    assert re.search(each + r'"AIA_AZURE_PARSER_URL" => "https://', shared)


def test_the_web_application_gets_the_data_roles_of_the_engineer() -> None:
    for name in ("app", "engineer"):
        roles = _resource("azurerm_role_assignment", name)
        assert re.search(r"for_each\s*=\s*local\.data_roles\n", roles), name


def test_an_address_that_is_not_named() -> None:
    app = _resource("azurerm_linux_web_app", "app")
    assert re.search(r'ip_restriction_default_action\s*=\s*"Deny"', app)
    assert re.search(r"scm_use_main_ip_restriction\s*=\s*true", app)
    # The list has no default, and an empty list is refused: nobody opens the site by leaving
    # the setting out.
    variables = (AZURE / "terraform" / "variables.tf").read_text()
    allowed = variables[: variables.index('variable "model_prices_usd_per_token"')]
    assert allowed.startswith('variable "allowed_ips"') and "default" not in allowed
    assert "length(var.allowed_ips) > 0" in allowed


def test_the_web_application_answers_over_http_2() -> None:
    assert re.search(r"http2_enabled\s*=\s*true", _resource("azurerm_linux_web_app", "app"))


def test_a_deleted_file_and_an_application_that_does_not_answer() -> None:
    storage = _resource("azurerm_storage_account", "main")
    for policy in ("delete_retention_policy", "container_delete_retention_policy"):
        assert re.search(rf"^ +{policy} {{\n +days = 7\n", storage, re.M), policy
    app = _resource("azurerm_linux_web_app", "app")
    assert re.search(r'health_check_path\s*=\s*"/healthz"', app)


def test_an_erased_note_is_gone() -> None:
    """The account of the notes keeps no version and no deleted file, and is there on request."""
    notes = _resource("azurerm_storage_account", "notes")
    assert _off("versioning_enabled", notes) and _off("shared_access_key_enabled", notes)
    assert "retention_policy" not in notes
    assert re.search(r"count\s*=\s*var\.private_notes \? 1 : 0", notes)


def test_the_model_deployments_stay_in_the_region() -> None:
    variables = (AZURE / "terraform" / "variables.tf").read_text()
    start = variables.index('variable "model_deployments"')
    defaults = variables[start : variables.index('variable "deployment_of_role"')]
    rows = re.findall(r'^ +([\w-]+) += \{.* kind = "(\w+)", capacity = (\d+) \}$', defaults, re.M)
    kinds = {name: kind for name, kind, _ in rows}
    assert set(kinds) == {"chat-small", "chat-load", "chat-writer", "embedding"}
    assert set(kinds.values()) == {"Standard"}
    # The two deployments of the small model share one regional quota.
    small = [int(capacity) for name, _, capacity in rows if name in ("chat-small", "chat-load")]
    assert len(small) == 2 and sum(small) <= 200


def test_a_price_that_leaves_the_cached_value_out() -> None:
    """Scenario: A price that leaves the cached value out."""
    variables = (AZURE / "terraform" / "variables.tf").read_text()
    start = variables.index('variable "model_prices_usd_per_token"')
    price = variables[start : variables.index('variable "name"')]
    assert "{ input = number, output = number, cached_input = optional(number) }" in price
    # Terraform gives null for a value that is left out, and the application takes no null.
    assert "AIA_MODEL_PRICES_USD_PER_TOKEN = jsonencode(local.prices)" in MAIN
    (prices,) = re.findall(r"^  prices = \{\n.*?^  \}$", MAIN, re.S | re.M)
    assert "in var.model_prices_usd_per_token" in prices and "if value != null" in prices


def test_a_second_environment_starts_from_the_same_checkout() -> None:
    """The checkout keeps the state path of the environment that ran last. Without
    `-reconfigure` the start of Terraform refuses another path, or offers to move the state."""
    (start,) = re.findall(r"^.*\btf init\b.*$", (AZURE / "deploy.sh").read_text(), re.M)
    assert "-reconfigure" in start and "-migrate-state" not in start
    assert '-backend-config="path=$ENV_DIR/terraform.tfstate"' in start


def _deploy(*options: str, folder: Path, **more: str) -> subprocess.CompletedProcess[bytes]:
    # This path holds no `az`, `terraform` or `npm`: a call would end with status 127.
    shell = {"PATH": "/usr/bin:/bin", "HOME": str(folder), "AIA_ENV_DIR": str(folder), **more}
    return subprocess.run(  # noqa: S603, S607 - a script of the repository, fixed options
        ["bash", str(AZURE / "deploy.sh"), *options], env=shell, capture_output=True
    )


def test_a_mistyped_option_of_the_deploy_script(tmp_path: Path) -> None:
    done = _deploy("--plna", folder=tmp_path)
    assert done.returncode == 2 and b"Unknown option" in done.stderr


def test_no_settings_file(tmp_path: Path) -> None:
    done = _deploy(folder=tmp_path)
    assert done.returncode == 1 and b"terraform.tfvars" in done.stderr


def _stand_ins(tmp_path: Path, served: str) -> tuple[Path, Path]:
    """A folder of tools that record their calls, and the file of the calls.

    `zip` keeps the mark of the package. `curl` answers a request for the mark with the shell
    text `served`, which may use `$MARK_FILE` and `$CALLS`.
    """
    tools, calls = tmp_path / "tools", tmp_path / "calls"
    tools.mkdir()
    record = '#!/bin/sh\necho "$(basename "$0") $*" >> "$CALLS"\n'
    mark = "web/dist/web/browser/package-mark.txt"
    bodies = {
        "zip": f'{record}if [ -f {mark} ]; then cp {mark} "$CALLS.mark"; fi\n',
        "curl": f'{record}MARK_FILE="$CALLS.mark"\n'
        f'case "$*" in *package-mark.txt) {served} ;; esac\n',
    }
    for name in ("az", "terraform", "npm", "uv", "zip", "curl", "sleep"):
        (tools / name).write_text(bodies.get(name, record))
        (tools / name).chmod(0o755)
    (tmp_path / "terraform.tfvars").write_text("")
    return tools, calls


def test_a_second_deployment(tmp_path: Path) -> None:
    """Scenario: A second deployment. Each tool is a stand-in that records its call.

    A stop would cancel the start of the new package and end the earlier one."""
    tools, calls = _stand_ins(tmp_path, served='cat "$MARK_FILE"')
    done = _deploy(folder=tmp_path, PATH=f"{tools}:/usr/bin:/bin", CALLS=str(calls))
    assert done.returncode == 0, done.stderr
    assert b"The application answers" in done.stdout
    lines = calls.read_text().splitlines()
    steps = [" ".join(call.split()[:3]) for call in lines]
    after_the_plan = steps[steps.index("terraform -chdir=" + str(AZURE / "terraform") + " apply") :]
    assert [step for step in after_the_plan if step.startswith(("az", "curl"))] == [
        "az webapp deploy",
        "curl --fail --silent",
        "curl --fail --silent",
    ]
    asked = [call.rsplit("/", 1)[-1] for call in lines if call.startswith("curl")]
    assert asked == ["package-mark.txt", "healthz"]
    assert re.fullmatch(r"\d+-\d+-\d+\n", Path(f"{calls}.mark").read_text())


def test_the_earlier_package_still_answers(tmp_path: Path) -> None:
    """Twice the web application serves the mark of another package, or none: no end yet."""
    # The first request finds no mark, the second one a mark of an earlier package.
    served = (
        'n=$(grep -c "^curl .*package-mark" "$CALLS"); '
        'if [ "$n" = 2 ]; then echo 1-2-3; elif [ "$n" -gt 2 ]; then cat "$MARK_FILE"; fi'
    )
    tools, calls = _stand_ins(tmp_path, served=served)
    done = _deploy(folder=tmp_path, PATH=f"{tools}:/usr/bin:/bin", CALLS=str(calls))
    assert done.returncode == 0, done.stderr
    assert done.stdout.count(b"The application answers") == 1
    waits = [call.split()[0] for call in calls.read_text().splitlines()]
    waits = [name for name in waits if name in ("curl", "sleep")]
    # A health check is made only when the mark is the one of this package.
    assert waits == ["curl", "sleep", "curl", "sleep", "curl", "curl"]
