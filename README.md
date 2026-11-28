# kleks

kleks tells whether the tests of a project would notice a wrong change. It makes one small change at a time (a mutant) to the functions it is pointed at, such as `>=` to `>`, runs the tests, and reports the mutants the tests did not catch, each with its location, the change and the function, so the line can be opened and a missing test written. It reads F# (`.fs`, `.fsx`), Kotlin (`.kt`) and Swift (`.swift`); `kleks --help` lists the languages it knows.

Coverage says a line ran during the tests, not that a test checks what it computes: a function can be fully covered and still pass every test after `>` becomes `>=`. A mutant the tests miss shows such a line.

It never writes in the project: each mutant is built and tested in a copy of the current directory that kleks keeps under the user's cache folder, so the project's files, build output and `git status` stay as they were, and others can work in it while kleks runs.

## Install

To work on kleks, from a clone:

```bash
uv sync
```

The first run in each language downloads that language's parser, so it needs network.

## Listing the mutants

```bash
uv run kleks --list path ...
```

Prints one line per mutant that would be made under the paths given, and one per function that holds none, then a summary on standard error, and starts no command. Given `shop/src/main/kotlin/Orders.kt`:

```kotlin
package shop

class Orders(private val prices: List<Int>) {
    val count = prices.size + 0

    fun total(discount: Int): Int {
        val sum = prices.sum()
        return if (sum >= 100) sum - discount else sum
    }

    fun label(): String = if (count == 1) "item" else "items"

    fun first(): Int = prices.first()
}
```

`uv run kleks --list shop` prints:

```
shop/src/main/kotlin/Orders.kt:8:20  sum >= 100 to true  total
shop/src/main/kotlin/Orders.kt:8:20  sum >= 100 to false  total
shop/src/main/kotlin/Orders.kt:8:24  >= to >  total
shop/src/main/kotlin/Orders.kt:8:36  - to +  total
shop/src/main/kotlin/Orders.kt:11:31  count == 1 to true  label
shop/src/main/kotlin/Orders.kt:11:31  count == 1 to false  label
shop/src/main/kotlin/Orders.kt:11:37  == to !=  label
shop/src/main/kotlin/Orders.kt:11:40  1 to 0  label
shop/src/main/kotlin/Orders.kt:13  no mutant  first
```

and on standard error:

```
kleks: 1 file, 8 mutants, 3 functions, 1 with no mutant, 0.03s
```

Each line holds:

- the location, `file:line:column`: the file relative to the current directory, the line, and the column as an editor counts it, from 1 and in characters, so it points at the operator, literal or expression changed;
- the change: `>= to >`, or `delete !` when the operator is removed. A change wider than a token is printed on one line, its line breaks and runs of spaces made one space, and cut after 40 characters with `…`, as in `"Left pool layout {PoolLayoutId} out of … to ""`; the mutant written into the copy still replaces the whole original;
- the name of the function the mutant is in, last because some languages allow spaces in it. It is the function's own name, without its class.

A function that holds nothing kleks can change, such as `first`, gets one line instead, `file:line  no mutant  function`, with the function's first line as its place. Its tests may still be weak: kleks has no mutant to ask them with. A run of mutants prints no such line, only the count in its summary.

Lines follow the files by path, then the place in the file, so a function's `no mutant` line comes where its mutants would. The `+ 0` of `count` gives no line: it lies in a property initializer, which no mutant changes (see [Code no mutant changes](#code-no-mutant-changes)).

The summary counts the files read, the mutants, the functions read and how many of those hold no mutant (`3 functions, 1 with no mutant`; a file left out adds no function), then the files left out by cause (`left out: 1 test code, 1 build output, 1 build configuration, 1 with parse errors, 1 not UTF-8, 1 outside the current directory`) when there are any, and the time. When there is no mutant, a line on standard error says `kleks: no mutant selected` before it.

### Choosing the files

Every argument is a file or folder that must exist and lie inside the current directory. With no argument, an argument that does not exist or one outside the current directory (`..`), kleks prints the reason on standard error and exits 1:

```
kleks: name the files or folders to mutate, inside the current directory
kleks: Orders does not exist
kleks: .. lies outside the current directory; start kleks in a folder that holds it
```

