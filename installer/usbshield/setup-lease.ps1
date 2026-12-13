#Requires -RunAsAdministrator
param([ValidateSet('Create','Remove')][string]$Action)

function New-LeaseSecurity {
    $acl = [Security.AccessControl.RegistrySecurity]::new()
    # Protected DACL. Interactive has KEY_QUERY_VALUE | KEY_SET_VALUE only.
    $acl.SetSecurityDescriptorSddlForm('O:BAD:P(A;;KA;;;SY)(A;;KA;;;BA)(A;;0x3;;;IU)')
    return $acl
}

function Open-LeaseBase {
    [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', 'Registry64')
}

function Set-LeaseKey($Operation) {
    $ErrorActionPreference = 'Stop'
    $path = 'SOFTWARE\SentinelGuard\UsbShieldLease'
    $base = Open-LeaseBase
    $key = $null
    try {
        $base.DeleteSubKeyTree($path, $false)
        if ($Operation -eq 'Remove') {
            # Keep ownership evidence on any error or remaining policy.
            $policy = $base.OpenSubKey('SOFTWARE\Policies\Microsoft\Windows\DeviceInstall\Restrictions', $false)
            try {
                if (!$policy -or $policy.GetValueNames() -notcontains 'DenyUnspecified') {
                    $base.DeleteSubKeyTree('SOFTWARE\SentinelGuard\UsbShield', $false)
                }
            } finally { if ($policy) { $policy.Dispose() } }
            return
        }
        $acl = New-LeaseSecurity
        $key = $base.CreateSubKey($path, 'ReadWriteSubTree', $acl)
        $sections = [Security.AccessControl.AccessControlSections]'Owner, Access'
        $actual = $key.GetAccessControl($sections)
        if ($actual.GetSecurityDescriptorSddlForm($sections) -cne $acl.GetSecurityDescriptorSddlForm($sections)) {
            throw 'Unexpected USB Shield lease owner or DACL.'
        }
    } finally {
        if ($key) { $key.Dispose() }
        $base.Dispose()
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    if (!$Action) { throw 'Specify -Action Create or Remove.' }
    Set-LeaseKey $Action
}
