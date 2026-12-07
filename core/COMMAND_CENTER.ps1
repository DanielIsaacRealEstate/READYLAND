<#  ============================================================================
    COMMAND_CENTER.ps1 -- READY LAND BUYERS / READYLAND COMMAND CENTER

    Console menu over every engine in READYLAND\engines\<id>\manifest.json.
    County -> source -> search mode -> inputs -> run (live progress) -> verdict.
    The pulling itself lives in the engines; the shared work (job files, name
    variations, master sheet, summaries, call list) lives in core\launch.py.

    Engine exit codes rendered here (see ENGINE_CONTRACT.md):
      0 complete | 2 sign-in refused / bot wall | 3 search page not usable
      4 partial - Resume finishes it | 5 geo-blocked (set proxy) | 6 login file missing
    ============================================================================ #>
$ErrorActionPreference = 'Continue'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
try { chcp 65001 > $null } catch {}
try { $Host.UI.RawUI.WindowTitle = 'READY LAND BUYERS  -  COMMAND CENTER' } catch {}
try { if ($Host.UI.RawUI.BufferSize.Width -lt 120) { $Host.UI.RawUI.BufferSize = New-Object Management.Automation.Host.Size(130, 3000) } } catch {}

$Core   = $PSScriptRoot
$Root   = Split-Path $Core -Parent
$Banner = Join-Path $Core 'banner.py'
$Runs   = Join-Path $Root 'runs'
$env:PYTHONIOENCODING = 'utf-8'

$GOLD='Yellow'; $DIM='DarkYellow'; $GREEN='Green'; $CYAN='Cyan'
$RED='Red'; $GREY='DarkGray'; $WHT='White'; $MAG='Magenta'

function Rule([string]$c = $GREY)   { Write-Host ('  ' + ([string][char]0x2500 * 76)) -ForegroundColor $c }
function BoxTop([string]$c = $DIM)  { Write-Host ('  ' + [char]0x256D + ([string][char]0x2500 * 74) + [char]0x256E) -ForegroundColor $c }
function BoxEnd([string]$c = $DIM)  { Write-Host ('  ' + [char]0x2570 + ([string][char]0x2500 * 74) + [char]0x256F) -ForegroundColor $c }
function BoxRow([string]$label, [string]$val, [string]$c = $WHT) {
    Write-Host ('  ' + [char]0x2502 + ' ') -ForegroundColor $DIM -NoNewline
    Write-Host ('{0,-14}' -f $label) -ForegroundColor $GREY -NoNewline
    $v = if ($val.Length -gt 58) { $val.Substring(0, 55) + '...' } else { $val }
    Write-Host ('{0,-58}' -f $v) -ForegroundColor $c -NoNewline
    Write-Host ([char]0x2502) -ForegroundColor $DIM
}
function Line([string]$txt, [string]$c = $GREY) { Write-Host ('  ' + $txt) -ForegroundColor $c }
function Key([string]$k, [string]$label, [string]$note = '', [string]$c = $WHT) {
    Write-Host '   [' -ForegroundColor $DIM -NoNewline
    Write-Host $k -ForegroundColor $GOLD -NoNewline
    Write-Host '] ' -ForegroundColor $DIM -NoNewline
    # Pad to 34, but never let a long label run into its note.
    $w = [Math]::Max(34, $label.Length + 2)
    Write-Host ($label.PadRight($w)) -ForegroundColor $c -NoNewline
    Write-Host $note -ForegroundColor $GREY
}
function Pause-Menu { Write-Host ''; [void](Read-Host '  ENTER for the menu') }
function Ask([string]$q) { return ([string](Read-Host ('  ' + $q))).Trim() }

function Py { param([Parameter(ValueFromRemainingArguments = $true)][string[]]$a)
    Push-Location $Root; try { & python @a } finally { Pop-Location } }

