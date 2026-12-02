# Releases (Git)

Built in (`app_mode(areas=true)` lists the `scm` area, named Releases): a project's versions released to GitHub
through GitHub's web API, with no Git on the computer (the owner, 2026-11-28: "the git page becomes a way to bump
versions only not track progress"). The project folder is a checked-out branch; GitHub's releases are the main
line ("Essentially we can treat the file share as a checked out branch. And we need to know when rebase is
needed"). The project's `base` is the release it was last released from or rebased onto (`.sab/project.json`
`version` and `base`).

The rail shows Releases only while the open project is connected (`app_mode(areas=true)`: `shown`, `when`; an
open project not connected has `action` Connect to releases); `app_navigate(to="releases")` goes there always.
A rebase's versions (and its `.sab/backup/` copy) are pinned in `.sab/pinned.json` until the next release. A
release opened as a copy refuses every write into it while it is open: "This is a copy of 1.2.0; Copy into a
new project to change it." (409).

## Signing in
- Signing in and out is the user's own (a token or Sign in with GitHub, on the Releases page).
  You cannot. `github_status` says who is signed in (never the token); `github_repositories` lists repositories.

## Releases (`releases_`)
- `releases_status(remote?, look?, check?)`: the open project's repository, base, the releases newest first (each
  one's notes and files changed with line counts), the unreleased changes since the base, `behind` (a newer
  release: "Behind 1.4.0: rebase needed", the files it changed, `overlap`: the ones you changed too), the next
  numbers, `checking` (Check for new releases). `look=true` looks for new releases now (at most once a minute);
  `check=false` turns the look off (waits for Allow).
- `releases_connect(repository | create)`: point the project at a repository, or a new private one; empty: none.
  No file moves. Waits for Allow.
- `releases_release(notes, bump?)`: History's one release (2026-12-02: the Releases page has no button of its
  own): the version recorded in the project and its history and, when connected, the whole project as one commit
  "Release 1.3.0: <notes>", tagged v1.3.0, a GitHub Release. `bump`: patch, minor or major (the first: major 1.0.0 or minor 0.1.0). What never goes:
  .gitignore's files, `.sab/data/`, `.sab/guard/`, `.sab/pinned.json`, `.sab/.gitignore`, `.sab/versions/`, `.sab/presence/`,
  `.sab/backup/`, `sandbox/`, `.venv/`,
  `local/`, files over 50 MB. Refused while behind ("Rebase onto 1.4.0 first"), while a conflict waits, or when a
  file looks like it holds a secret (it names the file). Waits for Allow.
- `releases_rebase(dry_run?, anyway?)`: the newer release's changes into the open project's folder, file by file:
  taken (only they changed it), kept (only you), merged (both, by lines), conflict (yours kept, theirs beside it as
  `<name>.theirs`). Every file it touches keeps the bytes it had in `.sab/versions/` (the project guard's; none
  is said as changed outside the app); only what the guard does not keep (`.sab/`, `builds/`, a data file, over
  5 MB) is copied to `.sab/backup/<date>/` (`backup`, else none). `dry_run=true` lists each
  file and writes nothing: run it first and tell the user. Someone else with the project open (never this app's own presence): refused unless
  `anyway`. `releases_rebase(path, keep=theirs|mine)` ends a conflict.
- `releases_diff(path, version?, conflict?)`: unified text: a release against the one before, the base against
  here (no version), or a conflict's yours against theirs.
- `releases_open(version)`: a released version as a read-only copy (the state folder's `releases/`), opened as the
  project; the working project is never written. `releases_copy(version, name?)`: into a new project.

The app looks for new releases by itself (a project opened, a window to the front, every 10 minutes; one
conditional request; signed in and switched on only). It never writes the project: a new release is said once,
and the project is behind until the user rebases.

## GitHub's sign-in and repositories
- `github_status`: who is signed in (never the token), whether Sign in with GitHub works, the token's steps.
- `github_repositories`: the repositories `releases_connect` can point a project at.
- A team held in a GitHub repository went (the owner, 2026-11-29: "Remove it"): a team is a team folder on a
  file share (guide topic library); the old pull and push commands, called, say so in one sentence.

The Source Control page's commands went (2026-11-28): each old name, called, says its Releases way.
