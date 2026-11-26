# kleks

A command-line tool that makes one small change at a time (a mutant) to the F#, Kotlin and Swift functions it is pointed at and reports the mutants the tests did not catch, each with its location, the change and the function. Python, parsed with tree-sitter through `tree-sitter-language-pack`, managed with uv. Cut from [dreck](https://github.com/felipearpa/dreck) and [doppel](https://github.com/felipearpa/doppel), with the mutation step from [mutator](https://github.com/unclebob/mutator).

## Commands

- Install: `uv sync` (needs network; the language pack downloads each parser on first use, so the first run in each language needs network too).
- Test: `uv run pytest`
- Run: `uv run kleks [options] path ...` (at least one file or folder inside the current directory; `uv run kleks --list core` lists the mutants of `core` and runs nothing).

## Rules

- The README changes with behavior: a change to what kleks reports, its options or its output updates the README in the same change.
- The engine (`src/kleks/*.py`) names no language. Everything about one language lives in its spec, `src/kleks/languages/<language>.py`, and its tests.
- `tree-sitter-language-pack` is pinned to an exact version in `pyproject.toml` and `uv.lock`: an upgrade can rename grammar nodes and silently change which sites are found, so upgrade it on purpose and rerun the tests.
- kleks never writes in the project it runs on. A run of mutants writes only its kept copy of the current directory and the lock beside it, under the user's cache folder (`~/Library/Caches/kleks/` on a Mac); `--list` writes nothing. The language pack keeps the parsers it downloads in its own cache.
- The copy never reaches back into the project or into itself: a folder that is or holds the cache folder is not copied, a link into the project is rewritten to point into the copy, and a file or folder kleks cannot read is named on standard error and left out.
- A site's byte range is the file's own: kleks reads files as bytes, and a spec that rewrites its source before parsing keeps every byte in place.
- Files copied or adapted from dreck, doppel or mutator keep their first-line comment naming the file they came from.
- Code uses short, meaningful names. A comment that repeats what a name already says is removed; comments stay where they say why, record a grammar quirk, or name the file the code came from.
