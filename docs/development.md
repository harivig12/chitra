# Development

## Run the tests

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q tests
npm install
node --test tests/js/frame_time.test.mjs tests/js/frame_nav.test.mjs
```

The tests use a fake Immich and run offline. One test checks that every environment variable read in `app/config.py` and listed in `example.env` is in the table in [Configuration](configuration.md).

## Run a demo without Immich

`scripts/demo_immich.py` is a small fake Immich with one album `Frame`, four made-up people and generated pictures. It needs only the packages in `requirements.txt`.

```bash
.venv/bin/python scripts/demo_immich.py 18900 &
IMMICH_URL=http://127.0.0.1:18900 IMMICH_API_KEY=demo FRAME_DATA_DIR=/tmp/chitra-demo \
  FRAME_ADMIN_PASSWORD=demo-password-1 FRAME_ADMIN_PORT=18781 \
  .venv/bin/python -c "from app.main import run; run(18780)"
```

Allow your own machine at `http://127.0.0.1:18781` (user `admin`), then open `http://127.0.0.1:18780`.

## Build these docs

MkDocs is optional tooling and is not in the requirements files.

```bash
pip install mkdocs-material
mkdocs serve
```

The pages are plain Markdown and also read fine on GitHub. Screenshots in `docs/img/` are copies of generated demo data from `docs/evidence/`.

## Project layout

| Path | Content |
|---|---|
| `app/main.py` | The frame server (port 8780) |
| `app/admin.py`, `app/admin_static/` | The settings page server and its files (port 8781) |
| `app/frame.py` | Photo choice and slide building |
| `app/settings.py`, `app/config.py` | Saved settings and environment variables |
| `app/access.py`, `app/auth.py` | Allow-list, admin account, sessions |
| `app/immich.py` | Read-only Immich client |
| `app/cli.py` | Admin commands |
| `app/static/` | The iPad page: `frame.js`, `frame_nav.js`, `frame_time.js`, `frame.css` |
| `tests/`, `scripts/` | Tests, demo Immich, screenshot tools |
| `docs/diagnosis/`, `docs/evidence/` | Findings and screenshot evidence |

## ES5 rules for the iPad page

`frame.js`, `frame_nav.js` and `frame_time.js` run on iOS 9 Safari, and a test checks that they stay ES5.

- Use `var`, `function` and string concatenation. No `let`, `const`, arrow functions, template strings, `Promise` or `fetch`.
- Use `XMLHttpRequest` for requests.
- Keep at most three images in memory.
- Do not depend on `crypto.randomUUID()`: it exists only in secure contexts, and the frame is opened over plain `http`.
