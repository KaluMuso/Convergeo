<#
.SYNOPSIS
  Push a PR's database migrations to STAGING (never prod) and unblock its Review verdict check.

.DESCRIPTION
  push-staging.ps1 <PR#>
    1. Fetches the PR head into a temporary git worktree (your checkout is not touched).
    2. Links the worktree to the STAGING project (iyasmrmbcrvlfxpzescb) and refuses anything else.
    3. Copies in migration files that staging already has but the PR branch lacks (found in any
       branch/commit of this repo), so `db push` is not blocked by "remote versions not found locally".
    4. Shows `supabase migration list` and `supabase db push --dry-run`, then asks Y/N.
    5. On Y: `supabase db push`, then re-checks the PR head is still the one you reviewed, then
       `gh pr edit <PR#> --add-label staging-pushed` and re-runs the latest completed "Review
       verdict" run. The worktree is removed afterwards (also on failure or N).
    If nothing is pending it does NOT label on its own: it lists the PR's migration files, says
    that only version numbers were compared (not file content), and asks first.

  Runs under YOUR gh login (so the label counts as King's; a GitHub App token would be ignored by
  the gate). Needs: git, gh (logged in), supabase CLI (logged in: `supabase login`).
  The staging DB password is read from $env:SUPABASE_DB_PASSWORD or asked once (hidden).
  Prod project ref is hard-refused. Run it from inside your Convergeo clone.

.EXAMPLE
  pwsh scripts/ops/push-staging.ps1 1820
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true, Position = 0)][int]$PrNumber
)

# Windows' built-in PowerShell is 5.1 and cannot run this script. Say so plainly, before doing anything.
if ($PSVersionTable.PSVersion.Major -lt 7) {
  Write-Host ''
  Write-Host "This script needs PowerShell 7 or newer; this window is PowerShell $($PSVersionTable.PSVersion)." -ForegroundColor Red
  Write-Host 'Install it once:   winget install --id Microsoft.PowerShell'
  Write-Host 'Then open "PowerShell 7" (or run: pwsh) and run the same command again.'
  Write-Host 'Nothing was pushed or labelled.'
  exit 1
}

# Read the Supabase CLI's table (it may use the box-drawing character) as UTF-8.
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false

$ErrorActionPreference = 'Stop'
$Repo        = 'KaluMuso/Convergeo'
$StagingRef  = 'iyasmrmbcrvlfxpzescb'
$ProdRef     = 'dpadrlxukcjbewpqympu'
$Label       = 'staging-pushed'
$Workflow    = 'review-verdict.yml'
# `supabase migration list` draws a table with | or the box-drawing character U+2502 between cells (some versions add an outer border or
# wrap versions in backticks). Cells are split on this pattern; positions come from the header row.
$CellSplitPattern = '[|\u2502]'

function Fail([string]$msg) { throw $msg }

# Run a native command, fail on non-zero exit, return its output lines.
function Invoke-Native {
  param([string]$Exe, [string[]]$Arguments, [switch]$Quiet)
  $out = & $Exe @Arguments 2>&1 | ForEach-Object { "$_" }
  if ($LASTEXITCODE -ne 0) {
    $out | ForEach-Object { Write-Host $_ }
    Fail "$Exe $($Arguments -join ' ') failed (exit $LASTEXITCODE)"
  }
  if (-not $Quiet) { $out | ForEach-Object { Write-Host $_ } }
  return $out
}

# Run a native command with its output going straight to the console (not captured), so a
# prompt that does not end in a newline is visible. Fails on a non-zero exit.
function Invoke-Live {
  param([string]$Exe, [string[]]$Arguments)
  & $Exe @Arguments
  if ($LASTEXITCODE -ne 0) { Fail "$Exe $($Arguments -join ' ') failed (exit $LASTEXITCODE)" }
}

