---
description: LumiNoxe nightly-only development and main-release Git workflow
---

# LumiNoxe Repository Rules

## Strict Branching Discipline (`nightly` vs `main`)
1. **Develop only on `nightly`**: All feature work, bugfixes, CI updates, and tests MUST happen on the `nightly` branch (`git checkout nightly` before editing if not already on `nightly`). NEVER commit daily development changes directly onto `main`.
2. **Nightly verification & push**: Every push to `origin/nightly` triggers the automated Nightly Pre-release CI workflow (`.github/workflows/build-and-release.yml`). Before committing on `nightly`:
   - If any file under `client/assets/web_overlay/*.js` was edited, bump `OVERLAY_REV` in `client/src/overlay_bundle.py`, normalize LF line endings, regenerate `client/assets/web_overlay/manifest.json`, and run `node --check` on every overlay `.js` file.
   - Run `python -B client/run.py --self-test` (cleaning temporary `luminoxe_client.json*` / `luminoxe_secrets.dpapi` afterward) and `python -B server/hub/test_hub.py`.
3. **`main` is release-only**: Switch to `main` ONLY when the user explicitly requests cutting an official release:
   - Check out `main` and merge `nightly` (`git checkout main`; `git merge nightly`)
   - Push `main`, create and push the `vX.Y.Z` tag (triggers Official Release + Docker Hub publish)
   - Immediately switch back to `nightly` (`git checkout nightly`) once done.
