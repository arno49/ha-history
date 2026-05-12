# Copilot instructions

This repository is a **Home Assistant OS local add-on**, not a generic Linux service.

## Product and deployment

- Keep the add-on install path as `/addons/ha-history-export` on the Home Assistant host.
- The project is a stable MVP Home Assistant add-on: current metadata lives in `config.yaml`, UI docs in `DOCS.md`, and release notes in `CHANGELOG.md`.
- Do not reintroduce root-level `config.example.yaml`; Home Assistant Supervisor may mis-detect it as add-on metadata. Use `standalone.example.yaml` for local development.

## Runtime defaults

- Default recorder database path: `/homeassistant_config/home-assistant_v2.db`
- Default export directory: `/share/ha-history`
- Add-on state path: `/data/state/last_success.json`
- The add-on must use the **system timezone by default**. Only use `timezone` when the user explicitly overrides it.
- Weekly exports target the **previous completed Monday-to-Monday week** and log both the ISO week and the date range.

## Scope and technical constraints

- SQLite recorder is supported; PostgreSQL is intentionally not implemented yet.
- The exporter must stay read-only against the Home Assistant recorder database.
- Suggestions are written as JSON candidates only; the add-on must not create Home Assistant automations automatically.
- Keep logging of export output paths in place so users can see where files were written.

## Add-on packaging expectations

- Keep `apparmor.txt` wired through `config.yaml` so the add-on can reach a `6/6` security rating after install/start.
- Preserve `CHANGELOG.md`; Home Assistant shows a warning when it is missing.
- The add-on build uses a virtual environment inside the container to avoid PEP 668 issues in the Home Assistant base image.

## Repository hygiene

- Keep generated local output folders ignored in git, especially `/share/`.
- Validate Python changes with `python3 -m unittest discover -s tests`.