# Fail unless the PR is still open and still at the head that was reviewed.
function Assert-PrHeadUnchanged {
  param([int]$Number, [string]$ExpectedOid)
  $now = (Invoke-Native gh @('pr', 'view', "$Number", '--repo', $Repo, '--json', 'state,headRefOid') -Quiet) -join "`n" | ConvertFrom-Json
  if ($now.state -ne 'OPEN') { Fail "PR #$Number is now $($now.state). Nothing was labelled." }
  if ($now.headRefOid -ne $ExpectedOid) {
    Fail "PR #$Number moved from $($ExpectedOid.Substring(0,8)) to $($now.headRefOid.Substring(0,8)) while this ran. Nothing was labelled; review the new commit and run this again."
  }
}

foreach ($tool in 'git', 'gh', 'supabase') {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { Fail "'$tool' is not on PATH." }
}
$null = Invoke-Native gh @('auth', 'status') -Quiet

$root = (Invoke-Native git @('rev-parse', '--show-toplevel') -Quiet | Select-Object -First 1)
Set-Location $root

# ---- PR info --------------------------------------------------------------------------------
$pr = (Invoke-Native gh @('pr', 'view', "$PrNumber", '--repo', $Repo, '--json',
      'number,state,headRefName,headRefOid,isCrossRepository,title') -Quiet) -join "`n" | ConvertFrom-Json
if ($pr.state -ne 'OPEN') { Fail "PR #$PrNumber is $($pr.state), not OPEN." }
if ($pr.isCrossRepository) { Fail "PR #$PrNumber is from a fork: refusing to run its migrations." }
Write-Host "PR #$PrNumber '$($pr.title)' on $($pr.headRefName) @ $($pr.headRefOid.Substring(0,8))"

