# Design

[Requirements](REQUIREMENTS.md) defines observable behavior. This document explains the choices behind it. The [TG migration checklist](TURBOGEARS_CHANGES.md) covers changes outside webevel.

## Compatibility boundary

The goal is to migrate TurboGears 2 with minimal disruption to ordinary applications, not to reproduce every WebOb or Starlette feature. WebOb 1.8.11 is the default behavioral reference. Starlette informs asynchronous behavior, not a second API vocabulary.

Ask two questions about a feature:

1. Would it still make sense in an HTTP library if neither WSGI nor ASGI existed?
2. Do TurboGears or ordinary applications rely on it?

For example, consuming a path segment makes sense for any mounted application. Invoking a raw WSGI callable belongs in an adapter. TG can retain a live `environ` on its WSGI subclass without making an ASGI application emulate WSGI.

## One HTTP model, two boundaries

```text
WSGI environ ─────────┐                     ┌─ WSGI status, headers, byte iterator
                      ├─ Request → Response ┤
ASGI scope + events ──┘                     └─ ASGI start and body messages
```

Adapters translate the transport, not application policy. Keep request metadata (including the mount prefix, original path information when available, peer and server addresses), ordered header pairs, request-local state and body source distinct. A response has a numeric status and reason, headers and a body source. A source may be live, buffered or already materialized.

Headers are not a plain dictionary: two `Set-Cookie` fields must survive emission. Nor can an adapter reconstruct every original field after a WSGI server has combined values. Compare what each transport can actually express.

## Acquisition is separate from access

A synchronous Python property cannot suspend a running event loop to fetch the next incoming chunk. Buffering every request at construction would prevent early rejection and true streaming. Instead, the caller chooses when to acquire data. Both transports expose ordinary synchronous properties afterwards.

`body_io.fill()` acquires bytes without interpreting them. After filling, `POST`, `params` and `json_body` parse on first access. Synchronous parsing can read from disk and block the caller, including on ASGI.

For example, a TG dispatcher needs form values, not every request body. It calls `read_params()` before dispatch. A JSON controller can still choose whether to acquire the body, and a binary upload remains available for incremental reads. TG owns the policy for merging JSON into controller arguments.

`BodyIO` owns the lifecycle, not the interpretation of HTTP data. Peeking retains a prefix for replay. Filling makes the complete content reusable. Reading a live stream directly consumes it. Returning a complete `bytes` value is distinct from making the source replayable: `.body` can allocate the entire payload even when the buffer is on disk.

## Bounded storage and ownership

Use the standard library's `SpooledTemporaryFile`: start in memory and spill to disk past a threshold. The threshold is not a request size limit. ASGI awaits network input and offloads the write that crosses the threshold and subsequent disk operations during acquisition. Await each write before requesting more data. No dependency, dedicated thread pool or special application execution context is needed.

Cancellation of an await does not necessarily stop a running file operation. Finish outstanding storage operations before closing or reusing the underlying file. Synchronous access to already buffered, disk-backed data can still block.

Multipart uploads share one backing store. Each `UploadedFile` exposes a bounded view with its own cursor. Reading one file cannot expose a boundary, a neighboring part or alter another cursor. Dropping the request body releases its reference, not the upload views. Request cleanup owns the shared store and temporary paths; the application owns destinations it explicitly requested.

The request creator owns [final cleanup](REQUIREMENTS.md#webevel-upload-004). Returning a response is too early. For example, a generator may still be reading `upload.file`:

- WSGI: if dispatch fails, close the request immediately. Otherwise the application returns a closeable iterable. On exhaustion, failure or server close, close the response iterable first, then `request.close()` even if the first close failed. The server may close before the first pull, so a `finally` inside an unstarted generator alone is insufficient.
- ASGI: await emission inside the request's lifetime. On cancellation the emitter finalizes its producer, then the application's `finally` awaits `request.close()`. If acquisition was cancelled during a disk write, finish that write before releasing the file.

## Streaming and connection lifetime

A WSGI server pulls chunks from an iterator. An ASGI application pushes chunks to the server. The party driving iteration must ensure cleanup. Do not silently run an application's synchronous generator in a thread pool. Offloading internal disk writes is not permission to move application code between threads.

Server-Sent Events are ordinary streaming HTTP. Without a disconnect watcher, an idle producer waiting indefinitely cannot discover a failed send. Applications that need timely detection must arrange periodic writes or bounded waits; the server must report the failure.

A WebSocket handshake has useful request metadata but no ordinary HTTP body to dispatch. Keep the request for authorization and routing. Put acceptance, rejection, messages and closure on `request.websocket`. After acceptance there is no HTTP response to render. TG decides which controllers opt in and how their lifetime affects transactions and cleanup.
