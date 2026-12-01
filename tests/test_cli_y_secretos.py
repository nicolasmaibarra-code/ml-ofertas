import logging

import httpx
import pytest

from ml_ofertas import cli
from ml_ofertas.alertas import TelegramError, TelegramNotificador
from ml_ofertas.logs import FiltroSecretos, registrar_secreto


def test_validate_config_ok(capsys):
    assert cli.main(["validate-config"]) == 0
    assert "Config OK" in capsys.readouterr().out


def test_validate_config_error(tmp_path, capsys):
    f = tmp_path / "w.yaml"
    f.write_text("productos:\n  - nombre: X\n    criterio: {tipo: precio_max, valor: 1}\n", encoding="utf-8")
    assert cli.main(["--config", str(f), "validate-config"]) == 2
    assert "query" in capsys.readouterr().err


def test_stats_sin_datos(tmp_path, capsys):
    assert cli.main(["--db", str(tmp_path / "h.duckdb"), "stats", "Kindle Paperwhite"]) == 0
    assert "Sin datos" in capsys.readouterr().out


def test_logs_redactan_secretos(caplog):
    registrar_secreto("TOKEN-SUPER-SECRETO-123")
    logger = logging.getLogger("test.secretos")
    logger.addFilter(FiltroSecretos())
    with caplog.at_level(logging.INFO):
        logger.info("url https://api.telegram.org/botTOKEN-SUPER-SECRETO-123/sendMessage")
    assert "TOKEN-SUPER-SECRETO-123" not in caplog.text
    assert "***" in caplog.text


def test_telegram_error_no_expone_token():
    def falla(req):
        raise httpx.ConnectError("fallo conectando a " + str(req.url))

    t = TelegramNotificador("BOT-TOKEN-123456", "1", transport=httpx.MockTransport(falla))
    with pytest.raises(TelegramError) as e:
        t.enviar("hola")
    assert "BOT-TOKEN-123456" not in str(e.value)


def test_telegram_envia_json():
    vistos = []

    def ok(req):
        vistos.append(req)
        return httpx.Response(200, json={"ok": True})

    TelegramNotificador("BOT-TOKEN-123456", "42", transport=httpx.MockTransport(ok)).enviar("hola")
    assert vistos[0].url.path == "/botBOT-TOKEN-123456/sendMessage"
    assert b'"chat_id":"42"' in vistos[0].content.replace(b" ", b"")
