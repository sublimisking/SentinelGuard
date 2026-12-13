Describe 'USB Shield scheduled tasks' {
    It 'ships a ready-to-register <_> task' -ForEach @('Loop', 'Once') {
        $mode = $_
        $path = (Resolve-Path "$PSScriptRoot\..\..\installer\usbshield\UsbShield-$mode.xml").Path
        $bytes = [IO.File]::ReadAllBytes($path)
        $bytes[0] | Should -Be 0xFF
        $bytes[1] | Should -Be 0xFE
        $doc = [xml]::new()
        $doc.Load($path)
        $doc.FirstChild.Encoding | Should -BeExactly 'UTF-16'
        $doc.OuterXml | Should -Not -Match '@@'

        $task = $doc.Task
        $task.Actions.Exec.Command | Should -BeExactly '%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe'
        $task.Actions.Exec.Arguments | Should -BeExactly ('-NoProfile -ExecutionPolicy Bypass -File "%ProgramFiles%\SentinelGuard\UsbShield\usbshield.ps1" -Mode ' + $mode)
        $task.Principals.Principal.UserId | Should -Be 'S-1-5-18'
        $task.Principals.Principal.RunLevel | Should -Be 'HighestAvailable'
        $task.Triggers.BootTrigger.Enabled | Should -Be 'true'
        $task.Settings.Enabled | Should -Be 'true'
        $task.Settings.MultipleInstancesPolicy | Should -Be 'IgnoreNew'
        $task.Settings.DisallowStartIfOnBatteries | Should -Be 'false'
        $task.Settings.StopIfGoingOnBatteries | Should -Be 'false'
        $task.Settings.StartWhenAvailable | Should -Be 'true'
        if ($mode -eq 'Loop') {
            $task.Triggers.TimeTrigger | Should -BeNullOrEmpty
            $task.Settings.ExecutionTimeLimit | Should -Be 'PT0S'
            $task.Settings.RestartOnFailure.Interval | Should -Be 'PT1M'
            $task.Settings.RestartOnFailure.Count | Should -Be '255'
        } else {
            $task.Triggers.TimeTrigger.Enabled | Should -Be 'true'
            $task.Triggers.TimeTrigger.Repetition.Interval | Should -Be 'PT1M'
            $task.Settings.ExecutionTimeLimit | Should -Be 'PT5M'
        }
    }
}
