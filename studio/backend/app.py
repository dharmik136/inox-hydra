"""
Inox Hydra - Core API Gateway & Lifespan Controller
====================================================================
FastAPI application orchestrating local creator analytics, post scheduling,
AI hook generation, 1080x1080 PDF carousel builds, and CRM lead pipelines.

Zero Cloud Egress Guarantee:
- Binds strictly to 127.0.0.1:8000.
- All drafts, metrics, leads, and tokens persisted in local SQLite (WAL mode).
- Interactive OpenAPI documentation available at /docs.
"""

import os
import io
import logging
import csv
import json
import sqlite3
import uuid
import re
from typing import Optional, List, Dict, Any
from urllib.parse import unquote
from datetime import datetime, date, timedelta, timezone
from contextlib import asynccontextmanager
import time

from fastapi import FastAPI, HTTPException, Response, UploadFile, File, Form, Request, Header, Depends, Query
from fastapi.responses import StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

try:
    from ..__version__ import __version__
except ImportError:
    import os as _os, sys as _sys
    _sys.path.insert(0, _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..")))
    from __version__ import __version__

try:
    from .database import get_db, init_db, seed_initial_data, create_draft, get_draft, list_drafts, checkpoint_db
    from .formatters import (
        to_sans_bold,
        to_sans_italic,
        to_serif_bold,
        to_serif_italic,
        to_blackboard_bold,
        to_underline,
        to_circled_numbers,
        to_monospace,
        to_strikethrough,
        clean_text_formatting,
        analyze_hook,
        calculate_dwell_metrics
    )
    from .repurposer import generate_10x_hooks, audit_linkedin_algorithm_safety, repurpose_content, get_ai_status, command_ai_engine
    from .leads import list_leads, add_lead, batch_add_leads, update_lead_status, delete_lead, generate_dm_script, export_leads_csv
    from .linkedin_client import linkedin_client
    from . import linkedin_client as linkedin_client_module
    from . import egress as egress_policy
    from .scheduler import (start_scheduler, shutdown_scheduler, native_scheduler,
                            parse_datetime_flexible, normalize_datetime_to_utc_iso,
                            is_queue_paused, set_queue_paused, LINKEDIN_HOLDS_KEY)
    from .agno_agent import agno_orchestrator
    from .agno_agentos import orchestrator
    from .image_studio import image_studio_manager, image_providers
    from .ingress import IngressMessageParser, TelegramIngressDaemon, ingress_daemon
    from .ingress import apply_settings as ingress_apply_settings
    from .crm import ICPScoringEngine, ReverseCRMManager, reverse_crm
    from .rate_limiter import rate_limiter, write_actor
    from . import hook_forms
    from . import universal_search
    from .gstack_governance import gstack_engine
    from .internal_sheet import internal_sheet_manager
    from . import onboarding
    from . import ingest_contract
    from . import changes
    from . import accounts
    from . import licensing
    from . import archive_import
    from . import analytics_export
    from . import today as today_module
    from . import insights
    from . import devtools
    from . import security
    from . import bridge_routing
    from . import desktop as desktop_integration
    from .migrations import describe as describe_schema
    from . import support as support_tools
    from . import safe_mode
    from . import updates as update_checker
    from .paths import (get_assets_dir, get_uploads_dir, get_generated_dir, get_data_dir,
                        get_frontend_dir, get_docs_dir, get_modules_docs_dir, get_backups_dir,
                        describe as describe_paths)
    from . import paths as paths_module
    from .docs_engine import (search_docs_fts, init_docs_search_index,
                              document_library, document_slug,
                              help_sections, section_meta, section_kind)
    from .carousel_engine import carousel_engine
    from . import post_identity
    from . import mcp_client
    from .browser_launcher import (
        detect_installed_browsers,
        create_desktop_shortcuts,
        launch_browser_with_extension,
        copy_extension_path_to_clipboard,
        get_extension_dir
    )
    try:
        from studio.core.telemetry_shard import telemetry_engine, telemetry_buffer
    except ImportError:
        try:
            from core.telemetry_shard import telemetry_engine, telemetry_buffer
        except ImportError:
            telemetry_engine = None
            telemetry_buffer = None
except ImportError:
    from database import get_db, init_db, seed_initial_data, create_draft, get_draft, list_drafts, checkpoint_db
    from formatters import (
        to_sans_bold,
        to_sans_italic,
        to_serif_bold,
        to_serif_italic,
        to_blackboard_bold,
        to_underline,
        to_circled_numbers,
        to_monospace,
        to_strikethrough,
        clean_text_formatting,
        analyze_hook,
        calculate_dwell_metrics
    )
    from repurposer import generate_10x_hooks, audit_linkedin_algorithm_safety, repurpose_content, get_ai_status, command_ai_engine
    from leads import list_leads, add_lead, batch_add_leads, update_lead_status, delete_lead, generate_dm_script, export_leads_csv
    from linkedin_client import linkedin_client
    import linkedin_client as linkedin_client_module
    import egress as egress_policy
    from scheduler import (start_scheduler, shutdown_scheduler, native_scheduler,
                           parse_datetime_flexible, normalize_datetime_to_utc_iso,
                           is_queue_paused, set_queue_paused, LINKEDIN_HOLDS_KEY)
    from agno_agent import agno_orchestrator
    from agno_agentos import orchestrator
    from image_studio import image_studio_manager, image_providers
    from ingress import IngressMessageParser, TelegramIngressDaemon, ingress_daemon
    from ingress import apply_settings as ingress_apply_settings
    from crm import ICPScoringEngine, ReverseCRMManager, reverse_crm
    from rate_limiter import rate_limiter, write_actor
    import hook_forms
    import universal_search
    from gstack_governance import gstack_engine
    from internal_sheet import internal_sheet_manager
    import onboarding
    import ingest_contract
    import changes
    import accounts
    import licensing
    import archive_import
    import analytics_export
    import today as today_module
    import insights
    import devtools
    import security
    import bridge_routing
    import desktop as desktop_integration
    from migrations import describe as describe_schema
    import support as support_tools
    import safe_mode
    import updates as update_checker
    from paths import (get_assets_dir, get_uploads_dir, get_generated_dir, get_data_dir,
                       get_frontend_dir, get_docs_dir, get_modules_docs_dir, get_backups_dir,
                        describe as describe_paths)
    import paths as paths_module
    from docs_engine import (search_docs_fts, init_docs_search_index,
                            document_library, document_slug,
                            help_sections, section_meta, section_kind)
    from carousel_engine import carousel_engine
    import post_identity
    import mcp_client
    from browser_launcher import (
        detect_installed_browsers,
        create_desktop_shortcuts,
        launch_browser_with_extension,
        copy_extension_path_to_clipboard,
        get_extension_dir
    )
    try:
        from studio.core.telemetry_shard import telemetry_engine, telemetry_buffer
    except ImportError:
        try:
            from core.telemetry_shard import telemetry_engine, telemetry_buffer
        except ImportError:
            telemetry_engine = None
            telemetry_buffer = None

OPENAPI_TAGS = [
    {"name": "Analytics", "description": "Creator metrics, impressions, period deltas, demographics, and CSV exports."},
    {"name": "Post Studio", "description": "Draft authoring, scheduling, real-time simulator validation, and post lifecycle."},
    {"name": "Media Studio & Dropzone", "description": "Drag-and-drop file uploads for Images, PDF Carousels, and MP4/WebM Videos."},
    {"name": "AI Image Studio", "description": "Multi-stage AI image generation with Agno prompt synthesis and 1%..100% progress tracking."},
    {"name": "AI Content Copilot", "description": "Agno AgentOS post drafting, hook generation, and dwell optimization."},
    {"name": "AI Command Engine", "description": "Dual-mode AI: Gemini 2.5 Flash cloud API & Antigravity local deterministic engine."},
    {"name": "Formatting & Audit", "description": "Unicode mathematical formatting, em-dash scrubber, and 2026 algorithm safety scoring."},
    {"name": "Leads & CRM", "description": "Prospect engagement pipeline, status transitions, and personalized DM scripts."},
    {"name": "Smart Queue", "description": "Cadence management and peak engagement time slots."},
    {"name": "LinkedIn Bridge", "description": "Passive session token synchronization and live analytics ingestion."},
    {"name": "Settings & Creator Profile", "description": "Creator branding, personal watermark configuration, and session bridge."},
    {"name": "Documentation", "description": "Interactive enterprise documentation suite and in-app playbook viewer."},
    {"name": "Ubiquitous Ingress", "description": "Outbound long-polling Telegram ingress, directive parser, and mobile fold analyzer."},
    {"name": "LinkedIn Native Scheduler", "description": "Voyager cloud pre-staging and self-healing morning grace window recovery."},
    {"name": "Enterprise Reverse CRM", "description": "Deterministic ICP scoring engine and anti-slop 1-to-1 contextual DM generation."},
    {"name": "Anti-Bot & Rate Limiting", "description": "Gaussian jitter request governor, human pacing, and single-writer WAL actor."},
    {"name": "Intelligence Sync & Radar", "description": "The hook rail's forms: the starter forms and the opt-in engineering pack, kept on this machine."},
    {"name": "G-Stack Multi-Agent Governance", "description": "Garry Tan 6-role virtual team governance, role backlogs, and multi-gate anti-slop audits."},
    {"name": "Internal Sheet & Concept Identifier", "description": "Visual screen element inspection, bug annotations, and zero-egress internal sheet tracking."},
    {"name": "Developer Tools", "description": "Maintainer only. Screen registry, state and migration inspectors, and annotation portability. Absent unless INOX_DEV_MODE is set."}
]

def _is_damaged_database(error: BaseException) -> bool:
    """A database file SQLite cannot read, as opposed to one that is only busy."""
    said = str(error).lower()
    return isinstance(error, sqlite3.DatabaseError) and (
        "malformed" in said or "not a database" in said or "encrypted" in said
        or not isinstance(error, sqlite3.OperationalError))


def _seal_plaintext_secrets() -> None:
    # An AI key saved before keys were sealed is still readable in the file
    # until something saves it again. Sealed here instead, once; a sealed
    # value is left alone, so this does nothing on every later start.
    try:
        from secret_settings import upgrade_plaintext as _upgrade_secrets
    except ImportError:
        from .secret_settings import upgrade_plaintext as _upgrade_secrets
    try:
        _conn = get_db()
        try:
            _upgrade_secrets(_conn)
        finally:
            _conn.close()
    except Exception:
        logging.getLogger("studio.vault").warning("Could not seal stored secrets at startup.", exc_info=True)


def _forgotten_before_restore() -> list:
    """
    The people forgotten in the live database whom backups may still hold.

    Read before a restore replaces that database: the lead_forgotten trigger
    notes each forgotten id in forgotten_in_backups until the creator removes
    them from backups too. A database too damaged to read has nothing to say.
    """
    try:
        conn = get_db()
        try:
            return [row[0] for row in conn.execute("SELECT lead_id FROM forgotten_in_backups")]
        finally:
            conn.close()
    except sqlite3.Error:
        return []


def _bring_up_restored(forgotten=()) -> int:
    """
    What a normal start does with the database, run once a restore has put
    one in place, by Brand Studio's Restore and by safe mode's alike.

    Brings it up to this build's schema, seals any key stored in plain text,
    and rebuilds the documentation index. Then forgets again everyone in
    `forgotten` the restored backup still holds: a backup made before someone
    was forgotten brought them back. Returns how many were forgotten again.
    """
    init_db()
    seed_initial_data()
    _seal_plaintext_secrets()
    try:
        init_docs_search_index()
    except Exception:
        logging.getLogger("studio.docs").warning("The documentation search index did not build.", exc_info=True)
    again = 0
    for lead_id in forgotten:
        # The one removal path every forget uses, whose trigger notes them for
        # removal from backups again.
        if reverse_crm.purge_lead(lead_id)["lead_deleted"]:
            again += 1
    return again


def _open_after_restore() -> None:
    """What a normal start does with the database, run again once safe mode has restored one."""
    _bring_up_restored()
    start_scheduler()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # A database SQLite cannot read starts the studio in safe mode rather than
    # not at all: one page that says what happened and offers the backups.
    # See safe_mode.py. Nothing below touches the damaged file.
    try:
        init_db()
        seed_initial_data()
    except sqlite3.DatabaseError as damaged:
        if not _is_damaged_database(damaged):
            raise
        safe_mode.enter(damaged)
    # Every other creator profile's database too, so switching to one, or the
    # scheduler visiting it, never meets a schema older than this build.
    for _profile in paths_module.profile_ids():
        if _profile == paths_module.get_active_profile_id():
            continue
        try:
            with paths_module.using_profile(_profile):
                init_db()
        except Exception:
            logging.getLogger("studio.profiles").warning(
                "Could not bring profile %s up to this build's schema.", _profile, exc_info=True)
    if not safe_mode.is_active():
        _seal_plaintext_secrets()
        # Decision D9: no profile beyond the first keeps a LinkedIn session.
        # One an earlier version kept is deleted now, in that profile's own
        # database, and its Local security panel says so once.
        try:
            linkedin_client_module.remove_sessions_beyond_the_first_profile()
        except Exception:
            logging.getLogger("studio.linkedin").warning(
                "Could not remove the sessions kept in profiles beyond the first.", exc_info=True)
        # A copy of an analytics export chosen by hand is kept for a day at
        # most, whether or not Setup is opened again, as the policy says.
        try:
            analytics_export.sweep_uploads()
        except OSError:
            logging.getLogger("studio.analytics_export").warning("Could not sweep old export copies.", exc_info=True)
    # The offline documentation index, built here rather than on whichever
    # search happened to run first. It was imported into this module and never
    # called, so the index was a snapshot of the corpus as it stood the first
    # time anyone searched, for the life of the database. Cheap: 38 files.
    # Not in safe mode: the index lives in the damaged file.
    try:
        if not safe_mode.is_active():
            init_docs_search_index()
    except Exception:
        # A documentation index that cannot build is not a reason to refuse to
        # start. search_docs_fts retries, and the reader opens documents from
        # disk either way. Logged through the docs_engine logger, which already
        # records the specific failures; this module declares none of its own,
        # and reaching for an undefined one here would turn a warning into a
        # NameError inside the startup path.
        logging.getLogger("studio.docs").warning(
            "The documentation search index did not build at startup.", exc_info=True
        )
    if not safe_mode.is_active():
        start_scheduler()
    # Maintainer only, like its routes (D4). A token in the environment alone
    # used to start it in a creator's install.
    if (os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("PRUDENT_TELEGRAM_BOT_TOKEN")) \
            and devtools.is_dev_mode():
        ingress_daemon.start_worker()
    else:
        # A bot the creator set up in Brand Studio's Local security tab runs
        # without dev mode (cycle 4, decision D6); nothing starts without
        # both the token and the chat id in the active profile's settings.
        try:
            ingress_apply_settings(at_startup=True)
        except Exception:
            logging.getLogger("studio.ingress").warning("Could not read the Telegram settings at startup.", exc_info=True)
    yield
    shutdown_scheduler()
    ingress_daemon.stop_worker()
    # Up to a batch of events waits in memory between flushes, and every stop
    # lost it. Written out now, while the files are still there to write to.
    if telemetry_buffer is not None:
        try:
            telemetry_buffer.flush()
        except Exception:
            logging.getLogger("studio.telemetry_shard").warning("Telemetry was not flushed at shutdown.",
                                                                exc_info=True)


# The interactive documentation is a maintainer tool, so it follows the same
# gate everything else maintainer facing does.
#
# It was not gated, and none of /openapi.json, /docs or /redoc begins with
# "/api", so the auth middleware never saw them either. A consumer build
# published a complete, unauthenticated map of its own API, including every
# devtools route it otherwise answers 404 for. That directly contradicted the
# invariant those 404s exist to maintain. Swagger UI also pulls its bundle
# from a CDN, which a product claiming zero egress should not do by default.
#
# Read from the environment rather than devtools.is_dev_mode(), because this
# runs before the database exists.
_DEV_DOCS = devtools.env_allows_dev_mode()

app = FastAPI(
    title="Inox Hydra",
    description="A self-hosted, local-first LinkedIn creator studio on localhost. Nothing leaves this machine unless a feature you switch on needs to.",
    version=__version__,
    openapi_url="/openapi.json" if _DEV_DOCS else None,
    docs_url="/docs" if _DEV_DOCS else None,
    redoc_url="/redoc" if _DEV_DOCS else None,
    openapi_tags=OPENAPI_TAGS,
    lifespan=lifespan
)

# CORS for the studio interface and the extension, and nothing else.
#
# This used to be allow_origins=["*"] with credentials enabled, which meant any
# page the creator had open in another tab could call this server and read the
# response. Binding to 127.0.0.1 never prevented that: the browser is already
# on this machine. See studio/backend/security.py for the full reasoning,
# including why LinkedIn itself is not on this list.
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(security.allowed_origins()),
    allow_origin_regex=r"^chrome-extension://[a-z]{32}$",
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", security.TOKEN_HEADER],
)


# -------------------------------------------------------------
# One error boundary
#
# Without these, any error a route did not catch answered a bare
# "500 Internal Server Error" in plain text, which the interface showed as
# "The studio refused this request (500)". Worse, a request carrying half an
# emoji (a lone UTF-16 surrogate) or a NaN failed validation, and FastAPI's own
# 422 handler then crashed echoing that input back, so the extension's capture
# was answered 500 and resent for ever.
#
# Every answer below is JSON in the shape refusalFrom() in the interface
# reads: {"detail": {"code", "message"}} or, for validation, a list of
# {"loc", "msg", "type"}. None carries a traceback, the request's input, or a
# stored value. The traceback goes to the log only.
# -------------------------------------------------------------
_error_log = logging.getLogger("studio.errors")