[string[]]$DateFormats = @('M/d/yyyy', 'M/d/yy', 'M-d-yyyy', 'M-d-yy', 'yyyy-M-d')
function Parse-Date([string]$s) {
    $d = [datetime]::MinValue
    if ([datetime]::TryParseExact($s, [string[]]$DateFormats, [Globalization.CultureInfo]::InvariantCulture,
                                  [Globalization.DateTimeStyles]::None, [ref]$d)) { return $d.ToString('MM/dd/yyyy') }
    return $null
}

# --- one window at a time --------------------------------------------------
$Mutex = New-Object System.Threading.Mutex($false, 'Local\READYLAND_COMMAND_CENTER')
$Mine = $false
try { $Mine = $Mutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $Mine = $true }
if (-not $Mine) {
    Write-Host ''; Line 'ALREADY RUNNING - another COMMAND CENTER window is open.' $GOLD
    Line 'Use that window, or close it first.' $GREY; Write-Host ''
    [void](Read-Host '  ENTER to close'); exit 1
}

# --- data helpers ------------------------------------------------------------
function Load-Engines {
    $raw = Py -m core.launch engines 2>$null
    try { return @(($raw -join "`n") | ConvertFrom-Json) } catch { return @() }
}
function Load-Stats {
    $raw = Py -m core.launch stats 2>$null
    try { return (($raw -join "`n") | ConvertFrom-Json) } catch { return $null }
}

$Modules = [ordered]@{
    '1' = @{ id = 'probate';          label = 'PROBATE / COURT CASES';     note = 'probate, summary admin, guardianship, civil' }
    '2' = @{ id = 'official_records'; label = 'OFFICIAL RECORDS';          note = 'deeds, lis pendens, liens by doc type' }
    '3' = @{ id = 'tax_delinquent';   label = 'TAX DELINQUENT';            note = 'owner/parcel + payment history, long payer stopped' }
    '4' = @{ id = 'tax_deed';         label = 'TAX DEED / FORECLOSURE';    note = 'realtdm / realforeclose case lists' }
    '5' = @{ id = 'skip_trace';       label = 'SKIP TRACE FROM COURT DOCS';note = 'phones, emails, addresses from filings' }
    '6' = @{ id = 'listings';         label = 'LISTINGS (stale / price cut / comps)'; note = 'Zillow, LandWatch, owner + flood'; src = @('ZILLOW_LAND', 'LISTINGS_STALE') }
    '7' = @{ id = 'buyers';           label = 'BUYERS (who buys lots)';    note = 'builders and permit activity'; src = @('BUYERS') }
    '8' = @{ id = 'money';            label = 'DEAL MONEY (what to chase)';  note = 'price every lead, fee per deal, cash plan'; src = @('MONEY_PLAN') }
    '9' = @{ id = 'other';            label = 'OTHER ENGINES';             note = 'anything not filed under a group above' }
}

# Which engines belong to a menu group. Every installed engine lands in exactly one
# group, so nothing is invisible from the menu (module 'other' used to be).
function Select-Group($engines, $mod) {
    $all = @($engines | Where-Object { $_ })
    if ($mod.src) { return @($all | Where-Object { $mod.src -contains $_.source }) }
    if ($mod.id -eq 'other') {
        $grouped = @('probate', 'official_records', 'tax_delinquent', 'tax_deed', 'skip_trace')
        $srcs = @('ZILLOW_LAND', 'LISTINGS_STALE', 'BUYERS', 'MONEY_PLAN')
        return @($all | Where-Object { $grouped -notcontains $_.module -and $srcs -notcontains $_.source })
    }
    return @($all | Where-Object { $_.module -eq $mod.id })
}

function Header([string]$sub = '') {
    Clear-Host
    if (Test-Path -LiteralPath $Banner) { try { & python $Banner $sub } catch {} }
    else { Write-Host ''; Write-Host '  READY LAND BUYERS  .  COMMAND CENTER' -ForegroundColor Green; Write-Host '' }
}

