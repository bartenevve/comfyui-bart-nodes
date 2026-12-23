"""The node's two helpers for the frontend: the model list for the picker and the thinking check.

Both are POSTs with a JSON body (a cross-site page cannot send those without a CORS preflight, which fails). The only
outbound requests are to the Ollama address given (http or https, no credentials): `GET /api/tags`, `POST /api/show` and
`POST /api/chat`; only values parsed from the answers go back, never a raw response.
"""
import asyncio
import concurrent.futures
import functools
import logging
import threading
import time
import urllib.error

from aiohttp import web
from server import PromptServer

from . import client, discover

logger = logging.getLogger("comfyui-bart-nodes")

_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=3, thread_name_prefix="easy_ollama")
MAX_IN_FLIGHT = 4
MAX_BODY_BYTES = 64 * 1024
_in_flight = 0


async def _run(func, *args, **kwargs):
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(_POOL, functools.partial(func, *args, **kwargs))


def _error(message, status):
    return web.json_response({"error": message}, status=status)


async def _body(request):
    if request.content_type != "application/json":
        return None, _error("send the values as application/json", 415)
    if request.content_length is not None and request.content_length > MAX_BODY_BYTES:
        return None, _error("request body is too large", 413)
    try:
        values = await request.json()
    except (ValueError, LookupError, RecursionError):
        return None, _error("body must be a JSON object", 400)
    if not isinstance(values, dict):
        return None, _error("body must be a JSON object", 400)
    return values, None


async def _guarded(func, *args, **kwargs):
    """Run blocking work with a cap on how many run at once; returns (result, error response)."""
    global _in_flight
    if _in_flight >= MAX_IN_FLIGHT:
        return None, _error("too many requests are already running, try again in a moment", 429)
    _in_flight += 1
    try:
        return await _run(func, *args, **kwargs), None
    except client.SettingsError as exc:
        return None, _error(str(exc), 400)
    except urllib.error.URLError as exc:
        return None, _error(f"cannot reach the server: {exc.reason}", 502)
    except (OSError, ValueError) as exc:
        return None, _error(f"the server could not be asked: {str(exc)[:300]}", 502)
    except Exception:
        logger.exception("comfyui-bart-nodes: an Easy Ollama route failed")
        return None, _error("internal error, see the ComfyUI log", 500)
    finally:
        _in_flight -= 1


@PromptServer.instance.routes.post("/easy_ollama/models")
async def models(request):
    values, problem = await _body(request)
    if problem:
        return problem
    result, problem = await _guarded(client.list_models, str(values.get("address") or ""))
    return problem or web.json_response(result)


@PromptServer.instance.routes.post("/easy_ollama/check_think")
async def check_think(request):
    values, problem = await _body(request)
    if problem:
        return problem
    settings = values.get("settings")
    result, problem = await _guarded(
        client.check_think,
        str(values.get("address") or ""),
        str(values.get("model") or ""),
        str(values.get("think") or "default"),
        settings if isinstance(settings, str) else "",
    )
    return problem or web.json_response(result)


@PromptServer.instance.routes.post("/easy_ollama/ping")
async def ping(request):
    """What one server is doing right now (answering, busy, without the model, not there): a quick look at /api/tags."""
    values, problem = await _body(request)
    if problem:
        return problem
    result, problem = await _guarded(client.ping, str(values.get("address") or ""), str(values.get("model") or ""))
    return problem or web.json_response(result)


_scan_lock = threading.Lock()
_last_scan = {"at": 0.0, "result": None}
SCAN_CACHE_SECONDS = 20


def _scan_once():
    """One scan at a time, and a scan made a moment ago is handed out again (a double click must not scan twice)."""
    if not _scan_lock.acquire(blocking=False):
        return None  # a scan is running
    try:
        if _last_scan["result"] is not None and time.monotonic() - _last_scan["at"] < SCAN_CACHE_SECONDS:
            return _last_scan["result"]
        result = discover.scan()
        _last_scan.update(at=time.monotonic(), result=result)
        return result
    finally:
        _scan_lock.release()


@PromptServer.instance.routes.post("/easy_ollama/discover")
async def discover_servers(request):
    """Ollama servers on this computer's own private networks (see discover.py). Takes no address: the body is only checked
    to be JSON, so a page of another site cannot start a scan."""
    _values, problem = await _body(request)
    if problem:
        return problem
    result, problem = await _guarded(_scan_once)
    if problem:
        return problem
    if result is None:
        return _error("a scan is already running, wait for it", 429)
    return web.json_response(result)
