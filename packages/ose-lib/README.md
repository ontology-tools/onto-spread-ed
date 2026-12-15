# OSE Lib

Core library of OntoSpreadEd - Ontology Spreadsheet Editor. Import name: `ose`.

## Description

This package contains the ontology logic of OntoSpreadEd without any web framework. It is used by the web application
(`ose-app`), the command-line interface (`ose-cli`) and the build stage plugins. It includes:

- `ose.project`: the model of a project configuration (`.onto-ed/config.yaml`): files, sources, prefixes, validation
  and build configurations
- `ose.schema`: spreadsheet schemas that map spreadsheet columns to ontology terms and relations
- `ose.ontology`: `ExcelOntology`, loading ontologies from project files, and hierarchy support
- `ose.building`: running builds as a sequence of build stages over a `BuildContext`, with the builtin stages
  `EXTERNAL_IMPORTS`, `VALIDATION`, `EXCEL2OWL` and `MERGE`, and ontology build services (ROBOT based)
- `ose.result`: `Result` values with logs, used throughout the library

## Installation

```bash
pip install ose-lib
```

## Requirements

- Python 3.13+
- Java and [ROBOT](https://robot.obolibrary.org/) for builds that use the ROBOT build service. The command is taken
  from the `ROBOT` environment variable (default: `robot`); downloads are cached in `OSE_ROBOT_CACHE_DIR` for
  `OSE_ROBOT_CACHE_MAX_AGE` seconds.

## Usage

For command-line use, install [`ose-cli`](https://pypi.org/project/ose-cli/), which runs the same build stages:

```bash
pip install ose-cli
ose --help
```

## Extending builds

Additional build stages are discovered through the `ose.build_stages` entry point group. An entry point names a module;
every concrete `ose.building.stages.BuildStage` subclass in it becomes available by its `name()`. See the
[plugins documentation](https://github.com/ontology-tools/onto-spread-ed/blob/main/plugins/README.md) for examples.

## License

LGPL-3.0-or-later