# ---- DB password (never printed, never stored) ------------------------------------------------
if (-not $env:SUPABASE_DB_PASSWORD) {
  $sec = Read-Host 'Staging database password' -AsSecureString
  $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
  try { $env:SUPABASE_DB_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
  finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

$wt = Join-Path ([IO.Path]::GetTempPath()) ("push-staging-pr$PrNumber-" + [Guid]::NewGuid().ToString('N').Substring(0, 8))
$worktreeCreated = $false
try {
  Write-Host "`n[1/5] Fetching the PR into a temporary worktree: $wt"
  $null = Invoke-Native git @('fetch', 'origin', '--prune', '--quiet') -Quiet
  $null = Invoke-Native git @('fetch', 'origin', "pull/$PrNumber/head", '--quiet') -Quiet
  $null = Invoke-Native git @('worktree', 'add', '--detach', $wt, 'FETCH_HEAD') -Quiet
  $worktreeCreated = $true
  $head = (Invoke-Native git @('-C', $wt, 'rev-parse', 'HEAD') -Quiet | Select-Object -First 1)
  if ($head -ne $pr.headRefOid) { Fail "Fetched head $head does not match the PR head $($pr.headRefOid). Try again." }

  Write-Host "`n[2/5] Linking the worktree to STAGING ($StagingRef)"
  Set-Location $wt
  $null = Invoke-Native supabase @('link', '--project-ref', $StagingRef) -Quiet
  $linked = (Get-Content (Join-Path $wt 'supabase/.temp/project-ref') -Raw).Trim()
  if ($linked -eq $ProdRef) { Fail 'Linked project is PROD. Refusing.' }
  if ($linked -ne $StagingRef) { Fail "Linked project '$linked' is not staging ($StagingRef). Refusing." }

  # Parse `supabase migration list`: rows "  <local> | <remote> | <time>"
  function Get-MigrationRows {
    $lines = @(Invoke-Native supabase @('migration', 'list', '--linked') -Quiet)
    $trim = [char[]]@(' ', '`', "`t", "`r")
    $headerAt = -1; $li = -1; $ri = -1
    for ($i = 0; $i -lt $lines.Count -and $headerAt -lt 0; $i++) {
      if ($lines[$i] -match 'Local' -and $lines[$i] -match 'Remote') {
        $cells = @($lines[$i] -split $CellSplitPattern | ForEach-Object { $_.Trim($trim).ToLowerInvariant() })
        $li = [array]::IndexOf($cells, 'local'); $ri = [array]::IndexOf($cells, 'remote')
        if ($li -ge 0 -and $ri -ge 0) { $headerAt = $i }
      }
    }
    if ($headerAt -lt 0) { Fail 'Could not find the Local | Remote header in `supabase migration list`. Nothing was pushed or labelled.' }
    $parsed = @(for ($i = $headerAt + 1; $i -lt $lines.Count; $i++) {
      $line = $lines[$i]
      if ($line -notmatch '\d{14}') { continue }
      $cells = @($line -split $CellSplitPattern | ForEach-Object { $_.Trim($trim) })
      if ($cells.Count -le [Math]::Max($li, $ri)) { Fail "Unreadable migration row: '$line'. Nothing was pushed or labelled." }
      foreach ($c in @($cells[$li], $cells[$ri])) {
        if ($c -ne '' -and $c -notmatch '^\d{14}$') { Fail "Unreadable migration row: '$line'. Nothing was pushed or labelled." }
      }
      [pscustomobject]@{ Local = $(if ($cells[$li]) { $cells[$li] } else { $null }); Remote = $(if ($cells[$ri]) { $cells[$ri] } else { $null }) }
    })
    # Unrecognised output must never read as "everything is already on staging".
    if ($parsed.Count -eq 0) { Fail 'No migration rows found in `supabase migration list`. Nothing was pushed or labelled.' }
    return $parsed
  }

  # Every migration file this PR adds or changes must be listed on staging (Remote column).
  function Assert-PrMigrationsOnStaging {
    param([string[]]$Files)
    $remote = @(Get-MigrationRows | Where-Object { $_.Remote } | ForEach-Object { $_.Remote })
    $missing = @()
    foreach ($f in $Files) {
      $name = ($f -split '/')[-1]
      if ($name -match '^(\d{14})_') { $version = $Matches[1] }
      else { Fail "Migration file '$f' does not start with a 14-digit version. Nothing was labelled." }
      if ($remote -notcontains $version) { $missing += $version }
    }
    if ($missing) { Fail "These migration versions from this PR are NOT on staging: $($missing -join ', '). Nothing was labelled." }
  }

  Write-Host "`n[3/5] Looking for migrations that exist on staging but not in this branch"
  $rows = @(Get-MigrationRows)
  $remoteOnly = @($rows | Where-Object { -not $_.Local -and $_.Remote } | ForEach-Object { $_.Remote })
  foreach ($v in $remoteOnly) {
    $c = (Invoke-Native git @('-C', $wt, 'log', '--all', '--diff-filter=A', '--format=%H', '-n', '1',
          '--', "supabase/migrations/${v}_*") -Quiet | Select-Object -First 1)
    if (-not $c) { Fail "Staging has migration $v but no commit in this repo adds it. Fetch the branch that has it, or repair staging's history, then re-run." }
    $path = Invoke-Native git @('-C', $wt, 'ls-tree', '-r', '--name-only', $c, 'supabase/migrations/') -Quiet |
            Where-Object { $_ -like "supabase/migrations/${v}_*" } | Select-Object -First 1
    if (-not $path) { Fail "Could not locate the file for $v in commit $c." }
    $content = (Invoke-Native git @('-C', $wt, 'show', "${c}:$path") -Quiet) -join "`n"
    [IO.File]::WriteAllText((Join-Path $wt $path), $content + "`n", (New-Object Text.UTF8Encoding $false))
    Write-Host "  copied $path (from $($c.Substring(0,8)))"
  }
  if (-not $remoteOnly) { Write-Host '  none needed.' }

  Write-Host "`n[4/5] Migration status (Local | Remote). Rows with only a Local value will be pushed:"
  $null = Invoke-Native supabase @('migration', 'list', '--linked')
  $rows = @(Get-MigrationRows)
  $pending = @($rows | Where-Object { $_.Local -and -not $_.Remote } | ForEach-Object { $_.Local })
  # Migration files this PR adds or changes (against master), for the summary and the checks below.
  $prFiles = @(Invoke-Native git @('-C', $wt, 'diff', '--name-only', '--diff-filter=AM', 'origin/master...HEAD', '--', 'supabase/migrations') -Quiet |
               Where-Object { $_ })
  if (-not $pending) {
    Write-Host "`nNothing to push: every migration version in this branch is already on staging."
    Write-Host 'Only version numbers were compared, not file content. This PR adds or changes:'
    if ($prFiles) { $prFiles | ForEach-Object { Write-Host "  $_" } } else { Write-Host '  (no migration files)' }
    Assert-PrMigrationsOnStaging -Files $prFiles
    $answer = Read-Host "Add the '$Label' label to PR #$PrNumber without pushing anything? (Y/N)"
    if ($answer -notmatch '^(y|yes)$') { Write-Host 'Cancelled. Nothing was pushed or labelled.'; return }
  } else {
    $maxRemote = ($rows | Where-Object { $_.Remote } | ForEach-Object { $_.Remote } | Sort-Object | Select-Object -Last 1)
    $pushArgs = @('db', 'push', '--linked')
    if ($maxRemote -and ($pending | Where-Object { $_ -lt $maxRemote })) {
      Write-Host "Note: a pending migration is older than the newest one on staging; using --include-all."
      $pushArgs += '--include-all'
    }
    Write-Host "`nDry run: supabase $($pushArgs -join ' ') --dry-run"
    $null = Invoke-Native supabase ($pushArgs + '--dry-run')

    Write-Host "`nSTAGING project $StagingRef will receive: $($pending -join ', ')"
    $answer = Read-Host "Push these to STAGING and label PR #$PrNumber '$Label'? (Y/N)"
    if ($answer -notmatch '^(y|yes)$') { Write-Host 'Cancelled. Nothing was pushed.'; return }

    Write-Host "`n[5/5] Pushing to staging"
    # --yes: you just confirmed above, and the CLI's own prompt would otherwise be swallowed
    # by output capture and look like a hang. Output is streamed live.
    Invoke-Live supabase ($pushArgs + '--yes')
    Assert-PrMigrationsOnStaging -Files $prFiles
  }

  Assert-PrHeadUnchanged -Number $PrNumber -ExpectedOid $pr.headRefOid
  Write-Host "`nLabelling PR #$PrNumber '$Label'"
  $null = Invoke-Native gh @('pr', 'edit', "$PrNumber", '--repo', $Repo, '--add-label', $Label) -Quiet

  Write-Host 'Re-running the latest completed Review verdict run'
  Start-Sleep -Seconds 5
  $runs = (Invoke-Native gh @('run', 'list', '--repo', $Repo, '--workflow', $Workflow,
           '--branch', $pr.headRefName, '--limit', '5', '--json', 'databaseId,status') -Quiet) -join "`n" | ConvertFrom-Json
  $done = @($runs | Where-Object { $_.status -eq 'completed' })[0]
  if ($done) {
    try { $null = Invoke-Native gh @('run', 'rerun', "$($done.databaseId)", '--repo', $Repo) -Quiet; Write-Host "  re-ran run $($done.databaseId)" }
    catch { Write-Warning "Could not re-run (the label event already starts a fresh run): $_" }
  } else {
    Write-Host '  no completed run yet; the label event already started one.'
  }
  Write-Host "`nDone. PR #$PrNumber is labelled and staging is up to date. Prod was not touched."
}
finally {
  Set-Location $root
  Remove-Item Env:\SUPABASE_DB_PASSWORD -ErrorAction SilentlyContinue
  if ($worktreeCreated) {
    & git worktree remove --force $wt 2>&1 | Out-Null
    if (Test-Path $wt) { Remove-Item -Recurse -Force $wt -ErrorAction SilentlyContinue }
    & git worktree prune 2>&1 | Out-Null
    Write-Host 'Temporary worktree removed.'
  }
}