# The access log keeps paths, never query strings, and only the requests that
# failed or changed something. See log_setup.py.
try:
    from . import log_setup
except ImportError:
    import log_setup
log_setup.install()

try:
    from fastapi.exceptions import RequestValidationError
    from pydantic import ValidationError as _PydanticValidationError
except ImportError:  # pragma: no cover
    RequestValidationError = _PydanticValidationError = None


def _printable(text: Any) -> str:
    """Text that can always be encoded as UTF-8: a lone surrogate becomes U+FFFD."""
    return str(text).encode("utf-8", "replace").decode("utf-8") if text is not None else ""


def _studio_error(status: int, code: str, message: str, headers: Optional[Dict[str, str]] = None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": {"code": code, "message": message}}, headers=headers)


def _validation_answer(errors) -> JSONResponse:
    detail = []
    for error in errors or []:
        detail.append({
            "loc": [_printable(part) if not isinstance(part, int) else part for part in error.get("loc", ())],
            "msg": _printable(error.get("msg", "")),
            "type": _printable(error.get("type", "")),
        })
    return JSONResponse(status_code=422, content={"detail": detail})


def _database_trouble(error: BaseException) -> Optional[JSONResponse]:
    """The answer for a database or disk failure a person can act on, or None."""
    said = str(error).lower()
    full = (isinstance(error, OSError) and getattr(error, "errno", None) == 28) or "disk is full" in said \
        or "database or disk is full" in said
    if full:
        return _studio_error(
            503, "disk_full",
            "The drive that holds the studio's data is full, so this was not saved. "
            f"Free some space on it (the data folder is {paths_module.get_app_home()}) and try again.",
        )
    if isinstance(error, sqlite3.OperationalError) and ("locked" in said or "busy" in said):
        return _studio_error(
            503, "studio_busy",
            "The studio's database is busy with another task, such as an import, a backup or a second "
            "copy of the studio. Nothing was saved. Try again in a moment.",
            headers={"Retry-After": "5"},
        )
    if isinstance(error, sqlite3.DatabaseError) and ("malformed" in said or "not a database" in said):
        return _studio_error(
            503, "database_damaged",
            "The studio's database file is damaged, so this could not be read or saved. Restore your "
            "newest backup: run \"python -m studio.cli doctor\", which prints the exact restore command, "
            "then start the studio again.",
        )
    return None


_LONE_SURROGATE = re.compile("[\ud800-\udfff]")
_SURROGATE_ESCAPE = re.compile(rb"\\u[dD][89a-fA-F][0-9a-fA-F]{2}")


def _without_lone_surrogates(value: Any) -> Any:
    if isinstance(value, str):
        return _LONE_SURROGATE.sub("", value)
    if isinstance(value, list):
        return [_without_lone_surrogates(item) for item in value]
    if isinstance(value, dict):
        return {_without_lone_surrogates(k): _without_lone_surrogates(v) for k, v in value.items()}
    return value


class DropLoneSurrogates:
    """
    Removes half-characters from a JSON body before any route reads it.

    JavaScript cuts strings in UTF-16 units, so a client that trims text to a
    length can cut an emoji in half, and JSON.stringify then sends the lone
    half as an escape such as \\ud83d. Python decodes it into a string nothing
    can store or encode: SQLite refused it, and the extension's lead was lost.
    A lone half shows as nothing on any screen, so it is dropped and the rest
    of the text is kept. A whole pair decodes to one character and is never
    touched. Only a body that contains such an escape is re-read.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope.get("path", "").startswith("/api"):
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        if b"json" not in headers.get(b"content-type", b""):
            return await self.app(scope, receive, send)

        chunks, more = [], True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                return await self.app(scope, _replay([message], receive), send)
            chunks.append(message.get("body", b""))
            more = message.get("more_body", False)
        body = b"".join(chunks)

        if _SURROGATE_ESCAPE.search(body):
            try:
                cleaned = _without_lone_surrogates(json.loads(body))
                body = json.dumps(cleaned, ensure_ascii=False).encode("utf-8")
                scope = dict(scope)
                scope["headers"] = [(k, v) for k, v in scope["headers"] if k != b"content-length"] + [
                    (b"content-length", str(len(body)).encode("ascii"))]
            except ValueError:
                pass  # Not JSON at all: the route's own validation answers it.
        return await self.app(scope, _replay([{"type": "http.request", "body": body, "more_body": False}], receive),
                              send)


def _replay(messages, then):
    """Hands back the messages already read, then whatever the client sends next."""
    pending = list(messages)

    async def receive():
        if pending:
            return pending.pop(0)
        return await then()

    return receive


app.add_middleware(DropLoneSurrogates)


async def _safe_mode_answer(request: Request):
    """
    Every answer while the database is damaged. See safe_mode.py.

    Called from enforce_local_access after its checks, so the restore button
    needs the same token as everything else, and the page load still hands
    the interface its cookie.
    """
    from fastapi.responses import HTMLResponse

    path = request.scope.get("path", "")
    if path == "/api/v1/health":
        # Still 200 with the app's name, so the desktop shell opens its window
        # onto the page below instead of waiting on a splash for ever.
        return JSONResponse({"status": "safe_mode", "app": "inox-hydra", "version": __version__})
    if path == safe_mode.STATE_PATH and request.method == "GET":
        return JSONResponse(await run_in_threadpool(safe_mode.describe))
    if path == safe_mode.RESTORE_PATH and request.method == "POST":
        try:
            name = str((await request.json() or {}).get("name") or "")
        except Exception:
            name = ""
        try:
            result = await run_in_threadpool(safe_mode.restore, name, _open_after_restore)
        except ValueError as refused:
            return _studio_error(409, "not_restorable", str(refused))
        except Exception as failed:
            _error_log.error("Safe-mode restore failed", exc_info=True)
            return _studio_error(500, "restore_failed", _printable(failed))
        return JSONResponse(result)
    if path.startswith("/api"):
        described = await run_in_threadpool(safe_mode.describe)
        return _studio_error(503, "database_damaged", described["message"])
    return HTMLResponse(await run_in_threadpool(safe_mode.page), status_code=503)


@app.exception_handler(RequestValidationError)
async def _answer_invalid_request(request: Request, error):
    return _validation_answer(error.errors())


@app.exception_handler(_PydanticValidationError)
async def _answer_invalid_value(request: Request, error):
    # A model built inside a route from the request's values, such as an
    # agent's input contract, is the request's fault, not the studio's.
    return _validation_answer(error.errors(include_url=False, include_input=False, include_context=False))


@app.exception_handler(ingest_contract.RefusedIngest)
async def _answer_refused_ingest(request: Request, error):
    # A capture the studio refuses and the creator can act on. The body
    # carries the reason code beside the sentence, and repeats the sentence
    # as `detail` so every reader written before the contract still works.
    return JSONResponse(status_code=409, content=ingest_contract.refusal_body(error.reason, error.message))


@app.exception_handler(sqlite3.Error)
async def _answer_database_error(request: Request, error):
    answer = _database_trouble(error)
    if answer is not None:
        _error_log.warning("%s %s: %s", request.method, request.scope.get("path", ""), _printable(error))
        return answer
    return _answer_unexpected_error_now(request, error)


@app.exception_handler(OSError)
async def _answer_os_error(request: Request, error):
    answer = _database_trouble(error)
    if answer is not None:
        _error_log.warning("%s %s: %s", request.method, request.scope.get("path", ""), _printable(error))
        return answer
    return _answer_unexpected_error_now(request, error)


def _answer_unexpected_error_now(request: Request, error: BaseException, log: bool = True) -> JSONResponse:
    if log:
        _error_log.error("%s %s failed", request.method, request.scope.get("path", ""),
                         exc_info=(type(error), error, error.__traceback__))
    return _studio_error(
        500, "internal_error",
        "Something went wrong inside the studio and this did not finish. Nothing more is shown here; "
        "the details are in the studio's log (engine.log in the logs folder).",
    )


@app.exception_handler(Exception)
async def _answer_unexpected_error(request: Request, error):
    # Starlette raises the error again after this answer is sent, and the
    # server logs its traceback then, so it is not logged twice here.
    return _answer_unexpected_error_now(request, error, log=False)


@app.middleware("http")
async def enforce_local_access(request: Request, call_next):
    """
    Host, origin and token, checked before anything reaches a route.

    Applied as middleware rather than as a dependency on each route so that a
    new endpoint is protected the moment it is written. A route that has to be
    remembered about is a route that will eventually be forgotten about.
    """
    # scope["path"], not request.url.path.
    #
    # Starlette reconstructs request.url from the path PLUS the raw Host header
    # as the netloc, then re-splits it. A Host of "127.0.0.1:8000/x" therefore
    # yields request.url.path == "/x/api/v1/..." while the router still matches
    # scope["path"] == "/api/v1/...". Gating on the reconstructed value let a
    # caller move their own request out from behind this check while still
    # reaching the endpoint. Reading the same value the router reads closes
    # that by construction rather than by relying on Starlette's Host parsing.
    path = request.scope.get("path", "")
    host_header = request.headers.get("host")
    port = security.extract_port(host_header)

    # The Host check applies to everything, not only /api.
    #
    # It used to guard the API alone, which left the SPA and the /assets mount
    # answering a rebound origin. That is enough for an attacker who points
    # their domain at 127.0.0.1 to read the creator's uploaded and generated
    # media from a page they control, and to fingerprint the install.
    if not security.is_loopback_host(host_header):
        return JSONResponse(
            status_code=403,
            content={"detail": "This server answers on loopback only."},
        )

    if path.startswith("/api") and not security.request_is_exempt(path):
        # Preflight carries no credentials by design. CORSMiddleware has
        # already decided whether the origin may ask.
        if request.method != "OPTIONS":
            if not security.is_allowed_origin(request.headers.get("origin"), port):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "This origin is not permitted to use the local studio."},
                )

            supplied = (
                request.headers.get(security.TOKEN_HEADER)
                or request.cookies.get(security.TOKEN_COOKIE)
            )
            if not security.constant_time_match(supplied, security.get_or_create_token()):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Missing or invalid studio token."},
                )

    if safe_mode.is_active():
        response = await _safe_mode_answer(request)
    else:
        response = await call_next(request)

    # Hand the interface its token as it loads. SameSite=Strict is the part
    # that matters: a browser will not attach this cookie to a request started
    # by any other site, so a hostile page cannot borrow the creator's session
    # even from the same machine.
    if not path.startswith("/api") and security.is_loopback_host(host_header):
        response.set_cookie(
            key=security.TOKEN_COOKIE,
            value=security.get_or_create_token(),
            # HttpOnly, so no script on this origin can read the token.
            #
            # This was briefly false, on the assumption that the extension
            # needed script access. It does not: chrome.cookies.get is a
            # privileged extension API that reads HttpOnly cookies given host
            # permission, which the extension holds for 127.0.0.1:8000. The
            # only thing the false setting bought was letting any script on
            # this origin exfiltrate the token, which turns an XSS here into
            # full API access.
            httponly=True,
            samesite="strict",
            path="/",
            max_age=60 * 60 * 24 * 365,
        )

    return response


# Which creator profile a window is showing. The interface sends it on every
# request, and every trusted answer carries the profile that served it.
PROFILE_HEADER = "X-Inox-Profile"


def _is_trusted_api_request(request: Request) -> bool:
    """
    The checks enforce_local_access makes, asked again here.

    pin_creator_profile is the outer middleware, so it runs before the
    security one. Without these it would tell an unauthenticated caller which
    profile is active, and refuse its writes with a different code than the
    401 it is owed.
    """
    path = request.scope.get("path", "")
    if not path.startswith("/api") or security.request_is_exempt(path):
        return False
    host = request.headers.get("host")
    if not security.is_loopback_host(host):
        return False
    if not security.is_allowed_origin(request.headers.get("origin"), security.extract_port(host)):
        return False
    supplied = request.headers.get(security.TOKEN_HEADER) or request.cookies.get(security.TOKEN_COOKIE)
    return security.constant_time_match(supplied, security.get_or_create_token())


def _profile_name(profile_id: str) -> str:
    try:
        account = accounts.get_account(profile_id)
    except Exception:
        account = None
    return (account or {}).get("name") or profile_id[:64]


@app.middleware("http")
async def pin_creator_profile(request: Request, call_next):
    """
    Resolves the active creator profile once, at the start of each request.

    Every connection the request opens then goes to the same profile's
    database, even if the creator switches profile while it is running. A
    switch takes effect from the next request.

    A write from a window that still shows another profile is refused. The
    active profile is one value for the whole studio, so a second window left
    on profile A went on saving into profile B after another window switched,
    while still showing A and reporting SAVED: one client's confidential draft
    landed in another client's profile. The interface names the profile it
    loaded with in X-Inox-Profile; a write naming one that is no longer active
    is a 409 the window shows, and changes nothing. Reads still answer, and
    each answer names the active profile, which is how the window notices.
    The profile routes themselves are exempt: switching from a stale window is
    the creator's explicit choice, and it reloads that window.
    """
    active = paths_module.get_active_profile_id()
    trusted = _is_trusted_api_request(request)
    shown = request.headers.get(PROFILE_HEADER)
    path = request.scope.get("path", "")
    if (
        trusted
        and shown
        and shown != active
        and request.method not in ("GET", "HEAD", "OPTIONS")
        and not path.startswith("/api/v1/accounts")
    ):
        response = JSONResponse(
            status_code=409,
            content={
                "detail": {
                    "code": "profile_changed",
                    "message": (
                        f"This window still shows {_profile_name(shown)}, but the studio has "
                        f"switched to {_profile_name(active)} in another window. Nothing was "
                        "changed. Copy anything you have not saved, then reload this window."
                    ),
                }
            },
        )
    else:
        # A bridge request names the LinkedIn account it was read in, and goes
        # to the profile that has confirmed that account (bridge_routing).
        account = request.headers.get(bridge_routing.ACCOUNT_HEADER) if trusted else None
        decision, routed = ("pass", None)
        if account:
            decision, routed = await run_in_threadpool(bridge_routing.decide, path, account)
        if decision == "held":
            vanity = account.strip().lower()
            response = JSONResponse(status_code=202, content={
                "status": "held", "outcome": "held", "reason": "no_profile_for_account", "account": vanity,
                "message": bridge_routing.held_message(vanity), "show": False,
                "contract_version": ingest_contract.CONTRACT_VERSION})
        elif decision == "skip":
            response = JSONResponse(content={
                "status": "skipped", "outcome": ingest_contract.NOTHING_NEW, "reason": "no_profile_for_account",
                "message": bridge_routing.held_message(account.strip().lower()), "show": False,
                "contract_version": ingest_contract.CONTRACT_VERSION})
        else:
            with paths_module.using_profile(routed or active):
                response = await call_next(request)
    if trusted:
        response.headers[PROFILE_HEADER] = active
    return response


# -------------------------------------------------------------
# Pydantic Request Models
# -------------------------------------------------------------
class PostCreate(BaseModel):
    content: str
    media_urls: Optional[List[str]] = []
    status: Optional[str] = "draft"
    scheduled_for: Optional[str] = None
    tags: Optional[List[str]] = []


class PostUpdate(BaseModel):
    content: Optional[str] = None
    media_urls: Optional[List[str]] = None
    status: Optional[str] = None
    scheduled_for: Optional[str] = None
    tags: Optional[List[str]] = None


class ReschedulePayload(BaseModel):
    scheduled_for: str


class FormatRequest(BaseModel):
    text: str = Field(..., max_length=20000)


class ImageGenerateRequest(BaseModel):
    concept: str = Field(..., max_length=2000)
    aspect_ratio: Optional[str] = "1:1"
    visual_style: Optional[str] = "photorealistic"
    color_palette: Optional[str] = "navy_cyan"
    lighting: Optional[str] = "studio"
    render_quote_overlay: Optional[bool] = True
    custom_quote_text: Optional[str] = None
    custom_quote_author: Optional[str] = None
    eliminate_provider_watermark: Optional[bool] = True
    apply_personal_watermark: Optional[bool] = False
    personal_watermark_text: Optional[str] = None
    personal_watermark_position: Optional[str] = "bottom_right"
    personal_watermark_style: Optional[str] = "glass_pill"

    @field_validator("concept")
    @classmethod
    def validate_concept_non_empty(cls, v: str) -> str:
        s = v.strip() if isinstance(v, str) else ""
        if not s:
            raise ValueError("concept cannot be empty or only whitespace")
        # The image agent's own contract needs three characters. Said here, at
        # the boundary, instead of as a 500 on Preview and a pydantic dump
        # in Generate's failure message.
        if len(s) < 3:
            raise ValueError("the concept needs at least 3 characters, for example \"AI chip\" rather than \"AI\"")
        return s[:2000]


class CreatorProfilePayload(BaseModel):
    # Bounded: a 10 MB name was stored and then returned by every later read.
    name: Optional[str] = Field("", max_length=200)
    headline: Optional[str] = Field("", max_length=500)
    company: Optional[str] = Field("", max_length=200)
    brand_watermark_text: Optional[str] = Field("", max_length=200)
    brand_watermark_position: Optional[str] = Field("bottom_right", max_length=64)
    brand_watermark_style: Optional[str] = Field("glass_pill", max_length=64)
    brand_watermark_enabled: Optional[bool] = True
    eliminate_provider_watermark_default: Optional[bool] = True
    default_aspect_ratio: Optional[str] = Field("1:1", max_length=16)
    default_visual_style: Optional[str] = Field("photorealistic", max_length=64)


class CopilotRequest(BaseModel):
    raw_content: str
    # No default: an audience nobody gave is not told to the model (F2-N2).
    target_audience: Optional[str] = None
    post_format: Optional[str] = "framework_breakdown"
    attached_media_type: Optional[str] = None


class LeadCreate(BaseModel):
    name: str
    headline: Optional[str] = ""
    company: Optional[str] = ""
    profile_url: Optional[str] = ""
    engagement_type: Optional[str] = "Commented"
    post_id: Optional[str] = ""
    status: Optional[str] = "New Lead"
    notes: Optional[str] = ""


class LeadStatusUpdate(BaseModel):
    status: str
    notes: Optional[str] = None


class CookiePayload(BaseModel):
    li_at: str
    JSESSIONID: str
    # The account signed in to that browser, as the bridge noted it on the
    # creator's own profile, and its member URN, which Send to LinkedIn names
    # as the author. Absent from an older extension.
    vanity: Optional[str] = Field(None, max_length=100)
    member_urn: Optional[str] = Field(None, max_length=120)


class AIConfigureRequest(BaseModel):
    provider: str
    api_key: Optional[str] = ""
    model: Optional[str] = None
    base_url: Optional[str] = None


class AICommandPayload(BaseModel):
    command: str
    context: Optional[str] = None
    draft_context: Optional[str] = None

    def resolved_context(self) -> Optional[str]:
        return self.context if self.context is not None else self.draft_context


# -------------------------------------------------------------
# Module 1: Analytics Endpoints (Multi-Range & Period Deltas)
# (Modularized into studio/backend/routers/analytics.py)
# -------------------------------------------------------------
try:
    from .routers import analytics as analytics_router_module
except (ImportError, ValueError):
    from routers import analytics as analytics_router_module

app.include_router(analytics_router_module.router)

get_range_days = analytics_router_module.get_range_days
get_kpis = analytics_router_module.get_kpis
get_analytics_overview = analytics_router_module.get_analytics_overview
export_analytics = analytics_router_module.export_analytics
get_posts_leaderboard = analytics_router_module.get_posts_leaderboard
get_post_leads_attribution = analytics_router_module.get_post_leads_attribution


# -------------------------------------------------------------
# Module 2: Post Studio & Simulator Endpoints
# (Modularized into studio/backend/routers/posts.py)
# -------------------------------------------------------------
try:
    from .routers import posts as posts_router_module
except (ImportError, ValueError):
    from routers import posts as posts_router_module

app.include_router(posts_router_module.router)

list_posts = posts_router_module.list_posts
create_post = posts_router_module.create_post
update_post = posts_router_module.update_post
reschedule_post = posts_router_module.reschedule_post
delete_post = posts_router_module.delete_post


@app.post("/api/posts/{post_id}/publish-now", tags=["LinkedIn Native Scheduler"])
def publish_post_now(post_id: str):
    """
    Records that a post the creator wrote has gone out.

    Normalizes status to published, records UTC published_at, and then does
    what an imported own post does: arms the fingerprint that will recognise
    the post on LinkedIn, writes the publication record so every surface that
    reads own_posts can see it, and creates its engagement row. This used to
    write two columns, so the studio could not see its own published post
    until the extension imported it back from LinkedIn.
    """
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM posts WHERE id = ?", (post_id,))
        existing = cursor.fetchone()
        if not existing:
            conn.close()
            raise HTTPException(status_code=404, detail="Post not found")

        if existing["status"] == "published":
            conn.close()
            raise HTTPException(status_code=400, detail="Post is already published")

        now_iso = datetime.now(timezone.utc).isoformat()
        # One transaction: a post is either published with everything that
        # follows from it, or not published.
        with conn:
            conn.execute("""
            UPDATE posts
            SET status = 'published', published_at = ?
            WHERE id = ?
            """, (now_iso, post_id))
            recorded = post_identity.record_publication(conn, post_id, published_at=now_iso)
        conn.close()

        return {
            "status": "success",
            "message": "Post published immediately.",
            "post_id": post_id,
            "published_at": now_iso,
            "publication_urn": recorded.get("publication_urn"),
            "content_fingerprint": recorded.get("content_fingerprint"),
        }
    finally:
        conn.close()


# -------------------------------------------------------------
# Module 3: Media Studio & Unified Drag-and-Drop Dropzone
# -------------------------------------------------------------
# The largest file each kind of upload accepts. Documents and video match what
# LinkedIn itself takes (100 MB per document, 5 GB per video); images are
# capped well above what a post image needs. There was no limit at all, and
# the whole file was read into memory, so a large video could take the studio
# down mid-session.
MEDIA_UPLOAD_CAPS = {
    "image": 50 * 1024 * 1024,
    "carousel": 100 * 1024 * 1024,
    "video": 5 * 1024 * 1024 * 1024,
}
MEDIA_UPLOAD_CHUNK = 1024 * 1024


def _readable_size(size: int) -> str:
    for unit, step in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if size >= step:
            return f"{size / step:.0f} {unit}" if size % step == 0 else f"{size / step:.1f} {unit}"
    return f"{size} bytes"


@app.post("/api/media/upload", tags=["Media Studio & Dropzone"])
def upload_media_file(file: UploadFile = File(...)):
    """
    Unified drag-and-drop media upload handler supporting:
    - Single & Multi-Images (.png, .jpg, .jpeg, .webp)
    - Multi-Slide Document Carousels (.pdf)
    - High-Definition Video (.mp4, .webm)
    """
    filename = file.filename or "uploaded_media"
    ext = os.path.splitext(filename)[1].lower()

    ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
    ALLOWED_DOC_EXTS = {".pdf"}
    ALLOWED_VIDEO_EXTS = {".mp4", ".webm"}

    if ext in ALLOWED_IMAGE_EXTS:
        media_type = "image"
    elif ext in ALLOWED_DOC_EXTS:
        media_type = "carousel"
    elif ext in ALLOWED_VIDEO_EXTS:
        media_type = "video"
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: Images (.png, .jpg, .webp), Carousels (.pdf), Videos (.mp4, .webm)"
        )

    uploads_dir = get_uploads_dir()

    clean_name = re.sub(r'[^a-zA-Z0-9_\.-]', '_', filename)
    safe_name = f"{uuid.uuid4().hex[:8]}_{clean_name}"
    file_path = os.path.join(uploads_dir, safe_name)

    cap = MEDIA_UPLOAD_CAPS[media_type]
    too_big = HTTPException(
        status_code=413,
        detail=f"That file is larger than the {_readable_size(cap)} the studio accepts for a {media_type}.",
    )
    declared = getattr(file, "size", None)
    if isinstance(declared, int) and declared > cap:
        raise too_big

    # The signature checks below need only the start of the file; the rest is
    # copied to disk in chunks, so memory stays bounded whatever the size.
    # A plain function, so this runs on the thread pool: the disk and database
    # work below no longer holds up every other request while it waits.
    content = file.file.read(64 * 1024)
    size_bytes = len(content)

    if size_bytes == 0:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty (0 bytes). Please upload a valid media file."
        )

    # Validate file signatures against declared extension
    if ext == ".pdf":
        if b"%PDF-" not in content[:1024]:
            raise HTTPException(
                status_code=400,
                detail="Invalid PDF format. The file content does not match the .pdf extension."
            )
    elif ext == ".png":
        if not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(
                status_code=400,
                detail="Invalid PNG format. The file content does not match the .png extension."
            )
    elif ext in {".jpg", ".jpeg"}:
        if not content.startswith(b"\xff\xd8"):
            raise HTTPException(
                status_code=400,
                detail="Invalid JPEG format. The file content does not match the image extension."
            )
    elif ext == ".webp":
        if not (content.startswith(b"RIFF") and b"WEBP" in content[:16]):
            raise HTTPException(
                status_code=400,
                detail="Invalid WEBP format. The file content does not match the .webp extension."
            )
    elif ext == ".mp4":
        if b"ftyp" not in content[:64] and not content.startswith(b"\x00\x00\x00"):
            raise HTTPException(
                status_code=400,
                detail="Invalid MP4 format. The file content does not match the .mp4 extension."
            )

    try:
        with open(file_path, "wb") as f:
            f.write(content)
            while True:
                chunk = file.file.read(MEDIA_UPLOAD_CHUNK)
                if not chunk:
                    break
                size_bytes += len(chunk)
                if size_bytes > cap:
                    raise too_big
                f.write(chunk)
    except BaseException:
        if os.path.exists(file_path):
            os.remove(file_path)
        raise
    if size_bytes > cap:
        os.remove(file_path)
        raise too_big

    relative_url = f"/assets/uploads/{safe_name}"
    page_count = None
    dimensions = None

    if media_type == "carousel":
        try:
            import fitz
            doc = fitz.open(file_path)
            page_count = len(doc)
            doc.close()
        except Exception:
            page_count = 1
    elif media_type == "image":
        try:
            from PIL import Image
            with Image.open(file_path) as im:
                dimensions = {"width": im.width, "height": im.height}
        except Exception:
            pass

    asset_id = f"asset_{uuid.uuid4().hex[:10]}"
    conn = get_db()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT OR REPLACE INTO media_assets 
            (id, filename, storage_path, media_type, mime_type, size_bytes, dimensions, page_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                asset_id,
                filename,
                relative_url,
                media_type,
                file.content_type or f"application/{ext.lstrip('.')}",
                size_bytes,
                json.dumps(dimensions) if dimensions else None,
                page_count
            ))
    finally:
        conn.close()

    return {
        "status": "success",
        "asset_id": asset_id,
        "media_type": media_type,
        "url": relative_url,
        "filename": filename,
        "size_bytes": size_bytes,
        "page_count": page_count,
        "dimensions": dimensions
    }


@app.get("/api/media", tags=["Media Studio & Dropzone"])
def list_media_assets():
    """Lists all uploaded and AI-generated media assets in the local library."""
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM media_assets ORDER BY created_at DESC")
        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return {"status": "success", "count": len(rows), "assets": rows}
    finally:
        conn.close()


@app.delete("/api/media/{asset_id}", tags=["Media Studio & Dropzone"])
def delete_media_asset(asset_id: str):
    """
    Deletes an uploaded media asset: the file first, then its library row.

    The file goes first, because a row removed while its file stays hides a
    photo the creator asked to delete and carries it into every later backup.
    That is what happened when the removal failed (a viewer, OneDrive or
    antivirus holding the file on Windows): the error was swallowed, the row
    dropped, and the answer was "deleted". Now a file that cannot be removed
    keeps its row and answers 409 with the reason, and an id that is not in
    the library answers 404.
    """
    conn = get_db()
    try:
        row = conn.execute("SELECT filename, storage_path FROM media_assets WHERE id = ?", (asset_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="That file is not in the media library. Nothing was deleted.")
        rel_path = row["storage_path"] or ""
        if rel_path.startswith("/assets/"):
            assets_root = os.path.realpath(get_assets_dir())
            full_path = os.path.realpath(os.path.join(assets_root, rel_path[len("/assets/"):]))
            inside = os.path.commonpath([assets_root, full_path]) == assets_root
            if inside and os.path.exists(full_path):
                try:
                    os.remove(full_path)
                except OSError as error:
                    raise HTTPException(status_code=409, detail=(
                        f"{row['filename'] or 'The file'} could not be removed "
                        f"({error.strerror or 'the system refused'}). It may be open in another program, "
                        "or its folder may be read-only. It is still in the library; close it and try again."
                    ))
        with conn:
            conn.execute("DELETE FROM media_assets WHERE id = ?", (asset_id,))
        return {"status": "success", "message": f"Deleted {row['filename'] or asset_id}."}
    finally:
        conn.close()


# -------------------------------------------------------------
# Module 4: Structured AI Image Generation Studio
# -------------------------------------------------------------
@app.post("/api/image/generate", tags=["AI Image Studio"])
def generate_ai_image(req: ImageGenerateRequest):
    """
    Launches asynchronous AI image generation task with live 1%..100% progress tracking.
    Poll /api/image/progress/{task_id} for live progress updates.

    Refused at once, with the reason, when the image provider is off or is
    missing its key, rather than starting a task that can only fail.
    """
    not_ready = image_providers.current_config().not_ready()
    if not_ready:
        raise HTTPException(status_code=409, detail=not_ready)
    task_id = image_studio_manager.start_task(req.model_dump())
    return {
        "status": "started",
        "task_id": task_id,
        "message": "AI image generation launched. Poll /api/image/progress/{task_id} for progress percentage."
    }


@app.get("/api/image/progress/{task_id}", tags=["AI Image Studio"])
def get_image_progress(task_id: str):
    """Returns live percentage (1%..100%), stage message, and result URL."""
    return image_studio_manager.get_progress(task_id)


@app.post("/api/image/synthesize-prompt", tags=["AI Image Studio"])
def synthesize_image_prompt(req: ImageGenerateRequest):
    """Agno prompt engineering preview before rendering."""
    result = orchestrator.synthesize_image_prompt(req.model_dump())
    dump = result.model_dump()
    return {"status": "success", "synthesized": dump, **dump}


class ImageProviderRequest(BaseModel):
    provider: str = Field(..., max_length=40)
    api_key: Optional[str] = Field(default="", max_length=500)
    model: Optional[str] = Field(default="", max_length=200)
    base_url: Optional[str] = Field(default="", max_length=500)


@app.get("/api/image/provider", tags=["AI Image Studio"])
def get_image_provider():
    """
    The image provider Generate uses for this profile, and every one it could.

    Each carries what leaves this machine with it. The key is never returned;
    api_key_masked holds its last four characters at most.
    """
    ai = orchestrator.get_ai_config()
    return {
        "config": image_providers.current_config().to_public(),
        "providers": image_providers.catalogue(),
        # So the Prompt tab can offer the AI provider's key for the same company.
        "ai_provider": ai.provider if ai.api_key else None,
        "image_egress_allowed": egress_policy.allowed("image"),
    }


@app.post("/api/image/provider", tags=["AI Image Studio"])
def save_image_provider(req: ImageProviderRequest):
    """
    Checks an image provider without making an image and, if it works, saves it.

    A failed check answers 400 with the reason and leaves the saved setup as
    it was. fal.ai has no check that does not bill an image, so it is saved
    unchecked, and the answer says so.
    """
    try:
        saved = image_providers.save(req.provider, req.api_key or "", req.model or "", req.base_url or "")
    except image_providers.ImageProviderError as failure:
        raise HTTPException(status_code=400, detail=str(failure))
    return {"status": "success", **saved}


# Backwards compatibility stub for legacy carousel call


class CarouselDeckRequest(BaseModel):
    slides: List[Dict[str, Any]] = Field(..., min_length=1, max_length=50)
    theme: Optional[str] = "dark_obsidian"
    aspect_ratio: Optional[str] = "4:5"
    author_name: Optional[str] = None
    # None means "the creator's own": see _creator_byline. This defaulted to one
    # particular author's title, which every new user then saw on their slides.
    author_title: Optional[str] = None

    @field_validator("slides")
    @classmethod
    def validate_slides_list(cls, v: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not v or len(v) < 1:
            raise ValueError("Carousel requires at least 1 slide")
        if len(v) > 50:
            raise ValueError("Carousel cannot exceed 50 slides")
        return v


def _creator_byline() -> tuple:
    """
    The name and title a slide is signed with when the request names neither.

    Brand Studio's saved profile first, then the confirmed LinkedIn profile,
    then nothing. Nothing is a blank byline, which is honest; a stranger's
    title is not.
    """
    conn = get_db()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = 'creator_profile'").fetchone()
        saved = json.loads(row["value"]) if row and row["value"] else {}
        name, title = (saved.get("name") or "").strip(), (saved.get("headline") or "").strip()
        if not (name and title):
            try:
                me = conn.execute(
                    "SELECT display_name, headline FROM creator_identity WHERE id = 1 AND confirmed_at IS NOT NULL"
                ).fetchone()
            except sqlite3.OperationalError:
                me = None
            if me:
                name = name or (me["display_name"] or "")
                title = title or (me["headline"] or "")
        return name, title
    except (ValueError, TypeError):
        return "", ""
    finally:
        conn.close()


@app.post("/api/v1/carousel/deck/generate", tags=["Media Studio & Dropzone"])
def generate_vector_carousel_deck(req: CarouselDeckRequest):
    """
    Day 13: Compiles structured slide cards into 4:5 vertical (1080x1350)
    or 1:1 square vector SVG slides with Swiss typography.
    """
    own_name, own_title = _creator_byline()
    res = carousel_engine.compile_carousel_deck(
        slides=req.slides,
        theme=req.theme or "dark_obsidian",
        aspect_ratio=req.aspect_ratio or "4:5",
        author_name=req.author_name or own_name,
        author_title=req.author_title if req.author_title is not None else own_title,
    )
    if res.get("status") == "error":
        raise HTTPException(status_code=400, detail=res.get("message", "Failed to compile carousel deck"))
    return res


get_10x_hooks = posts_router_module.get_10x_hooks
audit_algorithm = posts_router_module.audit_algorithm


# -------------------------------------------------------------
# Module 5: Agno AgentOS Content Copilot & Bring-Your-Own-AI
# -------------------------------------------------------------
try:
    from .routers import ai as ai_router_module
except ImportError:
    from routers import ai as ai_router_module

app.include_router(ai_router_module.router)
ai_status = ai_router_module.ai_status
get_ai_config_endpoint = ai_router_module.get_ai_config_endpoint
configure_ai_endpoint = ai_router_module.configure_ai_endpoint
execute_ai_command = ai_router_module.execute_ai_command
copilot_optimize = ai_router_module.copilot_optimize


format_bold = posts_router_module.format_bold
format_italic = posts_router_module.format_italic
format_mono = posts_router_module.format_mono
format_strike = posts_router_module.format_strike
format_clean = posts_router_module.format_clean
format_serif_bold = posts_router_module.format_serif_bold
format_serif_italic = posts_router_module.format_serif_italic
format_blackboard = posts_router_module.format_blackboard
format_underline = posts_router_module.format_underline
format_circled_numbers = posts_router_module.format_circled_numbers


# -------------------------------------------------------------
# Taplio Pro ($199/mo) Feature 5: Lead Database & Relationship CRM
# (Modularized into studio/backend/routers/crm.py)
# -------------------------------------------------------------
try:
    from .routers import crm as crm_router_module
except (ImportError, ValueError):
    from routers import crm as crm_router_module

app.include_router(crm_router_module.router)

get_leads = crm_router_module.get_leads
export_leads_csv_route = crm_router_module.export_leads_csv_route
update_lead = crm_router_module.update_lead
remove_lead = crm_router_module.remove_lead
get_lead_dm = crm_router_module.get_lead_dm
enrich_lead_endpoint = crm_router_module.enrich_lead_endpoint
get_lead_enrichment_endpoint = crm_router_module.get_lead_enrichment_endpoint
_ENRICHMENT_RETIRED = crm_router_module._ENRICHMENT_RETIRED


# -------------------------------------------------------------
# Module: Onboarding, the creator's own identity and history
# -------------------------------------------------------------
# The extension reaches the POST routes through its service worker relay, and
# the onboarding screen reads the state. Every write goes through onboarding.py,
# which refuses anything that is not the confirmed creator's. A refusal is a 409
# with the reason, because the extension logs it and the screen may show it.

class BridgeHeartbeat(BaseModel):
    extension_version: Optional[str] = None
    page_kind: Optional[str] = None
    # Which version of the ingest contract this extension speaks, and how many
    # captures it is holding for a studio that was busy. Absent means an
    # extension older than the contract, which the handshake answers.
    contract_version: Optional[int] = None
    waiting_captures: Optional[int] = None
    oldest_waiting_at: Optional[str] = None
    # Network reading's state and the page's count of LinkedIn's data calls,
    # which an extension before 2.10.2 still sends. Accepted, so its
    # heartbeat is not refused, and kept nowhere: network reading was retired.
    network_reading: Optional[Dict[str, Any]] = None
    voyager_calls: Optional[Dict[str, Any]] = None
    # The worker's own heartbeat, one per browser per minute (cycle 4, track
    # 1, phase 2): which browser, the LinkedIn account it is signed in to,
    # the LinkedIn pages it has open by kind, the captures it is holding for
    # an account no profile holds, the tabs still carrying an older copy of
    # its readers, and whether it reloads itself when its files change; and
    # what it last found in its own folder (the version there, when it
    # looked, whether the folder could be read at all).
    browser_instance_id: Optional[str] = None
    browser: Optional[str] = None
    signed_in_vanity: Optional[str] = None
    open_pages: Optional[Dict[str, Any]] = None
    held: Optional[Dict[str, Any]] = None
    tabs_needing_reload: Optional[int] = None
    self_reload: Optional[bool] = None
    files_version: Optional[str] = None
    files_readable: Optional[bool] = None
    files_checked_at: Optional[str] = None


class IdentityConfirm(BaseModel):
    vanity: str


class OwnPostsIngest(BaseModel):
    author: str
    posts: List[Dict[str, Any]]


class OutboundIngest(BaseModel):
    actor: str
    items: List[Dict[str, Any]]


class ImportRequest(BaseModel):
    kind: str
    # The worker's stamp: which browser and tab asks, so one tab holds the import.
    stamp: Optional[Dict[str, Any]] = None


class ImportEvent(BaseModel):
    id: int
    event: str
    items_seen: Optional[int] = None
    outcome: Optional[str] = None
    stamp: Optional[Dict[str, Any]] = None


def _refusal(error: "onboarding.RefusedCapture"):
    """
    Turns a refused capture into the contract's 409: the sentence the creator
    reads, the reason code a screen can count, and `show` so the extension
    knows to put it on the page. It used to be a bare HTTPException whose
    detail the extension discarded, which is why "import your posts first"
    was invisible.
    """
    raise ingest_contract.RefusedIngest(ingest_contract.reason_code(error), str(error))


try:
    from .routers import insights as insights_router_module
except (ImportError, ValueError):
    from routers import insights as insights_router_module

app.include_router(insights_router_module.router)

get_posts_insights = insights_router_module.get_posts_insights
get_patterns_insights = insights_router_module.get_patterns_insights
get_cadence_insights = insights_router_module.get_cadence_insights
get_outbound_insights = insights_router_module.get_outbound_insights
get_contrast_insights = insights_router_module.get_contrast_insights
get_attribution_insights = insights_router_module.get_attribution_insights
get_evidence_brief = insights_router_module.get_evidence_brief


@app.get("/api/v1/today", tags=["Onboarding"])
def get_today():
    """What to do in the next hour. See today.py."""
    return today_module.today_brief()


@app.post("/api/v1/today/demo-cleanup-notice/dismiss", tags=["Onboarding"])
def dismiss_demo_cleanup_notice():
    """Hides Today's note on removed demo content; the record of it is kept."""
    return today_module.dismiss_demo_cleanup()


@app.get("/api/v1/onboarding/state", tags=["Onboarding"])
def get_onboarding_state():
    # Setup and the popup read the session from here: one restored into a
    # profile beyond the first goes before they can say it is saved (D9).
    linkedin_client_module.remove_session_beyond_first_profile()
    return onboarding.onboarding_state()


@app.post("/api/v1/bridge/heartbeat", tags=["Onboarding"])
def post_bridge_heartbeat(payload: BridgeHeartbeat):
    """
    The extension saying it is here, and the one place the two sides agree on
    what they are. The answer carries the handshake, so an extension older
    than the studio's ingest contract is told to reload once instead of
    failing quietly on a field name that moved.
    """
    seen = onboarding.record_heartbeat(
        payload.extension_version, payload.page_kind,
        browser_instance_id=payload.browser_instance_id, browser=payload.browser,
        signed_in_vanity=payload.signed_in_vanity, contract_version=payload.contract_version,
        open_pages=payload.open_pages, held=payload.held, tabs_needing_reload=payload.tabs_needing_reload,
        self_reload=payload.self_reload, files_version=payload.files_version,
        files_readable=payload.files_readable, files_checked_at=payload.files_checked_at)
    ingest_contract.note_waiting(payload.waiting_captures, payload.oldest_waiting_at)
    changes.publish("heartbeat", waiting=payload.waiting_captures is not None)
    seen["handshake"] = ingest_contract.handshake(
        payload.extension_version, payload.contract_version, self_reload=payload.self_reload,
        files_version=payload.files_version, tabs_needing_reload=payload.tabs_needing_reload,
        files_readable=payload.files_readable, files_checked_at=payload.files_checked_at)
    # The accounts a profile here has confirmed, as one-way digests, so the
    # worker sends what it held for one of them as soon as it has a home.
    seen["profile_accounts"] = bridge_routing.profile_account_digests()
    return seen


@app.post("/api/v1/bridge/capture", tags=["Onboarding"])
def post_bridge_capture(payload: Dict[str, Any]):
    """One extractor run, as the extension saw it. See onboarding.record_capture."""
    try:
        return onboarding.record_capture(payload)
    except onboarding.RefusedCapture as error:
        _refusal(error)


@app.post("/api/v1/bridge/voyager-ingest", tags=["Onboarding"])
def post_bridge_voyager_ingest():
    """
    Retired in 2.10.2 with network reading. An extension not yet reloaded may
    still send a reading here: it is answered "retired", with a 200 so the
    extension neither keeps it to send again nor reports an error, and
    nothing is read from it or written.
    """
    return onboarding.network_reading_retired_answer()


@app.post("/api/v1/bridge/schema-drift", tags=["Onboarding"])
def post_bridge_schema_drift():
    """Retired in 2.10.2 with network reading; answered as voyager-ingest is."""
    return onboarding.network_reading_retired_answer()


@app.get("/api/v1/extension/health", tags=["Onboarding"])
def get_extension_health():
    """
    Aggregated health of the extension and its readers, plus the two things
    the creator could not see before: which contract the extension speaks,
    and how many captures it is holding because the studio was busy.
    """
    health = onboarding.extension_health()
    health["contract"] = ingest_contract.handshake()
    health["waiting_captures"] = ingest_contract.waiting_captures()
    health["refusals"] = ingest_contract.refusal_counts()
    return health


@app.get("/api/v1/extension/captures/waiting", tags=["Onboarding"])
def get_waiting_captures():
    """
    How many captures the extension is holding for a studio that was busy, as
    the extension last said, and how many each refusal reason has turned away
    since the studio started.

    The extension keeps a capture it could not deliver and sends it again, and
    nothing in the studio could say so, so a creator had no way to learn that
    work was waiting. `measured` is false until the extension has reported,
    and `waiting` is then null rather than zero.
    """
    return {"status": "success", **ingest_contract.waiting_captures(),
            "refusals": ingest_contract.refusal_counts()}


@app.post("/api/v1/identity/observe", tags=["Onboarding"])
def post_identity_observe(payload: Dict[str, Any]):
    try:
        return changes.published(onboarding.observe_profile(payload), "identity", ("updated", "candidate"))
    except onboarding.RefusedCapture as error:
        _refusal(error)


@app.post("/api/v1/identity/me", tags=["Onboarding"])
def post_identity_me():
    """
    The confirmed vanity, or null. POST only so the extension's relay, which
    forwards a fixed allowlist of paths, can reach it without a query string.
    The extension uses it to recognise the creator's own pages, and to send a
    profile only when that profile could be the creator's.
    """
    return {"status": "success", "vanity": onboarding.confirmed_vanity() or None}


@app.post("/api/v1/identity/confirm", tags=["Onboarding"])
def post_identity_confirm(payload: IdentityConfirm):
    try:
        return onboarding.confirm_identity(payload.vanity)
    except onboarding.RefusedCapture as error:
        _refusal(error)


@app.post("/api/v1/identity/reject", tags=["Onboarding"])
def post_identity_reject():
    return onboarding.reject_candidate()


@app.delete("/api/v1/identity", tags=["Onboarding"])
def delete_identity():
    result = onboarding.forget_identity()
    # The telemetry shard is a separate file, which forgetting left alone [DATA-14].
    if telemetry_buffer is not None:
        telemetry_buffer.forget()
    return result


@app.post("/api/v1/self/posts/ingest", tags=["Onboarding"])
def post_own_posts(payload: OwnPostsIngest):
    try:
        return onboarding.ingest_own_posts(payload.author, payload.posts)
    except onboarding.RefusedCapture as error:
        _refusal(error)


class PostAnalyticsIngest(BaseModel):
    author: str
    activity_urn: str
    metrics: Dict[str, Any]


@app.post("/api/v1/self/posts/analytics", tags=["Onboarding"])
def post_own_post_analytics(payload: PostAnalyticsIngest):
    """
    One post's analytics page, read. A reading is kept one per post, source
    and hour (ON CONFLICT(activity_urn, source, observed_hour)), so the same
    page read again in the same hour with the same figures, by a second tab
    or a reloaded one, is answered already_seen before the writer
    (ingest_contract.RECENT). A read whose figures differ refreshes the
    hour's reading, as it always did.
    """
    key = ingest_contract.grain_key("post_analytics", onboarding.normalise_vanity(payload.author),
                                    payload.activity_urn, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H"),
                                    json.dumps(payload.metrics, sort_keys=True, default=str))
    if ingest_contract.RECENT.seen(key):
        return ingest_contract.already_seen()
    try:
        answer = onboarding.ingest_post_analytics(payload.author, payload.activity_urn, payload.metrics)
    except onboarding.RefusedCapture as error:
        _refusal(error)
    ingest_contract.RECENT.remember(key)
    return answer


@app.post("/api/v1/self/outbound/ingest", tags=["Onboarding"])
def post_outbound(payload: OutboundIngest):
    try:
        return onboarding.ingest_outbound(payload.actor, payload.items)
    except onboarding.RefusedCapture as error:
        _refusal(error)


@app.post("/api/v1/self/imports", tags=["Onboarding"])
def post_import_request(payload: ImportRequest):
    try:
        return onboarding.request_import(payload.kind)
    except onboarding.RefusedCapture as error:
        _refusal(error)


@app.post("/api/v1/self/imports/pending", tags=["Onboarding"])
def get_pending_import(payload: ImportRequest):
    kind = payload.kind
    claimant = onboarding.claimant_of(onboarding.clean_stamp(payload.stamp))
    return {"status": "success", "request": onboarding.pending_import(kind, claimant=claimant),
            "vanity": onboarding.confirmed_vanity() or None}


@app.post("/api/v1/self/imports/event", tags=["Onboarding"])
def post_import_event(payload: ImportEvent):
    try:
        return onboarding.update_import(payload.id, payload.event, payload.items_seen, payload.outcome,
                                        claimant=onboarding.claimant_of(onboarding.clean_stamp(payload.stamp)))
    except onboarding.RefusedCapture as error:
        _refusal(error)


# -------------------------------------------------------------
# Module: Browser Bridge & Extension Launcher
# (Modularized into studio/backend/routers/browser.py)
# -------------------------------------------------------------
try:
    from .routers import browser as browser_router_module
except (ImportError, ValueError):
    from routers import browser as browser_router_module

app.include_router(browser_router_module.router)

get_browser_status_endpoint = browser_router_module.get_browser_status_endpoint
create_browser_shortcuts_endpoint = browser_router_module.create_browser_shortcuts_endpoint
launch_browser_endpoint = browser_router_module.launch_browser_endpoint
copy_browser_path_endpoint = browser_router_module.copy_browser_path_endpoint
sync_all_activity = browser_router_module.sync_all_activity
get_activity_stream = browser_router_module.get_activity_stream



# -------------------------------------------------------------
# Module 3: Smart Queue & Slots
# -------------------------------------------------------------
try:
    from .routers import queue as queue_router_module
except ImportError:
    from routers import queue as queue_router_module

app.include_router(queue_router_module.router)
CadenceValidationPayload = queue_router_module.CadenceValidationPayload
QueuePausePayload = queue_router_module.QueuePausePayload
get_smart_slots = queue_router_module.get_smart_slots
get_next_smart_slot = queue_router_module.get_next_smart_slot
get_cadence_health = queue_router_module.get_cadence_health
validate_queue_cadence = queue_router_module.validate_queue_cadence
trigger_scheduler_dispatch = queue_router_module.trigger_scheduler_dispatch
get_queue_status = queue_router_module.get_queue_status
toggle_queue_pause = queue_router_module.toggle_queue_pause



# -------------------------------------------------------------
# Module 4: Extension Ingestion & Session Bridge
# -------------------------------------------------------------
@app.post("/api/auth/cookies")
def receive_cookies(payload: CookiePayload):
    # Saving a token is local bookkeeping. It used to also trigger an
    # authenticated GET to LinkedIn, which meant every creator-analytics page
    # load and every 15 minute alarm produced a request the creator never made.
    # The sync is still available on its own endpoint for anyone who opts into
    # egress deliberately.
    saved = linkedin_client.save_tokens(
        payload.li_at, payload.JSESSIONID,
        account={"vanity": onboarding.normalise_vanity(payload.vanity or ""), "member_urn": payload.member_urn},
    )
    if saved.get("status") == "refused":
        # A creator profile beyond the first (decision D9). The detail is the
        # sentence the popup and the Local security tab show, not a bare 409.
        raise HTTPException(status_code=409, detail={"code": saved["code"], "message": saved["message"]})
    return {
        "status": "success",
        "message": "LinkedIn session tokens saved to local studio",
        "sync": {"status": "skipped", "message": "Token save does not contact LinkedIn"}
    }


@app.delete("/api/auth/cookies")
def delete_cookies():
    linkedin_client.clear_tokens()
    return {"status": "success", "message": "The stored LinkedIn session is deleted."}


@app.get("/api/auth/status")
def get_auth_status():
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM settings WHERE key = 'session_status'")
        row = cursor.fetchone()
        status = row["value"] if row else "disconnected"
        # is_connected requires both halves, not just the stored string.
        #
        # It used to read the settings row alone, so a fresh install with no
        # credentials at all answered {"is_connected": true,
        # "client_session": false}: the endpoint certifying a session in the
        # same breath as reporting that none is held. The interface already
        # worked around it by reading client_session and ignoring this field,
        # which is the shape of a bug that survives because everyone routes
        # around it.
        #
        # Both are still reported separately, because they mean different
        # things and a caller may need to tell "the app believes it connected
        # once" apart from "usable tokens are on disk right now".
        held = linkedin_client.is_authenticated()
        # Since when, and whose: the one answer Setup and Brand Studio used
        # to give from two keys (sections report, batch 5). The account is
        # known only for a session the extension's Sync captured.
        saved = conn.execute("SELECT value FROM settings WHERE key = 'last_token_update'").fetchone()
        account = conn.execute("SELECT value FROM settings WHERE key = 'linkedin_session_account'").fetchone()
        # Anything on disk, usable or not: what Setup called stored. A stored
        # session the client cannot use is still a credential to delete.
        stored = conn.execute("SELECT 1 FROM settings WHERE key = 'li_at' AND COALESCE(value, '') != ''").fetchone()
        try:
            account_value = json.loads(account["value"]) if account and account["value"] else None
        except (TypeError, ValueError):
            account_value = None
        return {
            "status": status,
            "is_connected": status in ["connected", "ready"] and held,
            "client_session": held,
            "stored": bool(stored),
            "saved_at": saved["value"] if stored and saved else None,
            "account": ({"vanity": account_value.get("vanity")}
                        if held and isinstance(account_value, dict) and account_value.get("vanity") else None),
            # Said once, where sessions are managed, when a session an earlier
            # version kept in a profile beyond the first was removed (D9).
            "session_removed": linkedin_client_module.session_removed_notice(),
        }
    finally:
        conn.close()


@app.post("/api/auth/session-removed/dismiss")
def dismiss_session_removed():
    """The creator has read that this profile's session was removed; it is not said again."""
    return {"status": "success", "dismissed": linkedin_client_module.dismiss_session_removed_notice()}


ingest_live_analytics = analytics_router_module.ingest_live_analytics


# -------------------------------------------------------------
# Module 5: Personal Settings & Creator Onboarding Profile
# -------------------------------------------------------------
@app.get("/api/settings/profile", tags=["Settings & Creator Profile"])
def get_creator_profile():
    """
    Returns the creator's saved profile, personal watermark preferences,
    studio defaults, and passive LinkedIn session telemetry.
    """
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM settings WHERE key = 'creator_profile'")
        row = cursor.fetchone()

        defaults = {
            # Empty, not absent: the shape stays stable for the form that binds to
            # it. `is_set` in the response is how a caller tells "not configured"
            # apart from "configured to an empty string".
            "name": "",
            "headline": "",
            "company": "",
            "brand_watermark_text": "",
            "brand_watermark_position": "bottom_right",
            "brand_watermark_style": "glass_pill",
            "brand_watermark_enabled": True,
            "eliminate_provider_watermark_default": True,
            "default_aspect_ratio": "1:1",
            "default_visual_style": "photorealistic"
        }

        profile = json.loads(row["value"]) if row and row["value"] else defaults
        for k, v in defaults.items():
            if k not in profile:
                profile[k] = v

        cursor.execute("SELECT value FROM settings WHERE key = 'session_status'")
        s_row = cursor.fetchone()
        cursor.execute("SELECT value FROM settings WHERE key = 'last_token_update'")
        t_row = cursor.fetchone()
        cursor.execute("SELECT value FROM settings WHERE key = 'li_at'")
        li_row = cursor.fetchone()
        conn.close()

        # Whether this install knows who its creator is. Callers need to tell
        # "never configured" apart from "configured to an empty string", and the
        # first is the state every fresh install starts in. Anything that renders a
        # name (watermarks, carousel footers, the feed simulator) should ask before
        # rendering rather than falling back to a value it invented.
        identity_is_set = bool((profile.get("name") or "").strip())

        return {
            "status": "success",
            "profile": profile,
            "is_set": identity_is_set,
            "linkedin_connected": linkedin_client.is_authenticated(),
            "session_status": s_row["value"] if s_row else "ready",
            "last_token_update": t_row["value"] if t_row else None,
            "has_li_cookie": bool(li_row and li_row["value"])
        }
    finally:
        conn.close()


@app.post("/api/settings/profile", tags=["Settings & Creator Profile"])
def update_creator_profile(payload: CreatorProfilePayload):
    """
    Persists creator onboarding profile, personal watermark styling,
    and studio defaults into local SQLite vault.
    """
    conn = get_db()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('creator_profile', ?)", (
                json.dumps(payload.model_dump()),
            ))
    finally:
        conn.close()

    return {
        "status": "success",
        "message": "Creator profile and watermark settings saved successfully",
        "profile": payload.model_dump()
    }


