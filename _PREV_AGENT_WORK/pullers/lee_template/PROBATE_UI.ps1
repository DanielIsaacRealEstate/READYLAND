<#  ============================================================================
    PROBATE_UI.ps1 -- READY LAND BUYERS / Lee County Probate.

    PRESENTATION ONLY. The search, the FILED filter, the documents and the
    resume all stay in lee_matrix_pull.py (the engine), which this calls with
    arguments. Nothing is duplicated here.

    Engine exit codes this renders:
        0   complete
        2   sign-in refused by the county site (Akamai cooldown)
        3   the search page did not come back cleanly
        4   stopped early; re-run the same dates to continue
      other  the pull never ran; NOT a search result (1 = never started)
    ============================================================================ #>
param([string]$DateFrom, [string]$DateTo,
      [Parameter(ValueFromRemainingArguments = $true)][string[]]$Extra)

$ErrorActionPreference = 'Continue'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
try { chcp 65001 > $null } catch {}

$Root    = $PSScriptRoot
$Engine  = Join-Path $Root 'lee_matrix_pull.py'
$Banner  = Join-Path $Root 'banner_probate.py'
$Leads   = Join-Path $Root 'leads'
$LastRun = Join-Path $Root '_last_run.json'

$GOLD='Yellow'; $DIM='DarkYellow'; $GREEN='Green'; $CYAN='Cyan'
$RED='Red'; $GREY='DarkGray'; $WHT='White'

function Rule([string]$c = $GREY)   { Write-Host ('  ' + ('─' * 70)) -ForegroundColor $c }
function BoxTop([string]$c = $DIM)  { Write-Host ('  ╭' + ('─' * 68) + '╮') -ForegroundColor $c }
function BoxEnd([string]$c = $DIM)  { Write-Host ('  ╰' + ('─' * 68) + '╯') -ForegroundColor $c }

function BoxRow([string]$label, [string]$val, [string]$c = $WHT) {
    Write-Host '  │ ' -ForegroundColor $DIM -NoNewline
    Write-Host ('{0,-12}' -f $label) -ForegroundColor $GREY -NoNewline
    $v = if ($val.Length -gt 55) { $val.Substring(0, 52) + '...' } else { $val }
    Write-Host ('{0,-55}' -f $v) -ForegroundColor $c -NoNewline
    Write-Host '│' -ForegroundColor $DIM
}

function Line([string]$txt, [string]$c = $GREY) { Write-Host ('  ' + $txt) -ForegroundColor $c }

# a real calendar date, not just 1-2 digits and a slash: 13/45/2026 must stop here
# instead of reaching the engine and coming back as a failed run.
# [string[]] matters: without the cast PowerShell binds the single-format
# overload and rejects every date, valid ones included.
[string[]]$DateFormats = @('M/d/yyyy', 'M/d/yy', 'M-d-yyyy', 'M-d-yy')
function Bad-Date([string]$s) {
    $d = [datetime]::MinValue
    $ok = [datetime]::TryParseExact($s, [string[]]$DateFormats,
                                    [Globalization.CultureInfo]::InvariantCulture,
                                    [Globalization.DateTimeStyles]::None, [ref]$d)
    return (-not $ok)
}

# --- preflight: one run at a time, and no Chrome left on the saved profile ---
# Two copies of this launcher would share one Chrome profile and one leads
# folder, and the two engines would corrupt each other. A mutex dies with this
# process, so a crashed run never leaves a stale lock behind.
$OneAtATime = New-Object -TypeName System.Threading.Mutex -ArgumentList $false, 'Local\READYLAND_LEE_PROBATE'
$Mine = $false
try { $Mine = $OneAtATime.WaitOne(0) }
catch [System.Threading.AbandonedMutexException] { $Mine = $true }
if (-not $Mine) {
    Write-Host ''
    Line 'ALREADY RUNNING - another probate puller window is open.' $GOLD
    Line 'Let it finish, or close that window, before starting a second one.' $GREY
    Write-Host ''
    Read-Host '  ENTER to close'
    exit 1
}