function Show-Status($engines) {
    $st = Load-Stats
    $rows = 0; $ph = 0
    if ($st) { $rows = [int]$st.rows; $ph = [int]$st.with_phones }
    $ready = @($engines | Where-Object { -not $_.broken }).Count
    Write-Host ''
    Write-Host '   MASTER ' -ForegroundColor $GREY -NoNewline
    Write-Host ("{0} leads" -f $rows) -ForegroundColor $GREEN -NoNewline
    Write-Host ("  ({0} with phones)" -f $ph) -ForegroundColor $GREY -NoNewline
    Write-Host '    ENGINES ' -ForegroundColor $GREY -NoNewline
    Write-Host ("{0} installed" -f $ready) -ForegroundColor $GREEN -NoNewline
    $last = Join-Path $Runs '_last_result.json'
    if (Test-Path $last) {
        try { $l = Get-Content $last -Raw | ConvertFrom-Json
              $c = if ($l.code -eq 0) { $GREEN } else { $GOLD }
              Write-Host '    LAST RUN ' -ForegroundColor $GREY -NoNewline
              Write-Host ("code {0}" -f $l.code) -ForegroundColor $c -NoNewline } catch {}
    }
    Write-Host ''
}

# --- input prompts driven by manifest ----------------------------------------
function Ask-Input($inp) {
    $label = if ($inp.label) { $inp.label } else { $inp.key }
    $opt = [bool]$inp.optional
    switch ($inp.type) {
        'date' {
            while ($true) {
                $v = Ask ("{0}{1}" -f $label, $(if ($opt) { '  [ENTER = none]' } else { '' }))
                if ($v -eq '' -and $opt) { return '' }
                if ($v -match '^(t|today)$') { return (Get-Date).ToString('MM/dd/yyyy') }
                if ($v -match '^-(\d+)$') { return (Get-Date).AddDays(-[int]$Matches[1]).ToString('MM/dd/yyyy') }
                $d = Parse-Date $v
                if ($d) { return $d }
                Line 'not a date - use mm/dd/yyyy, "today", or -30 for 30 days ago' $GOLD
            }
        }
        'multi' {
            $ch = @($inp.choices); $def = @($inp.default)
            Line $label $CYAN
            for ($i = 0; $i -lt $ch.Count; $i++) {
                $mark = if ($def -contains $ch[$i]) { '*' } else { ' ' }
                Write-Host ("     {0}{1,2}. {2}" -f $mark, ($i + 1), $ch[$i]) -ForegroundColor $(if ($mark -eq '*') { $GREEN } else { $WHT })
            }
            while ($true) {
                $v = Ask 'pick numbers, comma separated  [ENTER = the * ones]'
                if ($v -eq '') { return $def }
                $sel = @()
                $okAll = $true
                foreach ($p in ($v -split '[,\s]+' | Where-Object { $_ })) {
                    $n = 0
                    if ([int]::TryParse($p, [ref]$n) -and $n -ge 1 -and $n -le $ch.Count) { $sel += $ch[$n - 1] } else { $okAll = $false }
                }
                if ($okAll -and $sel.Count) { return $sel }
                Line 'use the numbers shown, e.g. 1,2' $GOLD
            }
        }
        'choice' {
            $ch = @($inp.choices)
            Line $label $CYAN
            for ($i = 0; $i -lt $ch.Count; $i++) {
                $mark = if ($inp.default -eq $ch[$i]) { '*' } else { ' ' }
                Write-Host ("     {0}{1,2}. {2}" -f $mark, ($i + 1), $ch[$i]) -ForegroundColor $(if ($mark -eq '*') { $GREEN } else { $WHT })
            }
            while ($true) {
                $v = Ask 'pick one  [ENTER = *]'
                if ($v -eq '') { if ($inp.default) { return $inp.default } else { return $ch[0] } }
                $n = 0
                if ([int]::TryParse($v, [ref]$n) -and $n -ge 1 -and $n -le $ch.Count) { return $ch[$n - 1] }
                Line 'use one of the numbers shown' $GOLD
            }
        }
        'name' {
            while ($true) {
                $v = Ask $label
                if ($v.Length -lt 3) { Line 'type at least a last and first name' $GOLD; continue }
                Write-Host ''
                Line 'Searches that will run (name variations):' $CYAN
                $vs = Py -m core.launch variants $v
                foreach ($x in $vs) { Line ('   - ' + $x) $WHT }
                $ok = Ask 'use these? [Y/n]  (n = retype; tip: put a comma after the LAST name)'
                if ($ok -eq '' -or $ok -match '^[Yy]') { return $v }
            }
        }
        'list' {
            while ($true) {
                $v = Ask $label
                if ($v -ne '') { return $v }
                if ($opt) { return '' }
                Line 'type at least one' $GOLD
            }
        }
        default {
            $v = Ask $label
            return $v
        }
    }
}

