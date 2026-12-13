Describe 'USB Shield emergency helper' {
    BeforeAll {
        # #Requires -RunAsAdministrator would block a non-elevated test run.
        $src = (Resolve-Path "$PSScriptRoot\..\..\installer\usbshield\emergency.ps1").Path
        $script:copy = Join-Path $TestDrive 'emergency.ps1'
        (Get-Content -LiteralPath $src) -notmatch '^#Requires' | Set-Content -LiteralPath $script:copy
        . $script:copy
    }
    BeforeEach {
        $script:calls = [Collections.Generic.List[string]]::new()
        Mock Invoke-Schtasks { $script:calls.Add("schtasks $args"); 0 }
        Mock Invoke-ShieldOff { $script:calls.Add('OFF'); 0 }
        Mock Get-ScheduledTask { [pscustomobject]@{ State = 'Ready' } }
        Mock Get-DenyState { 'Absent' }
        Mock Start-Sleep { }
    }

    Context 'Missing tasks' {
        BeforeEach {
            Mock Invoke-Schtasks { 1 }
            Mock Get-ScheduledTask {
                throw [Management.Automation.ErrorRecord]::new(
                    [Exception]::new('missing'), 'CmdletizationQuery_NotFound,Get-ScheduledTask',
                    [Management.Automation.ErrorCategory]::ObjectNotFound, $TaskName)
            }
        }
        It 'runs Off and succeeds when both tasks and deny are absent' {
            Invoke-Emergency Disable | Should -Be 0
            Should -Invoke Invoke-ShieldOff -Exactly -Times 1
        }
        It 'runs Off with Loop absent and Once ready' {
            Mock Invoke-Schtasks { 0 } -ParameterFilter { $args[2] -like '*Once' }
            Mock Get-ScheduledTask { [pscustomobject]@{ State = 'Ready' } } -ParameterFilter { $TaskName -like '*Once' }
            Invoke-Emergency Disable | Should -Be 0
            Should -Invoke Invoke-ShieldOff -Exactly -Times 1
        }
        It 'fails if our deny remains after Off' {
            Mock Get-DenyState { 'Ours' }
            Invoke-Emergency Disable | Should -Be 1
            Should -Invoke Invoke-ShieldOff -Exactly -Times 1
        }
    }

    It 'Disable disables and ends both tasks before Off' {
        Invoke-Emergency Disable | Should -Be 0
        $script:calls | Should -Be @(
            'schtasks /Change /TN SentinelGuard\UsbShield Loop /DISABLE'
            'schtasks /Change /TN SentinelGuard\UsbShield Once /DISABLE'
            'schtasks /End /TN SentinelGuard\UsbShield Loop'
            'schtasks /End /TN SentinelGuard\UsbShield Once'
            'OFF')
    }

    It 'Disable waits for a running task to stop' {
        $script:polls = 0
        Mock Get-TaskState { if ($Name -like '*Loop' -and $script:polls++ -lt 3) { 'Running' } else { 'Ready' } }
        Invoke-Emergency Disable | Should -Be 0
        Should -Invoke Start-Sleep -Times 1
        $script:calls[-1] | Should -Be 'OFF'
    }

    It 'Disable fails without calling Off when a task is still running' {
        Mock Get-TaskState { 'Running' }
        Invoke-Emergency Disable | Should -BeGreaterThan 0
        $script:calls | Should -Not -Contain 'OFF'
        Should -Invoke Start-Sleep -Times 30 -Exactly
    }

    It 'Disable fails when our deny is still present, tolerates a foreign one' {
        Mock Get-DenyState { 'Ours' }
        Invoke-Emergency Disable | Should -Be 1
        Mock Get-DenyState { 'Foreign' }
        Invoke-Emergency Disable | Should -Be 0
    }

    It 'fails on a task query error' {
        Mock Get-ScheduledTask { throw 'query failed' }
        Invoke-Emergency Disable | Should -Be 1
        Should -Invoke Invoke-ShieldOff -Times 0 -Exactly
    }

    It 'fails on schtasks failure' {
        Mock Invoke-Schtasks { 1 }
        Invoke-Emergency Disable | Should -Be 1
        Should -Invoke Invoke-ShieldOff -Times 0 -Exactly
    }

    It 'fails on Off failure' {
        Mock Invoke-ShieldOff { 1 }
        Invoke-Emergency Disable | Should -Be 1
    }

    It 'fails if ownership cannot be checked' {
        Mock Get-DenyState { throw 'access denied' }
        Invoke-Emergency Disable | Should -Be 1
    }

    It 'Enable enables both tasks and runs Loop' {
        Invoke-Emergency Enable | Should -Be 0
        $script:calls | Should -Be @(
            'schtasks /Change /TN SentinelGuard\UsbShield Loop /ENABLE'
            'schtasks /Change /TN SentinelGuard\UsbShield Once /ENABLE'
            'schtasks /Run /TN SentinelGuard\UsbShield Loop')
    }

    It 'rejects an unknown action' {
        { & $script:copy -Action Format } | Should -Throw
        $script:calls.Count | Should -Be 0
    }
}
