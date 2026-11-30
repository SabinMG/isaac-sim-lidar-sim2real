"""
Shared Claude helpers: photo encoding and one structured-output request, through one of two backends.

Backends (choose with --backend, or the SIM2REAL_CLAUDE environment variable):
  api          Anthropic API with your API key (ANTHROPIC_API_KEY, or an `ant auth login` profile).
               Billed per request on console.anthropic.com.
  claude-code  The local Claude Code CLI (`claude`), using the account it is logged in with
               (e.g. your Claude subscription). Runs `claude -p` headless with no tools.
  auto         (default) api if ANTHROPIC_API_KEY is set, otherwise claude-code if `claude` is installed.

Both return the same validated pydantic object, so the rest of sim2real doesn't care which one ran.
"""

import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageOps

MODEL = "claude-opus-5-5"           # API backend; the claude-code backend uses the CLI's configured model
MAX_EDGE = 1568                     # longest edge sent to Claude (px)
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")
BACKENDS = ("auto", "api", "claude-code")


def camel_name(name, fallback="Object"):
    """'IKEA cardboard boxes (stacked)' -> 'IkeaCardboardBoxesStacked' (max 40 chars): safe USD prim names."""
    import re
    words = re.findall(r"[A-Za-z0-9]+", name)
    out = "".join(w[:1].upper() + w[1:] for w in words)[:40]
    return out if out and not out[0].isdigit() else fallback + out


def add_backend_arg(parser):
    parser.add_argument("--backend", choices=BACKENDS, default=os.environ.get("SIM2REAL_CLAUDE", "auto"),
                        help="api (Anthropic API key), claude-code (local `claude` CLI login), "
                             "or auto (default: api if ANTHROPIC_API_KEY is set, else claude-code)")


def resolve_backend(backend):
    if backend in (None, "auto"):
        if os.environ.get("ANTHROPIC_API_KEY"):
            return "api"
        if shutil.which("claude"):
            return "claude-code"
        sys.exit("No Claude backend: set ANTHROPIC_API_KEY (console.anthropic.com) or install Claude Code "
                 "(`claude`) and log in.")
    return backend


def list_photos(folder, max_photos=8):
    photos = sorted(os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith(PHOTO_EXT))
    if not photos:
        sys.exit(f"No photos ({', '.join(PHOTO_EXT)}) in {folder}")
    return photos[:max_photos]


def photo_blocks(paths, tag="identify"):
    """Content blocks for the photos: a caption + a downscaled JPEG each."""
    blocks = []
    for i, path in enumerate(paths, 1):
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((MAX_EDGE, MAX_EDGE))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=85)
            size = im.size
        data = base64.standard_b64encode(buf.getvalue()).decode("ascii")
        blocks.append({"type": "text", "text": f"Photo {i}: {os.path.basename(path)}"})
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}})
        print(f"[{tag}] photo {i}: {os.path.basename(path)} -> {size[0]}x{size[1]}")
    return blocks


def ask(system, content, output_format, max_tokens=16000, backend="auto"):
    """One structured-output request. Returns (parsed pydantic object, meta dict). Exits clearly on failure."""
    backend = resolve_backend(backend)
    print(f"[claude] backend: {backend}")
    if backend == "api":
        return _ask_api(system, content, output_format, max_tokens)
    return _ask_claude_code(system, content, output_format)


# ---------------------------------------------------------------- backend: Anthropic API

def _ask_api(system, content, output_format, max_tokens):
    import anthropic                                  # only needed for this backend

    client = anthropic.Anthropic()
    try:
        response = client.beta.messages.parse(
            model=MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": content}],
            output_format=output_format,
            # If a safety classifier declines, re-run on Anthropic's recommended fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError:
        sys.exit("Claude API: not authenticated. Set ANTHROPIC_API_KEY or run `ant auth login` "
                 "(or use --backend claude-code).")
    except anthropic.RateLimitError as e:
        sys.exit(f"Claude API: rate limited, retry after {e.response.headers.get('retry-after', '?')} s.")
    except anthropic.APIStatusError as e:
        sys.exit(f"Claude API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        sys.exit("Claude API: network error, check the internet connection.")

    if response.stop_reason == "refusal":
        d = response.stop_details
        sys.exit(f"Claude declined the request ({d.category if d else 'no details'}).")
    if response.parsed_output is None:
        sys.exit(f"No structured answer (stop_reason={response.stop_reason}); request id {response._request_id}")
    meta = {"backend": "api", "model": response.model, "request_id": response._request_id,
            "usage": response.usage.to_dict()}
    print(f"[claude] {response.model}, tokens in/out {response.usage.input_tokens}/{response.usage.output_tokens}")
    return response.parsed_output, meta


# ---------------------------------------------------------------- backend: local Claude Code CLI

def _ask_claude_code(system, content, output_format, timeout=900):
    """Run `claude -p` headless: photos go in as image blocks (stream-json input), the answer comes back
    validated against the JSON schema of output_format. No tools, no session saved, run outside the repo
    so no project CLAUDE.md / settings influence the answer."""
    from anthropic.lib._parse._transform import transform_schema   # same schema shape as the API backend

    exe = shutil.which("claude")
    if not exe:
        sys.exit("Claude Code CLI `claude` not found (install Claude Code, or use --backend api).")
    schema = transform_schema(output_format)
    message = {"type": "user", "message": {"role": "user", "content": content}}
    cmd = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
           "--json-schema", json.dumps(schema), "--system-prompt", system,
           "--tools", "", "--no-session-persistence"]
    with tempfile.TemporaryDirectory() as cwd:
        try:
            proc = subprocess.run(cmd, input=json.dumps(message) + "\n", capture_output=True, text=True,
                                  cwd=cwd, timeout=timeout)
        except subprocess.TimeoutExpired:
            sys.exit(f"Claude Code did not answer within {timeout} s.")

    result = None
    for line in proc.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "result":
            result = event
    if result is None:
        sys.exit(f"Claude Code gave no result (exit {proc.returncode}). Is it logged in? Run `claude` once.\n"
                 f"{proc.stderr[-1500:]}")
    if result.get("is_error") or result.get("subtype") != "success" or result.get("structured_output") is None:
        sys.exit(f"Claude Code error ({result.get('subtype')}): {str(result.get('result'))[:1500]}")

    parsed = output_format.model_validate(result["structured_output"])
    models = list((result.get("modelUsage") or {}).keys())
    meta = {"backend": "claude-code", "model": models[0] if models else "claude-code",
            "request_id": result.get("session_id"), "usage": result.get("usage"),
            "cost_usd_equivalent": result.get("total_cost_usd")}
    print(f"[claude] Claude Code ({meta['model']}), {result.get('num_turns')} turn(s), "
          f"{result.get('duration_ms', 0) / 1000:.0f} s")
    return parsed, meta
