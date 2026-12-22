# Changelog

All notable changes to Freehand are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.5-0.20261222033300-219f774449da] - 2026-12-22

A pre-release of `main` at 219f774, named by its Go pseudo-version (Python: `0.1.5a20261222033300`).

### Changed
- A watch that is done is absorbed by itself: the terminal that has its session open puts the watch's turns after that
  session's own and shows its reply, once nothing goes on there. A watch that failed or was stopped, or that would drop
  one side, is left to you. `"absorb_watches": false` keeps the old behaviour (#20).

### Fixed
- On macOS a call to a persistent MCP server could lose its answer with "Socket is not connected" (#20).
- The desktop build takes `plist` and `semver` versions without known vulnerabilities (#21).

## [0.1.5-0.20261221234319-9bc61dca4b3a] - 2026-12-21

A pre-release of `main` at 9bc61dc, named by its Go pseudo-version (Python: `0.1.5a20261221234319`).

### Fixed
- Persistent MCP servers: callers that arrive together start one server instead of one each, and a server busy with a
  slow call is waited for instead of being replaced. A call that times out is reported in words, and a server that
  cannot start fails at once (#19).

## [0.1.5-0.20261221225356-e3a32d0aca31] - 2026-12-21

A pre-release of `main` at e3a32d0, named by its Go pseudo-version (Python: `0.1.5a20261221225356`).

### Added
- Watches: `/watch TASK` forks the session and lets the fork work on TASK in the background, also while the model
  works. `/bg` lists them, `/fg` brings one to the foreground, and `/absorb` puts its turns back onto the session it
  was forked from. The same from the shell: `freehand watch`, `bg`, `fg` and `absorb` (#17, #18).

## [0.1.5-0.20261215185636-0e7677c4c102] - 2026-12-15

A pre-release of `main` at 0e7677c, named by its Go pseudo-version (Python: `0.1.5a20261215185636`).

### Added
- The terminal's `/login` list offers "Continue with Claude" (a Claude Pro/Max plan): it shows the claude.ai link and
  asks for the code claude.ai shows, so it works over SSH too; `/logout` removes the Claude sign-in (#15).

### Fixed
- A connection signed with the Claude Pro/Max sign-in is no longer asked for an Anthropic API key: its models are
  listed with the plan's token, and the status, banner and sidebar name the "Claude Pro/Max plan" (#14).

## [0.1.5-0.20261215182804-aafd749c3dbc] - 2026-12-15

A pre-release of `main` at aafd749, named by its Go pseudo-version (Python: `0.1.5a20261215182804`).

### Fixed
- On the `.rpm` and `.deb`, the bundled Python finds Freehand without the `/usr/bin/freehand` launcher: `build.sh`
  writes `freehand.pth` into its site-packages, so `python3.12 -m freehand` works for the MCP command in the
  context, persistent MCP servers, the web daemon, the terminal child and the ACP MCP bridge (#13).

## [0.1.5-0.20261213014452-1afa46ea3a4e] - 2026-12-13

A pre-release of `main` at 1afa46e, named by its Go pseudo-version (Python: `0.1.5a20261213014452`).

### Added
- A `session_context` hook runs once, on a session's first message, with `cwd` and `prompt` on stdin; what it prints
  with exit status 0 joins that message's context block inside `<hook_context>` (at most 16,000 characters). A hook
  that fails or times out adds nothing. Without such a hook the first message is unchanged (#7).
- `freehand -p TASK --resume BASE --fork` forks a resumed session in print mode as the terminal does, and the
  transcript is named to the model through `$FREEHAND_SESSION`, so a fork's first request extends its base's (#12).
- MCP servers that need OAuth sign in with `freehand mcp login NAME`; tokens refresh themselves (#5).
- The CLI is documented as an AsyncAPI 3.1 spec (#6).

### Changed
- Linux `.rpm` and `.deb` packages are self-contained: they bundle Python 3.12 under `/opt/freehand/python` and no
  longer depend on the host's `python3` (#4).
- Versions are Go pseudo-versions in the tag and npm package and their PEP 440 form in Python (#8).

## [0.1.4] - 2026-12-07

### Added
- The web interface and desktop app can sign in with a Claude Pro/Max subscription, at parity with the ChatGPT
  sign-in: a "Use your Claude Pro/Max plan" option opens claude.ai and takes the code it shows back, and a
  signed-in Claude connection needs no API key. Previously this sign-in was reachable only from the command line
  (`freehand login claude`): the settings validator rejected the Claude connection the page already offered with
  "Unknown authentication method", and a `freehand login claude` prompt opened the ChatGPT sign-in instead (#3).

### Fixed
- Undo and rewind no longer overwrite changes you made after the agent's turn. They take back only the lines the
  agent changed and keep yours, also when you edited a file between two of the turns being rewound (#197). Where you
  changed the same lines, nothing is restored until you choose **Revert anyway**, and **Put them back** (the next
  `/undo` in the terminal) restores your version afterwards. The terminal now records each turn's end as the browser
  does, so it gets the same protection.

## [0.1.3] - 2026-12-06

### Added
- ChatGPT plan limits appear in Settings → Usage and on the sidebar's service label when the Codex CLI is installed
  and signed in. Limits come from the account signed in to Codex; installing that CLI from Settings requires
  confirmation. Usage opens on the service in use and distinguishes plan-covered usage from money spent (#166).
- On the new-session page the model picker groups the other connections' models under their connection
  names; picking one makes that connection the default and uses the model for the new conversation, as Settings'
  "Make default" does. Existing conversations keep their own connection's picker. In the browser's model pickers,
  typing a model's full ID now highlights that model instead of the first match (#46).
- A connection can keep its own model list: in Settings → Models, tick the models to offer (discovered names plus
  ones typed by hand) and save. The composer's picker and the terminal's `/model` then offer exactly that list
  without asking the service; removing it goes back to live discovery (#93).
- Amazon Bedrock is a service preset: `freehand login bedrock` reaches Claude and `freehand login bedrock-openai`
  reaches Bedrock's OpenAI-compatible models (such as gpt-oss) with one Bedrock API key, in the region asked for at
  sign-in (`--region`, or `AWS_REGION`). The browser's Models settings ask for the region too.
- Azure is a service preset: `freehand login azure` reaches Azure OpenAI (Responses) and `freehand login
  azure-claude` reaches Claude in Microsoft Foundry, each with an API key, the resource's name (`--resource`) and
  the deployment the model is called by (`--deployment`), also asked for in the browser's Models settings.
- Google Vertex AI is a service preset: `freehand login vertex` reaches Gemini and `freehand login vertex-claude`
  reaches Claude in the project named (`--project`, or `GOOGLE_CLOUD_PROJECT`), signed with the Google Cloud sign-in
  (`gcloud auth application-default login`) instead of a key. It needs the optional `freehand-ai[vertex]`.

### Changed
- Reasoning effort offers only the levels a model takes at its service, as the models.dev catalog lists them:
  three for Kimi K3 or GLM-5.3, Off and On for a model that can only turn thinking on or off, none for one whose
  effort is fixed. Models it does not list keep every level. A model that does not take the effort set gets the
  nearest level, and Freehand says so. Off (`--effort none`) turns thinking off where the model allows it.
- Go anywhere (⌘K) shows, under a session's title, the line of the conversation a search found, with the words
  marked, so sessions with similar titles can be told apart.
- The sidebar's search marks the words found in a session's matching line and keeps them in view in a long line,
  instead of leaving them behind the ellipsis.

### Fixed
- Session listings and forks accept wrapped and bare-list transcripts. Malformed transcript entries, non-string
  text parts and context-only messages no longer crash untitled-session fallback titles or hide other sessions (#192).
- Session metadata, messages and titles are saved atomically. Moving a session to Trash holds its lock throughout
  the move; garbage collection keeps traces for restorable Trash entries and respects retention for snapshots whose
  project folders are missing, including temporarily unmounted drives (#165).
- Undo stays available when a project contains a nested Git repository with no commit yet, without removing the
  protection against overwriting nested repositories during a restore (#168).
- Chat Completions sends tool results as strings without rewriting the transcript, avoiding HTTP 422 rejections
  from gateways that require string tool content (#99).
- MiniMax M4 receives supported reasoning efforts on its direct Chat Completions endpoints, without sending
  unsupported Off/None settings or changing gateway routing (#181).
- MiniMax-M3.1-Flash gets the reasoning effort chosen instead of always thinking at the service's default (max).
- GLM-5.4 and GLM-5.2 (Z.ai, Zhipu) get the reasoning effort chosen, as GLM-5.3 already did, instead of always
  thinking at the service's default.
- The browser's @ file suggestions list and find files with non-ASCII, quote or backslash characters by their real
  names instead of Git's escaped form.
- The browser's model picker keeps Recent and Favorites per connection: a model picked or starred on one
  connection no longer shows as recent or starred on another that lists the same model ID. Lists kept before
  still show on every connection until that connection's own list changes. Where the new-session picker lists
  other connections too, the default connection's models are named for it like every other group, and each group
  puts that connection's favorites, then its recent models, first.
- WebSocket HTTP proxy tunnels bracket IPv6 destination addresses correctly in CONNECT requests.
- MCP ignores non-object JSON diagnostics on standard output while continuing to read valid protocol replies.
- MCP tool discovery reports cyclic or incomplete pagination instead of returning duplicate or truncated tool lists.
- Persistent MCP servers use the short socket path when a Unicode home directory exceeds the Unix byte limit.
- Markdown exports close interrupted command blocks so later messages and usage totals remain readable.
- Malformed session or runtime metadata no longer prevents other saved conversations from being listed.
- Integrated terminals release both PTY descriptors if terminal setup fails before the shell starts.
- MCP reports a transport error when a server closes standard output while its process remains alive.
- Browser pull request links preserve branch names containing URL-special characters such as `#` and `%`.
- Saving a session image preserves existing attachments when earlier image files have been removed.
- Git file completion preserves filenames containing quotes, backslashes, tabs, and newlines.
- MCP HTTP calls return completed results and errors without waiting for an event stream to close.
- Headless runs (`freehand -p`, also with `-c` and `--resume`) expand slash commands that are messages
  (your own, the project's in a trusted folder, skills, `/init`, `/review`) as the terminal and web interfaces
  do, instead of sending the model the literal `/name` (#120).
- A hook that starts a background process is no longer treated as timed out: such a `pre_bash` hook no longer refuses
  the command, and other hooks no longer hold up the session for their timeout (#151).

## [0.1.2] - 2026-12-04

### Added
- HTML files render in an isolated local preview with relative assets and a source toggle. File menus offer explicit
  browser/editor actions by type, plus download, copy path, and Finder reveal on macOS.
- Experimental GitHub Copilot sign-in and model support through the optional official SDK, with device-code login
  in the terminal and browser, while Freehand retains its tool loop and editable transcript (#36).
- Custom connections pre-fill model limits from an offline, bundled models.dev catalog when choosing or typing a
  model ID. Automatic limits are saved per model; manual overrides stay intact. `freehand models --sync` also
  refreshes output limits and capabilities (#47).
- Linux x86_64 RPM desktop packages for installation with dnf on Fedora, built and published alongside AppImage and deb.
- Optional Responses processing tiers in Settings → Models, with connection defaults and per-model overrides;
  explicitly selected tiers are forwarded unchanged, while an unset tier leaves requests unchanged (#32).

### Upgrade notes
- Desktop users on 0.1.0 or 0.1.1 must install 0.1.2 manually once. Updating the standalone CLI does not update
  the desktop application or its bundled CLI. Unsigned macOS previews require manual installation.

### Fixed
- Fresh installations keep the Anthropic SDK on the supported 1.x line so API-key authentication retains
  the `x-api-key` header required by compatible endpoints.
- Chat Completions normalizes malformed and alternate image blocks on send without rewriting the transcript;
  unusable images become text notes, and explicit 422 content-schema rejections can restore a pending edit (#70).
- OpenAI-compatible Chat and Responses HTTP requests identify themselves as `freehand/<version>` instead of
  Python urllib, avoiding User-Agent-based rejections by gateways such as Cloudflare (#85).
- Undo and file restores check the full restore plan before touching files, refusing to remove or overwrite nested
  Git repositories and keeping checkpoints. Terminal and browser messages explain the blocked path, rewind previews
  disable unsafe file restores, and unrelated files can still be restored individually (#59).
- Web and desktop branch pickers show every local branch in a scrollable, searchable list, including older branches
  such as `main`, for both switching branches and choosing a new worktree base.
- Model discovery in the CLI and terminal/web pickers uses safe error messages instead of raw service responses;
  CLI discovery requests use a short timeout, while a ChatGPT sign-in refresh keeps its normal one so that a slow
  refresh is not cut short by the model-list timeout (#43, #97).
- Terminal image attachments in WSL accept Windows drive and UNC paths from drag-and-drop or pasted text,
  preserving literal backslashes and using `wslpath` for mount translation.
- Saving a new connection or changing its endpoint or credentials checks its model list in the background,
  with a short timeout, safe error details and a retryable inline result; failed checks never undo the save (#44).
- Restore the previous transcript without retrying when a gateway rejects an edit for mismatched tool calls and
  results inside a successful HTTP response.
- Anthropic sessions convert path-based image blocks to API-ready images on send, including inside tool results;
  unreadable or unsupported files become text notes without rewriting the transcript. Image recovery also handles 422.
- `max_turns` applies per run or user message instead of across the whole session, so long-running headless sessions
  can keep resuming without exhausting a lifetime limit. Session turn numbers and usage totals stay cumulative (#37).
- Web and desktop model pickers filter recent and favorite models by the conversation's connection. Switching
  connections clears stale model lists and unsent model picks without changing existing conversations' endpoints.
- The macOS desktop app uses the system CA file by default, so OpenRouter model lists and ChatGPT sign-in no longer
  require a Homebrew certificate file (#69).
- The READMEs list the deb and rpm Linux installers next to the AppImage, matching what releases publish.
- Desktop updates explicitly discover preview/stable releases, retain postponed downloads, and validate macOS updates
  before stopping the local service. Unsigned Mac previews offer the matching official installer instead.
- Desktop publishing joins all native builds into one verified release draft with both Mac architectures in the update
  manifest, Linux AppImage/deb/RPM entries and desktop checksums, without overwriting existing releases.
- After a desktop update, a busy older background service is replaced automatically once idle, preserving drafts
  and the selected conversation instead of silently continuing to run the old build (#45).
- Make `freehand gc` clean up sessions by time spent in Trash. Legacy entries use their modification time (#116).
- Copilot's Auto model and models without reasoning-effort support no longer fail when a reasoning level is set.
- Copilot streaming now marks completed output items, so the live connectivity check recognizes successful turns.
- Copilot tool turns no longer intermittently fail in the terminal after a successful response when the SDK's
  one-turn limit notification arrives before Freehand finishes handing off the tools (#86).

### Documentation
- Credit pi-mono (MIT, Earendil Inc.) for the context compaction that `src/freehand/runtime/compaction.py` adapts from
  it, in `THIRD_PARTY_NOTICES.md` and the file header.
- The READMEs now say that automatic compaction is optional and off by default, and how to turn it on.

## [0.1.1] - 2026-12-03

### Added
- README translations in Japanese, Korean, French and Spanish, next to the existing Simplified Chinese one. The English
  README remains the reference.
- PyPI package `freehand-ai` installation instructions and badge in the READMEs.

### Changed
- Fake API servers used by offline tests close promptly instead of waiting for the default half-second server poll.
- CI separates cross-platform core tests from sharded browser tests, gives documentation-only changes a quick path,
  reports one required result, and avoids rerunning the full suite during desktop packaging.

### Fixed
- Linux deb packaging supplies the required project homepage and maintainer metadata.
- Updating the background server tolerates an incomplete HTTP response from the exiting older process.
- Office attachments (`.docx`, `.xlsx`, `.pptx`) are no longer mistaken for text files; the desktop app sends their
  local file references. Failed or unsupported attachments stay visible and must be removed or reattached before
  sending.
- macOS CI preserves Chrome's application bundle and verifies renderer startup before running browser tests.
- CI routes imported and renamed browser fixtures to jobs with Chrome and math fonts, and diagnoses stalled tests.
- Terminal `/theme auto` follows appearance notifications where supported, and running it again rechecks the background.
  Theme changes repaint the conversation without losing the input draft or scroll position.
- Web settings now apply notification preference updates as soon as saving completes, even if Settings is closed before
  the request finishes.

## [0.1.0] - 2026-12-01

The first public release.

### Added
- An agent harness that leaves the decisions to the model: a runtime description of about 200 words, one `bash` tool
  whose timeout the model sets, and a transcript (`transcript.json`) the model edits to manage its own context. The
  model sees its context size, tokens, cost and elapsed time after every turn.
- Providers: ChatGPT sign-in (Plus or Pro), OpenAI, Anthropic, and OpenAI-compatible services and gateways, with
  presets for OpenRouter, Gemini, DeepSeek, Kimi, Qwen, Z.ai, MiniMax, xAI, Groq and Mistral; `freehand check` tests
  any of them.
- A terminal interface: streaming Markdown, interrupt and steering, sessions and resume, per-turn undo, model
  switching, cost and context display, and HTML export.
- Headless runs (`freehand -p`) with activity on stderr and the final summary on stdout.
- `freehand web`: the same sessions in a browser, with a workbench for files, changes, Git, worktrees, a terminal,
  bundled model brand icons, streamed reply images, and a web preview.
- A beta desktop app (Electron, identifier `com.microsoft.freehand`) around the browser interface, built from source
  (macOS Apple Silicon/Intel and Linux x64; Node 22.12 or later; native Windows coming soon).
- Skills, your own slash commands, `freehand mcp` for MCP servers reached from bash, and a `pre_bash` hook that can
  refuse a command.
- Folder trust: `AGENTS.md`, `CLAUDE.md` and project skills are loaded only in a folder you have trusted.
- Progress updates (on by default in interactive sessions, off in headless runs), optional fixed-threshold context
  compaction and optional next-question suggestions (off by default).
- Installation from GitHub source via `install.sh` and `freehand update` while PyPI publication is pending.
- English and Simplified Chinese READMEs (`README.md`, `README.zh-CN.md`) and third-party license notices
  (`THIRD_PARTY_NOTICES.md`).

### Security
- Freehand has no sandbox and no approval prompt: commands run with your permissions. See the
  [security model](docs/security.md), and [docs/container.md](docs/container.md) to run it in a container.
- Shared macOS/Linux tests, browser tests, Python 3.9 runtime checks, install checks, pinned workflow actions and
  desktop dependency audits gate PyPI and desktop releases.