# -------------------------------------------------------------
# Enterprise Documentation Suite & Universal Search API
# (Modularized into studio/backend/routers/search.py)
# -------------------------------------------------------------
try:
    from .routers import search as search_router_module
except (ImportError, ValueError):
    from routers import search as search_router_module

app.include_router(search_router_module.router)

# Storage and privacy: retention rules, backups, the silent-lead review list
# (studio/backend/routers/storage.py, rules in studio/backend/retention.py).
try:
    from .routers import storage as storage_router_module
except (ImportError, ValueError):
    from routers import storage as storage_router_module

app.include_router(storage_router_module.router)

# The change stream: one connection per window, told when something changed,
# so a screen reads again only then (studio/backend/routers/events.py, fed by
# studio/backend/changes.py).
try:
    from .routers import events as events_router_module
except (ImportError, ValueError):
    from routers import events as events_router_module

app.include_router(events_router_module.router)

# Brand and Settings, split from Brand Studio (cycle 4, track 4, phase b): the
# profile as last read, and the overview Settings opens on.
try:
    from .routers import brand_settings as brand_settings_router_module
except (ImportError, ValueError):
    from routers import brand_settings as brand_settings_router_module

app.include_router(brand_settings_router_module.router)

# From your record (cycle 4, track 7): the daily section's routes.
try:
    from .routers import record as record_router_module