function Verdict([int]$rc, [int]$secs) {
    Write-Host ''
    Rule $DIM
    switch ($rc) {
        0 { Write-Host '  OK  COMPLETE' -ForegroundColor $GREEN -NoNewline
            Write-Host ("   every matching record pulled with its documents   ({0}s)" -f $secs) -ForegroundColor $GREY }
        2 { Write-Host '  !!  SIGN-IN REFUSED / BOT WALL' -ForegroundColor $GOLD
            Line 'The county site is rate-limiting this PC right now. Nothing is wrong with your login.' $WHT
            Line 'Wait 20-30 minutes, then pick [R] RESUME. Or turn on "show browser" and click Log in yourself.' $GREY }
        3 { Write-Host '  !!  NO SEARCH PAGE' -ForegroundColor $GOLD
            Line 'The results page did not come back cleanly. This is NOT "no results".' $WHT
            Line 'Pick [R] RESUME in a few minutes.' $GREY }
        4 { Write-Host '  !!  PARTIAL' -ForegroundColor $GOLD
            Line 'What was saved is good. Pick [R] RESUME to finish - nothing is downloaded twice.' $WHT }
        5 { Write-Host '  !!  GEO-BLOCKED' -ForegroundColor $GOLD
            Line 'The site refuses non-US connections. Put a US proxy in READYLAND\config.json ("proxy").' $WHT }
        8 { Write-Host '  !!  INPUT PROBLEM' -ForegroundColor $GOLD
            Line 'Nothing was searched. The reason is shown above - go back and fix the input.' $WHT }
        6 { Write-Host '  !!  LOGIN FILE MISSING' -ForegroundColor $GOLD
            Line 'Open [S] SETUP to see which login file to fill in (READYLAND\creds\).' $WHT }
        default { Write-Host '  XX  DID NOT COMPLETE' -ForegroundColor $RED -NoNewline
                  Write-Host ("   (code {0})" -f $rc) -ForegroundColor $GREY
                  Line 'Read the messages above, or open [L] LOGS.' $WHT }
    }
    $last = Join-Path $Runs '_last_result.json'
    if (Test-Path $last) {
        try {
            $l = Get-Content $last -Raw | ConvertFrom-Json
            $pdfs = 0; $leads = 0
            if (Test-Path -LiteralPath $l.lead_base) {
                $pdfs = @(Get-ChildItem -LiteralPath $l.lead_base -Recurse -File -Include *.pdf,*.tif,*.tiff,*.jpg,*.png -ErrorAction SilentlyContinue).Count
                $leads = @(Get-ChildItem -LiteralPath $l.lead_base -Directory -ErrorAction SilentlyContinue).Count
            }
            Write-Host ''
            BoxTop $DIM
            BoxRow 'LEAD FOLDERS' ("{0}" -f $leads) $(if ($leads) { $GREEN } else { $GREY })
            BoxRow 'DOCUMENTS'    ("{0} file(s)" -f $pdfs) $(if ($pdfs) { $GREEN } else { $GREY })
            BoxRow 'FOLDER'       $l.lead_base $CYAN
            BoxRow 'MASTER'       'READYLAND\LEADS\MASTER_LEADS.xlsx (updated)' $GREY
            BoxEnd $DIM
            if ($leads -gt 0) {
                $o = Ask 'open the leads folder now? [y/N]'
                if ($o -match '^[Yy]') { Start-Process explorer.exe $l.lead_base }
            }
        } catch {}
    }
}

