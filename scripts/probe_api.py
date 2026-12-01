"""Paso 0: spike contra la API de Mercado Libre.

Uso (Windows, PowerShell, desde la raiz del repo):
    py -m pip install httpx python-dotenv
    py scripts/probe_api.py                       # query por defecto
    py scripts/probe_api.py --query "kindle paperwhite"

Lee ML_CLIENT_ID y ML_CLIENT_SECRET de .env. Imprime status codes, estructura
de campos y paginacion de cada endpoint, y guarda las respuestas crudas en
tests/fixtures/probe/ para usarlas como fixtures de tests.

Nunca imprime ni guarda el token ni el client_secret.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

API = "https://api.mercadolibre.com"
ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "probe"
SECRET_KEYS = {"access_token", "refresh_token", "client_secret", "token"}


def scrub(obj: Any) -> Any:
    """Saca cualquier clave que pueda ser un secreto antes de imprimir o guardar."""
    if isinstance(obj, dict):
        return {k: ("<redacted>" if k.lower() in SECRET_KEYS else scrub(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    return obj


def schema(obj: Any, prefix: str = "", depth: int = 0, max_depth: int = 4) -> list[str]:
    """Devuelve lineas 'ruta: tipo = ejemplo' para ver los campos reales."""
    lines: list[str] = []
    if depth > max_depth:
        return lines
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}.{k}" if prefix else k
            if isinstance(v, (dict, list)):
                lines.append(f"{path}: {type(v).__name__}" + (f"[{len(v)}]" if isinstance(v, list) else ""))
                lines.extend(schema(v, path, depth + 1, max_depth))
            else:
                ex = repr(v)
                lines.append(f"{path}: {type(v).__name__} = {ex[:70]}")
    elif isinstance(obj, list) and obj:
        lines.extend(schema(obj[0], f"{prefix}[0]", depth + 1, max_depth))
    return lines


def save(name: str, data: Any) -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    path = FIXTURES / f"{name}.json"
    path.write_text(json.dumps(scrub(data), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"   -> guardado {path.relative_to(ROOT)}")


def report(name: str, resp: httpx.Response, max_lines: int = 120) -> Any:
    print(f"\n=== {name} ===")
    print(f"GET {resp.request.url}")
    print(f"status: {resp.status_code}")
    try:
        data = resp.json()
    except ValueError:
        print(f"cuerpo no JSON: {resp.text[:300]!r}")
        return None
    if resp.status_code >= 400:
        print(f"error: {json.dumps(scrub(data), ensure_ascii=False)[:500]}")
    else:
        lines = schema(scrub(data))
        for line in lines[:max_lines]:
            print(f"   {line}")
        if len(lines) > max_lines:
            print(f"   ... ({len(lines) - max_lines} lineas mas)")
        if isinstance(data, dict):
            for key in ("paging", "total", "limit", "offset"):
                if key in data:
                    print(f"   PAGINACION {key}: {data[key]}")
    save(name, {"status_code": resp.status_code, "url": str(resp.request.url), "body": data})
    return data


def get_token(client: httpx.Client) -> str:
    cid = os.getenv("ML_CLIENT_ID")
    secret = os.getenv("ML_CLIENT_SECRET")
    if not cid or not secret:
        sys.exit("Faltan ML_CLIENT_ID / ML_CLIENT_SECRET en .env")
    resp = client.post(
        f"{API}/oauth/token",
        data={"grant_type": "client_credentials", "client_id": cid, "client_secret": secret},
        headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"},
    )
    print("=== POST /oauth/token ===")
    print(f"status: {resp.status_code}")
    body = resp.json()
    if resp.status_code != 200:
        sys.exit(f"No se pudo obtener token: {scrub(body)}")
    meta = {k: v for k, v in body.items() if k not in SECRET_KEYS}
    print(f"   campos devueltos: {sorted(body.keys())}")
    print(f"   metadatos (sin token): {meta}")
    save("oauth_token_meta", {"status_code": resp.status_code, "body": meta})
    return body["access_token"]


def first_list(data: Any, *keys: str) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in keys:
            if isinstance(data.get(k), list):
                return data[k]
    return []


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", default="iphone 15 128gb")
    parser.add_argument("--max-products", type=int, default=2, help="cuantos product_id inspeccionar")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    with httpx.Client(timeout=20) as client:
        token = get_token(client)
        client.headers["Authorization"] = f"Bearer {token}"

        # 1. Busqueda de catalogo (pagina 1 y 2 para ver paginacion)
        search = report(
            "products_search",
            client.get(
                f"{API}/products/search", params={"site_id": "MLA", "q": args.query, "status": "active"}
            ),
        )
        report(
            "products_search_offset",
            client.get(
                f"{API}/products/search",
                params={"site_id": "MLA", "q": args.query, "status": "active", "offset": 10, "limit": 10},
            ),
        )
        results = first_list(search, "results")
        product_ids = [r.get("id") for r in results if isinstance(r, dict) and r.get("id")]
        print(f"\nproduct_ids encontrados: {product_ids[:10]}")

        item_ids: list[str] = []
        seller_ids: list[int] = []
        for pid in product_ids[: args.max_products]:
            # 2. Detalle del producto
            report(f"product_{pid}", client.get(f"{API}/products/{pid}"))
            # 3. Ofertas del producto
            items = report(f"product_{pid}_items", client.get(f"{API}/products/{pid}/items"))
            for it in first_list(items, "results"):
                if isinstance(it, dict) and it.get("item_id"):
                    item_ids.append(it["item_id"])
                if isinstance(it, dict) and it.get("seller_id"):
                    seller_ids.append(it["seller_id"])
            # paginacion de ofertas
            report(
                f"product_{pid}_items_offset",
                client.get(f"{API}/products/{pid}/items", params={"offset": 5, "limit": 5}),
                max_lines=10,
            )

        # 4. Datos publicos del vendedor (para el filtro de reputacion)
        if seller_ids:
            report(f"user_{seller_ids[0]}", client.get(f"{API}/users/{seller_ids[0]}"), max_lines=40)

        # 5. Endpoints que se esperan bloqueados: documentar
        report("sites_search", client.get(f"{API}/sites/MLA/search", params={"q": args.query}), max_lines=20)
        if item_ids:
            report(f"item_{item_ids[0]}", client.get(f"{API}/items/{item_ids[0]}"), max_lines=20)
            report(
                "items_multiget",
                client.get(f"{API}/items", params={"ids": ",".join(item_ids[:3])}),
                max_lines=20,
            )

    print(f"\nListo. Fixtures en {FIXTURES.relative_to(ROOT)}. Pegame esta salida (no contiene secrets).")


if __name__ == "__main__":
    main()