except (ImportError, ValueError):
    from routers import record as record_router_module

app.include_router(record_router_module.router)

# The collection box (phase 3 of the Telegram bot): what the creator sent
# their bot, which From your record's "Your collection" level reads.
try:
    from .routers import collection as collection_router_module
except (ImportError, ValueError):
    from routers import collection as collection_router_module

app.include_router(collection_router_module.router)

# How the studio writes for the creator: their writing preferences (phase 3).
try:
    from .routers import writing as writing_router_module
except (ImportError, ValueError):
    from routers import writing as writing_router_module

app.include_router(writing_router_module.router)

# Your phone, through Telegram: the settings behind the Local security panel.
try:
    from .routers import phone as phone_router_module
except ImportError:
    from routers import phone as phone_router_module
app.include_router(phone_router_module.router)

# LinkedIn's analytics export: Setup's block beside the archive (cycle 4, item 28).
try:
    from .routers import analytics_export_routes as analytics_export_router_module
except ImportError:
    from routers import analytics_export_routes as analytics_export_router_module
app.include_router(analytics_export_router_module.router)

# Health: the run rows per reader and the heartbeat summary
# (studio/backend/routers/health.py, reads in studio/backend/health.py).
try:
    from .routers import health as health_router_module
except (ImportError, ValueError):
    from routers import health as health_router_module