# A run whose window was closed mid-flight leaves Chrome running and still
# holding %LOCALAPPDATA%\LEE_PROBATE\_profile, which the next pull cannot use.
# Only OUR Chrome is matched, by that exact profile path - never the user's own.
$ProfileDir = Join-Path $env:LOCALAPPDATA 'LEE_PROBATE\_profile'
$Procs = @()
try {
    $Procs = @(Get-CimInstance Win32_Process -Filter "Name='chrome.exe' OR Name='python.exe'" -ErrorAction Stop)
} catch {}

# A pull started from a command window holds no mutex, so its Chrome would look
# exactly like a stale one. Find the engine first and never touch a live run.
$LiveEngine = @($Procs | Where-Object {
    $_.Name -eq 'python.exe' -and $_.CommandLine -and $_.CommandLine -like '*lee_matrix_pull.py*'
})
if ($LiveEngine.Count -gt 0) {
    Write-Host ''
    Line 'ALREADY RUNNING - lee_matrix_pull.py is open in another window.' $GOLD
    Line 'Let that pull finish before starting this one; nothing was closed.' $GREY
    Write-Host ''
    Read-Host '  ENTER to close'
    exit 1
}

$Stale = @($Procs | Where-Object {
    $_.Name -eq 'chrome.exe' -and $_.CommandLine -and $_.CommandLine -like "*$ProfileDir*"
})
if ($Stale.Count -gt 0) {
    Clear-Host
    Write-Host ''
    Line 'a Chrome from an earlier closed run is still holding the saved profile.' $GOLD
    Line ("{0} process(es) running on ...\LEE_PROBATE\_profile" -f $Stale.Count) $GREY
    $ans = Read-Host '  close them now? [Y/n]'
    if ($ans -eq '' -or $ans -match '^[Yy]') {
        foreach ($p in $Stale) { try { Stop-Process -Id $p.ProcessId -Force -ErrorAction Stop } catch {} }
        Start-Sleep -Milliseconds 1200
        Line 'closed - carrying on.' $GREEN
        Start-Sleep -Milliseconds 500
    } else {
        Line 'left running - this pull will probably fail. Close them and start again.' $GOLD
        Write-Host ''
        Read-Host '  ENTER to close'
        exit 1
    }
}

# --- header -----------------------------------------------------------------
Clear-Host
if (Test-Path -LiteralPath $Banner) {
    try { & python $Banner } catch {}
} else {
    Write-Host ''
    Write-Host '  READY LAND BUYERS  .  Lee County Probate' -ForegroundColor Green
    Write-Host ''
}

if (-not (Test-Path -LiteralPath $Engine)) {
    Line 'ERROR: lee_matrix_pull.py is missing from this folder.' $RED
    Read-Host '  ENTER to close'
    exit 1
}

# --- inputs -----------------------------------------------------------------
if (-not $DateFrom) { $DateFrom = ([string](Read-Host '  FROM date (mm/dd/yyyy)')).Trim() }
if (Bad-Date $DateFrom) { Line 'that is not a date -- stopping.' $GOLD; Read-Host '  ENTER to close'; exit 1 }

if (-not $DateTo) { $DateTo = ([string](Read-Host '  TO   date (mm/dd/yyyy)')).Trim() }
if (Bad-Date $DateTo) { Line 'that is not a date -- stopping.' $GOLD; Read-Host '  ENTER to close'; exit 1 }

# the engine reads mm/dd/yyyy; accept dashes here and hand it one shape
$DateFrom = $DateFrom -replace '-', '/'
$DateTo   = $DateTo   -replace '-', '/'

Write-Host ''
BoxTop $GOLD
BoxRow 'FROM'      $DateFrom $WHT
BoxRow 'TO'        $DateTo $WHT
BoxRow 'FILTER'    'status = FILED only (everything else dropped)' $GREEN
BoxRow 'DOCUMENTS' 'every docket document, saved as PDF' $WHT
BoxRow 'LEADS'     'leads\<from>_to_<to>\  (one folder per range)' $CYAN
BoxEnd $GOLD
Write-Host ''
Line 'working - live progress below. Leave this window open.' $GREY
Rule $DIM
Write-Host ''