A folder is walked, leaving out test code, build output and build configuration without a word. Every path is judged from the current directory, whether it is walked into or named, so the same rules hold however a path is given. Whether a folder holds test code is decided per language: a named folder is walked as it would be from its parent, leaving out the files of each language whose rule calls it test code. Build output is not: a folder any language calls build output is left out for every language, as [the copy](#the-copy) leaves it out, so a Swift file under a `build` folder, which Kotlin calls build output, is never mutated, and a package folder named `bin` or `obj` in a Kotlin or Swift project is neither mutated nor copied, so a build in the copy that needs it fails before any mutant. A path named as an argument and left out gets a line on standard error, and nothing under it is mutated; a named folder is called test code, build output, or build configuration, only when nothing under it is left and some file under it was:

```
kleks: core/src/test is test code; left out
kleks: core/build lies in build output; left out
kleks: core/build.gradle.kts is in no language kleks reads; left out
kleks: Core/Package.swift is build configuration; left out
```

Kotlin leaves out:

- test code: a folder right under `src` whose name contains `test` (`test`, `androidTest`, `commonTest`, `testFixtures`), and files ending `Test.kt`, `Tests.kt` or `Spec.kt`;
- build output: a `build` or `.gradle` folder above `src`, and a `.kotlin` folder anywhere. A package folder called `build` inside `src` is code. The current directory's own name never counts, so kleks started inside a project called `build` reads it.

F# leaves out:

- test code: a folder named `test` or `tests`, or ending `.Test` or `.Tests`, at any depth;
- build output: a `bin` or `obj` folder at any depth.

Swift leaves out:

- test code: a folder whose name ends `Tests` (`Tests`, `CoreTests`, `AppUITests`), and files ending `Tests.swift`, at any depth;
- build configuration: the package manifest, `Package.swift`, at any depth, which no test checks. The copy still takes it, since the build needs it;
- build output: a `.build` or `DerivedData` folder at any depth. `Pods` and `Carthage` hold dependencies a build needs, so they are copied, and walked too: name the package's or module's folder, not a folder above them.

Every language leaves out `.git`, `.hg`, `.svn`, `.idea` and `.vscode`, and a folder that is or holds kleks's cache folder, which the copy leaves out too; named, such a path reads `kleks: .git lies in a tool's folder; left out`. `--build-output <name>` names a further folder that holds only build output, such as the `target` folder a coverage command writes; it is left out wherever it lies, as `bin` is, and the option is given once per name.

A file is also left out, with a line on standard error, when it cannot be read, when it is not UTF-8 (`kleks: <file> is not UTF-8; left out`), or when the parser reports errors in it (`kleks: <file> has parse errors; left out`): with the structure around an error lost, a mutant could be the wrong operator or sit in the wrong function. Such a file compiles; the parser is behind the language.

Every file mutated lies inside the current directory. A file the walk reaches through a link that leads outside it is left out and named (`kleks: <file> lies outside the current directory; left out`). A linked file is judged by its own path and by its target's: it is mutated, as its target, only when neither is test code, build output or outside the current directory, and otherwise left out as any such file is (named on standard error when it is named as an argument). The walk does not follow a linked folder.

### Mutating only what changed

Two options keep, among the files the paths select, only what git reports as changed, so a run after an edit tests the edit and not the whole module:

- `--changed` keeps the files git reports as added, modified or untracked, staged or not. Every function of such a file is mutated.
- `--changed-functions` keeps the functions holding a line changed since the last commit (`git diff HEAD`, staged or not), and every function of an untracked file. A deleted line counts as a change to the line above it. A change outside every function, such as an import, selects nothing. Once the change is committed it selects nothing: run kleks before committing. The summary counts only the files left with a mutant, and only the functions holding a changed line, so a change that touches only functions with no mutant reads `0 files, 0 mutants, 2 functions, 2 with no mutant`.

Git is asked in each named folder, or a named file's folder, so the paths still decide which module is mutated: a change outside them selects nothing. Outside a git repository, either option prints git's reason and exits 1 (`kleks: --changed-functions needs git: fatal: not a git repository …`), and so does a machine without git (`kleks: --changed needs git: git is not installed`).

A changed file the walk leaves out as test code or build configuration is named on standard error and counted in the summary, so an edit to a test is not dropped without a word. Changed build output is not named, since a build changes it:

```
kleks: core/src/test/java/com/felipearpa/tyche/core/type/EmailTest.kt is test code; left out
```

After one line of `ofKickoffGroup` in tyche's `RankMovement.kt` is edited, `kleks --changed-functions core --list` in `Android/` prints that function's mutants only, not the other 18 of `core`:

```
core/src/main/java/com/felipearpa/tyche/core/type/RankMovement.kt:56:17  beforePosition == null || position == nu… to true  ofKickoffGroup
core/src/main/java/com/felipearpa/tyche/core/type/RankMovement.kt:56:17  beforePosition == null || position == nu… to false  ofKickoffGroup
core/src/main/java/com/felipearpa/tyche/core/type/RankMovement.kt:56:32  == to !=  ofKickoffGroup
core/src/main/java/com/felipearpa/tyche/core/type/RankMovement.kt:56:40  || to &&  ofKickoffGroup
core/src/main/java/com/felipearpa/tyche/core/type/RankMovement.kt:56:52  == to !=  ofKickoffGroup
core/src/main/java/com/felipearpa/tyche/core/type/RankMovement.kt:56:72  hasComputedMatch to true  ofKickoffGroup
core/src/main/java/com/felipearpa/tyche/core/type/RankMovement.kt:56:72  hasComputedMatch to false  ofKickoffGroup
```

A run with the same selection and the commands of [Android](#android), made on 2026-11-25 before the conditions were forced, built and tested its 3 operator mutants only, in 12 seconds with the copy warm (`kleks: 1 file, 3 mutants, 3 did not compile, 0 killed, 0 timed out, 0 survived, longest 1.12s, 11.69s`, from before the summary counted functions).

On a tree with nothing changed under the paths, kleks says `kleks: no mutant selected` and exits 0, and a run starts no command.

## Running the mutants

```bash
uv run kleks --build-command "<command>" --test-command "<command>" --timeout <seconds> path ...
```

All three options are required for a run; `--list` needs none, and given any option only a run uses (these three, `--coverage-command`, `--coverage-report`), it says so on standard error and goes on, `kleks: --list starts no command; ignored: --build-command, --coverage-command`. Without one, kleks names what is missing on standard error and exits 1:

```
kleks: a run needs --build-command, --test-command and --timeout; missing: --timeout
```

- `--build-command` compiles the code and its tests and runs none. When it fails for a mutant, no test runs for it and the mutant is counted as `did not compile`, not as killed: a test that does not compile is no test that caught the mutant.
- `--test-command` runs the tests, and must run them every time it is called: a build tool that finds its test task up to date runs no test, and every mutant would survive. The command is the same for every mutant, so give the commands of the one module the paths belong to (see [Android](#android)).
- `--timeout` is the longest, in seconds, one mutant's build and tests may take together. A mutant that takes longer is stopped, with every process its command started in the command's process group, and reported as `timed out`. The summary prints the longest mutant, which is what to set the limit from.
- `--coverage-command` and `--coverage-report`, optional and given together, skip the mutants no test reaches; see [Skipping what no test reaches](#skipping-what-no-test-reaches).
- `--build-output <name>`, optional and given once per name, names a further build-output folder, which the copy neither takes from the project nor touches (see [The copy](#the-copy)) and in which no mutant is made.

Both commands run through a shell, in the root of the copy, each in a process group of its own. kleks kills a command's whole group only when the time limit passes or kleks is stopped (see [Stopping a run](#stopping-a-run)). A command that ends on its own keeps what it left running: the processes a build tool leaves behind on purpose, such as Gradle's daemons, which leave the group, or .NET's shared compiler server `VBCSCompiler`, which stays in it and serves the builds of whoever works in the project too, outlive the run as they outlive any build. kleks never runs a build tool's own stop command (`gradlew --stop`, `dotnet build-server shutdown`), which would stop those builds. A run:

1. reads and parses the selected files in the project, as `--list` does;
2. brings the copy up to date with the project (see [The copy](#the-copy));
3. given a coverage command, deletes each report path in the copy, runs the command there with no time limit, and reads the reports it left. Deleting the path first makes the report read the one this run wrote: a report under build output stays in the copy from run to run, and a build tool finding it up to date would not write it again. It is the one thing kleks deletes in the copy's build output, and never outside the copy: a report path a link leads out of the copy deletes nothing and exits 1 (see [The copy](#the-copy)). When the command fails, kleks prints its last lines as for a failed baseline (`kleks: the coverage command failed, exit code 1; its last lines:`) and exits 1; when a report path holds no report it reads, `kleks: the coverage command left no report at <path>`, and exits 1 too. It runs before the baseline, so a coverage run that rebuilds the module its own way is built back by the baseline's build, outside any mutant's time limit. When the report leaves no mutant to run, the run ends here, with exit 0;
4. runs the build command, then the test command, on the unmutated copy, with no time limit. When either fails, kleks prints its last 20 lines on standard error, with the copy's paths replaced by the project's, and exits 1:

   ```
   kleks: the test command failed before any mutant, exit code 1; its last lines:
   ```
5. for each mutant, one at a time, unless it is [not reached](#skipping-what-no-test-reaches): writes it into the copy's file, runs the build command and, when it passes, the test command, then writes the original bytes back. Before writing, the copy's whole file is compared with the bytes parsed; when the project changed in between, the file's mutants are left out with `kleks: <file> changed since it was read; its mutants are left out`;
6. runs the build command and the test command once more on the unmutated copy, with no time limit (the closing baseline), which also leaves the copy's binaries those of the project. A mutant stopped at its time limit in the middle of a build can leave the build output damaged, and every later mutant would then read `did not compile` or killed. When the closing baseline fails, kleks prints the command's last lines, then says so, then the summary, and exits 1. The lines already printed stand, since damaged output fails a mutant and never passes one; the counts of killed and did not compile are not to be trusted:

   ```
   kleks: the build command failed after the last mutant, exit code 1; its last lines:
   ...
   kleks: a mutant stopped midway may have damaged the copy's build output, so the counts of killed and did not compile are not to be trusted; the lines printed stand
   ```

Standard output holds one line per mutant that was not killed, printed as each ends, so a run cut short still reports what it found:

```
survived         core/src/main/java/com/felipearpa/tyche/core/type/Email.kt:23:17  true to false  isValid
survived         core/src/main/java/com/felipearpa/tyche/core/type/Email.kt:25:17  false to true  isValid
did not compile  core/src/main/java/com/felipearpa/tyche/core/type/RankMovement.kt:40:26  == to !=  ofTrendGroup
```

(from the run on tyche's `core` in [Android](#android), made on 2026-11-25, before the Kotlin kinds of 2026-11-27 (forced conditions, dropped fallbacks, deleted calls); a mutant that passes the limit reads `timed out        <file>:<line>:<column>  <change>  <function>`)

- `survived`: the build and the tests passed with the mutant. A test may be missing, or the mutant may behave as the original does.
- `timed out`: the mutant's build and tests passed the time limit. The limit may be too short, or the mutant made a loop endless (see [For agents](#for-agents)).
- `did not compile`: the build command failed. Usually the compiler rejects the change; a build that fails for another reason, such as a lost network, shows here too.
- `not reached`, only with a coverage command: no test ran the function's mutants, so none was built or tested. One line per function, `not reached      <file>:<line>  <N> mutants  <function>`; see [Skipping what no test reaches](#skipping-what-no-test-reaches).

Killed mutants, those whose tests failed, are not printed. The summary on standard error counts them, after the functions read and those with no mutant as `--list` counts them (this recorded run, made on 2026-11-25, is from before the summary counted functions and before the Kotlin kinds of 2026-11-27 (forced conditions, dropped fallbacks, deleted calls)):

```
kleks: 12 files, 15 mutants, 7 did not compile, 6 killed, 0 timed out, 2 survived, longest 6.77s, 50.71s
```

with a coverage command, the mutants not reached (`2 not reached`) and, when there are any, the files the report does not hold (`1 file in no report`), then the files left out by cause (`left out: 1 test code`) and the mutants left out as their file changed (`2 mutants left out as their file changed`), when there are any, and the time of the whole run. `longest` is left out when no mutant was built, as when none was reached or every file changed. With no mutant selected, kleks says `kleks: no mutant selected`, makes no copy and runs no command.

### Skipping what no test reaches

A mutant on a line no test runs survives whatever the tests check, and says only what a coverage report says. Given `--coverage-command` and `--coverage-report`, kleks runs the module's tests with coverage before the mutants and neither builds nor tests the mutants no test reaches, so a survivor means a test ran its line and none noticed the change. Without the two options, a run builds and tests every mutant.

- `--coverage-command "<command>"` runs the tests the test command runs, with coverage switched on, and writes a report. It runs through a shell in the root of the copy, with no time limit, once the copy is up to date and before the opening baseline (step 3 of the run above). It runs only in a run with a mutant to run, never under `--list`, which lists every mutant, reached or not.
- `--coverage-report <path>` says where the command leaves its report: a file or folder relative to the current directory and inside it, given once per path. A folder is read whole, a line counting as run when any report in it says so. kleks reads Kover's and JaCoCo's XML, Cobertura's XML and LCOV, each told by content, not by name; of a Cobertura report it keeps the files inside the copy and leaves out the absolute paths of other folders, such as a framework's own sources, and it looks for a file named by a relative path under each of the report's `<source>` folders, taking the one that holds it in the copy, and keeps the path as written when none or more than one does. A report path that is itself Xcode derived data (a folder holding `Build/Products`, `Build/Intermediates.noindex` or `Build/ProfileData`) is not searched for reports: each coverage profile in it is converted in memory with `xcrun llvm-cov export` against the test bundles built beside it, and only the lines of the files under the paths named are kept. An llvm-cov JSON export, the file `xcrun llvm-cov export` writes, is not read: name the derived data it comes from instead. A folder that only holds derived data further down is an ordinary folder, read and deleted whole, so name the derived data itself. Each path is deleted in the copy before the command runs, so the report read is the one this run wrote, never one left there before: a folder where each test run adds a folder of results beside the older ones, as `dotnet test` does, holds only this run's. Of Xcode derived data only the coverage profiles (`Build/ProfileData`) and the test result bundles (`Logs/Test/*.xcresult`) are deleted, never the build it holds.
- The command must run the module's tests and no more: with more, a line only another test reaches reads as run, and its mutants survive as without the options. kleks cannot check that the two commands run the same tests. See [Android](#android), [the F# backend](#the-f-backend) and [a Swift package](#a-swift-package) for the commands that worked.

Which mutants run, by the first line of each mutant's change:

- its line is in the report: the mutant runs when the line ran, and is not reached when it did not;
- its line is not in the report, as a constant alone on a line of a longer expression can be: the mutant runs when any line of its function ran, and is not reached when none did. In doubt a mutant runs: one run for nothing costs a build, one wrongly skipped hides a gap;
- its file is in no report, while the report holds another file of the same language under the paths named: not reached, and the summary counts the file (`1 file in no report`), so a coverage command for another module than the paths name does not pass in silence. The other file is looked for among every file under the paths, before `--changed` or `--changed-functions` narrows them, so one edited file no test reaches is not reached, although it is the only file left;
- the report names its file in a way that fits more than one file under the paths, as Kover's package folder and file name do for one file in two source sets or two modules named together: the report cannot tell which file a line belongs to, and every mutant of the file runs;
- the report holds no file of the language under the paths named: every mutant of that language runs, and one line on standard error says so, `kleks: the coverage report holds no Kotlin file under the paths named; their mutants are built and tested`.

A function with mutants and none of them reached prints one line on standard output, where its mutants' lines would come, with its first line as the place and its number of mutants where the change goes:

```
not reached      core/src/main/java/com/felipearpa/tyche/core/type/Email.kt:20  2 mutants  isValid
did not compile  core/src/main/java/com/felipearpa/tyche/core/type/RankMovement.kt:40:26  == to !=  ofTrendGroup
```

(from the run with coverage on tyche's `core` in [Android](#android), made on 2026-11-27 before that day's Kotlin kinds, which give `isValid` a third mutant)

A function with some mutants reached and some not prints no such line: the reached ones run and print as usual, the others are only counted in the summary (`2 not reached`). A branch no test enters, inside a function a test calls, is then only a number; dreck shows such a function as partly covered. Coverage is per line: where part of a line ran, such as the right side of `&&`, a mutant in the part that did not run still runs and survives.

When no mutant is reached, kleks prints the `not reached` lines, says `kleks: no mutant was reached by the coverage command; no baseline and no mutant was run`, runs no baseline and exits 0.

A run with the options exits 1, before any mutant, when:

- one option is given without the other, or a report path lies outside the current directory; nothing is copied and no command runs:

  ```
  kleks: --coverage-command and --coverage-report go together; missing: --coverage-report
  kleks: --coverage-report needs a file or folder inside the current directory, not ../report.xml
  ```
- the coverage command fails: its last 20 lines follow `kleks: the coverage command failed, exit code 1; its last lines:`, with the copy's paths made the project's;
- the coverage command leaves no report at a report path, `kleks: the coverage command left no report at <path>`, or leaves one kleks cannot parse, or leaves Xcode derived data `xcrun` cannot convert, `kleks: the coverage report <path> is Xcode derived data kleks cannot convert: <reason>`;
- a link on the way to a report path leads out of the copy (see [The copy](#the-copy)).

Deleting the report path, or the profiles and test result bundles of derived data, is the one thing kleks deletes in the copy's build output, never in the project, so a run with a coverage command, however it ends, leaves the project's files, build output and `git status` as they were. The coverage run costs about one more run of the module's tests at the start of every run with a mutant to run.

### Stopping a run

An interrupt (Ctrl-C) or a termination signal (`SIGTERM`, `SIGHUP`) stops the command kleks is running with its whole process group, puts the original bytes back in the copy (a signal that lands while a mutant or the original is being written waits until the write is done), and ends kleks with `kleks: stopped by SIGINT, and so is the command it was running` and exit code 128 plus the signal's number (130 for Ctrl-C). No summary is printed; the lines printed so far stand.

A run killed outright (`kill -9`) cannot stop its command, which runs on in the copy until it ends: the build or test command finishes, or fails, as if kleks were still waiting for it, and the mutant stays in the copy's file. The next run in the folder stops it before it starts, `kleks: stopped process group 77949, which a run cut off left running in the copy`, then brings the copy up to date, which puts back the file the mutant was in. It stops every process still in that group, also once the command itself has ended: a .NET compiler server (`VBCSCompiler`) the killed command started stays in its group, so the next run stops it too, and the next .NET build starts another.

### One run at a time

A run holds a lock on its copy, so two runs in one folder never test each other's mutants. A second run, or `--forget`, started while one holds it prints which process holds it and exits 1:

```
kleks: another run holds the copy of this folder (process 79281, started 2026-11-26 09:49:08); wait for it to end
```

It means wait, not that anything is broken: runs on several modules of one folder go one after another. The lock is a file beside the copy (`<copy>.lock`), released by the system when the process ends, however it ends, so no run ever leaves it held. It also records the process group of the command running, which is how the next run finds a command a killed run left behind; kleks stops a recorded group only while it is still the one recorded, never a later process given the same number.

### The copy

The copy of a folder lies under the user's cache folder (`~/Library/Caches/kleks/` on a Mac, `$XDG_CACHE_HOME/kleks` or `~/.cache/kleks` elsewhere), at a path made from the folder's absolute path, so every run in the folder finds the same copy and its build output stays warm. It keeps the folder's own name. It holds every file of the folder, tracked by git or not (a build may read ignored files such as `local.properties`), except `.git`, the folders a language calls build output (for Kotlin, a `build` folder above `src`, `.gradle` and `.kotlin`; for F#, `bin` and `obj`; for Swift, `.build` and `DerivedData`) and the folders named with `--build-output`. Those folders are neither copied from the project nor touched in the copy, which keeps its own; the one exception is a `--coverage-report` path, deleted in the copy before the coverage command runs (of Xcode derived data, only its coverage profiles and test result bundles). When a link on the way to that path leads out of the copy, as a link in the project to a folder outside it does, kleks deletes nothing, says `kleks: --coverage-report <path> leads out of the copy through a link; nothing was deleted`, and exits 1.

The copy never reaches back into the project or into itself:

- a folder that is or holds kleks's cache folder is not copied, so a run started in the home folder does not copy its own copies;
- a link is copied as a link. A link whose target lies inside the project points to the same path inside the copy, so a build in the copy never writes into the project; a link to anything else is copied as it is;
- a project file kleks cannot read, or a folder it cannot list, is left out of the copy, removed from it if an earlier run copied it, and named on standard error (`kleks: <path> cannot be read; left out of the copy`), and the run goes on: the baseline shows whether the build needs it.

Before each run kleks brings the copy up to date, comparing each file's bytes:

- a file that differs, or is new, is written, with the project's permissions (so `gradlew` stays executable) and the time of writing, so a build that decides by file time rebuilds it; a mutant an earlier run left in the copy is such a file;
- a file that is the same is not touched, so the build sees only what changed;
- a file or folder only the copy holds is removed, including what a build left outside its build output (`TestResults/`), which the build makes again.

The first run in a folder copies it and builds from nothing, which is slow once and needs the network to fetch dependencies.

### Forgetting the copy

```bash
kleks --forget
```

deletes the copy of the current directory, `kleks: deleted the copy <path>`, or says `kleks: this folder has no copy`; it takes no path and no other option. It takes the lock first, so it never deletes under a run, and stops a command a killed run left behind. It deletes only the copy: not the lock file beside it, not what a build tool keeps outside the copy (Gradle's and NuGet's caches in the home folder, Xcode's derived data unless the test command puts it inside the copy with `-derivedDataPath`), and not a build tool's daemons. The next run copies the folder again and builds from nothing. An interrupt during `--forget` can leave the copy partly deleted, and says so; the next run copies what is missing. Copies of folders that were moved or deleted are not found by `--forget`; delete them under the cache folder by hand.

## For agents

- Start kleks in the background and read its output when it ends: a shell call cut off after ten minutes kills the run, and only the lines printed until then are kept. Survivors print as each mutant ends, so a run cut short loses only the rest; the next run stops what the killed one left running and starts over.
- `another run holds the copy` means another run is working in the same folder: wait for it to end and start again. Do not delete the lock or the copy.
- `timed out` means the mutant ran past `--timeout`, for one of two causes. The limit may be too short: set it from the longest mutant in the summary, with room to spare. Or the mutant made a loop endless, as a forced condition can (`if done { break }` forced to `false`; kleks never forces a `while` to `true`), or made a test retry what now always fails: the mutant then times out at any limit, and tests that never end do not pass, so read the line as a caught mutant, not as a gap in the tests. Many `timed out` lines, or a closing baseline that fails, can mean a stopped build damaged the copy's build output: run `kleks --forget` and start again.
- Forget a copy to free its disk once the work in the folder is done, or when the closing baseline keeps failing. It does not delete the build tool's own caches outside the copy, nor stop its daemons.
- Each platform's commands follow one pattern: a build command that compiles the module and its tests and runs none, a test command that runs that module's tests without building, and a time limit with room above the longest mutant:

  | | build command | test command | time limit |
  |---|---|---|---|
  | Android, in `Android/` | `./gradlew :core:compileDebugUnitTestKotlin` | `./gradlew :core:testDebugUnitTest --rerun` | 60 |
  | F# backend, in `Amazon.Lambda/` | `dotnet build <project>/test/<project>.Test.fsproj --nologo -v q` | `dotnet test <project>/test/<project>.Test.fsproj --no-build --nologo -v q` | 120 |
  | Swift package, in `iOS/` | `cd Core && xcodebuild build-for-testing -scheme Core -destination '<simulator>' -derivedDataPath "$PWD/DerivedData" -packageCachePath "$PWD/DerivedData/PackageCache" -quiet` | `cd Core && xcodebuild test-without-building -scheme Core -destination '<simulator>' -derivedDataPath "$PWD/DerivedData" -quiet` | 120 |

  Each was proven on one tyche module, with the times in its section.
- With a coverage command, `survived` and `not reached` ask for different things. `survived`: a test runs this line and misses the change, so strengthen that test until it fails with the change, or decide the change behaves as the original. `not reached`: no test runs this function at all, so write one that calls it and run kleks again; its mutants then run. Prefer giving a coverage command: without it, a survivor may be either.
- Read a survivor as a question, not a defect: would any test notice this change? Open the line, apply the change in your head, and either write the test that fails with it, or decide the change behaves as the original does (an equivalent mutant, such as `<` to `<=` where both sides are never equal) and leave it. A survivor in code no test was meant to reach, or one only another module's tests would catch, is a gap in the tests run, not in the code. kleks exits 0 either way: it is a diagnostic, never a gate.
- Give each run the commands of the one module its paths belong to, from the platform's section below: [Android](#android), [the F# backend](#the-f-backend) and [a Swift package](#a-swift-package). Both commands must build or test that module only, and the test command must run the tests every time it is called.

## Android

Start kleks in the Gradle project's root folder, the one holding `gradlew` and `settings.gradle.kts`, name one module's folder or files, and give that module's commands:

```bash
cd Android
kleks core \
  --build-command "./gradlew :core:compileDebugUnitTestKotlin" \
  --test-command "./gradlew :core:testDebugUnitTest --rerun" \
  --timeout 60
```

- `compileDebugUnitTestKotlin` compiles the module's code and its unit tests and runs none, so a mutant the compiler rejects reads `did not compile`, and a mutant that breaks only the tests' compilation is not counted as killed.
- `--rerun` makes Gradle run the test task even when it finds it up to date, which it does in a copy where nothing changed since the last run; without it, the baseline and every mutant the build accepts would run no test. It reruns that task only, not the compilation before it.
- Narrow both to the module named, as `:core:` does, so a mutant runs only the tests that can notice it; a change across several modules is one run per module. A mutant that only another module's tests would catch is reported as a survivor.

Measured on tyche's Android `core` module (12 source files, 5 test files, 19 tests), with Gradle 9.6 and JDK 17, on 2026-11-25, before the Kotlin kinds of 2026-11-27 (forced conditions, dropped fallbacks, deleted calls), which bring `core` from 15 mutants to 25, its dependencies already in Gradle's cache:

| | time |
|---|---|
| first run on `RankMovement.kt`, making the copy and building it from nothing (8 mutants) | 37s |
| build command, nothing changed | 3.2s |
| test command, nothing changed (the 19 tests run) | 3.6s |
| one mutant the build accepts: build, then tests | 1.3s, then 3.2s |
| longest mutant of a run on all of `core` (15 mutants) | 6.8s |
| run on all of `core` (15 mutants), copy warm | 51s |

A time limit of 60 seconds leaves room for a mutant that recompiles more than one file. In the run on all of `core`, made on 2026-11-25 before the Kotlin kinds of 2026-11-27, 7 of the 15 mutants did not compile, all in `RankMovement.kt`: `== null` to `!= null` and `||` to `&&` in a null check break the smart cast that follows, and the Kotlin compiler rejects each (`Argument type mismatch`). 6 were killed and 2 survived (`true`/`false` in `Email.isValid`, which no test calls).

With coverage, the same run adds the debug variant's Kover task of the one module and the report it writes:

```bash
kleks core \
  --build-command "./gradlew :core:compileDebugUnitTestKotlin" \
  --test-command "./gradlew :core:testDebugUnitTest --rerun" \
  --timeout 60 \
  --coverage-command "./gradlew :core:koverXmlReportDebug" \
  --coverage-report core/build/reports/kover/reportDebug.xml
```

- `koverXmlReportDebug` runs the module's debug unit tests, the ones the test command runs, and writes `reportDebug.xml`. `koverXmlReport` would build and test every build variant, and tyche's root `:koverXmlReport` every module's tests, so lines only another module's tests reach would read as run.
- The report lies in the copy's build output, where it stays from run to run; kleks deletes it before the command, and Gradle writes it again although nothing else changed.

Measured on `core` on 2026-11-27, before that day's Kotlin kinds, Kover 0.9.10, Gradle's daemon warm: the run ends `kleks: 12 files, 15 mutants, 18 functions, 12 with no mutant, 7 did not compile, 6 killed, 0 timed out, 0 survived, 2 not reached, longest 5.10s, 68.55s` the first time and in 41.60s the second. The 2 mutants not reached are those of `Email.isValid`, which no test of `core` calls, and no build is started for them; the run prints `not reached      core/src/main/java/com/felipearpa/tyche/core/type/Email.kt:20  2 mutants  isValid` for them (checked again on 2026-11-27 with this line: same counts, 43.60s), and without the options they are the run's 2 survivors. After one line of `isValid` is edited, the same run with `--changed-functions` prints that line, says `kleks: no mutant was reached by the coverage command; no baseline and no mutant was run` and exits 0 in 2.9s. A second run with nothing changed found no report at the path when its command started and read the one that command wrote. The lines of the `inline` function `CursorPage.map`, which `CursorPageTest` calls, read as ran in the report. The clone's `git status` was the same after both runs.

The Kotlin kinds added on 2026-11-27 (forced conditions, dropped fallbacks and deleted calls; see [The mutations](#the-mutations)) were run with coverage the same day, on `core` with the commands above and on `account`, whose unit tests reach its six view models, with the same commands for `:account:` and `--timeout 120`:

| run | summary |
|---|---|
| `core` | 25 mutants: 13 did not compile, 8 killed, 1 survived, 3 not reached, 63s |
| `account` | 492 mutants: 29 did not compile, 159 killed, 76 survived, 228 not reached, 27 minutes |

By kind, over the two runs:

| kind | mutants | did not compile | killed | timed out | survived | not reached |
|---|---|---|---|---|---|---|
| force a condition | 164 | 8 | 56 | 0 | 26 | 74 |
| drop the fallback | 34 | 3 | 14 | 0 | 3 | 14 |
| delete a call | 70 | 0 | 8 | 0 | 10 | 52 |

The forced conditions that did not compile are null checks whose smart cast the code after them needs, as for the `==` mutants of `RankMovement.kt`; those that survived are mostly guards of the view models (`if (_state.value.isLoading()) return` to `false`), which no test calls twice in a row, and the color search of `InitialAvatar.kt`. The deleted calls that survived are `ensureActive()` and `cancel()` calls, which matter only when a coroutine is cancelled, `_state.update { … }` of a busy flag no test reads in between, and `checkEmpty(value)` in `core`'s `Email.check`, whose case the pattern check after it also rejects. The fallbacks that did not compile are `?: return` replaced by its `return` alone, and those that survived are `(a)!!` mutants of `?: return` guards whose null case no test passes. Applied by hand in the clone, one survivor per kind leaves the tests passing: `if (false) return` in `EmailSignInViewModel.sendSignInLinkToEmail`, `val code = (code)!!` in `NewPasswordViewModel.save`, the deleted `ensureActive()` in `PasswordResetViewModel.sendLink`, and the deleted `checkEmpty(value)` in `Email.check`. The clone's `git status` was the same after each run as before it.

A coverage command is close to necessary for a module with view code. In Compose every element of a view is a call that is a statement, so a view module holds many deleted calls, and its unit tests reach its view models, not its views: in `account`, 51 of the 68 deleted calls and 228 of the 492 mutants were not reached, among them all 23 deleted calls in files named for a view (`…View.kt`, `…Preview…`, `…Theme…`), so none of them cost a build. Without the options each of those 228 mutants is built and tested, at 4–11s each, and most of them survive, burying the 76 survivors that say something about the tests.

Stopping was checked on the same module, on 2026-11-26, before the Kotlin kinds of 2026-11-27, with `Email.kt`'s 2 mutants of then (it holds 4 now): with `--timeout 0.8`, which falls during the build command, and with `--timeout 2.5`, which falls during the test command, both mutants print `timed out`, the closing baseline passes and the run exits 0. Killing the `gradlew` client stops the build the Gradle daemon runs for it, test JVMs included; no process is left in a group kleks started; what stays is the Gradle daemon and the Kotlin compile daemon it started, which leave the group, as after any Gradle build. After `kill -9` on kleks in the middle of a mutant's tests, the next run stopped the test command left running, put back the mutated file, and gave the same 15-mutant result. `./gradlew :core:testDebugUnitTest --rerun` run in the project while kleks ran on `core` passed its 19 tests, and kleks's result was unchanged; Gradle started a second daemon for it, as it does for any build started while its daemon is busy.

## The F# backend

Start kleks in the folder holding the solution, name one project's source folder or files, and give the commands of that project's test project, which builds the project it references:

```bash
cd Amazon.Lambda
kleks Felipearpa.Type \
  --build-command "dotnet build Felipearpa.Type/test/Felipearpa.Type.Test.fsproj --nologo -v q" \
  --test-command "dotnet test Felipearpa.Type/test/Felipearpa.Type.Test.fsproj --no-build --nologo -v q" \
  --timeout 120 \
  --build-output target
```

- `dotnet build` on the test project compiles the project under test, the projects it references and the tests, and runs none. MSBuild decides what to compile by file time; kleks writes each changed file, each mutant and each original put back with the time of writing, so the build recompiles them and nothing else.
- `--no-build` makes `dotnet test` run the tests the build command just built, without building again; `dotnet test` runs them every time it is called.
- Naming the folder (`Felipearpa.Type`) walks its source and leaves its `test` folder out. A mutant in a project many others reference, such as `Felipearpa.Core`, is tested only by that project's tests; one only another project's tests would catch is reported as a survivor.
- `--build-output target` keeps the `target` folder the coverage commands write out of the copy; `bin` and `obj` are left out without it.

Measured on tyche's `Felipearpa.Type` (9 source files, 7 test files, 54 tests), with the .NET SDK 10.0.201, on 2026-11-26, its packages already in NuGet's cache, before the F# kinds of 2026-11-27 (forced conditions, `Some` to `None`, deleted calls and emptied strings), which bring `Validation.fs` from 12 mutants to 13 and `Felipearpa.Type` from 19 to 45:

| | time |
|---|---|
| first run on `Validation.fs`, making the copy of `Amazon.Lambda` and building `Felipearpa.Type` from nothing (12 mutants) | 59s |
| build command, nothing changed | 0.9s |
| test command (the 54 tests run) | 1.5s |
| one mutant: build, then tests | 2.7s, then 1.4s |
| longest mutant of a run on all of `Felipearpa.Type` (19 mutants) | 5.1s |
| run on all of `Felipearpa.Type` (19 mutants), copy warm | 87s |

In the run on all of `Felipearpa.Type`, no mutant failed to compile, 11 were killed and 8 survived, all in `Validation.fs`: the comparisons of the active patterns `HasMoreCharsThan` and `NotRange` at their bounds, which no test reaches (applied by hand, `value.Length > length` to `>=` leaves the 54 tests passing), and `Less`, `LessOrEqual`, `Greater`, `GreaterOrEqual` and `Equal`, which no test calls.

With coverage, the same run adds the test project's tests with Microsoft's coverage collector, which writes a Cobertura report in a new folder under the results folder each time:

```bash
kleks Felipearpa.Type \
  --build-command "dotnet build Felipearpa.Type/test/Felipearpa.Type.Test.fsproj --nologo -v q" \
  --test-command "dotnet test Felipearpa.Type/test/Felipearpa.Type.Test.fsproj --no-build --nologo -v q" \
  --timeout 120 \
  --build-output target \
  --coverage-command "dotnet test Felipearpa.Type/test/Felipearpa.Type.Test.fsproj --nologo -v q --collect:'Code Coverage;Format=cobertura' --results-directory target/kleks/coverage" \
  --coverage-report target/kleks/coverage
```

- The command runs the one test project the test command runs; `dotnet test` on the solution would run every project's tests, so lines only another project's tests reach would read as run. Without `--no-build` it builds the test project first, which the first run in a new copy needs.
- `Code Coverage;Format=cobertura` is the collector the .NET test SDK brings; its report names each file by its absolute path in the copy, which kleks matches to the file exactly. It also lists the F# core library's sources under the paths of the machine that built it, which kleks drops as outside the copy, and the test project's files, which kleks reads but which hold no mutant, as test code is left out. `XPlat Code Coverage` (coverlet, which tyche's test projects reference) also works, but names each file by its path under a `<source>` folder, here the file name alone, which kleks joins with the `<source>` folders the report lists: a name only one of them holds is matched to that file, so two files of one name in two projects are told apart when each project's report lists its own folder; a name more than one listed folder holds fits all those files, and their mutants all run.
- The results folder lies under `target`, which `--build-output target` keeps out of the copy and the copy keeps from run to run; `dotnet test` adds a new folder of results each time, and kleks deletes `target/kleks/coverage` before the command, so only this run's report is read.

Measured on `Felipearpa.Type` on 2026-11-27, before that day's F# kinds, copy warm: the run ends `kleks: 9 files, 19 mutants, 64 functions, 54 with no mutant, 0 did not compile, 11 killed, 0 timed out, 3 survived, 5 not reached, longest 5.53s, 80.95s`, against 87s without the options. The 5 mutants not reached are those of `Less`, `LessOrEqual`, `Greater`, `GreaterOrEqual` and `Equal`, which no test calls, each printed on its own line, such as `not reached      Felipearpa.Type/src/Validation.fs:31  1 mutant  |Less|_|`, and no build is started for them. The 3 survivors are the bounds of `HasMoreCharsThan` and `NotRange`, on lines the tests run. Each of the 19 mutants sat on a line the report lists. The lines inside an `async { }` body are listed under their own file, the closures the compiler makes for them as classes of their own: in a run on `Felipearpa.Tyche.Account`'s `IssueAvatarUploadUrl.fs`, its 4 mutants inside `ExecuteAsync`'s `async { }` were reached (3 killed, 1 survived). A `task { }` body is listed the same way, under a class named after the function (`…scaleAsync@8`): in a run on a throwaway function added to `Felipearpa.Type` for the check, whose test enters one branch of an `if`, the body's lines read as run and not run line by line, the 3 mutants in the branch the test does not enter were not reached and the other 3 were built (2 killed, 1 survived), none on a line the report does not list. The clone's `git status` was the same after each of the three runs as before them, the throwaway `task { }` function and its test being removed after theirs.

The F# kinds added on 2026-11-27 (forced conditions, `Some` to `None`, deleted calls and emptied strings; see [The mutations](#the-mutations)) were run with coverage the same day, with the commands above and the test project of each project named:

| run | summary |
|---|---|
| `Felipearpa.Type` | 45 mutants: 0 did not compile, 19 killed, 15 survived, 11 not reached, 165s |
| `Felipearpa.Tyche.Pool`'s 27 request builders, `--timeout 180` | 373 mutants: 2 did not compile, 306 killed, 4 timed out, 37 survived, 24 not reached, 108 minutes |
| `Felipearpa.Tyche.Pool`'s `RankedMatchBetsCursor.fs` and `InitialPoolGamblerBetTransformer.fs`, for deleted calls | 60 mutants: 1 did not compile, 54 killed, 5 survived, 0 not reached, 19 minutes |

By kind, over the three runs:

| kind | mutants | did not compile | killed | timed out | survived | not reached |
|---|---|---|---|---|---|---|
| force a condition | 46 | 0 | 32 | 1 | 13 | 0 |
| `Some` to `None` | 10 | 0 | 9 | 0 | 0 | 1 |
| delete a call | 17 | 0 | 16 | 0 | 1 | 0 |
| empty a string | 332 | 0 | 279 | 0 | 25 | 28 |

No forced condition, `Some` to `None`, deleted call or emptied string sat on a line the report does not list. The 12 strings that survived in `Felipearpa.Type` are all error messages (`Error "String is null"`), which its tests do not pin; the 13 in the request builders are none: attribute names, key prefixes and expressions (`"checkedAt"`, `$"SET {…}"`) that no test reads back. The forced conditions that survived are flags and revision checks of the request builders (`change.FirstWrite` to `true`, `allowReplacingDeferred` to `false`), branches whose two requests no test tells apart. The one that timed out, in `PoolSettlementRequestBuilder.admit`, timed out with that line's `=` and `0` mutants too: the tests retry a write the changed condition keeps failing. Applied by hand in the clone, one survivor per kind leaves the tests passing: `Error ""` in `Barcode.create` (54 tests), `if false then` for `allowReplacingDeferred` in `PoolSettlementRequestBuilder.recordReceipt` and the deleted `setWhenSome PoolTable.Attribute.groupName …` in `InitialPoolGamblerBetTransformer.toAmazonItem` (323 tests).

Bringing the copy up to date was checked on the same project: with nothing changed since the copy was last built, the baseline skips `CoreCompile` for both projects; after one line of `Email.fs` is edited, it compiles `Felipearpa.Type` and its test project and no other; after a run is killed in the middle of a mutant, the next run puts the original back in the copy and its baseline builds a library identical, byte for byte, to the unmutated one.

The closing baseline rebuilds the original after the last mutant, so after a run the copy's binaries are the project's, and the next run's baseline compiles nothing unless the project changed.

## A Swift package

Start kleks in the folder holding the packages, name one package's sources or files, and give that package's commands, with `xcodebuild` on a simulator of its own:

```bash
cd iOS
xcrun simctl create kleks-tests "iPhone 18 Pro Max"    # prints the simulator's identifier
xcrun simctl boot <identifier>
D='platform=iOS Simulator,id=<identifier>'
kleks Core/Sources/Core/Ulid.swift \
  --build-command "cd Core && xcodebuild build-for-testing -scheme Core -destination '$D' -derivedDataPath \"\$PWD/DerivedData\" -packageCachePath \"\$PWD/DerivedData/PackageCache\" -quiet" \
  --test-command "cd Core && xcodebuild test-without-building -scheme Core -destination '$D' -derivedDataPath \"\$PWD/DerivedData\" -quiet" \
  --timeout 120
```

- `build-for-testing` compiles the package and its test target and runs nothing; `test-without-building` runs the tests just built, every time it is called.
- `-scheme Core` run inside the package's folder builds and tests that package only. Name the package's own sources (`Core/Sources`, or files under it): naming `Core` walks its `Tests` folder out, but a folder above several packages tests them all with one package's tests.
- `-derivedDataPath "$PWD/DerivedData"` keeps Xcode's build output inside the copy, in the package's folder (`<copy>/Core/DerivedData`), where `DerivedData` is build output kleks never touches, at any depth, so it stays warm from one run to the next and `kleks --forget` deletes it. Without it, the build goes to Xcode's shared derived data in the home folder. `-packageCachePath` keeps the fetched packages there too; both paths must be absolute (the commands run in the copy's root, so after `cd Core` `$PWD` is the package's folder inside the copy, `<copy>/Core`), as a relative package cache resolves no package and the scheme is then not found.
- The destination names a simulator made for kleks by its identifier, never by device name, and never one anybody signs in on. Boot it before the run (`xcrun simctl boot <identifier>`): it then stays booted, and a test run takes 3–6s once the first after the boot is done. Left shut down, it is booted by `xcodebuild` for each test run and shut down again after it, which makes every test run take 18–22s instead.
- Resolving the packages can rewrite `Package.resolved` (on tyche's `Core`, which pins versions older than `Package.swift` asks for, it always does). That happens in the copy only, and each run's update of the copy puts the project's file back, so the project's `Package.resolved` is never touched. `-onlyUsePackageVersionsFromResolvedFile` would fail on such a file.

Measured on tyche's `Core` package (22 source files, 9 test files, 13 XCTest and 11 Swift Testing tests), with Xcode 27.2 on an iPhone 18 Pro Max simulator with iOS 27.2, on 2026-11-26, the simulator already booted unless the row says otherwise. `Ulid.swift` holds none of the Swift kinds of 2026-11-27, so its 10 mutants are the same today:

| | time |
|---|---|
| first run on `Ulid.swift`, making the copy, fetching the packages and building from nothing (10 mutants) | 260–326s |
| the same with the simulator left shut down, so that each test run boots it (longest mutant 74s) | 438s |
| build command, nothing changed | 3–4s |
| test command (the tests run) | 3–4s |
| one mutant the tests do not catch: build, then tests | 3–5s, then 3–6s |
| one mutant the tests catch: build, then tests (a failing test run takes `xcodebuild` longer) | 3–5s, then 19–25s |
| longest mutant of a run on `Ulid.swift` | 28–51s |
| run on `Ulid.swift` (10 mutants), copy warm | 153–299s, varying from run to run |

The times grow when other builds share the Mac, as other Swift builds did during some of these runs. A time limit of 120 seconds leaves room for a mutant that rebuilds more than one file and fails its tests, even then. In the run on `Ulid.swift`, 4 mutants were killed, 1 did not compile (`timestampCharacters + randomCharacters` to `-`: Swift has no `-` for two arrays, and the compiler says so) and 5 survived: the 4 of `isValid`, which no test calls, and `Int.random(in: 0..<…)` to `1..<…` in `generate`, which never picks the first character, and which the tests, checking only that each character is one of the alphabet, cannot see (applied by hand, `Core`'s tests pass).

With coverage, the same run adds the package's tests run by `xcodebuild test` with coverage switched on, in the same derived data, and names that derived data as the report:

```bash
kleks Core/Sources/Core/Ulid.swift \
  --build-command "cd Core && xcodebuild build-for-testing -scheme Core -destination '$D' -derivedDataPath \"\$PWD/DerivedData\" -packageCachePath \"\$PWD/DerivedData/PackageCache\" -quiet" \
  --test-command "cd Core && xcodebuild test-without-building -scheme Core -destination '$D' -derivedDataPath \"\$PWD/DerivedData\" -quiet" \
  --timeout 120 \
  --coverage-command "cd Core && xcodebuild test -scheme Core -destination '$D' -derivedDataPath \"\$PWD/DerivedData\" -packageCachePath \"\$PWD/DerivedData/PackageCache\" -enableCodeCoverage YES -quiet" \
  --coverage-report Core/DerivedData
```

- `xcodebuild test` builds before it tests, which the first run in a new copy needs, since the coverage command runs before the opening baseline; with nothing changed it builds nothing. `-scheme Core` in the package's folder runs that package's tests only, the ones the test command runs.
- The report path is the derived data itself. kleks deletes only its coverage profiles (`Build/ProfileData`) and its test result bundles (`Logs/Test/*.xcresult`: every `xcodebuild test` or `test-without-building` adds one, and nothing else prunes them) before the command, never the build in it nor the rest of `Logs`, and converts the profile the command leaves with `xcrun llvm-cov` against the test bundle beside it (`Build/Products/Debug-iphonesimulator/CoreTests.xctest`), which holds the package's code. The bundles the mutants' test runs add stay until the next run with the coverage options; a run without them deletes none.
- The two builds do not rebuild each other, and nothing had to be done to avoid it: the scheme Xcode makes for a Swift package gathers coverage already, so `build-for-testing` compiles the package with coverage instrumentation, the plain test runs write profiles too, and `-enableCodeCoverage YES` changes no build setting. Measured: after the coverage command `build-for-testing` compiled no file (2.3s), and after `build-for-testing` the coverage command compiled none (3.6s). `-enableCodeCoverage` is refused by `build-for-testing`, so a build without instrumentation cannot be asked for there. A second derived-data folder is not needed.

Measured on `Ulid.swift` on 2026-11-27, Xcode 27.2, the simulator booted and the copy warm: the run ends `kleks: 1 file, 10 mutants, 2 functions, 0 with no mutant, 1 did not compile, 4 killed, 0 timed out, 1 survived, 4 not reached, longest 28.19s, 138.04s`, and in 168.81s in a second run, against 174.95s for the same run without the options. The coverage command, which runs the tests once more, took 11.3s, and the opening baseline after it 6.8s, so no rebuild reached the first mutant, which did not time out. The 4 mutants of `isValid`, which no test calls, print `not reached      Core/Sources/Core/Ulid.swift:10  4 mutants  isValid`, and no build is started for them: 8 builds ran, the two baselines and the 6 mutants of `generate`, each with `isValid` as written. The clone's `git status` was the same after each run as before it.

The coverage run costs one more test run, 4–11s, at the start of every run with a mutant; each mutant it leaves out saves a build and a test run, 4–34s each in these runs. So a run without the options is the shorter one when the mutants named all sit on lines the tests run, as after an edit, with `--changed-functions`, to a function the tests call: then nothing is left out and the run is that much longer. Kept for a function no test calls, it saves more than it costs as soon as one mutant is left out.

Stopping was checked on the same file, on 2026-11-26: with `--timeout 6.5`, which falls during the test command (the build takes 3–4s), the mutants the build accepts print `timed out` (9 of 9 in one run; 7 in another, where 2 test runs ended just under the limit and survived), the closing baseline passes, the run exits 0 and the next run with `--timeout 120` gives the same result as before. No `xcodebuild` is left running. What stays is outside kleks's process groups: the simulator, booted, with one or more `xctest` processes that stopped test runs left inside it (their number varies from run to run), which stay until the simulator shuts down and which a later run does not notice; and Xcode's `DTServiceHub`, `dtarbiter` and `dtsecurity`, started by the system for the test runs. Shutting the simulator down (`xcrun simctl shutdown <identifier>`) ends what runs in it.

The Swift kinds added on 2026-11-27 (forced conditions, dropped fallbacks and deleted calls; see [The mutations](#the-mutations)) were run with coverage the same day on all of `Core`'s sources, with the commands above and `Core/Sources` as the path. The run ends `kleks: 22 files, 42 mutants, 38 functions, 23 with no mutant, 1 did not compile, 29 killed, 0 timed out, 1 survived, 11 not reached, longest 30.27s, 696.52s`; no mutant timed out, so no forced condition made a loop endless. By kind:

| kind | mutants | did not compile | killed | timed out | survived | not reached |
|---|---|---|---|---|---|---|
| force a condition | 16 | 0 | 12 | 0 | 0 | 4 |
| drop the fallback | 2 | 0 | 2 | 0 | 0 | 0 |
| delete a call | 0 | | | | | |

The 4 forced conditions not reached are the `status == errSecSuccess` checks of the two keychain functions of `StorageInUserDefaults.swift`, which no test calls; the other 12, the validity checks of `Email` and `BetScore` and the conditions of `RankMovement`, and both fallback mutants of `HTTPStatusCode(rawValue: code) ?? .unrecognized` in `AlamofireErrorHandler.handle` were killed, so none survived to be applied by hand. `Core` holds no call that is a statement before the last of its block, so it has no deleted call; tyche's iOS code holds about 500, nearly all in views and in dependency registrations (`container.register`) outside `Core`, which were not run. The older kinds gave `Ulid.swift` the result recorded above (4 not reached, 4 killed, 1 did not compile, 1 survived), and 7 not reached in all. The clone's `git status` was the same after the run as before it.

## The mutations

Each `a`/`b` pair is replaced both ways; no replacement outside the table is made (no `<` to `>=`):

| Kind | Kotlin | Swift | F# |
|---|---|---|---|
| Arithmetic | `+`/`-`, `*`/`/` | same | same |
| Comparison | `<`/`<=`, `>`/`>=`, never the brackets of type arguments (`listOf<Int>`) | same (`Array<Int>`) | same |
| Equality | `==`/`!=`, `===`/`!==` | same | `=`/`<>` in an expression, never the `=` of a binding (`let x = …`, a record field, a method call's named argument `T(Count = 1)`) |
| Logical | `&&`/`\|\|` | same | same |
| Negation | delete a prefix `!` or `-` (not the `!` of `!in` and `!is`) | delete a prefix `!` or `-`, never the force unwrap `opt!`, `try!` or `as!` | delete `not` applied to a value, `\|> not` with its pipe, and a prefix `-` |
| Literals | `true`/`false`; the integer literal `0` becomes `1` and `1` becomes `0` (`0L` and `0u` too), other numbers are left alone | same, without the suffixes | same |
| Force a condition | the condition of `if`, and of an entry of a `when` without subject, becomes `true` in one mutant and `false` in another; the condition of `while` and `do … while` becomes `false` only, since `true` would not end | each condition of `if` and `guard`, and the condition of `a ? b : c`, becomes `true` in one mutant and `false` in another; the condition of `while` and `repeat … while` becomes `false` only | the condition of `if` and `elif`, and the `when` guard of a `match` arm, becomes `true` in one mutant and `false` in another; the condition of `while` becomes `false` only, since `true` would not end |
| Drop the fallback | `a ?: b` becomes `b` in one mutant and `(a)!!` in another; the parentheses keep `x as? T ?: b` from becoming `x as? T!!`, a cast to another type | `a ?? b` becomes `b` in one mutant and `(a)!` in another, the parentheses for the same reason (`x as? T ?? d`) | — |
| `Some` to `None` | — | — | `Some x` in an expression becomes `None` |
| Delete a call | a call that is a statement of its own and not the last of its block or lambda is deleted (`log(x)`, `state.update { … }`, `Text("…")`); with a `;` after it, past spaces, line breaks and comments only, the `;` goes too | a call that is a statement of its own and not the last of its block or closure is deleted (`cache.removeObject(forKey: k)`, `Text("…")`); with a `;` after it, right after it or past block comments only (`a() /* c */;`), the `;` goes too | a call that is not the last expression of a sequence is deleted: a function or method call (`log.Info "x"`, `writer.WriteEndObject()`), a pipeline into one (`x \|> ignore`), or `do`/`do!` of one; with a `;` after it on the same line, the `;` goes too |
| Empty a string | — | — | a string literal becomes `""`: plain, interpolated (`$"…"`), verbatim (`@"…"`) and triple-quoted (`"""…"""`) |

In Kotlin and Swift `-1` gives two mutants: deleting the `-`, and `1` to `0`. In F# `-1` is one literal and gives none. Swift's own operators beyond these (`...`, `..<`, `+=`) and operators a project declares are left alone.

Forcing a condition and deleting a call leave some code alone in every language. A condition that is already `true` or `false`, such as `while (true)`, is not forced: forcing it gives the original back, or repeats the `true`/`false` swap. A pattern has no value to force. The last statement of a block, a lambda or a sequence is not deleted, since it may be its value, and a statement that is not a plain call, such as an assignment or a declaration, is not deleted either. Annotation and attribute arguments are constants, not code a function runs, and hold no mutant of any kind.

In Kotlin, an entry of a `when` with a subject (`when (x) { 1 -> … }`) holds a pattern, and `else` has no condition. `foo()!!` and a call behind an annotation (`@Suppress("…") legacy()`) are not plain calls. Forcing a null check to `true` often breaks the smart cast that follows it, and the mutant reads `did not compile`.

In Swift, a condition that binds a value or matches a pattern (`if let`, `guard let`, `while let`, `if case`) is not forced, and neither is `#available`, which has no value either; in a list of conditions (`guard a, let b = c`) each condition that holds a value is forced on its own. The cases of a `switch` hold patterns. `try f()`, `await f()` and a `defer` block are not plain calls. The arguments of `#available(iOS 15, *)`, like an attribute's, hold no mutant of any kind.

Patterns hold no mutant in F#: not the `0` of `| 0 -> …`, nor of `let (a, 0) = …` or `fun (x, 1) -> …`, nor the `Some y` or `"text"` of `| Some y -> …` and `| "text" -> …`; a `when` guard is an expression and holds them. A `match` or `function` whose arms share one line (`match a with | 0 -> x | _ -> y`) holds no mutant at all, its first arm's guard neither: the parser cannot tell its patterns from its expressions. A method call's argument `Name = value` is taken for a named argument, so `M(a = b)` gives no `=` mutant even where `a` is a value.

In F#, an arm without a guard has nothing to force, and a `do` block holding more than a call is not deleted. A string that is already empty (`""`, `@""`), a byte string (`"…"B`), and a string in a pattern or an attribute (`[<Obsolete("…")>]`) give no mutant. An emptied format string (`sprintf "SET %s" x`) does not compile, and an emptied error message (`failwith "…"`) survives where no test pins the message; such survivors say a test does not look at the string at all, not that its text is wrong.

## Code no mutant changes

Only code inside a function is mutated, so every mutant has a function to be reported under. What kleks calls a function leaves code out, so the count `--list` prints is not all the code:

- F#: a function is a `let` with arguments at module or type level, a member, an active pattern (named by its pattern, `|Even|Odd|`), or a value bound to a lambda (`let handler = fun …` or `= function …`) or to an object expression. A function, lambda or object expression inside a function is part of it. In a `let rec … and …` group, each binding is its own function. Other values (`let limit = 1 + 1`, a partial application, a composition) are left out, and so are two kinds of function: a property with explicit accessors (`member _.X with get() = …`, or `with get () = … and set v = …`), and a `let` function whose name starts with an uppercase letter (`let Create a = a + 1`), which the parser cannot tell from a union-case pattern such as `let Some y = opt`. Attributes inside a function (`[<Obsolete("…")>]` on an object expression's member) are constants and hold no mutant, strings and literals alike.
- Kotlin: a function is a `fun` with a body, `= …` or `{ … }`, that is not inside another function, a lambda or an anonymous object; a function, lambda or class inside a function is part of it. Constructors, `init` blocks, property accessors (`get()`, `set()`), property initializers (`val count = …` outside a function), lambdas outside a function, and abstract functions are left out. So are annotation arguments (`@Preview(widthDp = 1)`), which are constants, not code a function runs. An annotation in a type before a parenthesis (`@Composable () -> Unit`), which the parser cannot read, is blanked before parsing, byte for byte, so the places printed stay the file's own, and a mutant that spans it, such as `(slot as? (@Composable () -> Unit))!!`, is written with the file's own text.
- Swift: a function is a `func` with a body (an operator function, `static func ==`, is named by its operator), an initializer (`init`), `deinit`, a `subscript` with a body, and a property with a body: a computed property (getter and setter are one function), a `willSet`/`didSet` observer, or a property set to a closure (`let make = { … }`), also at the top of a file. A function or closure inside one is part of it. Stored properties without a body, a property's initial value (the `0` of `var count = 0 { didSet … }`), protocol requirements and attribute arguments (`@available(iOS 15, *)`) are left out. An initializer's `where` clause, which the parser cannot read when it spans lines, is blanked before parsing, byte for byte, so the places printed stay the file's own, and a mutant that spans it, such as a dropped fallback whose left side is a closure declaring such an initializer, is written with the file's own text.

## Exit codes

- `0`: the listing or the run finished, also when mutants survived, no mutant was selected, or no mutant was reached.
- `1`: a bad option, which prints the reason and the help on standard error; a run without `--build-command`, `--test-command` or `--timeout`; no path, a path that does not exist or lies outside the current directory; a language's parser that cannot be loaded (its first download needs the network); a build or test command that fails on the unmutated copy, before any mutant or after the last one; `--coverage-command` without `--coverage-report` or the reverse, or a coverage report path outside the current directory; a coverage command that fails, leaves no report at a report path, or leaves one that cannot be parsed; a report path a link leads out of the copy; a copy another run holds; or git failing for `--changed` or `--changed-functions`, outside a git repository for one.
- `128` plus the signal's number: the run was stopped by an interrupt or a termination signal, after stopping the command it was running.

## Adding a language

A language is one file, `src/kleks/languages/<language>.py`, exposing `SPEC`, a `LanguageSpec` (`src/kleks/spec.py`): its name, its extensions, which paths are test code (`tests`), the build-output folders it names by their name alone (`prunes`, such as `bin`) and, for build output a name does not tell, which folders are (`skips`, such as Kotlin's `build` above `src`), optionally which files are build configuration (`configuration`), left out of the mutants but copied, and `read`, which parses a file's bytes and returns its sites, each with the function it lies in, and whether the parser reported errors. kleks finds the file by scanning that folder: no list names it, and `--help` shows it. A site's byte range must be the file's own: a spec that rewrites its source before parsing keeps every byte in place, and kleks drops a site whose original text differs from the file's bytes. The changes every language shares, mutator's operator pairs, `true`/`false` and `0`/`1`, are in `src/kleks/pairs.py`; a spec finds where they apply in its own tree and adds its own, as F# pairs `=` with `<>`. Its walk can subclass `Sites` (`src/kleks/sites.py`), which records each site with its original text taken from the file's own bytes, forces a condition to the literals the spec names unless the spec's `literal` says it already is `true` or `false`, and carries a deleted statement's end through the trailing `;` the grammar keeps out of the tree, when the spec's `semicolon` matches one. Build output is left out for every language, in the walk and in the copy alike. A language's tests go in `tests/test_<language>.py`, with one test per row of the mutation table.