app.include_router(health_router_module.router)

# Replies: every comment waiting on the creator's posts, and their own mark
# (studio/backend/routers/replies.py, rules in studio/backend/replies.py).
try:
    from .routers import replies as replies_router_module
except (ImportError, ValueError):
    from routers import replies as replies_router_module

app.include_router(replies_router_module.router)

# Audience: the set of people the bridge has seen, ordered by facts
# (studio/backend/routers/audience.py, rules in studio/backend/audience.py).
try:
    from .routers import audience as audience_router_module
except (ImportError, ValueError):
    from routers import audience as audience_router_module

app.include_router(audience_router_module.router)

DOCS_DIR = search_router_module.DOCS_DIR
MODULES_DIR = search_router_module.MODULES_DIR
DOCS_MODULES = search_router_module.DOCS_MODULES
_docs_catalogue = search_router_module._docs_catalogue
list_docs_modules = search_router_module.list_docs_modules
search_documentation = search_router_module.search_documentation
search_everything = search_router_module.search_everything
get_doc_module = search_router_module.get_doc_module

# -------------------------------------------------------------
# Grounding: the creator's own material, through MCP
#
# These routes are the surface for a feature that already worked and that
# nobody could switch on. The client was built and wired into hook generation
# and there was no way to add a server except from Python.
#
# One property decides the shape of everything below: adding a server stores a
# command this studio will execute. That is not incidental, it is what MCP is,
# and it is a larger grant than any other route here. The guards, in order of
# how much they carry:
#
#   The middleware already limits this to loopback with a matching Host, an
#   allowed Origin and the session cookie, which is what keeps another site on
#   the machine from reaching it at all.
#
#   The extension cannot relay these. RELAYABLE_PATHS in background.js lists
#   three ingest endpoints and nothing else, so a content script on
#   linkedin.com has no path to them. A test pins that, because adding one
#   would be a one line change with consequences nobody would notice.
#
#   A command is a list, never a string, and is never passed to a shell. The
#   browser launcher was rewritten after "--gpu-launcher=cmd.exe /c calc.exe"
#   turned a URL field into arbitrary execution, and the same reasoning
#   applies to a field that is openly a command.
#
#   Adding does not enable. They are separate calls because they are separate
#   decisions, and a configuration pasted from a README must not start reading
#   a notes directory on the next draft.
# -------------------------------------------------------------

def _active_provider():
    """
    The provider in force right now, for the egress answer.

    Resolved per call rather than cached, because the provider can change
    between one draft and the next and a stale value would make a claim about
    where a creator's notes are going that is true of a different
    configuration. Falls back to the local engine on any failure, which is the
    conservative direction only for the label; gather computes its own report
    from the same value.
    """
    try:
        from .agno_agentos.model_gateway import get_current_ai_config
    except ImportError:
        from agno_agentos.model_gateway import get_current_ai_config
    try:
        config = get_current_ai_config()
        return (
            getattr(config, "provider", "") or "",
            getattr(config, "base_url", "") or "",
        )
    except Exception:
        return "", ""


class McpServerRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=48)
    command: List[str] = Field(..., min_length=1, max_length=24)
    cwd: Optional[str] = None
    env: Optional[Dict[str, str]] = None
    description: Optional[str] = ""

    @field_validator("command")
    @classmethod
    def command_is_a_list_of_arguments(cls, v: List[str]) -> List[str]:
        cleaned = [str(part) for part in v if str(part).strip()]
        if not cleaned:
            raise ValueError("A command needs at least one argument.")
        return cleaned


class McpEnabledRequest(BaseModel):
    enabled: bool


@app.get("/api/v1/mcp/servers", tags=["Grounding"])
def list_mcp_servers():
    """
    Every configured server and whether the creator switched it on.

    Also reports where grounding material would go, computed from the provider
    in force right now rather than stored, so the interface can say it before
    anything is gathered rather than after.

    Each server is listed without its environment, which may hold a token
    and which no screen shows (mcp_client.servers.for_screen).
    """
    return {
        "status": "success",
        "servers": mcp_client.list_servers_for_screen(),
        "egress": mcp_client.egress_report(*_active_provider()),
    }


@app.post("/api/v1/mcp/servers", tags=["Grounding"])
def add_mcp_server(req: McpServerRequest):
    """
    Registers a server, switched off.

    There is no `enabled` field on this request on purpose. Agreeing that a
    command exists and agreeing to be read by it are different acts.
    """
    result = mcp_client.add_server(
        name=req.name,
        command=req.command,
        cwd=req.cwd,
        env=req.env or {},
        description=req.description or "",
    )
    if result.get("status") != "success":
        raise HTTPException(status_code=400, detail=result.get("message", "Could not add the server."))
    # Echoed back without the environment the request carried, for the same
    # reason the listing leaves it out.
    return {**result, "server": mcp_client.for_screen(result["server"])}


@app.post("/api/v1/mcp/servers/{name}/enabled", tags=["Grounding"])
def set_mcp_server_enabled(name: str, req: McpEnabledRequest):
    """
    Switches a server on or off, and reports the state it achieved.

    Reads the value back rather than echoing the request, for the reason the
    queue pause was rewritten: a caller told "enabled" when the write failed
    believes their drafts are grounded when they are not.
    """
    result = mcp_client.set_enabled(name, req.enabled)
    if result.get("status") != "success":
        raise HTTPException(status_code=400, detail=result.get("message", "Could not change the server."))
    return result


@app.delete("/api/v1/mcp/servers/{name}", tags=["Grounding"])
def remove_mcp_server(name: str):
    result = mcp_client.remove_server(name)
    if result.get("status") != "success":
        raise HTTPException(status_code=404, detail=result.get("message", "No such server."))
    return result


@app.get("/api/v1/mcp/preview", tags=["Grounding"])
def preview_mcp_grounding():
    """
    What would be gathered, and whether it is about to leave this machine.

    The point of this route. The backend has been computing an egress answer
    on every gather and telling nobody, so a creator could not see what their
    notes server was handing over, or that it was about to be pasted into a
    prompt bound for a hosted provider. Showing the material before it is used
    is the difference between consent and a setting.

    Reads from the servers that are enabled, which is the same path a draft
    takes, so this is a preview of the real thing rather than a description
    of it.
    """
    provider, base_url = _active_provider()
    gathered = mcp_client.gather(provider=provider, base_url=base_url)
    return {
        "status": "success",
        "egress": gathered["egress"],
        "material": gathered["material"],
        # Sentences, "notes: did not start", which the interface shows as
        # they are. They were objects, and it showed "[object Object]".
        "errors": [f"{e.get('server')}: {e.get('error')}" if isinstance(e, dict) else str(e)
                   for e in gathered["errors"]],
        "bytes_used": gathered["bytes_used"],
        "bytes_budget": gathered["bytes_budget"],
    }


# -------------------------------------------------------------
# Ubiquitous Ingress & Thought Capture
#
# Telegram ingress is a maintainer feature: no screen offers it, nothing
# documents it for a creator beyond its own help article, and it ships in
# every install. So, like the devtools, its routes answer 404 and its worker
# never starts outside dev mode (owner decision D4, cycle 2).
# -------------------------------------------------------------
def _maintainer_only():
    """require_dev_mode, by a name that exists before that function is defined further down."""
    return require_dev_mode()


class IngressSimulateRequest(BaseModel):
    text: str
    chat_id: Optional[str] = None
    sender_name: Optional[str] = "Creator"


@app.post("/api/v1/ingress/simulate", tags=["Ubiquitous Ingress"], dependencies=[Depends(_maintainer_only)])
def simulate_ingress(req: IngressSimulateRequest):
    """
    Simulates incoming message from Telegram mobile bot or desktop tray.
    Parses directives (Draft:, Idea:, Schedule:), evaluates mobile fold, and
    persists into SQLite WAL.
    """
    update_payload = {
        "update_id": int(time.time()),
        "message": {
            "chat": {"id": req.chat_id or ingress_daemon.authorized_chat_id or "local_creator"},
            "text": req.text,
            "from": {"first_name": req.sender_name}
        }
    }
    # from_telegram=False, because this request is not from Telegram. It came
    # through the local API, which already required a loopback Host, an allowed
    # Origin and the session cookie, so the caller is someone at this machine's
    # keyboard. The Telegram chat id whitelist answers a different question and
    # must not be the thing standing between the creator and their own tray.
    result = ingress_daemon.process_incoming_update(update_payload, from_telegram=False)
    if not result:
        return {"status": "skipped", "message": "Message was empty or carried no usable text."}
    return {"status": "success", "record": result}


class ParseTextRequest(BaseModel):
    text: str


@app.post("/api/v1/ingress/parse", tags=["Ubiquitous Ingress"], dependencies=[Depends(_maintainer_only)])
def parse_ingress_text(req: ParseTextRequest):
    """Parses text without persisting, returning fold metrics and directives."""
    parsed = IngressMessageParser.parse_message(req.text)
    return {"status": "success", "parsed": parsed}


@app.get("/api/v1/ingress/drafts", tags=["Ubiquitous Ingress"], dependencies=[Depends(_maintainer_only)])
def get_ingress_drafts(limit: int = Query(50, ge=1, le=500), status: Optional[str] = Query(None, max_length=40)):
    """Retrieves sovereign drafts from SQLite drafts table."""
    drafts = list_drafts(limit=limit, status=status)
    return {"status": "success", "count": len(drafts), "drafts": drafts}


# -------------------------------------------------------------
# LinkedIn Native Cloud Scheduler & Grace Recovery
# -------------------------------------------------------------
class StagePostRequest(BaseModel):
    scheduled_at: str
    confirm: bool = False
    # The LinkedIn account the confirmation named (its vanity). The send goes
    # only when the saved session is still that account's.
    confirm_account: Optional[str] = Field(None, max_length=100)
    # Sends again after an earlier send got no answer, once the creator has
    # checked LinkedIn and the post is not there.
    confirm_resend: bool = False


# The account-risk sentence a studio installation must acknowledge, once,
# before its first Send to LinkedIn. It names the one thing the per-send
# confirmation dialog does not: this writes to LinkedIn's private, undocumented
# scheduling API, outside LinkedIn's published terms, and could affect the
# account's standing if LinkedIn's systems treat it as automation. The same
# sentence is in the risk register (planning/7 Roadmap/Risk - LinkedIn terms
# and detection.md) and docs/ARCHITECTURE.md, so a creator who reads any of the
# three meets the same words.
LINKEDIN_SEND_RISK_SENTENCE = (
    "Send to LinkedIn writes to LinkedIn's private, undocumented scheduling API, a use "
    "outside LinkedIn's published terms, and it could affect your account's standing if "
    "LinkedIn's systems treat it as automation."
)

# One flag, not one per post: acknowledged once for this installation, never
# asked again. Separate from confirm/confirm_account above, which is asked on
# every send and names the account and the time, not this risk.
LINKEDIN_RISK_ACK_KEY = "linkedin_send_risk_ack"


def _risk_acknowledged() -> Optional[str]:
    """When this installation acknowledged the risk sentence, or None."""
    conn = get_db()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (LINKEDIN_RISK_ACK_KEY,)).fetchone()
        return row["value"] if row else None
    finally:
        conn.close()