# --- run --------------------------------------------------------------------
if (Test-Path -LiteralPath $LastRun) { Remove-Item -LiteralPath $LastRun -Force -ErrorAction SilentlyContinue }
$t0 = Get-Date
$pyArgs = @('--from', $DateFrom, '--to', $DateTo, '--out', $Root, '--show')
if ($Extra) { $pyArgs += $Extra }
# $LASTEXITCODE still holds 0 from the banner's python call, so clear it first:
# a python that never starts must NOT be able to read as a completed run.
$LASTEXITCODE = $null
& python $Engine @pyArgs
$rc = $LASTEXITCODE
if ($null -eq $rc) { $rc = 1 }
$secs = [int]((Get-Date) - $t0).TotalSeconds

# --- verdict ----------------------------------------------------------------
Write-Host ''
Rule $DIM
switch ($rc) {
  0  { Write-Host '  OK  COMPLETE' -ForegroundColor $GREEN -NoNewline
       Write-Host ("   FILED probate pulled and every document saved   ({0}s)" -f $secs) -ForegroundColor $GREY }
  2  { Write-Host '  !!  SIGN-IN REFUSED' -ForegroundColor $GOLD -NoNewline
       Write-Host '   the county site blocked the automated login' -ForegroundColor $GREY
       Line 'Nothing was searched. Wait 10-15 minutes and run it again.' $WHT
       Line 'If a Chrome window is open, click "Log in" in it once - the puller waits.' $GREY }
  3  { Write-Host '  !!  NO SEARCH PAGE' -ForegroundColor $GOLD -NoNewline
       Write-Host '   the results grid did not come back cleanly' -ForegroundColor $GREY
       Line 'This is NOT "no probate cases". Run it again in a few minutes.' $WHT }
  4  { Write-Host '  !!  INCOMPLETE' -ForegroundColor $GOLD -NoNewline
       Write-Host '   the run stopped before every FILED case was pulled' -ForegroundColor $GREY
       Line 'What was saved is good. Run the SAME dates again and it continues' $WHT
       Line 'from where it stopped - finished cases and PDFs are not re-fetched.' $GREY }
  default { Write-Host '  XX  DID NOT COMPLETE' -ForegroundColor $RED -NoNewline
            Write-Host ("   (code {0})" -f $rc) -ForegroundColor $GREY
            Line 'This is NOT a search result. Read the messages above.' $WHT }
}

# --- what landed on disk ----------------------------------------------------
if (Test-Path -LiteralPath $LastRun) {
    try {
        $j = Get-Content -LiteralPath $LastRun -Raw | ConvertFrom-Json
        $Folder = $Leads
        if ("$($j.folder)" -ne '') { $Folder = "$($j.folder)" }
        $docs = 0
        if (Test-Path -LiteralPath $Folder) {
            $docs = @(Get-ChildItem -LiteralPath $Folder -Recurse -File -Filter *.pdf -ErrorAction SilentlyContinue).Count
        }
        $Shown = $Folder
        if ($Shown.StartsWith($Root, 'OrdinalIgnoreCase')) { $Shown = $Shown.Substring($Root.Length).TrimStart('\') }
        Write-Host ''
        BoxTop $DIM
        BoxRow 'RANGE'     ("{0} -> {1}" -f $j.from, $j.to) $WHT
        $Kept = "{0} case(s) kept" -f $j.cases
        $Col  = $GREEN
        if ("$($j.wanted)" -ne '') { $Kept = "{0} of {1} FILED case(s) done" -f $j.cases, $j.wanted }
        if ("$($j.complete)" -eq 'False') { $Col = $GOLD }
        BoxRow 'FILED ONLY' $Kept $Col
        if ("$($j.missing)" -ne '' -and [int]$j.missing -gt 0) {
            BoxRow 'STILL TO GO' ("{0} case(s), {1} document(s) - re-run the same dates" -f $j.missing, $j.failed_docs) $CYAN
        }
        BoxRow 'DOCUMENTS' ("{0} PDF(s) in this range's folder" -f $docs) $(if ($docs) { $GREEN } else { $GREY })
        BoxRow 'FOLDER'    $Shown $GREY
        BoxEnd $DIM
    } catch {}
}

Write-Host ''
Line 'Only cases whose status is FILED are kept. Disposed, Reclosed and' $GREY
Line 'Non-SRS cases never reach the leads folder.' $GREY
Write-Host ''
Read-Host '  ENTER to close'
exit $rc
