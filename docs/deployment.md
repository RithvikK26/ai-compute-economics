# Deploy and operate the existing application

| Setting | Production |
|---|---|
| Public URL | [Existing Streamlit application](https://ai-compute-economics-ln4kzm3c2kn74qbpntdomz.streamlit.app/) |
| GitHub repository | [RithvikK26/ai-compute-economics](https://github.com/RithvikK26/ai-compute-economics) |
| Branch and entrypoint | `main` and root `app.py` |
| Python | 3.12 |
| Dependency source | `uv.lock` and `pyproject.toml` |
| Additional hosting | Community Cloud. No application secrets, external database or GPU required. |

Community Cloud watches the repository coordinates. Keep the current app and its settings. Verify a change locally, run the locked test and replay commands in the README, and commit to the existing production branch. Confirm the public URL loads the new release in a fresh browser. The release is displayed in **Data & Methodology**. [Community Cloud update behavior](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/edit-your-app)

To roll back a code release, revert its commit on `main` using a new Git commit. The pre-release comparison point is **d1aa0466abf750fb8ba912f4bdae0a0f04262319**. Verify the same URL after rollback. Preserve later unrelated work and coordinate a pending market refresh. [Data refresh and rollback](market_refresh.md)

The Streamlit hosted environment may sleep, wake slowly, enforce memory ceilings and restart sessions. Those behaviors are separate from application computation. New sessions use public historical fixtures and the bundled price archive. Custom results and downloads are session-local. Import accepts bounded JSON and validates data, hashes and lineage. Use illustrative inputs rather than confidential borrower information. Hosted logs, concurrent load and provider availability need their own operational review.

For production smoke testing, run `uv sync --locked --no-dev --python 3.12` then `.venv/bin/python scripts/smoke_app.py`. If rebuilding from the fallback requirements file, also install the local project in editable mode. Regenerate the fallback with `uv export --locked --no-header --no-dev --no-emit-project --format requirements-txt --output-file requirements.txt`.
