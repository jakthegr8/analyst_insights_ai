from app import prompts


def test_every_prompt_has_a_version_and_a_text() -> None:
    versions = prompts.versions()
    assert {"router", "planner", "writer"} <= versions.keys()
    for name, version in versions.items():
        assert prompts.system_prompt(name)[0] == version != ""
        assert not prompts.system_prompt(name)[1].startswith("version:")
