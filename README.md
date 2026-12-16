# Ontology Spreadsheet Editor

A Python-based web platform for collaborative editing of OWL ontologies through intuitive spreadsheet interfaces. The Ontology Spreadsheet Editor enables teams to work with complex ontologies using familiar Excel-like spreadsheet views, making ontology curation accessible to domain experts without requiring deep technical knowledge of OWL syntax.

## 🚀 Features

### Core Functionality

- **Spreadsheet-based Ontology Editing**: Edit OWL ontologies using familiar tabular interfaces
- **Real-time Collaboration**: Multiple users can work on the same ontology simultaneously
- **Version Control Integration**: Built-in GitHub integration for tracking changes and managing releases
- **Advanced Search & Discovery**: Powerful search capabilities across all loaded ontologies
- **Validation & Quality Control**: Built-in validation with error highlighting and suggestions
- **Merge Conflict Resolution**: Automatic and manual merge conflict resolution for collaborative editing

### User Interface

- **Interactive Tables**: Powered by Tabulator.js with sorting, filtering, and grouping
- **Autocomplete & Suggestions**: Context-aware autocomplete for ontology terms and relationships
- **Visual Feedback**: Color-coded rows for different curation statuses and validation states
- **Customizable Views**: Filter by curation status, user assignments, and validation results

### Ontology Management

- **Multi-Repository Support**: Manage multiple ontology repositories simultaneously
- **External Ontology Import**: Import terms from external ontologies and vocabularies, managed on the "Ontology
  imports" page of a repository with term search in the Ontology Lookup Service
- **Hierarchical Views**: Navigate complex ontology structures with expandable hierarchies
- **Relationship Management**: Define and edit object properties, data properties, and annotations
- **Curation Workflow**: Built-in support for ontology curation workflows with status tracking

### Integration & APIs

- **GitHub OAuth Authentication**: Secure authentication using GitHub accounts
- **Flexible Configuration**: YAML-based configuration for easy deployment customization

## 🛠️ Technology Stack

- **Backend**: Python 3.13+ with Flask framework
- **Frontend**: Single-page app in Vue 3 with TypeScript, vue-router and Bootstrap (served by Flask, which only provides a JSON API)
- **Database**: SQLAlchemy with SQLite/PostgreSQL support
- **Search**: Whoosh full-text search engine
- **Ontology Processing**: py-horned-owl for OWL parsing and manipulation
- **File Processing**: openpyxl for Excel file handling
- **Authentication**: GitHub OAuth integration

## 📋 Prerequisites

- Python 3.13 or higher
- Node.js 20.19+ and npm (for frontend build; required by Vite 7)
- GitHub OAuth application (for authentication)
- Git (for repository integration)

## ⚙️ Setup for Your Own Use

### 1. Clone the Repository

```bash
git clone https://github.com/ontology-tools/onto-spread-ed.git
cd onto-spread-ed
```

### 2. Set Up Python Environment

Create and activate a virtual environment:

```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

Install Python dependencies:

```bash
pip install -r requirements.txt
```

### 3. Install Frontend Dependencies

```bash
npm install
```

### 4. GitHub OAuth Setup

1. Go to [GitHub Settings > Developer settings > OAuth Apps](https://github.com/settings/developers)
2. Click "New OAuth App"
3. Fill in the application details:
   - **Application name**: Your Ontology Spreadsheet Editor
   - **Homepage URL**: e.g. `http://localhost:5000` (for development)
   - **Authorization callback URL**: `{URL}/github-callback?`
4. Note down the Client ID and Client Secret

### 5. Configuration

Edit  `config.yaml` file in the project root. You can control the following parameters via environment variables

