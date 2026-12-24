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


def _deploy(*options: str, folder: Path) -> subprocess.CompletedProcess[bytes]:
    # This path holds no `az`, `terraform` or `npm`: a call would end with status 127.
    shell = {"PATH": "/usr/bin:/bin", "HOME": str(folder), "AIA_ENV_DIR": str(folder)}
    return subprocess.run(  # noqa: S603, S607 - a script of the repository, fixed options
        ["bash", str(AZURE / "deploy.sh"), *options], env=shell, capture_output=True
    )


def test_a_mistyped_option_of_the_deploy_script(tmp_path: Path) -> None:
    done = _deploy("--plna", folder=tmp_path)
    assert done.returncode == 2 and b"Unknown option" in done.stderr


def test_no_settings_file(tmp_path: Path) -> None:
    done = _deploy(folder=tmp_path)
    assert done.returncode == 1 and b"terraform.tfvars" in done.stderr
