"""Zero-dependency localhost HTTP JSON API for AI agents integrating with outgetter.

Binds strictly to loopback addresses (``127.0.0.1``, ``localhost``, ``::1``)
unless ``allow_remote=True`` is explicitly requested. Serves offline Parquet
briefs, OpenAPI 3.1 discovery, evidence review scorecards, 30-team replays,
writable AI opinion journal entries, and bounded sandbox simulations.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from outgetter.ai_interface import (
    DEFAULT_DEMO_DIR,
    DEFAULT_PROCESSED_DIR,
    VERSION,
    build_capabilities_payload,
    build_evidence_review,
    build_summary_brief,
    build_teams_payload,
    run_ai_simulation,
    run_team_simulation,
)
from outgetter.journal import (
    VALID_OPINION_VERDICTS,
    append_ai_opinion,
    configure_logging,
    read_journal_entries,
)

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
MAX_BODY_BYTES = 65_536
MAX_JOURNAL_BODY_BYTES = 16_384


def build_openapi_spec() -> dict[str, object]:
    """Return an OpenAPI 3.1.0 specification describing the local HTTP API."""
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "outgetter Local AI API",
            "version": VERSION,
            "description": (
                "Offline loopback-only API exposing MLB pitching-staff Monte Carlo briefs, "
                "evidence review scorecards, 30-team same-roster replays, bounded simulations, "
                "and a writable AI analyst opinion journal."
            ),
        },
        "paths": {
            "/health": {"get": {"summary": "Readiness and active data source"}},
            "/openapi.json": {"get": {"summary": "OpenAPI 3.1.0 specification"}},
            "/api/v1/capabilities": {
                "get": {"summary": "Schemas, parameter bounds, glossary, and guardrails"}
            },
            "/api/v1/brief": {
                "get": {
                    "summary": "Summary brief with paired CIs, realism audit, and bootstrap",
                    "parameters": [
                        {"name": "season", "in": "query", "schema": {"type": "string"}},
                        {"name": "mode", "in": "query", "schema": {"type": "string"}},
                    ],
                }
            },
            "/api/v1/review": {
                "get": {
                    "summary": "Deterministic 5-check evidence review scorecard",
                    "parameters": [{"name": "season", "in": "query", "schema": {"type": "string"}}],
                }
            },
            "/api/v1/teams": {
                "get": {
                    "summary": "30 MLB clubs and cached same-roster replay summary",
                    "parameters": [
                        {"name": "season", "in": "query", "schema": {"type": "integer"}}
                    ],
                }
            },
            "/api/v1/journal": {
                "get": {
                    "summary": "Read newest JSONL run-journal and AI opinion entries",
                    "parameters": [{"name": "limit", "in": "query", "schema": {"type": "integer"}}],
                },
                "post": {
                    "summary": "Append a structured AI analyst opinion (max 16 KB)",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["actor", "verdict", "summary"],
                                    "properties": {
                                        "actor": {"type": "string"},
                                        "verdict": {
                                            "type": "string",
                                            "enum": sorted(VALID_OPINION_VERDICTS),
                                        },
                                        "summary": {"type": "string"},
                                        "season": {"type": "string"},
                                        "mode": {"type": "string"},
                                        "caveats_noted": {
                                            "type": "array",
                                            "items": {"type": "string"},
                                        },
                                        "recommended_next_experiment": {"type": "string"},
                                    },
                                }
                            }
                        },
                    },
                },
            },
            "/api/v1/simulate": {
                "post": {"summary": "Run bounded equal-payroll CRN simulation (max 64 KB)"}
            },
            "/api/v1/team-simulate": {
                "post": {
                    "summary": "Run same-roster simulation for one MLB club (max 64 KB)",
                }
            },
        },
    }


class _OutgetterHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        processed_dir: Path,
        demo_dir: Path,
        journal_path: Path | None,
    ) -> None:
        self.processed_dir = processed_dir
        self.demo_dir = demo_dir
        self.journal_path = journal_path
        super().__init__(server_address, handler_cls)


class _OutgetterHandler(BaseHTTPRequestHandler):
    server: _OutgetterHTTPServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        logger = configure_logging()
        logger.info("%s - %s", self.address_string(), format % args)

    def _send_json(self, status: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_object(self, max_bytes: int) -> dict[str, Any] | None:
        raw_len = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_len)
        except ValueError:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "invalid Content-Length header", "code": "bad_request"},
            )
            return None
        if length < 0 or length > max_bytes:
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {"error": f"body exceeds {max_bytes} bytes", "code": "payload_too_large"},
            )
            return None

        raw_body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            params = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": f"invalid JSON payload: {exc}", "code": "invalid_json"},
            )
            return None
        if not isinstance(params, dict):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "JSON body must be an object", "code": "invalid_json"},
            )
            return None
        return params

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if path == "/health":
                caps = build_capabilities_payload(
                    processed_dir=self.server.processed_dir,
                    demo_dir=self.server.demo_dir,
                )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "schema_version": "v1",
                        "version": VERSION,
                        "data_source": caps["data_source"],
                        "cached_seasons": caps["cached_seasons"],
                        "live_simulation_available": caps["live_simulation_available"],
                    },
                )
                return
            if path == "/openapi.json":
                self._send_json(HTTPStatus.OK, build_openapi_spec())
                return
            if path == "/api/v1/capabilities":
                self._send_json(
                    HTTPStatus.OK,
                    build_capabilities_payload(
                        processed_dir=self.server.processed_dir,
                        demo_dir=self.server.demo_dir,
                    ),
                )
                return
            if path == "/api/v1/brief":
                season = qs.get("season", ["all"])[0]
                mode = qs.get("mode", ["talent_neutral"])[0]
                self._send_json(
                    HTTPStatus.OK,
                    build_summary_brief(
                        season=season,
                        mode=mode,
                        processed_dir=self.server.processed_dir,
                        demo_dir=self.server.demo_dir,
                    ),
                )
                return
            if path == "/api/v1/review":
                season = qs.get("season", ["all"])[0]
                self._send_json(
                    HTTPStatus.OK,
                    build_evidence_review(
                        season=season,
                        processed_dir=self.server.processed_dir,
                        demo_dir=self.server.demo_dir,
                    ),
                )
                return
            if path == "/api/v1/teams":
                team_season = int(qs.get("season", ["2025"])[0])
                self._send_json(
                    HTTPStatus.OK,
                    build_teams_payload(
                        season=team_season,
                        processed_dir=self.server.processed_dir,
                        demo_dir=self.server.demo_dir,
                    ),
                )
                return
            if path == "/api/v1/journal":
                raw_lim = qs.get("limit", ["20"])[0]
                limit = int(raw_lim)
                if not 1 <= limit <= 200:
                    raise ValueError(f"limit={limit} out of bounds [1, 200]")
                entries = read_journal_entries(path=self.server.journal_path, limit=limit)
                self._send_json(
                    HTTPStatus.OK,
                    {"schema": "outgetter.journal/v1", "entries": entries},
                )
                return
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"error": f"route not found: {path}", "code": "not_found"},
            )
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc), "code": "bad_request"})
        except FileNotFoundError as exc:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc), "code": "cache_missing"}
            )

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path not in ("/api/v1/simulate", "/api/v1/team-simulate", "/api/v1/journal"):
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"error": f"route not found: {parsed.path}", "code": "not_found"},
            )
            return

        limit = MAX_JOURNAL_BODY_BYTES if parsed.path == "/api/v1/journal" else MAX_BODY_BYTES
        params = self._read_json_object(limit)
        if params is None:
            return

        try:
            if parsed.path == "/api/v1/journal":
                caps = build_capabilities_payload(
                    processed_dir=self.server.processed_dir,
                    demo_dir=self.server.demo_dir,
                )
                caveats = params.get("caveats_noted")
                if caveats is not None and not isinstance(caveats, list):
                    raise ValueError("caveats_noted must be a list of strings")
                entry, wpath = append_ai_opinion(
                    actor=str(params.get("actor", "")),
                    verdict=str(params.get("verdict", "")),
                    summary=str(params.get("summary", "")),
                    season=str(params.get("season", "all")),
                    mode=str(params.get("mode", "talent_neutral")),
                    data_source=str(caps["data_source"]),
                    caveats_noted=caveats,
                    recommended_next_experiment=str(params.get("recommended_next_experiment", "")),
                    path=self.server.journal_path,
                )
                self._send_json(
                    HTTPStatus.CREATED,
                    {
                        "schema": "outgetter.journal_write/v1",
                        "entry": asdict(entry),
                        "journal_path": str(wpath),
                    },
                )
                return

            if parsed.path == "/api/v1/team-simulate":
                result = run_team_simulation(
                    params,
                    processed_dir=self.server.processed_dir,
                    journal_path=self.server.journal_path,
                    actor="ai_http_api",
                )
                self._send_json(HTTPStatus.OK, result)
                return

            result = run_ai_simulation(
                params,
                processed_dir=self.server.processed_dir,
                journal_path=self.server.journal_path,
                actor="ai_http_api",
            )
            self._send_json(HTTPStatus.OK, result)
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc), "code": "bad_request"})
        except FileNotFoundError as exc:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc), "code": "cache_missing"}
            )


def create_api_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    demo_dir: Path = DEFAULT_DEMO_DIR,
    journal_path: Path | None = None,
    allow_remote: bool = False,
) -> ThreadingHTTPServer:
    """Create a loopback-enforced JSON HTTP API server (supports ``port=0`` for tests)."""
    if host not in LOOPBACK_HOSTS and not allow_remote:
        raise ValueError(f"refusing to bind non-loopback host {host!r} without allow_remote=True")
    return _OutgetterHTTPServer(
        (host, port),
        _OutgetterHandler,
        processed_dir=processed_dir,
        demo_dir=demo_dir,
        journal_path=journal_path,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for ``outgetter-api``."""
    configure_logging()
    parser = argparse.ArgumentParser(
        prog="outgetter-api",
        description="Start the localhost-only outgetter JSON HTTP API for AI agents.",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--allow-remote", action="store_true")
    parser.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    parser.add_argument("--demo-dir", type=Path, default=DEFAULT_DEMO_DIR)
    parser.add_argument("--journal-path", type=Path, default=None)
    args = parser.parse_args(argv)

    server = create_api_server(
        host=args.host,
        port=args.port,
        processed_dir=args.processed_dir,
        demo_dir=args.demo_dir,
        journal_path=args.journal_path,
        allow_remote=args.allow_remote,
    )
    print(f"outgetter-api listening on http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
