from f1_agent.config import Settings, get_settings

VARIABLES = ("GEMINI_API_KEY", "GEMINI_MODEL", "ADMIN_DSN", "READER_DSN")


def test_defaults_without_env(monkeypatch, tmp_path):
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    settings = get_settings()
    assert settings.gemini_api_key is None
    assert settings.gemini_model == "gemini-3.5-flash-lite"
    assert settings.admin_dsn == ""
    assert settings.reader_dsn == ""


def test_blank_key_counts_as_missing_and_extra_lines_are_ignored(monkeypatch, tmp_path):
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".env").write_text("GEMINI_API_KEY=\nPOSTGRES_PASSWORD=x\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert Settings().gemini_api_key is None


def test_key_is_hidden_in_repr(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    assert "not-a-real-key" not in repr(get_settings())
