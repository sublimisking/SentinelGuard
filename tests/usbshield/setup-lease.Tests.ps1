Describe 'Lease setup' {
    BeforeAll {
        $src = "$PSScriptRoot\..\..\installer\usbshield\setup-lease.ps1"
        $copy = Join-Path $TestDrive 'lease.ps1'
        (Get-Content $src) -notmatch '^#Requires' | Set-Content $copy
        . $copy
    }
    BeforeEach {
        $script:fake = [pscustomobject]@{Security=$null; Wrong=$false}
        $script:fake | Add-Member NoteProperty Deleted ([Collections.Generic.List[string]]::new())
        $script:fake | Add-Member ScriptMethod DeleteSubKeyTree { param($path,$missing) $this.Deleted.Add($path) }
        $script:fake | Add-Member ScriptMethod CreateSubKey { param($path,$mode,$acl) $this.Security=$acl; return $this }
        $script:fake | Add-Member ScriptMethod GetAccessControl {
            if ($this.Wrong) { return [Security.AccessControl.RegistrySecurity]::new() }
            return $this.Security
        }
        $script:fake | Add-Member ScriptMethod Dispose {}
        Mock Open-LeaseBase { $script:fake }
    }
    It 'Remove clears lease and ownership when policy is absent' {
        $script:fake | Add-Member ScriptMethod OpenSubKey { return $null }
        Set-LeaseKey Remove
        $script:fake.Deleted | Should -Be @('SOFTWARE\SentinelGuard\UsbShieldLease','SOFTWARE\SentinelGuard\UsbShield')
    }
    It 'Remove retains ownership when deny remains' {
        $script:fake | Add-Member ScriptMethod OpenSubKey { return $this }
        $script:fake | Add-Member ScriptMethod GetValueNames { 'DenyUnspecified' }
        Set-LeaseKey Remove
        $script:fake.Deleted.Count | Should -Be 1
        $script:fake.Deleted[0] | Should -Be 'SOFTWARE\SentinelGuard\UsbShieldLease'
    }
    It 'Remove retains ownership on policy read failure' {
        $script:fake | Add-Member ScriptMethod OpenSubKey { throw 'access denied' }
        { Set-LeaseKey Remove } | Should -Throw
        $script:fake.Deleted.Count | Should -Be 1
        $script:fake.Deleted[0] | Should -Be 'SOFTWARE\SentinelGuard\UsbShieldLease'
    }
    Context 'Create' {
        BeforeEach {
            $script:fake | Add-Member NoteProperty ParentAcl $null
            $script:fake | Add-Member ScriptMethod OpenSubKey { return $this }
            $script:fake | Add-Member ScriptMethod SetAccessControl { param($acl) $this.ParentAcl=$acl; $this.Security=$acl }
        }
        It 'protects the parent and inherits only read rights for Users and Interactive' {
            Set-LeaseKey Create
            $sections = [Security.AccessControl.AccessControlSections]'Owner, Access'
            $parent = $script:fake.ParentAcl.GetSecurityDescriptorSddlForm($sections)
            ($parent -split '\(' | Sort-Object) | Should -Be @(
                'A;CI;KA;;;BA)', 'A;CI;KA;;;SY)', 'A;CI;KR;;;BU)', 'A;CI;KR;;;IU)', 'O:BAD:P'
            )
            $script:fake.Security.GetSecurityDescriptorSddlForm($sections) | Should -Not -Match ';CI;'
        }
        It 'creates a protected administrators-owned key with exactly three grants' {
            Set-LeaseKey Create
            $acl = $script:fake.Security
            $sid = [Security.Principal.SecurityIdentifier]
            $acl.GetOwner($sid).Value | Should -Be 'S-1-5-32-544'
            $acl.AreAccessRulesProtected | Should -BeTrue
            $rules = $acl.GetAccessRules($true,$true,$sid)
            $rules.Count | Should -Be 3
            $expected = @{'S-1-5-18'=983103; 'S-1-5-32-544'=983103; 'S-1-5-4'=3}
            foreach ($rule in $rules) {
                $rule.AccessControlType.ToString() | Should -Be Allow
                [int]$rule.RegistryRights | Should -Be $expected[$rule.IdentityReference.Value]
                $expected.Remove($rule.IdentityReference.Value)
            }
            $expected.Count | Should -Be 0
        }
        It 'rejects a different descriptor on readback' {
            $script:fake.Wrong = $true
            { Set-LeaseKey Create } | Should -Throw '*parent*'
        }
        It 'rejects a different lease descriptor' {
            $script:fake | Add-Member -Force ScriptMethod GetAccessControl {
                if ($this.Deleted.Count) { return [Security.AccessControl.RegistrySecurity]::new() }
                return $this.Security
            }
            { Set-LeaseKey Create } | Should -Throw '*lease owner*'
        }
    }
}
