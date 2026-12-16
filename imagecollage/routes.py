import asyncio
import errno
import functools

import folder_paths
from aiohttp import web
from server import PromptServer

from ..imagepicker.selection import PathError, clean_subfolder, list_pool
from .selection import MAX_IMAGES, pick_many


async def _run(func, *args, **kwargs):
    """Run the blocking folder walk off the event loop (a big tree must not stall every other ComfyUI request)."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, functools.partial(func, *args, **kwargs))


@PromptServer.instance.routes.get("/image_collage/pick")
async def pick(request):
    """The images a random collage run would take for `seed` and `count` from a folder: the node's preview of its next run."""
    query = request.rel_url.query
    try:
        subfolder = clean_subfolder(query.get("subfolder", ""))
        recursive = query.get("recursive", "0") == "1"
        seed = int(query.get("seed", "0"))
        count = int(query.get("count", "1"))
        if not 1 <= count <= MAX_IMAGES:
            raise ValueError
        files, truncated = await _run(list_pool, folder_paths.get_input_directory(), subfolder, recursive)
    except PathError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except (ValueError, OverflowError):
        return web.json_response({"error": f"seed must be an integer and count between 1 and {MAX_IMAGES}"}, status=400)
    except (FileNotFoundError, NotADirectoryError):
        return web.json_response({"error": "folder not found"}, status=404)
    except OSError as exc:
        refused = exc.errno in (errno.ENAMETOOLONG, errno.ELOOP, errno.EINVAL)
        return web.json_response({"error": f"cannot read folder: {exc.strerror}"}, status=400 if refused else 500)
    return web.json_response({"count": len(files), "truncated": truncated, "picked": pick_many(files, count, seed)})
