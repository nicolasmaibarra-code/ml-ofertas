"""CLI: ml-ofertas run | stats | validate-config."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import __version__
from .alertas import ConsolaNotificador, Notificador, TelegramNotificador, pesos
from .api import MLAPIError, MLClient
from .config import ConfigError, Watchlist, cargar
from .historial import Historial
from .logs import configurar_logging, redactar
from .runner import correr
from .settings import Credenciales, cargar_credenciales

log = logging.getLogger("ml_ofertas")
CONFIG_DEFAULT = Path("config/watchlist.yaml")


def _notificador(cred: Credenciales, dry_run: bool) -> Notificador:
    if dry_run:
        return ConsolaNotificador()
    if not cred.telegram_configurado:
        raise ConfigError("Faltan TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID en .env (o usa --dry-run)")
    assert cred.telegram_bot_token and cred.telegram_chat_id
    return TelegramNotificador(cred.telegram_bot_token, cred.telegram_chat_id)


def _avisar_error(hist: Historial | None, notif: Notificador | None, mensaje: str, dry_run: bool) -> None:
    """Aviso de corrida fallida: como maximo uno por dia."""
    mensaje = redactar(mensaje)
    if notif is None:
        return
    if dry_run:
        notif.enviar(f"[dry-run] ml-ofertas: la corrida fallo\n{mensaje}")
        return
    if hist is not None and not hist.reservar_aviso_error(mensaje):
        log.info("Ya se mando un aviso de error hoy; no se repite")
        return
    try:
        notif.enviar(f"ml-ofertas: la corrida fallo\n{mensaje}")
    except Exception as e:  # noqa: BLE001 - el aviso de error no debe tapar el error original
        log.error("No se pudo mandar el aviso de error: %s", e)


def cmd_run(args: argparse.Namespace, wl: Watchlist) -> int:
    cred = cargar_credenciales()
    notif = _notificador(cred, args.dry_run)
    hist = Historial(args.db or wl.ejecucion.db_path)
    try:
        with MLClient(
            cred.ml_client_id or "",
            cred.ml_client_secret or "",
            token_cache=Path("data/token.json"),
            pausa_seg=wl.ejecucion.pausa_entre_requests_seg,
            max_reintentos=wl.ejecucion.max_reintentos,
        ) as api:
            res = correr(api, hist, wl, notif, dry_run=args.dry_run, solo=args.producto)
        for p in res.productos:
            estado = f"ERROR {p.error}" if p.error else f"{p.ofertas} ofertas, {p.incluidas} incluidas"
            log.info("Resumen %s: %s, %d alertas", p.nombre, estado, p.alertas)
        if res.fallo_total:
            _avisar_error(
                hist,
                notif,
                "Fallaron todos los productos:\n"
                + "\n".join(f"- {p.nombre}: {p.error}" for p in res.productos),
                args.dry_run,
            )
            return 1
        return 0
    except MLAPIError as e:
        log.error("Corrida fallida: %s", e)
        _avisar_error(hist, notif, str(e), args.dry_run)
        return 1
    finally:
        hist.close()


def cmd_stats(args: argparse.Namespace, wl: Watchlist) -> int:
    producto = wl.producto(args.nombre)
    with Historial(args.db or wl.ejecucion.db_path) as hist:
        r = hist.resumen(producto.nombre, args.dias)
    print(f"{producto.nombre} - ultimos {args.dias} dias (1 muestra por item y dia, solo ofertas filtradas)")
    if r.n == 0:
        print("  Sin datos todavia. Corre `ml-ofertas run --dry-run` unas cuantas veces primero.")
        return 0
    filas = [
        ("n", str(r.n)),
        ("mediana", pesos(r.mediana)),
        ("MAD", pesos(r.mad)),
        ("1.4826*MAD", pesos(1.4826 * r.mad)),
        ("p5", pesos(r.p5)),
        ("p25", pesos(r.p25)),
        ("min", pesos(r.minimo)),
        ("max", pesos(r.maximo)),
    ]
    for k, v in filas:
        print(f"  {k:<11} {v:>16}")
    if r.n < producto.min_muestras:
        print(
            f"  Atencion: n={r.n} < min_muestras={producto.min_muestras}; los criterios estadisticos no disparan."
        )
    print(f"  Criterio actual: {producto.criterio.describir()}")
    return 0


def cmd_validate(args: argparse.Namespace, wl: Watchlist) -> int:
    print(f"Config OK: {len(wl.productos)} productos")
    for p in wl.productos:
        origen = f"product_ids={p.product_ids}" if p.product_ids else f"query='{p.query}'"
        print(f"  - {p.nombre}: {origen}; {p.criterio.describir()}")
    return 0


def construir_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="ml-ofertas", description="Monitor de ofertas de Mercado Libre Argentina"
    )
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("--config", type=Path, default=CONFIG_DEFAULT, help="ruta a watchlist.yaml")
    ap.add_argument("--db", type=Path, default=None, help="ruta a la base DuckDB (pisa la de la config)")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="comando", required=True)

    run = sub.add_parser("run", help="corre una vez el monitoreo")
    run.add_argument("--dry-run", action="store_true", help="imprime las alertas en vez de mandarlas")
    run.add_argument("--producto", metavar="NOMBRE", help="corre solo este producto")
    run.set_defaults(func=cmd_run)

    stats = sub.add_parser("stats", help="distribucion historica de precios de un producto")
    stats.add_argument("nombre")
    stats.add_argument("--dias", type=int, default=30)
    stats.set_defaults(func=cmd_stats)

    val = sub.add_parser("validate-config", help="valida config/watchlist.yaml")
    val.set_defaults(func=cmd_validate)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    try:
        wl = cargar(args.config)
    except ConfigError as e:
        print(e, file=sys.stderr)
        return 2
    log_path = wl.ejecucion.log_path if args.comando == "run" else None
    configurar_logging("DEBUG" if args.verbose else "INFO", log_path)
    try:
        return args.func(args, wl)
    except ConfigError as e:
        print(e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