def _record_risk_ack() -> str:
    at = datetime.now(timezone.utc).isoformat()
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP",
            (LINKEDIN_RISK_ACK_KEY, at),
        )
        conn.commit()
    finally:
        conn.close()
    return at


class LinkedInRiskAckRequest(BaseModel):
    acknowledge: bool = False


@app.post("/api/v1/linkedin/risk-ack", tags=["LinkedIn Native Scheduler"])
def acknowledge_linkedin_risk(req: LinkedInRiskAckRequest):
    """
    Records this installation's one-time acknowledgement of the Send to
    LinkedIn account risk, named in LINKEDIN_SEND_RISK_SENTENCE.

    Asked once per installation, not once per send: the Publish dialog's own
    per-send confirmation (StagePostRequest.confirm) still names the account
    and the time on every send, and is untouched by this. This is the
    separate, one-time gate the risk register and docs/ARCHITECTURE.md
    promise before a studio's first Send to LinkedIn.
    """
    if not req.acknowledge:
        raise HTTPException(
            status_code=400,
            detail="Acknowledge the risk sentence to continue. Nothing was recorded.",
        )
    at = _record_risk_ack()
    return {"acknowledged": True, "at": at}


# A send LinkedIn never answered, per post: the time it went out.
UNANSWERED_SEND_KEY = "linkedin_send_unanswered:"

# Every send of a post to LinkedIn, per post: what was sent and LinkedIn's
# answer, newest last, so a creator (and the owner testing on a real account)
# can see exactly what happened.
SEND_LOG_KEY = "linkedin_send_log:"
SEND_LOG_LIMIT = 20

# LinkedIn holds a scheduled post from shortly ahead up to about three months
# out. The studio refuses outside that window rather than spend a request on
# the creator's account that LinkedIn would refuse.
SEND_MIN_LEAD = timedelta(minutes=10)
SEND_MAX_LEAD = timedelta(days=90)


def send_readiness() -> Dict[str, Any]:
    """
    Whether Send to LinkedIn can work now, and if not, the one thing to do.

    Checked in the order the creator has to fix them, each with a sentence.
    The account is the one the saved session belongs to, as the bridge
    reported it; it has to be the creator this studio is set up for, and its
    member URN has to be known, because LinkedIn needs a post's author.
    """
    identity = onboarding.confirmed_vanity()
    account = linkedin_client.session_account()
    name = None
    try:
        conn = get_db()
        try:
            row = conn.execute("SELECT display_name FROM creator_identity WHERE id = 1").fetchone()
            name = row["display_name"] if row else None
        finally:
            conn.close()
    except Exception:
        name = None
    described = None
    if account:
        described = {
            "vanity": account["vanity"],
            "name": name if identity and identity == account["vanity"] else None,
            "profile_url": f"linkedin.com/in/{account['vanity']}",
            "member_urn_known": bool(account.get("member_urn")),
        }

    def verdict(code: Optional[str], reason: Optional[str]) -> Dict[str, Any]:
        return {
            "status": "success",
            "ready": code is None,
            "code": code,
            "reason": reason,
            "account": described,
            "egress_allowed": egress_policy.allowed("linkedin"),
        }

    # Decision D9, before everything: a creator profile beyond the first
    # cannot send, whatever session it holds, and the reason is a sentence.
    refusal = accounts.profile_refusal("send_to_linkedin")
    if refusal:
        return verdict("not_first_profile", refusal)
    if not linkedin_client.is_authenticated():
        return verdict("no_session", (
            "Nothing can be sent: this studio has no saved LinkedIn session. In the browser where you "
            "are signed in to LinkedIn, open the Inox Hydra Bridge and press Sync LinkedIn Session."
        ))
    if not identity:
        return verdict("no_identity", "Confirm which LinkedIn account is yours in Setup first.")
    if not account:
        return verdict("account_unknown", (
            "The saved session does not say which LinkedIn account it is. Open your own LinkedIn "
            "profile in that browser, then press Sync LinkedIn Session in the bridge again."
        ))
    if account["vanity"] != identity:
        return verdict("other_account", (
            f"The saved session is for linkedin.com/in/{account['vanity']}, but this studio is set up "
            f"for linkedin.com/in/{identity}. Sign in to LinkedIn as yourself in that browser, open your "
            "profile, and press Sync LinkedIn Session again."
        ))
    if not account.get("member_urn"):
        return verdict("author_unknown", (
            "The studio does not know your LinkedIn member id yet, which LinkedIn needs to name you as "
            "the author. It is read once from your own LinkedIn profile the first time you send with "
            "sending switched on; if this persists, your saved session may have expired, so sign in to "
            "LinkedIn again and press Sync LinkedIn Session in the bridge."
        ))
    if not _risk_acknowledged():
        # One-time per installation, not per send or per post: once acknowledged,
        # this never blocks again. The per-send confirmation that follows names
        # the account and the time; this is the only place that names the risk.
        #
        # Deliberately ahead of the egress check below, although egress is off
        # by default and so is the likelier answer on a fresh install. Checked
        # the other way round, a default install was told "start the studio
        # with INOX_ALLOW_LINKEDIN_EGRESS=1" and never met the risk sentence at
        # all: the instruction for switching the feature on arrived before the
        # disclosure of what switching it on means. For a consent gate that is
        # backwards, so the risk is named first and the flag second. Nothing is
        # lost, because the flag is what readiness says the moment this is
        # answered.
        return verdict("risk_not_acknowledged", LINKEDIN_SEND_RISK_SENTENCE)
    if not egress_policy.allowed("linkedin"):
        return verdict("egress_off", (
            "Sending to LinkedIn is switched off in this studio. It is allowed only when the studio is "
            "started with INOX_ALLOW_LINKEDIN_EGRESS=1; see Publish, queue or send a post to LinkedIn "
            "in Docs."
        ))
    return verdict(None, None)


def _send_log(post_id: str) -> List[Dict[str, Any]]:
    conn = get_db()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (SEND_LOG_KEY + post_id,)).fetchone()
    finally:
        conn.close()
    try:
        entries = json.loads(row["value"]) if row and row["value"] else []
    except (TypeError, ValueError):
        entries = []
    return entries if isinstance(entries, list) else []


def _record_send(post_id: str, entry: Dict[str, Any]) -> None:
    """Appends one send to the post's record. Never raises: the record must not hide the result."""
    try:
        entries = (_send_log(post_id) + [entry])[-SEND_LOG_LIMIT:]
        conn = get_db()
        try:
            conn.execute(
                "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP",
                (SEND_LOG_KEY + post_id, json.dumps(entries)),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        logging.getLogger("studio.linkedin").warning("Could not record a send of post %s to LinkedIn.", post_id, exc_info=True)


@app.get("/api/v1/posts/{post_id}/linkedin-send", tags=["LinkedIn Native Scheduler"])
def get_linkedin_send(post_id: str):
    """
    Whether Send to LinkedIn can work for this post, which account it would
    send as, and the record of every earlier send of it with LinkedIn's
    answer. Reads only this machine.
    """
    readiness = send_readiness()
    readiness["sends"] = _send_log(post_id)
    return readiness


def _unanswered_send(post_id: str) -> Optional[str]:
    conn = get_db()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (UNANSWERED_SEND_KEY + post_id,)).fetchone()
        return row["value"] if row else None
    finally:
        conn.close()


def _record_unanswered_send(post_id: str) -> None:
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP",
            (UNANSWERED_SEND_KEY + post_id, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
    finally:
        conn.close()


def _linkedin_said(answer: Any) -> Optional[str]:
    """LinkedIn's own reason from a JSON error body, when it gives one."""
    try:
        body = json.loads(answer) if isinstance(answer, str) and answer.strip().startswith("{") else None
    except ValueError:
        body = None
    message = body.get("message") if isinstance(body, dict) else None
    return " ".join(message.split())[:300] if isinstance(message, str) and message.strip() else None


def _send_refusal_text(result: Dict[str, Any]) -> str:
    """Why a send to LinkedIn did not happen, in one sentence the creator can act on."""
    message = result.get("message")
    if isinstance(message, str) and message.strip():
        return message
    status = result.get("http_status")
    if status:
        said = _linkedin_said(result.get("answer") or result.get("error"))
        if status in (401, 403):
            return (
                f"LinkedIn refused the post (HTTP {status}"
                + (f": {said}" if said else "")
                + "): it did not accept the saved session. Nothing was scheduled. Sign in to LinkedIn "
                "again, press Sync LinkedIn Session in the bridge, and try again in five minutes."
            )
        # LinkedIn's own body is often a page of HTML, which is not a reason,
        # so its words are quoted only from a JSON answer.
        return f"LinkedIn refused the post (HTTP {status}" + (f": {said}" if said else "") + "). Nothing was scheduled."
    error = str(result.get("error") or "").strip()
    if error:
        return f"The studio could not reach LinkedIn ({error[:200]}). Nothing was scheduled."
    return "LinkedIn did not accept the post. Nothing was scheduled."


@app.post("/api/v1/posts/{post_id}/stage-to-linkedin", tags=["LinkedIn Native Scheduler"])
def stage_post_to_linkedin(post_id: str, req: StagePostRequest):
    """
    Hands a stored post to LinkedIn's own scheduler, for real.

    This is the one route in this product that reaches LinkedIn on the
    creator's behalf, and everything about its shape follows from that.

    It schedules rather than posts. The Voyager payload carries
    lifecycleState SCHEDULED and a scheduledAt, so LinkedIn holds the post and
    publishes it at the given time. That is the point: it solves the sleeping
    laptop, which a local scheduler cannot.

    `confirm` must be true. A missing confirmation is a 400 rather than a
    default, because the request is not reversible from here: once LinkedIn has
    it, cancelling means going to LinkedIn. An interface that can fire this by
    accident is the wrong interface.

    The content is read from the record rather than accepted from the caller.
    The creator approved what is in the row; a body that carried its own text
    could post something they never saw.

    Three refusals are possible and all three are returned rather than
    swallowed. No saved session means nothing to authenticate with. The egress
    guard refuses the `linkedin` category by default, so this returns the
    refusal naming INOX_ALLOW_LINKEDIN_EGRESS unless the creator has opted in.
    And the circuit breaker refuses after repeated 401 or 403, which on this
    endpoint means LinkedIn has noticed.
    """
    if not req.confirm:
        raise HTTPException(
            status_code=400,
            detail=(
                "This sends the post to LinkedIn and cannot be undone from here. "
                "Set confirm to true to proceed."
            ),
        )

    scheduled = normalize_datetime_to_utc_iso(req.scheduled_at)
    if not scheduled:
        raise HTTPException(status_code=400, detail="Invalid scheduled_at timestamp.")

    parsed = parse_datetime_flexible(scheduled)
    if parsed is None:
        raise HTTPException(status_code=400, detail="Invalid scheduled_at timestamp.")
    now = datetime.now(timezone.utc)
    if parsed <= now:
        raise HTTPException(
            status_code=400,
            detail="LinkedIn will not hold a post for a time that has passed.",
        )
    if parsed < now + SEND_MIN_LEAD:
        raise HTTPException(
            status_code=400,
            detail=(
                "That time is less than 10 minutes away, too soon for LinkedIn to hold the post. "
                "Nothing was sent. Choose a later slot, or post it yourself now."
            ),
        )
    if parsed > now + SEND_MAX_LEAD:
        raise HTTPException(
            status_code=400,
            detail="LinkedIn holds a post for up to about three months ahead. Nothing was sent. Choose an earlier time.",
        )

    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id, content, status FROM posts WHERE id = ?", (post_id,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Post not found")
        if row["status"] == "published":
            raise HTTPException(status_code=400, detail="Post is already published")
        content = row["content"] or ""
    finally:
        conn.close()

    if not content.strip():
        raise HTTPException(status_code=400, detail="This post has no content to send.")

    # The creator's own member id is what LinkedIn needs to name as the author.
    # The bridge once read it from their profile page; LinkedIn stopped putting
    # it there, so when it is not yet known it is fetched once from the
    # creator's own /voyager/api/me, through the same egress gate as the send
    # and only because the creator pressed Send. Stored on success, so this is
    # a one-time cost per session; a refusal or a miss here changes nothing and
    # leaves readiness, next, to say what to do.
    linkedin_client.ensure_member_urn()

    # The account, before anything leaves. No session is a refusal here, not
    # a mock run reported as a send; and the confirmation must have named the
    # account the session belongs to now, so a session synced from another
    # account after the dialog opened cannot send as them.
    readiness = send_readiness()
    if readiness["code"] in (
        "not_first_profile",
        "no_session", "no_identity", "account_unknown", "other_account", "author_unknown",
        # The one-time, per-installation risk acknowledgement. Checked before
        # anything reaches LinkedIn, same as the identity checks above it, and
        # never satisfied by the per-send confirm/confirm_account on this request.
        "risk_not_acknowledged",
    ):
        raise HTTPException(status_code=409, detail={"code": readiness["code"], "message": readiness["reason"]})
    account = linkedin_client.session_account() or {}
    if onboarding.normalise_vanity(req.confirm_account or "") != account.get("vanity"):
        raise HTTPException(status_code=409, detail={
            "code": "account_changed",
            "message": (
                f"Nothing was sent. The confirmation did not name linkedin.com/in/{account.get('vanity')}, "
                "the account the saved session is for now. Close Publish and open it again."
            ),
        })

    # An earlier send that LinkedIn never answered may have scheduled the post
    # already, so a second one waits until the creator has looked.
    unanswered = _unanswered_send(post_id)
    if unanswered and not req.confirm_resend:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "send_unconfirmed",
                "message": (
                    f"An earlier send of this post ({unanswered[:16].replace('T', ' ')} UTC) got no "
                    "answer from LinkedIn, so LinkedIn may already be holding it. Check your "
                    "scheduled posts on LinkedIn. Send again only if it is not there."
                ),
            },
        )

    result = linkedin_client.schedule_norm_share(
        content=content,
        scheduled_at_ms=int(parsed.timestamp() * 1000),
        author_urn=account.get("member_urn"),
    )

    # What was sent and what LinkedIn said, whatever happened. A request the
    # egress guard or the breaker stopped is recorded as not sent.
    reached = result.get("mode") == "live" or result.get("status") == "unknown" or bool(result.get("http_status")) \
        or (result.get("status") == "error" and result.get("error") and not result.get("code"))
    outcome = (
        "accepted" if result.get("status") == "success" and result.get("mode") == "live"
        else "no_answer" if result.get("status") == "unknown"
        else "refused_by_linkedin" if result.get("http_status")
        else "failed_to_reach" if reached
        else "not_sent"
    )
    _record_send(post_id, {
        "at": datetime.now(timezone.utc).isoformat(),
        "account": account.get("vanity"),
        "author_urn": account.get("member_urn"),
        "scheduled_for": scheduled,
        "outcome": outcome,
        "sent": result.get("payload") if reached else None,
        "http_status": result.get("http_status"),
        "linkedin_answer": result.get("answer") if reached else None,
        "message": None if outcome == "accepted" else _send_refusal_text(result),
        "scheduled_urn": result.get("scheduled_urn") or None,
    })

    if result.get("status") == "unknown":
        _record_unanswered_send(post_id)
        raise HTTPException(
            status_code=504,
            detail={"code": "send_unknown", "message": _send_refusal_text(result)},
        )

    if result.get("status") != "success":
        # A 502 whose detail is a sentence. The refusal text names the flag or
        # the breaker, and rewording it here would lose the one thing the
        # creator needs in order to act, so it is passed through as written.
        # The detail used to be the whole result dict, which the interface
        # could not read, so the creator saw "502" and nothing else.
        raise HTTPException(status_code=502, detail=_send_refusal_text(result))

    # A mock result is not a send, and must never be reported as one.
    #
    # schedule_norm_share has a fast path that returns status "success" with
    # mode "mock" when there is no saved li_at, which is the default state of a
    # fresh install. The first version of this route checked only the status,
    # so a creator with no session was told "LinkedIn is holding this post" and
    # the row moved to scheduled while nothing left the machine. That is the
    # precise failure this product has spent its history removing, reintroduced
    # by the route added to fix a different one. Caught by its own test.
    #
    # The mock path is useful to the suite and to an air-gapped run. It is not
    # an acceptable answer to someone who pressed a button that says it sends.
    if result.get("mode") == "mock":
        raise HTTPException(
            status_code=409,
            detail=(
                "Nothing was sent. This studio has no saved LinkedIn session, so "
                "the scheduler ran in mock mode. Open the Studio Bridge extension "
                "in your LinkedIn browser, press Sync LinkedIn Session, then try "
                "again. The session is kept only for sending to LinkedIn, and "
                "Setup can delete it."
            ),
        )

    # Recorded only after LinkedIn accepted it. Writing the row first would
    # leave a post marked as handed over when it was not, which is the failure
    # this product keeps finding in its own history.
    conn = get_db()
    try:
        conn.execute(
            "UPDATE posts SET status = 'scheduled', scheduled_for = ? WHERE id = ?",
            (scheduled, post_id),
        )
        conn.execute("DELETE FROM settings WHERE key = ?", (UNANSWERED_SEND_KEY + post_id,))
        # LinkedIn holds it, so at its time the queue records it as published
        # rather than as due for the creator to post again.
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP",
            (LINKEDIN_HOLDS_KEY + post_id, result.get("scheduled_urn") or "held"),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "status": "success",
        "mode": result.get("mode", "live"),
        "scheduled_urn": result.get("scheduled_urn", ""),
        "scheduled_for": scheduled,
        "message": (
            "LinkedIn is holding this post and will publish it at the scheduled time."
        ),
    }