| Key |  Description | Default | Possible values  |
|---|---|---|---|
| `FLASK_ENV`       | Flask envrionment. See their documentation for more details. | `development`                       | |
|`FLASK_SECRET_KEY` | Random key used for session management | random | |
| `OSE_LOG_LEVEL` | Level of verbosity | `warning` | `debug`, `info`, `warning`, `error` |
| `OSE_ENVIRONMENT` | Toggles some estetics  | value of `FLASK_ENV` | `development`, `production`, `testing` |
| `OSE_GITHUB_CLIENT_ID` | Client id of the GitHub OAuth app| | |
| `OSE_GITHUB_CLIENT_SECRET` | Client secret of the GitHub OAuth app | | |
| `OSE_INDEX_PATH` | Path to store the search index at | `ose_index` | |
| `OSE_URL_PREFIX` | URL prefix the app is served under, e.g. `/onto-ed` (a trailing slash is removed) | empty (served at the root) | |
| `OSE_OLS_URL` | Ontology Lookup Service used to search external terms and ontologies | `https://www.ebi.ac.uk/ols4` | |
| `ROBOT` | Path to [`robot`](https://robot.obolibrary.org) | looks for robot in `$PATH` | |
| `OSE_ROBOT_CACHE_DIR` | Directory for downloaded and extracted ontologies | `$XDG_CACHE_HOME/ontospreaded` or `~/.cache/ontospreaded` | |
| `OSE_ROBOT_CACHE_MAX_AGE` | Download cache lifetime in seconds; refreshed content invalidates extracted ontologies | `86400` | `0` refreshes every build |


### 6. Repository Configuration

By default, OntoSpreadEd will not load any repositories on startup and lets users load them dynamically. To preload repositories, create a `startup-repositories.yaml` file to define which ontology repositories to load:

```yaml
- your_org1/your_repo1
- your_org1/your_repo2
- your_org2/your_repo1
```

### 7. Database Setup

Initialize the database:

```bash
flask run db upgrade
```

### 8. Build Frontend Assets

```bash
npm run build
```

This builds `ose-js-core`, generates the plugin shims and builds the Vue SPA into `packages/ose-app/src/ose_app/static/app`.
Flask serves it as a catch-all, so there are no server-rendered pages; without the build, every non-API page answers with an error.
Plugins with a frontend are built by `make build-js`.

### 9. Run the Application

For development:

```bash
make dev
```

This starts the vite dev server (`npm run dev`, port 5173), Flask on port 5000 (`make dev-python`) and the release runner (`make dev-release-runner`); they can also be run in separate terminals.
`npm run dev` builds `ose-js-core` and generates the plugin shims first, so it also works on a fresh clone (after `make install`).
Open the application at **`http://localhost:5173`** (use `localhost`, not `127.0.0.1`). Vite injects the runtime configuration (`OSE_CONFIG`, importmap)
and proxies `/api`, `/login`, `/logout`, `/github-callback`, `/status` and `/static` to Flask.
For GitHub login the OAuth app's callback URL may stay pointed at Flask directly (e.g. `http://localhost:5000/github-callback`, or your `FLASK_PORT`): the session cookie is shared across ports on `localhost`
and the login `next` URL points back to :5173.

To run Flask only: `flask --app ose_app:create_app run --debug`.

For production deployment, use a WSGI server like Gunicorn or uwsgi.

Releases are executed by the release runner, a separate process: `flask --app ose_app:create_app release-runner`.
Run exactly one per database, next to the web server. It runs at most `RELEASE_MAX_PARALLEL` (default 2) releases of
different repositories at once and stops them on `SIGTERM`; releases that were running are marked as interrupted and can
be rerun. With uwsgi, let it supervise the runner (see `attach-daemon2` below); with Gunicorn, add a systemd service for it.

### Custom Ontology Repositories

Each ontology repository should contain:

- `.onto-ed/config.yaml`: The project file describing the ontology setup and how it is built
- .xlsx files with ontology data

Example project file:

```yaml
short_name: MRO # Short alias to show in the UI
full_name: My Research Ontology
short_repository_name: mro
full_repository_name: my_org/my_repository # Full name of the GitHub repository
iri_prefix: http://example.org/mro/
id_digits: 6 # Number of digits to be used when generating IDs
main_branch: main # Name of the main branch of the repository
readonly_files: # Mapping of files and explanation to files which should be readonly
    "path/to/file.xlsx": This file is generated automatically from other_file.xlsx
prefixes: # Prefix mapping of used prefixes in the ontology
    BFO: http://purl.obolibrary.org/obo/BFO_
    IAO: http://purl.obolibrary.org/obo/IAO_
validation: # List of flags for validation
    - include-external # Load the externally imported files for validation
    - include-dependencies # Load dependencies for validation
external: # The externally imported terms
    sources: [imports/External_Imports.xlsx]
    target: imports/external.owl
files: # The ontology files to build. All their spreadsheets are included in the search index.
    upper:
        sources: [upper.xlsx]
        target: upper.owl
    lower:
        sources: [lower.xlsx]
        target: lower.owl
        needs: [upper]
build_configurations: # Stages of the builds, e.g. of a release
    - name: release
      stages:
          - name: PREPARATION
          - name: EXTERNAL_IMPORTS
          - name: VALIDATION
          - name: EXCEL2OWL
          - name: MERGE
          - name: HUMAN_VERIFICATION
          - name: GITHUB_PUBLISH
```

Stages may take optional `args`. For example, `EXTERNAL_IMPORTS` with `args: {use_existing_file: true}` does not rebuild
the external imports but uses the `external` target checked in to the repository (e.g. if it is built automatically
after each change).

The imports of the external ontology are edited on the *Ontology imports* page of a repository (`/imports/<repo>`,
linked from the repository page). It edits the non-OWL `sources` of `external` (one row per imported ontology with the
columns `Ontology ID`, `IRI`/`PURL`, `VERSION`, `ROOT_ID`, `IDs`, `Exclude`, `Intermediates` and `Prefix`) as well as the
`renameTermFile` and `addParentsFile` CSV tables, and commits each changed file. Changing the imported terms needs the
`edit` permission; adding, removing or reconfiguring an imported ontology needs `add-external-ontology`.

The project file can be edited in the settings of the admin area (Admin → Settings), which commit the changes to the repository. See the `Project` class of `ose-lib` (`packages/ose-lib/src/ose/project.py`) for details.


## 🔧 Advanced Configuration

### Production Deployment

For production deployment, consider:

- **Set up HTTPS** for secure authentication
- **Configure a reverse proxy** (nginx/Apache) for static file serving
- **Set up monitoring** and logging solutions


#### Example uswgi.ini

```ini
[uwsgi]
virtualenv = venv
module = app:app
socket = /data/ose/uwsgi.sock
harakiri = 120

master = true
processes = 8
vacuum = true
die-on-term = true

req-logger = file:/var/log/ose.req.log
logger = file:/var/log/ose.log

# The release runner, started, stopped and restarted with uwsgi
attach-daemon2 = cmd=venv/bin/flask --app app:app release-runner,stopsignal=15,reloadsignal=15
```

#### Example systemd service files

```ini
[Unit]
Description=uWSGI instance to serve ontology spreadsheet editor
After=network.target


[Service]
User=www-data
Group=www-data
Environment=FLASK_ENV=production
Environment=FLASK_SECRET_KEY=
Environment=OSE_GITHUB_CLIENT_ID=
Environment=OSE_GITHUB_CLIENT_SECRET=
Environment=OSE_INDEX_PATH="/data/ose/index"
Environment=OSE_LOG_LEVEL="warning"
WorkingDirectory=/srv/ose
ExecStartPre=/srv/ose/venv/bin/flask db upgrade
ExecStart=uwsgi --ini uwsg.ini --enable-threads

[Install]
WantedBy=multi-user.target
```

## 📄 License

This project is licensed under LGPL v3.0 - see the [COPYING](COPYING) file for details.

## 🆘 Support

- **Issues**: Report bugs and request features on GitHub Issues
- **Discussions**: Join community discussions on GitHub Discussions

## 🔗 Related Projects

- [py-horned-owl](https://github.com/jannahastings/py-horned-owl): Python OWL processing library
- [robot](https://github.com/ontodev/robot): Command line tool to interact with OWL ontologies
