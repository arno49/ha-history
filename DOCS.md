# HA History Export

Exports the previous completed week of Home Assistant history into JSON files for later analysis and automation suggestions.

Current stable MVP version: `1.0.0`.

## What it writes

- `/share/ha-history/<year>/week-XX.raw.json.gz`
- `/share/ha-history/<year>/week-XX.summary.json`
- `/share/ha-history/<year>/week-XX.suggestions.json`

## Required paths

- recorder database: `/homeassistant_config/home-assistant_v2.db`
- output directory: `/share/ha-history`

## Recommended first start

1. Install the add-on.
2. Keep the default `recorder_db_path` unless your recorder DB is stored elsewhere.
3. Start the add-on.
4. Check the logs.
5. Verify the output files in `/share/ha-history`.

The add-on uses the Home Assistant OS system timezone by default. Only set the `timezone` option if you want to override it manually.

## Scheduling

The add-on stays running and periodically checks whether the latest completed Monday-to-Monday week has already been exported. If not, it exports that week immediately.

## Notes

- SQLite recorder is supported.
- Export is read-only against the recorder database.
- Suggestions are written as JSON only; no automations are created automatically.
- A custom AppArmor profile is included, so the add-on security rating should show **6/6** after installation and startup.