# POST /api/v1/scheduler/native/stage was a second way to the same send with
# none of these guards: any text, any time, no confirmation, no record, and a
# mock "pre-staged successfully" when no session was saved (BE-08). Removed;
# the route above is the one way to LinkedIn.


class RecoveryEvaluateRequest(BaseModel):
    scheduled_at: str
    current_time: Optional[str] = None


@app.post("/api/v1/scheduler/recovery/evaluate", tags=["LinkedIn Native Scheduler"])
def evaluate_recovery(req: RecoveryEvaluateRequest):
    """
    Evaluates self-healing fallback when laptop wakes up late.
    Applies 45-minute morning grace window or auto-reschedules to 1:15 PM peak window.
    """
    try:
        sched_dt = datetime.fromisoformat(req.scheduled_at)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid ISO timestamp format for scheduled_at")

    # A caller-supplied current_time was parsed with no guard, so a malformed
    # one raised inside the handler and returned a 500 for what is a bad
    # request. The default carries the machine's offset, so the answer names
    # which 1:15 PM it means instead of leaving the client to assume.
    if req.current_time:
        try:
            now_dt = datetime.fromisoformat(req.current_time)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid ISO timestamp format for current_time")
    else:
        now_dt = datetime.now().astimezone()
    recovery = linkedin_client.evaluate_schedule_recovery(sched_dt, current_time=now_dt)
    return {"status": "success", "recovery": recovery}


# -------------------------------------------------------------
# Enterprise Reverse CRM & Audience Graph
# (Modularized into studio/backend/routers/crm.py)
# -------------------------------------------------------------
IngestInteractionRequest = crm_router_module.IngestInteractionRequest
ingest_crm_interaction = crm_router_module.ingest_crm_interaction
GenerateDMRequest = crm_router_module.GenerateDMRequest
generate_lead_dm = crm_router_module.generate_lead_dm
purge_crm_lead = crm_router_module.purge_crm_lead
get_lead_interaction_timeline = crm_router_module.get_lead_interaction_timeline
LeadRemoval = crm_router_module.LeadRemoval
get_lead_review = crm_router_module.get_lead_review
post_lead_review_remove = crm_router_module.post_lead_review_remove


# -------------------------------------------------------------
# Post Identity: binding what the creator wrote to what LinkedIn published
# (Modularized into studio/backend/routers/posts.py)
# -------------------------------------------------------------
InjectedPostRequest = posts_router_module.InjectedPostRequest
record_injected_post = posts_router_module.record_injected_post
BindUrnRequest = posts_router_module.BindUrnRequest
bind_post_urn = posts_router_module.bind_post_urn
get_post_engagers = posts_router_module.get_post_engagers


@app.get("/api/v1/egress/status", tags=["Support & Maintenance"])
def get_egress_status():
    """
    What has left this machine, and what currently may.

    Counters, not a promise. The interface used to state that nothing but
    provider prompts ever left, which was untrue of four other features, and
    there was no way for a reader to check. This is the check.
    """
    return egress_policy.describe()


@app.get("/api/v1/ingress/status", tags=["Mobile & Bot Ingress"], dependencies=[Depends(_maintainer_only)])
def get_ingress_status():
    """Diagnostics and adaptive polling metrics for Telegram Ingress Daemon."""
    return ingress_daemon.get_daemon_status()


@app.get("/api/v1/intelligence/templates", tags=["Intelligence Sync & Radar"])
def get_viral_templates(archetype: Optional[str] = None, query: Optional[str] = None, limit: int = 100):
    """The hook rail's forms: rated ones first by the rating typed into them, the starters last."""
    templates = hook_forms.get_templates(archetype=archetype, query=query, limit=limit)
    total_vaulted = hook_forms.get_total_count()
    return {
        "status": "success",
        "templates": templates,
        "count": len(templates),
        "total_vaulted": total_vaulted
    }


class HookPackRequest(BaseModel):
    enabled: bool


@app.post("/api/v1/intelligence/packs/engineering", tags=["Intelligence Sync & Radar"])
def set_engineering_hook_pack(req: HookPackRequest):
    """
    Adds or removes the opt-in engineering creator pack: the original
    author's hook forms for a software engineering audience. A new library
    holds neutral fill-in forms only.
    """
    return hook_forms.set_engineering_pack(req.enabled)


# No sync status, bundle export or bundle import here any more. They served
# intelligence_sync.py, an unsigned CDN sync that nothing called and whose
# import replaced the creator's whole hook library with whatever file it was
# handed. Cycle 4, track 7 deleted it (ideas report decision 10): the
# company's library now arrives signed, into a table of its own, through
# /api/v1/record/library (library_bundle.py).


class GStackBacklogTaskCreate(BaseModel):
    role: str = Field(..., max_length=50)
    title: str = Field(..., min_length=1, max_length=300)
    specification: str = Field(..., min_length=1, max_length=10000)
    status: Optional[str] = Field("PENDING", max_length=50)


class GStackBacklogStatusUpdate(BaseModel):
    status: str = Field(..., min_length=1, max_length=50)


class GStackAuditRequest(BaseModel):
    content: str = Field(..., max_length=50000)
    title: Optional[str] = Field(None, max_length=300)


class InternalSheetIssueCreate(BaseModel):
    target_selector: str = Field(..., min_length=1, max_length=500)
    title: str = Field(..., min_length=1, max_length=300)
    description: str = Field(..., min_length=1, max_length=10000)
    category: Optional[str] = Field("bug", max_length=50)
    severity: Optional[str] = Field("medium", max_length=50)
    suggested_role: Optional[str] = Field("ENGINEERING_MANAGER", max_length=50)
    element_tag: Optional[str] = Field(None, max_length=100)
    element_id: Optional[str] = Field(None, max_length=200)
    element_classes: Optional[str] = Field(None, max_length=500)
    element_text_snippet: Optional[str] = Field(None, max_length=1000)
    tab_name: Optional[str] = Field("composer", max_length=100)
    page_route: Optional[str] = Field("/", max_length=200)
    bounding_box: Optional[Dict[str, Any]] = None
    viewport_resolution: Optional[str] = Field(None, max_length=100)
    dom_path: Optional[str] = Field(None, max_length=1000)
    promote_to_backlog: Optional[bool] = False
    # Location and evidence. The browser proposes, devtools.resolve_location
    # and devtools.normalize_capture dispose.
    tab_id: Optional[str] = Field(None, max_length=100)
    section_hint: Optional[str] = Field(None, max_length=200)
    ancestor_ids: Optional[List[str]] = None
    capture: Optional[Dict[str, Any]] = None


class InternalSheetStatusUpdate(BaseModel):
    status: str = Field(..., min_length=1, max_length=50)


class InternalSheetImport(BaseModel):
    payload: Dict[str, Any]


class DevModeToggle(BaseModel):
    enabled: bool


class AutostartToggle(BaseModel):
    enabled: bool


def require_dev_mode():
    """
    The gate in front of every maintainer route.

    Answers 404 rather than 403 on purpose. A consumer build should look like a
    build where these endpoints were never written, not like one that has them
    and is declining to say so. Gating the router and not only the interface
    matters: hiding a button leaves the endpoint answering to anything that can
    reach the port.
    """
    if not devtools.is_dev_mode():
        raise HTTPException(status_code=404, detail="Not Found")
    return True


@app.get("/api/v1/schema/status", tags=["Settings & Creator Profile"])
def get_schema_status():
    """
    Reports the database schema version against what this build expects.

    This is the first thing to look at when a user says an upgrade went wrong,
    and it is included in the diagnostics bundle for exactly that reason.
    """
    try:
        status = describe_schema()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not read schema status: {exc}")

    status["app_version"] = __version__
    if status["too_new"]:
        status["advice"] = (
            "This database was written by a newer build. Reinstall the newer version, "
            "or restore a pre-migration backup."
        )
    elif not status["up_to_date"]:
        status["advice"] = "Pending migrations will be applied on the next restart."
    else:
        status["advice"] = "Schema is current."
    return status


@app.post("/api/v1/support/backup", tags=["Support & Maintenance"])
def create_support_backup(payload: Optional[Dict[str, Any]] = None):
    label = (payload or {}).get("label", "manual")
    archive = support_tools.create_backup(str(label)[:40])
    return {"status": "success", "archive": archive,
            "bytes": os.path.getsize(archive)}


@app.get("/api/v1/support/backups", tags=["Support & Maintenance"])
def list_support_backups():
    """
    The backups folder: full backups first, then pre-upgrade database copies,
    then anything else, each newest first.

    This was reverse file name order, so the automatic pre-upgrade copies
    always came first and the five the interface shows were rarely the newest,
    or ones the creator had made.
    """
    directory = get_backups_dir()
    entries = []
    for name in os.listdir(directory):
        full = os.path.join(directory, name)
        if not os.path.isfile(full):
            continue
        # One damaged file (a malformed manifest, a cut-short ZIP) must not
        # take the whole list down with it: it is listed as unreadable.
        info: Dict[str, Any] = {}
        try:
            info = support_tools.inspect_backup(full)
            kind = info.get("kind") if info.get("has_database") else "other"
        except Exception:
            kind = "unreadable"
        entries.append({"name": name, "bytes": os.path.getsize(full),
                        "modified": datetime.fromtimestamp(os.path.getmtime(full)).isoformat(),
                        "kind": kind, "restorable": kind in ("backup", "database"),
                        # Whether its integrity check passed when it was made,
                        # and the schema it holds (sections report, batch 5):
                        # the inspector read both and the list dropped them.
                        "verified": support_tools.verified_of(info.get("manifest")),
                        "schema_version": info.get("schema_version"),
                        "_mtime": os.path.getmtime(full)})
    order = {"backup": 0, "database": 1}
    entries.sort(key=lambda entry: (order.get(entry["kind"], 2), -entry["_mtime"]))
    for entry in entries:
        del entry["_mtime"]
    return {"directory": directory, "count": len(entries), "backups": entries}


@app.post("/api/v1/support/restore", tags=["Support & Maintenance"])
def restore_support_backup(payload: Optional[Dict[str, Any]] = None):
    """
    Restores one archive from the backups folder, after a safety backup.

    Restore was only on the command line, which a portable or desktop install
    has no checkout folder to run from. The request names a file listed in
    the backups folder and nothing else: the name selects an entry of that
    folder's listing, so a request never contributes a path. The restore
    itself is support.restore_backup, unchanged: it checks the archive, takes
    a pre_restore safety backup of the current state, then swaps all or
    nothing. The restored database is then brought up to this build's schema
    here, as a start would, so the running studio can read it at once.
    """
    name = str((payload or {}).get("name") or "")
    directory = get_backups_dir()
    if not name or name not in os.listdir(directory) or not os.path.isfile(os.path.join(directory, name)):
        raise HTTPException(status_code=404, detail="That backup is not in the backups folder.")
    archive = os.path.join(directory, name)
    forgotten = _forgotten_before_restore()
    try:
        result = support_tools.restore_backup(archive)
    except support_tools.ProfileMismatch:
        # The command line can restore into another profile on purpose; this
        # button cannot, so it says what the creator can do from here.
        origin = (support_tools.inspect_backup(archive).get("manifest") or {}).get("profile") or "another profile"
        raise HTTPException(status_code=409, detail=(
            f"Not restored. This backup is of creator profile '{origin}', and this window is on "
            f"'{paths_module.get_active_profile_id()}'. Switch to '{origin}' with the profile switcher, "
            f"then restore it there. Nothing was changed."))
    except support_tools.RestoreFailed as failed:
        safety = f" A safety backup of your state from just before is at {failed.safety_backup}." if failed.safety_backup else ""
        raise HTTPException(status_code=500, detail=f"Not restored. {failed}{safety}")
    except ValueError as refused:
        raise HTTPException(status_code=400, detail=f"Not restored. {refused}")
    forgotten_again = _bring_up_restored(forgotten)
    return {
        "status": "success",
        "restored_from": name,
        "safety_backup": result.get("safety_backup"),
        "safety_note": result.get("safety_note") or "",
        "assets_restored": result.get("assets_restored", 0),
        "forgotten_again": forgotten_again,
    }


@app.post("/api/v1/support/export", tags=["Support & Maintenance"])
def export_user_data(payload: Optional[Dict[str, Any]] = None):
    fmt = (payload or {}).get("format", "json")
    if fmt not in support_tools.EXPORT_FORMATS:
        raise HTTPException(status_code=400, detail="format must be json, csv or obsidian")
    # No destination from the request: the folder is always under the app
    # home, so a request can never point the export at a vault of the user's.
    note = "Content only. Credentials are deliberately excluded."
    if fmt == "obsidian":
        # The profile's one vault, refreshed in place, so the vault the creator
        # opened in Obsidian sees fresh data. Every press used to write a new
        # timestamped folder, and the refresh existed only in the CLI.
        try:
            from .obsidian_export import export_obsidian_vault
        except ImportError:
            from obsidian_export import export_obsidian_vault
        try:
            vault = export_obsidian_vault()
        except ValueError as refused:
            raise HTTPException(status_code=409, detail=str(refused))
        said = [f"{vault['notes']} notes. Open it in Obsidian with \"Open folder as vault\"; "
                "export again to refresh this same vault."]
        if vault["kept_your_notes"]:
            said.append(f"Kept what you wrote in {vault['kept_your_notes']} of them.")
        if vault["kept_edited"]:
            said.append(f"Left {len(vault['kept_edited'])} you edited as they are, with fresh copies beside them.")
        moved = [m for m in vault["renamed"] if m["wanted"] not in vault["kept_edited"]]
        if moved:
            said.append(f"Wrote {len(moved)} under another name, because a note of yours has the name.")
        return {"status": "success", "path": vault["path"], "format": fmt, "note": " ".join(said + [note])}
    path = support_tools.export_data(fmt=fmt)
    return {"status": "success", "path": path, "format": fmt, "note": note}


@app.get("/api/v1/updates/status", tags=["Support & Maintenance"])
def get_update_status():
    """Reports the preference without performing any network request."""
    return update_checker.describe()


@app.post("/api/v1/updates/preference", tags=["Support & Maintenance"])
def set_update_preference(payload: Dict[str, Any]):
    if "enabled" not in payload:
        raise HTTPException(status_code=400, detail="'enabled' is required")
    return update_checker.set_enabled(bool(payload["enabled"]))


@app.post("/api/v1/updates/check", tags=["Support & Maintenance"])
def run_update_check(payload: Optional[Dict[str, Any]] = None):
    """
    Performs the check only if the user opted in. Returns a version and a link.
    Nothing is downloaded, installed, or executed.
    """
    return update_checker.check_for_update(force=bool((payload or {}).get("force")))


@app.get("/api/v1/gstack/roles", tags=["G-Stack Multi-Agent Governance"], dependencies=[Depends(_maintainer_only)])
def get_gstack_roles():
    """Returns the 6 G-Stack cognitive roles, their titles, PRD references, and mandates."""
    return {
        "status": "success",
        "roles": gstack_engine.get_roles()
    }


@app.get("/api/v1/gstack/backlog", tags=["G-Stack Multi-Agent Governance"], dependencies=[Depends(_maintainer_only)])
def get_gstack_backlog(role: Optional[str] = None, status: Optional[str] = None, limit: int = 500):
    """Lists backlog tasks filtered by G-Stack role or status."""
    tasks = gstack_engine.get_backlog(role=role, status=status, limit=limit)
    return {
        "status": "success",
        "tasks": tasks,
        "count": len(tasks)
    }


@app.post("/api/v1/gstack/backlog", tags=["G-Stack Multi-Agent Governance"], dependencies=[Depends(_maintainer_only)])
def add_gstack_task(req: GStackBacklogTaskCreate):
    """Appends a new engineering task to the G-Stack governance backlog."""
    try:
        task_id = gstack_engine.add_backlog_task(
            role=req.role,
            title=req.title,
            specification=req.specification,
            status=req.status or "PENDING"
        )
        return {
            "status": "success",
            "task_id": task_id
        }
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@app.patch("/api/v1/gstack/backlog/{task_id}", tags=["G-Stack Multi-Agent Governance"], dependencies=[Depends(_maintainer_only)])
def update_gstack_task_status(task_id: int, req: GStackBacklogStatusUpdate):
    """Updates the execution status of a G-Stack backlog item."""
    try:
        updated = gstack_engine.update_backlog_status(task_id=task_id, status=req.status)
        return {
            "status": "success" if updated else "not_found",
            "updated": updated
        }
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@app.post("/api/v1/gstack/audit", tags=["G-Stack Multi-Agent Governance"])
def audit_gstack_content(req: GStackAuditRequest):
    """Audits content against all 6 G-Stack gates (anti-slop, fold pacing, zero-egress)."""
    return {
        "status": "success",
        "audit": gstack_engine.audit_content_or_feature(content=req.content, title=req.title)
    }


# -------------------------------------------------------------
# Module: Internal Sheet & Visual Concept Identifier
# -------------------------------------------------------------
@app.get("/api/v1/internal-sheet/issues", tags=["Internal Sheet & Concept Identifier"], dependencies=[Depends(require_dev_mode)])
def list_internal_sheet_issues(
    status: Optional[str] = None,
    category: Optional[str] = None,
    severity: Optional[str] = None,
    tab_name: Optional[str] = None,
    limit: int = 200
):
    """Lists logged screen concept issues, bugs, and annotations with summary metrics."""
    issues = internal_sheet_manager.list_issues(
        status=status,
        category=category,
        severity=severity,
        tab_name=tab_name,
        limit=limit
    )
    summary = internal_sheet_manager.get_summary_metrics()
    return {
        "status": "success",
        "issues": issues,
        "count": len(issues),
        "summary": summary
    }


