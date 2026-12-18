# Architecture

## Initial audit

37cd2f8 tracked a placeholder uv package. d699856 preserves the pre-existing uncommitted API and drafts. The two local SQLite files share an unversioned schema. The old API mixed Pydantic and ORM classes, consumed results twice, assumed missing columns, flushed without committing and used reserved metadata. The tests required an external process or skipped. The server log confirms a failing ORM select. Simulator, apps, research, checkpoints and benchmark trees had no implementations. Historical drafts in archive are superseded.

## Dependency map

React → loopback FastAPI → SQLite queue and event history ← exclusive worker → Qwen via loopback Ollama and bounded experiment tools → Python policies and training → Jackdaw Rust extension. Live validation uses Jackdaw lockstep with BalatroBot via HTTP or an isolated RealMyth21 subprocess using the installed Lua code. Only the trusted runner handles actual seeds, observations and terminal statistics. Policies plan in independently sampled worlds. Evaluation results stay separate from development feedback.
