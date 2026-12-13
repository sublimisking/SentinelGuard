#Requires -RunAsAdministrator
param([ValidateSet('Create','Remove')][string]$Action)

function Initialize-LeaseParent($Base) {
    $path = 'SOFTWARE\SentinelGuard'
    $sections = [Security.AccessControl.AccessControlSections]'Owner, Access'
    $acl = [Security.AccessControl.RegistrySecurity]::new()
    $acl.SetSecurityDescriptorSddlForm('O:BAD:P(A;CI;KA;;;SY)(A;CI;KA;;;BA)(A;CI;KR;;;BU)(A;CI;KR;;;IU)', $sections)
    # CreateSubKey ignores the descriptor on existing keys. Reopen with ACL rights.
    $Base.CreateSubKey($path, 'ReadWriteSubTree', $acl).Dispose()
    $parent = $Base.OpenSubKey($path, 'ReadWriteSubTree', [Security.AccessControl.RegistryRights]'ReadPermissions, ChangePermissions, TakeOwnership')
    try {
        $parent.SetAccessControl($acl)
        $actual = $parent.GetAccessControl($sections)
        if ($actual.GetSecurityDescriptorSddlForm($sections) -cne $acl.GetSecurityDescriptorSddlForm($sections)) {
            throw 'Unexpected SentinelGuard parent owner or DACL.'
        }
    } finally { if ($parent) { $parent.Dispose() } }
}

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
        if ($Operation -eq 'Create') { Initialize-LeaseParent $base }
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
