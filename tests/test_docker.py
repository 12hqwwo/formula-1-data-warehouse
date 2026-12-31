"""Static checks of the Docker files. They do not run Docker."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SERVICES = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]


def _dockerfile() -> list[list[str]]:
    lines = (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines()
    return [line.split() for line in lines if line and not line.startswith("#")]


def test_api_gets_no_admin_access():
    env = SERVICES["api"]["environment"]
    assert set(env) == {"READER_DSN", "GEMINI_API_KEY", "GEMINI_MODEL"}
    assert "POSTGRES_PASSWORD" not in str(env)
    assert "env_file" not in SERVICES["api"]


def test_init_gets_no_model_key():
    assert set(SERVICES["init"]["environment"]) == {"ADMIN_DSN", "READER_PASSWORD"}
    assert "GEMINI" not in str(SERVICES["init"])


def test_services_start_in_order():
    assert SERVICES["init"]["depends_on"] == {"db": {"condition": "service_healthy"}}
    assert SERVICES["api"]["depends_on"] == {
        "init": {"condition": "service_completed_successfully"}
    }


def test_ports_are_local_only():
    ports = [port for service in SERVICES.values() for port in service.get("ports", [])]
    assert "127.0.0.1:8000:8000" in ports
    assert all(port.startswith("127.0.0.1:") for port in ports)


def test_passwords_have_no_default():
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for name in ("POSTGRES_PASSWORD", "READER_PASSWORD"):
        assert text.count("${" + name) == text.count("${" + name + ":?")


def test_dockerfile_copies_existing_paths_and_drops_root():
    lines = _dockerfile()
    sources = [part for line in lines if line[0] == "COPY" for part in line[1:-1]]
    assert {"pyproject.toml", "src", "sql", "data", "docs/knowledge"} <= set(sources)
    assert all((ROOT / source).exists() for source in sources)
    assert ["FROM", "python:3.12-slim"] in lines
    assert [line[1] for line in lines if line[0] == "USER"][-1] != "root"


def test_env_file_stays_out_of_the_image():
    assert ".env" in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