@app.post("/api/v1/internal-sheet/issues", tags=["Internal Sheet & Concept Identifier"], dependencies=[Depends(require_dev_mode)])
def create_internal_sheet_issue(req: InternalSheetIssueCreate):
    """Creates a new screen concept identification or bug annotation in the internal sheet."""
    try:
        issue = internal_sheet_manager.create_issue(
            target_selector=req.target_selector,
            title=req.title,
            description=req.description,
            category=req.category or "bug",
            severity=req.severity or "medium",
            suggested_role=req.suggested_role or "ENGINEERING_MANAGER",
            element_tag=req.element_tag,
            element_id=req.element_id,
            element_classes=req.element_classes,
            element_text_snippet=req.element_text_snippet,
            tab_name=req.tab_name or "composer",
            page_route=req.page_route or "/",
            bounding_box=req.bounding_box,
            viewport_resolution=req.viewport_resolution,
            dom_path=req.dom_path,
            promote_to_backlog=bool(req.promote_to_backlog),
            tab_id=req.tab_id,
            section_hint=req.section_hint,
            ancestor_ids=req.ancestor_ids,
            capture=req.capture,
        )
        # Reported alongside the new record rather than made the caller's job to
        # go looking for. Filing the same broken card twice is the failure mode
        # an annotation ledger has, and this is where it gets caught.
        duplicates = internal_sheet_manager.find_duplicates(
            issue.get("repro_hash") or "", exclude_id=issue.get("id")
        )
        return {
            "status": "success",
            "issue": issue,
            "duplicates": [
                {"id": d["id"], "title": d["title"], "status": d["status"]}
                for d in duplicates
            ],
        }
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@app.get("/api/v1/internal-sheet/issues/{issue_id}", tags=["Internal Sheet & Concept Identifier"], dependencies=[Depends(require_dev_mode)])
def get_internal_sheet_issue(issue_id: int):
    """Retrieves a single internal sheet issue by ID."""
    issue = internal_sheet_manager.get_issue(issue_id)
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")
    return {
        "status": "success",
        "issue": issue
    }


@app.patch("/api/v1/internal-sheet/issues/{issue_id}/status", tags=["Internal Sheet & Concept Identifier"], dependencies=[Depends(require_dev_mode)])
def update_internal_sheet_issue_status(issue_id: int, req: InternalSheetStatusUpdate):
    """Updates the resolution status of an internal sheet issue (e.g. OPEN or RESOLVED)."""
    try:
        updated = internal_sheet_manager.update_issue_status(issue_id, req.status)
        if not updated:
            raise HTTPException(status_code=404, detail="Issue not found")
        return {
            "status": "success",
            "issue": internal_sheet_manager.get_issue(issue_id)
        }
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))


@app.delete("/api/v1/internal-sheet/issues/{issue_id}", tags=["Internal Sheet & Concept Identifier"], dependencies=[Depends(require_dev_mode)])
def delete_internal_sheet_issue(issue_id: int):
    """Deletes an internal sheet issue record."""
    deleted = internal_sheet_manager.delete_issue(issue_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Issue not found")
    return {
        "status": "success",
        "deleted": True
    }


@app.post("/api/v1/internal-sheet/issues/{issue_id}/promote", tags=["Internal Sheet & Concept Identifier"], dependencies=[Depends(require_dev_mode)])
def promote_internal_sheet_issue(issue_id: int):
    """Promotes an internal sheet issue to the active G-Stack multi-agent backlog."""
    task_id = internal_sheet_manager.promote_to_gstack(issue_id)
    if task_id is None:
        raise HTTPException(status_code=404, detail="Issue not found")
    return {
        "status": "success",
        "gstack_task_id": task_id
    }


@app.get("/api/v1/internal-sheet/export.csv", tags=["Internal Sheet & Concept Identifier"], dependencies=[Depends(require_dev_mode)])
def export_internal_sheet_csv():
    """Streams an RFC-4180 CSV spreadsheet file compatible with Google Sheets and Microsoft Excel."""
    csv_data = internal_sheet_manager.export_csv()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=internal_concept_sheet.csv"
        }
    )


@app.get("/api/v1/health", tags=["Settings & Creator Profile"])
def get_health():
    """
    Readiness probe. The one route that answers without a token.

    It exists for callers that have to know whether this process is up before
    they can do anything else, and that have nowhere to get a token from yet:
    the desktop shell deciding whether to show a window or keep waiting, and a
    launcher deciding whether to start a second server.

    Deliberately says almost nothing. An unauthenticated endpoint is readable
    by any process on the machine, so it reports liveness and version and not
    one fact about the creator, their content, or their configuration.
    """
    return {
        "status": "ok",
        "app": "inox-hydra",
        "version": __version__,
    }


# -------------------------------------------------------------
# Desktop Integration
#
# Whether this installation starts with Windows, and what Windows calls it.
# Autostart is off until asked for and visible in Settings once on, because
# software that quietly adds itself to startup is the kind of software this
# product exists to replace.
# -------------------------------------------------------------
@app.get("/api/v1/desktop/integration", tags=["Settings & Creator Profile"])
def get_desktop_integration():
    """Reports the desktop integration state, including why a control is off."""
    return {"status": "success", "desktop": desktop_integration.describe()}


@app.post("/api/v1/desktop/autostart", tags=["Settings & Creator Profile"])
def set_desktop_autostart(req: AutostartToggle):
    """
    Turns the Startup shortcut on or off.

    Reports the resulting state rather than echoing the request, so a failure
    to write the shortcut surfaces as the switch staying off rather than as a
    switch that says on while nothing happens at login.
    """
    if req.enabled:
        result = desktop_integration.enable_autostart()
    else:
        result = desktop_integration.disable_autostart()

    return {
        "status": "success",
        "result": result,
        "desktop": desktop_integration.describe(),
    }


# -------------------------------------------------------------
# Developer Tools
#
# Everything below is absent from a consumer build. The status endpoint is the
# one exception: the interface has to be able to ask whether the surface exists
# before deciding whether to render it, so that route answers honestly either
# way instead of 404ing and leaving the frontend to guess from a failed fetch.
# -------------------------------------------------------------
@app.get("/api/v1/devtools/status", tags=["Developer Tools"])
def get_devtools_status():
    """Whether the maintainer surface is available in this build."""
    if not devtools.is_dev_mode():
        return {"status": "success", "dev_mode": False, "capabilities": [], "screens": []}
    return {"status": "success", **devtools.capability_report()}


@app.post("/api/v1/devtools/mode", tags=["Developer Tools"], dependencies=[Depends(require_dev_mode)])
def set_devtools_mode(req: DevModeToggle):
    """
    Toggles the surface for this installation without a restart. Cannot turn dev
    mode on where the environment does not already allow it, so this is never a
    way into a consumer install.
    """
    effective = devtools.set_runtime_dev_mode(bool(req.enabled))
    return {"status": "success", "dev_mode": effective}


@app.get("/api/v1/devtools/state", tags=["Developer Tools"], dependencies=[Depends(require_dev_mode)])
def get_devtools_state():
    """Row counts, worker state, and the build this process is running."""
    return {"status": "success", "state": devtools.state_inspector()}


@app.get("/api/v1/devtools/migrations", tags=["Developer Tools"], dependencies=[Depends(require_dev_mode)])
def get_devtools_migrations():
    """Where this database sits against the forward-only ledger. Read only."""
    return {"status": "success", "migrations": devtools.migration_inspector()}


@app.post("/api/v1/devtools/migrations/apply", tags=["Developer Tools"], dependencies=[Depends(require_dev_mode)])
def apply_devtools_migrations():
    """
    Applies pending migrations. Separate from the inspector on purpose: looking
    at the schema should never be the thing that changes it.
    """
    try:
        from .migrations import ensure_schema
        from .database import get_db as _get_db
    except ImportError:
        from migrations import ensure_schema
        from database import get_db as _get_db

    conn = _get_db()
    try:
        report = ensure_schema(conn, take_backup=True)
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Migration failed: {err}")
    finally:
        conn.close()
    return {"status": "success", "report": report}


@app.get("/api/v1/devtools/coverage", tags=["Developer Tools"], dependencies=[Depends(require_dev_mode)])
def get_devtools_coverage():
    """
    How much of the interface can be addressed by name rather than by selector.
    A screen with a high unmapped count loses its annotation history the next
    time somebody restyles it.
    """
    return {"status": "success", "coverage": devtools.section_coverage()}


@app.get("/api/v1/devtools/sheet/export.json", tags=["Developer Tools"], dependencies=[Depends(require_dev_mode)])
def export_internal_sheet_json():
    """A lossless, re-importable dump of the annotation ledger."""
    return internal_sheet_manager.export_json()


@app.post("/api/v1/devtools/sheet/import", tags=["Developer Tools"], dependencies=[Depends(require_dev_mode)])
def import_internal_sheet_json(req: InternalSheetImport):
    """Merges an exported sheet into this database. Importing twice is a no-op."""
    try:
        result = internal_sheet_manager.import_json(req.payload)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    return {"status": "success", **result}


# -------------------------------------------------------------
# Module 17: Multi-Tenant Creator Accounts & Profile Switching
# -------------------------------------------------------------
class CreateAccountPayload(BaseModel):
    name: str = Field(..., max_length=120, description="Creator or company profile name")
    headline: Optional[str] = Field("", max_length=300, description="Professional headline or title")
    vanity: Optional[str] = Field("", max_length=100, description="LinkedIn vanity handle")
    id: Optional[str] = Field(None, max_length=40, description="Optional custom account slug")


class SwitchAccountPayload(BaseModel):
    account_id: str = Field(..., min_length=1, max_length=60, description="Target account identifier")


@app.get("/api/v1/accounts", tags=["Multi-Tenancy & Profiles"])
def get_accounts():
    """
    Returns all registered creator profile accounts, active account, and metrics.
    """
    return accounts.list_accounts()


@app.post("/api/v1/accounts", tags=["Multi-Tenancy & Profiles"])
def post_create_account(payload: CreateAccountPayload):
    """
    Registers a new creator profile account in the local studio.
    """
    res = accounts.create_account(payload.model_dump())
    if res.get("status") == "error":
        # 402 when the licence is what stands in the way, so the interface can
        # say so rather than show a generic failure.
        status = 402 if res.get("code") == "licence" else 400
        raise HTTPException(status_code=status, detail=res.get("message", "Could not create account"))
    return res


@app.post("/api/v1/accounts/switch", tags=["Multi-Tenancy & Profiles"])
def post_switch_account(payload: SwitchAccountPayload):
    """
    Switches the active studio creator profile to the target account.
    """
    res = accounts.switch_account(payload.account_id)
    if res.get("status") == "error":
        # 402 when the licence no longer covers the profile, 409 when a newer
        # build wrote its database, so the switcher can say why rather than
        # claim it does not exist or show a bare server error.
        status = {"licence": 402, "schema": 409}.get(res.get("code"), 404)
        raise HTTPException(status_code=status, detail=res.get("message", "Account not found"))
    return res


class DeleteAccountPayload(BaseModel):
    confirm: str = Field("", max_length=160, description="The profile's name or ID, repeated")


@app.delete("/api/v1/accounts/{account_id}", tags=["Multi-Tenancy & Profiles"])
def delete_creator_account(account_id: str, payload: Optional[DeleteAccountPayload] = None):
    """
    Deletes a secondary creator profile and every file it holds. The default
    profile cannot be deleted, and the caller must repeat the profile's name.
    """
    res = accounts.delete_account(account_id, confirm=payload.confirm if payload else "")
    if res.get("status") == "error":
        raise HTTPException(status_code=400, detail=res.get("message", "Cannot delete account"))
    return res


class LicencePayload(BaseModel):
    key: str = Field(..., min_length=1, max_length=4000, description="The licence key, as issued")


class ArchiveSourcePayload(BaseModel):
    source: str = Field(..., min_length=1, max_length=2000, description="upload:<token> or downloads:<path>")


class ArchiveImportPayload(ArchiveSourcePayload):
    include: Optional[List[str]] = Field(None, description="Kinds to import; the defaults when omitted")
    confirm_owner: bool = Field(False, description="The creator says the archive is theirs, whoever it names")


def _archive_call(work):
    try:
        return work()
    except (archive_import.OwnerUnconfirmed, archive_import.ArchiveBusy) as error:
        raise HTTPException(status_code=409, detail=str(error))
    except archive_import.ArchiveError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/api/v1/archive", tags=["Onboarding"])
def get_archive_state():
    """
    When the LinkedIn archive was asked for, what is waiting in Downloads, and
    the last import. Called by the Setup step while it is open; nothing else
    makes the studio look in Downloads.
    """
    return archive_import.archive_state(look=True)


@app.post("/api/v1/archive/requested", tags=["Onboarding"])
def post_archive_requested():
    """The creator says they asked LinkedIn for their archive, so Downloads may be looked in."""
    return archive_import.mark_requested()


@app.post("/api/v1/archive/no-posts", tags=["Onboarding"])
def post_archive_no_posts():
    """The creator says their LinkedIn account has no posts, so the archive step is done without any."""
    return archive_import.mark_no_posts()


@app.post("/api/v1/archive/upload", tags=["Onboarding"])
async def post_archive_upload(request: Request):
    """
    Keeps an archive the creator chose by hand, and previews it. Nothing is imported.

    The file is the raw request body, streamed to disk with the size cap
    checked as it arrives. A multipart form would be spooled to the system's
    temporary folder in full before any check could run.
    """
    declared = request.headers.get("content-length") or ""
    if declared.isdigit() and int(declared) > archive_import.MAX_ARCHIVE_BYTES:
        raise HTTPException(status_code=413, detail="That file is larger than any LinkedIn archive the studio expects.")
    writer = archive_import.UploadWriter(unquote(request.headers.get("x-archive-name") or "archive.zip"))
    try:
        async for chunk in request.stream():
            await run_in_threadpool(writer.write, chunk)
    except archive_import.ArchiveError as error:
        raise HTTPException(status_code=413, detail=str(error))
    except BaseException:
        writer.abort()
        raise
    source = writer.finish()

    def work():
        try:
            return archive_import.preview(source)
        except BaseException:
            archive_import.discard(source)
            raise
    return await run_in_threadpool(_archive_call, work)


@app.post("/api/v1/archive/discard", tags=["Onboarding"])
def post_archive_discard(payload: ArchiveSourcePayload):
    """Deletes the copy of an archive the creator chose by hand and then set aside."""
    return archive_import.discard(payload.source)


@app.post("/api/v1/archive/preview", tags=["Onboarding"])
def post_archive_preview(payload: ArchiveSourcePayload):
    """What an archive holds and what would be imported from it. Writes nothing."""
    return _archive_call(lambda: archive_import.preview(payload.source))


@app.post("/api/v1/archive/undo", tags=["Onboarding"])
def post_archive_undo():
    """Removes what the last archive import added: its posts, activity, profile fields and connections."""
    return _archive_call(archive_import.remove_last_import)


@app.post("/api/v1/archive/import", tags=["Onboarding"])
def post_archive_import(payload: ArchiveImportPayload):
    """
    Imports what the creator kept ticked from their own LinkedIn archive.

    409 when the archive names someone other than the confirmed creator, or
    no creator is confirmed yet, and the creator has not said it is theirs.
    """
    if not licensing.allows("archive_import"):
        raise HTTPException(status_code=402, detail="Importing the LinkedIn archive is part of the Creator licence.")
    return _archive_call(lambda: archive_import.import_archive(payload.source, payload.include,
                                                               confirm_owner=payload.confirm_owner))


@app.get("/api/v1/licence", tags=["Multi-Tenancy & Profiles"])
def get_licence():
    """The licence in effect, checked on this machine against the vendor's public key."""
    return licensing.current()


@app.post("/api/v1/licence", tags=["Multi-Tenancy & Profiles"])
def post_licence(payload: LicencePayload):
    res = licensing.install(payload.key)
    if res.get("status") == "error":
        raise HTTPException(status_code=400, detail=res["message"])
    return res


@app.delete("/api/v1/licence", tags=["Multi-Tenancy & Profiles"])
def delete_licence():
    return licensing.remove()


# -------------------------------------------------------------
# Static Dashboard UI & Master Asset Mount
# -------------------------------------------------------------
FRONTEND_DIR = get_frontend_dir()
class _ProfileAssets:
    """
    Serves /assets from the active creator profile's media folder.

    A StaticFiles mount fixes its directory when the app starts, so after a
    profile switch it kept serving the first profile's uploads and generated
    images. One StaticFiles per folder, chosen per request, keeps each
    profile's media its own.
    """

    def __init__(self) -> None:
        self._apps: Dict[str, StaticFiles] = {}

    async def __call__(self, scope, receive, send):
        directory = get_assets_dir()
        served = self._apps.get(directory)
        if served is None:
            served = self._apps[directory] = StaticFiles(directory=directory)
        await served(scope, receive, send)


app.mount("/assets", _ProfileAssets(), name="assets")

if os.path.exists(FRONTEND_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    # The interface is built from studio/ui and is not in the repository.
    # A bare 404 here reads like a wrong URL; this says which step was
    # missed. There used to be a second, vanilla page to fall back to, and
    # falling back silently is what kept a packaging defect invisible.
    @app.get("/", include_in_schema=False)
    def _interface_not_built():
        return JSONResponse(
            status_code=503,
            content={
                "detail": (
                    "The studio interface has not been built. Run npm ci and "
                    "npm run build in studio/ui, which writes studio/frontend_next."
                )
            },
        )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)
