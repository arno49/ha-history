# Changelog

## 1.0.0

- mark the add-on as a stable MVP release
- freeze the current Home Assistant add-on layout and runtime behavior
- keep weekly export logs explicit about week number, date range, and output paths
- keep system timezone detection as the default behavior

## 0.2.1

- add `CHANGELOG.md` for Home Assistant add-on metadata
- explicitly bind the custom AppArmor profile in `config.yaml`

## 0.2.0

- convert the project into a local Home Assistant add-on
- export the previous completed week into raw, summary, and suggestions JSON
- use system timezone by default, with optional manual override
- include completed week date ranges in logs and export state metadata
- add a custom AppArmor profile