function Run-Engine($eng, $mode, $inputs, [int]$limit, [bool]$show) {
    $tmp = Join-Path $env:TEMP ('readyland_inputs_{0}.json' -f (Get-Random))
    ($inputs | ConvertTo-Json -Depth 6) | Out-File -FilePath $tmp -Encoding utf8
    $a = @('-m', 'core.launch', 'run', '--engine', $eng.id, '--mode', $mode.id, '--inputs', $tmp)
    if ($limit -gt 0) { $a += @('--limit', "$limit") }
    if ($show) { $a += '--show' }
    Write-Host ''
    Line 'working - live progress below. Leave this window open (Ctrl+C stops; Resume continues).' $GREY
    Rule $DIM
    $t0 = Get-Date
    $LASTEXITCODE = $null
    Push-Location $Root
    try { & python @a } finally { Pop-Location }
    $rc = $LASTEXITCODE; if ($null -eq $rc) { $rc = 1 }
    Remove-Item $tmp -ErrorAction SilentlyContinue
    Verdict $rc ([int]((Get-Date) - $t0).TotalSeconds)
    Pause-Menu
}

function Module-Menu($mod, $engines) {
    $list = Select-Group $engines $mod
    Header $mod.label
    if ($list.Count -eq 0) {
        Write-Host ''
        Line ('No engine installed yet for ' + $mod.label + '.') $GOLD
        Line 'Engines appear here automatically when their folder lands in READYLAND\engines\.' $GREY
        Pause-Menu; return
    }
    Write-Host ''
    Line 'PICK A COUNTY / PORTAL' $CYAN
    for ($i = 0; $i -lt $list.Count; $i++) {
        $e = $list[$i]
        $cs = switch ($e.creds_status) { 'ok' { 'login ok' } 'none' { 'no login needed' } 'missing' { 'LOGIN FILE MISSING' } default { 'login file incomplete' } }
        $col = if ($e.broken) { $RED } elseif ($e.creds_status -in @('ok', 'none')) { $WHT } else { $GOLD }
        Key ("{0}" -f ($i + 1)) ("{0} {1}" -f $e.county, $e.state) ("{0}  |  {1}" -f $e.name, $cs) $col
    }
    Key 'B' 'Back'
    $v = Ask 'choice'
    $n = 0
    if (-not [int]::TryParse($v, [ref]$n) -or $n -lt 1 -or $n -gt $list.Count) { return }
    $eng = $list[$n - 1]
    if ($eng.broken) { Line $eng.broken $RED; Pause-Menu; return }

    Header ("{0} {1}  -  {2}" -f $eng.county, $eng.state, $mod.label)
    Write-Host ''
    Line 'SEARCH MODE' $CYAN
    $modes = @($eng.modes)
    for ($i = 0; $i -lt $modes.Count; $i++) { Key ("{0}" -f ($i + 1)) $modes[$i].label }
    Key 'B' 'Back'
    $v = Ask 'choice'
    if (-not [int]::TryParse($v, [ref]$n) -or $n -lt 1 -or $n -gt $modes.Count) { return }
    $mode = $modes[$n - 1]

    Write-Host ''
    $inputs = [ordered]@{}
    foreach ($inp in @($mode.inputs)) { $inputs[$inp.key] = Ask-Input $inp; Write-Host '' }
    if ($inputs.Contains('date_from') -and $inputs.Contains('date_to') -and $inputs['date_from'] -and $inputs['date_to']) {
        if ([datetime]::ParseExact($inputs['date_from'], 'MM/dd/yyyy', $null) -gt [datetime]::ParseExact($inputs['date_to'], 'MM/dd/yyyy', $null)) {
            Line 'the FROM date is after the TO date - swapped them.' $GOLD
            $t = $inputs['date_from']; $inputs['date_from'] = $inputs['date_to']; $inputs['date_to'] = $t
        }
    }
    $lim = Ask 'max records this run  [ENTER = all; e.g. 3 for a quick test]'
    $limit = 0; [void][int]::TryParse($lim, [ref]$limit)
    if ($eng.show_browser_default) {
        Line 'A Chrome window will open on its own private profile (this portal blocks hidden browsers).' $GREY
        Line 'Leave it alone; if it ever sits on the Log in page, click Log in once and it carries on.' $GREY
        $show = $true
    } else {
        $sh = Ask 'show the browser window? [y/N]  (y lets you click Log in if the site balks)'
        $show = ($sh -match '^[Yy]')
    }

    Write-Host ''
    BoxTop $GOLD
    BoxRow 'PORTAL' ("{0} {1} - {2}" -f $eng.county, $eng.state, $eng.portal) $WHT
    BoxRow 'MODE' $mode.label $WHT
    foreach ($k in $inputs.Keys) {
        $val = $inputs[$k]; if ($val -is [array]) { $val = ($val -join ', ') }
        BoxRow $k.ToUpper() ([string]$val) $GREEN
    }
    BoxRow 'LIMIT' $(if ($limit) { "$limit record(s)" } else { 'all' }) $WHT
    BoxRow 'DOCUMENTS' 'every document saved per lead (PDF)' $WHT
    BoxRow 'OUTPUT' ('LEADS\{0}\{1}\<run>\<NAME>__<case#>\' -f $eng.county.ToUpper(), $eng.source) $CYAN
    BoxEnd $GOLD
    $go = Ask 'START? [Y/n]'
    if ($go -ne '' -and $go -notmatch '^[Yy]') { return }
    Run-Engine $eng $mode $inputs $limit $show
}

function Recent-Menu {
    Header 'RECENT SEARCHES'
    $raw = Py -m core.launch recent
    $rec = @()
    try { $rec = @(($raw -join "`n") | ConvertFrom-Json) } catch {}
    if ($rec.Count -eq 0) { Line 'no searches yet' $GREY; Pause-Menu; return }
    Write-Host ''
    for ($i = 0; $i -lt [Math]::Min($rec.Count, 15); $i++) {
        $r = $rec[$i]
        Key ("{0}" -f ($i + 1)) ("{0} {1}" -f $r.engine, $r.mode) ("{0}   {1}" -f $r.label, $r.when)
    }
    Write-Host ''
    Line 'pick a number, then R = resume that run (skip what is done) or N = run it again fresh' $GREY
    $v = Ask 'choice'; $n = 0
    if (-not [int]::TryParse($v, [ref]$n) -or $n -lt 1 -or $n -gt $rec.Count) { return }
    $r = $rec[$n - 1]
    $how = Ask 'R = resume / N = new run  [R]'
    $t0 = Get-Date
    Rule $DIM
    $LASTEXITCODE = $null
    if ($how -match '^[Nn]') {
        $tmp = Join-Path $env:TEMP ('readyland_inputs_{0}.json' -f (Get-Random))
        ($r.inputs | ConvertTo-Json -Depth 6) | Out-File -FilePath $tmp -Encoding utf8
        Py -m core.launch run --engine $r.engine --mode $r.mode --inputs $tmp
    } else {
        Py -m core.launch resume $r.run_dir
    }
    $rc = $LASTEXITCODE; if ($null -eq $rc) { $rc = 1 }
    Verdict $rc ([int]((Get-Date) - $t0).TotalSeconds)
    Pause-Menu
}

function Logs-Menu {
    Header 'LOGS'
    $logs = @(Get-ChildItem -Path $Runs -Recurse -Filter run.log -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 12)
    if ($logs.Count -eq 0) { Line 'no runs yet' $GREY; Pause-Menu; return }
    Write-Host ''
    for ($i = 0; $i -lt $logs.Count; $i++) {
        $d = $logs[$i].Directory
        Key ("{0}" -f ($i + 1)) ("{0} / {1}" -f $d.Parent.Name, $d.Name) $logs[$i].LastWriteTime.ToString('MMM d HH:mm')
    }
    $v = Ask 'pick a log  (add o to open in Notepad, e.g. 1o)'
    if ($v -match '^(\d+)(o?)$') {
        $n = [int]$Matches[1]
        if ($n -ge 1 -and $n -le $logs.Count) {
            if ($Matches[2]) { Start-Process notepad.exe $logs[$n - 1].FullName }
            else {
                Rule $DIM
                Get-Content $logs[$n - 1].FullName -Tail 60 | ForEach-Object {
                    $c = if ($_ -match 'refus|blocked|FAILED|error|denied') { $RED } elseif ($_ -match '->|complete|pulled') { $GREEN } else { $GREY }
                    Write-Host ('  ' + $_) -ForegroundColor $c }
            }
        }
    }
    Pause-Menu
}

function Setup-Menu($engines) {
    Header 'SETUP / CHECK'
    Write-Host ''
    Line 'PORTAL LOGINS ON FILE  (yes / no only - values are never shown)' $CYAN
    $cs = Py -m core.launch creds-status
    foreach ($l in $cs) { $c = if ($l -match '\syes\s') { $GREEN } else { $GOLD }; Line ('   ' + $l) $c }
    Write-Host ''
    Line 'ENGINES' $CYAN
    foreach ($e in $engines) {
        if (-not $e.creds) { continue }
        $ok = ($e.creds_status -eq 'ok')
        Write-Host ('   {0,-24} login: ' -f $e.id) -ForegroundColor $WHT -NoNewline
        Write-Host $(if ($ok) { 'yes' } else { 'no  (READYLAND\creds\' + $e.creds + '.json)' }) -ForegroundColor $(if ($ok) { $GREEN } else { $GOLD })
    }
    Write-Host ''
    Line 'PYTHON PACKAGES' $CYAN
    $mods = @('zendriver', 'pdfplumber', 'openpyxl', 'pyfiglet', 'rapidocr_onnxruntime', 'curl_cffi', 'scrapling', 'camoufox')
    foreach ($m in $mods) {
        & python -c "import $m" 2>$null
        $ok = ($LASTEXITCODE -eq 0)
        Write-Host ('   {0,-22}' -f $m) -ForegroundColor $WHT -NoNewline
        Write-Host $(if ($ok) { 'ok' } else { 'missing  ->  python -m pip install ' + ($m -replace '_onnxruntime', '-onnxruntime') }) -ForegroundColor $(if ($ok) { $GREEN } else { $GOLD })
    }
    Write-Host ''
    Line ('CONFIG  ' + (Join-Path $Root 'config.json') + '   (proxy, OCR, leads folder)') $GREY
    Write-Host ''
    Key 'I' 'Index old LEE PROBATE leads' 'adds Desktop\LEE PROBATE\leads to the master (no download)'
    Key 'C' 'Open config.json' 'proxy, leads folder'
    Key 'B' 'Back'
    $o = (Ask 'choice').ToUpper()
    if ($o -eq 'C') { Start-Process notepad.exe (Join-Path $Root 'config.json') }
    if ($o -eq 'I') { Write-Host ''; Py -m core.launch backfill-lee --no-ocr }
}

function NewSince-Menu($engines) {
    $list = @($engines | Where-Object { -not $_.broken -and (@($_.modes) | Where-Object { $_.id -eq 'range' }) })
    Header 'NEW SINCE LAST RUN'
    if ($list.Count -eq 0) { Line 'no engine with a date-range search yet' $GOLD; Pause-Menu; return }
    Write-Host ''
    for ($i = 0; $i -lt $list.Count; $i++) { Key ("{0}" -f ($i + 1)) ("{0} {1}" -f $list[$i].county, $list[$i].state) $list[$i].name }
    Key 'A' 'ALL of them, one after another'
    Key 'B' 'Back'
    $v = (Ask 'choice').ToUpper(); $n = 0
    $pick = @()
    if ($v -eq 'A') { $pick = $list } elseif ([int]::TryParse($v, [ref]$n) -and $n -ge 1 -and $n -le $list.Count) { $pick = @($list[$n - 1]) } else { return }
    foreach ($e in $pick) {
        Rule $DIM
        Line ("{0} {1} - {2}" -f $e.county, $e.state, $e.name) $CYAN
        $t0 = Get-Date; $LASTEXITCODE = $null
        Py -m core.launch newsince --engine $e.id
        $rc = $LASTEXITCODE; if ($null -eq $rc) { $rc = 1 }
        Verdict $rc ([int]((Get-Date) - $t0).TotalSeconds)
    }
    Pause-Menu
}

function LandMatcher {
    $dir = Join-Path $Root 'tools\land_matcher'
    $bat = @(Get-ChildItem -Path $dir -Filter *.bat -ErrorAction SilentlyContinue | Select-Object -First 1)
    $py  = Join-Path $dir 'main.py'
    if ($bat.Count) { & cmd /c ('"' + $bat[0].FullName + '"') }
    elseif (Test-Path $py) { Push-Location $dir; try { & python $py } finally { Pop-Location } }
    else { Header 'LAND MATCHER'; Line 'The Land Matcher tool is not installed yet (READYLAND\tools\land_matcher\).' $GOLD }
    Pause-Menu
}

# --- main loop -----------------------------------------------------------------
while ($true) {
  try {
    $engines = Load-Engines
    Header ''
    Show-Status $engines
    Write-Host ''
    Line 'PULL LEADS' $CYAN
    foreach ($k in $Modules.Keys) {
        $m = $Modules[$k]
        $cnt = @(Select-Group $engines $m).Count
        $note = if ($cnt) { "{0} county engine(s)  -  {1}" -f $cnt, $m.note }
                elseif ($m.id -eq 'other') { 'none right now  -  every engine is filed under a group above' }
                else { 'coming  -  ' + $m.note }
        Key $k $m.label $note $(if ($cnt) { $WHT } else { $GREY })
    }
    Write-Host ''
    Key 'N' 'NEW SINCE LAST RUN' 'one key: last good pull date -> today'
    Key 'R' 'RESUME LAST RUN' 'finish a stopped or partial pull'
    Key 'H' 'RECENT SEARCHES' 'run one again, or resume it'
    Key 'M' 'OPEN MASTER SHEET' 'LEADS\MASTER_LEADS.xlsx'
    Key 'F' 'OPEN LEADS FOLDER' 'LEADS\<COUNTY>\<SOURCE>\...'
    Key 'T' 'LAND MATCHER' $(if (Test-Path (Join-Path $Root 'tools\land_matcher')) { 'separate tool' } else { 'coming (separate tool)' })
    Key 'L' 'LOGS' 'last 12 runs'
    Key 'S' 'SETUP' 'logins, packages, index old LEE PROBATE leads'
    Key 'Q' 'QUIT'
    Write-Host ''
    $c = (Ask 'choice').ToUpper()
    if ($Modules.Contains($c)) { Module-Menu $Modules[$c] $engines; continue }
    switch ($c) {
        'R' { Header 'RESUME'; $t0 = Get-Date; $LASTEXITCODE = $null; Py -m core.launch resume
              $rc = $LASTEXITCODE; if ($null -eq $rc) { $rc = 1 }; Verdict $rc ([int]((Get-Date) - $t0).TotalSeconds); Pause-Menu }
        'H' { Recent-Menu }
        'N' { NewSince-Menu $engines }
        'T' { LandMatcher }
        'M' { $p = Join-Path $Root 'LEADS\MASTER_LEADS.xlsx'
              if (Test-Path $p) { Invoke-Item $p } else { Line 'no master sheet yet - run a pull first' $GOLD; Pause-Menu } }
        'F' { $p = Join-Path $Root 'LEADS'; New-Item -ItemType Directory -Force $p | Out-Null; Start-Process explorer.exe $p }
        'L' { Logs-Menu }
        'S' { Setup-Menu $engines; Pause-Menu }
        'Q' { exit 0 }
        default { }
    }
  } catch {
    Write-Host ''
    Line ('Something went wrong in the menu: ' + $_.Exception.Message) $RED
    Line 'Nothing was lost. You are back at the menu; if it repeats, open [L] LOGS.' $GREY
    Pause-Menu
  }
}
