param(
    [Parameter(Mandatory = $true)][string]$MediaRoot,
    [ValidateSet("Verify", "Provision")][string]$Mode = "Verify",
    [switch]$RootOnly,
    [switch]$AllowInheritedRoot
)

$ErrorActionPreference = "Stop"
$service = [Security.Principal.WindowsIdentity]::GetCurrent().User
$trusted = @($service.Value, "S-1-5-18", "S-1-5-32-544")
$ownerRights = "S-1-3-4"
# Windows can assign ownership of volume roots and system ancestors to TrustedInstaller.
$trustedParents = $trusted + "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
$replaceRights = [Security.AccessControl.FileSystemRights]::Delete -bor
    [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor
    [Security.AccessControl.FileSystemRights]::ChangePermissions -bor
    [Security.AccessControl.FileSystemRights]::TakeOwnership -bor
    [Security.AccessControl.FileSystemRights]::WriteAttributes -bor
    [Security.AccessControl.FileSystemRights]::WriteExtendedAttributes
# Include generic write/all and MAXIMUM_ALLOWED in case they occur in an unusual ACE.
$replaceMask = [int64]$replaceRights -bor 0x52000000
$sidType = [Security.Principal.SecurityIdentifier]

function Check-NotReparse($Item) {
    if ($Item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw "Media storage cannot contain reparse points."
    }
}

function Get-AllowAces($Acl) {
    $descriptor = [Security.AccessControl.RawSecurityDescriptor]::new($Acl.GetSecurityDescriptorBinaryForm(), 0)
    if ($null -eq $descriptor.DiscretionaryAcl) { throw "Missing media DACL." }
    foreach ($ace in $descriptor.DiscretionaryAcl) {
        if ($ace -isnot [Security.AccessControl.CommonAce] -or $ace.IsCallback) {
            throw "Unsupported media ACL entry."
        }
        if ($ace.AceQualifier -eq [Security.AccessControl.AceQualifier]::AccessAllowed) {
            $ace
        }
    }
}

function Check-Parents($Parent) {
    while ($null -ne $Parent) {
        Check-NotReparse (Get-Item -LiteralPath $Parent.FullName -Force)
        $acl = Get-Acl -LiteralPath $Parent.FullName
        if ($acl.GetOwner($sidType).Value -notin $trustedParents) {
            throw "An untrusted account owns a media ancestor."
        }
        foreach ($ace in (Get-AllowAces $acl)) {
            if ($ace.SecurityIdentifier.Value -notin ($trustedParents + $ownerRights) -and
                -not ([int]$ace.AceFlags -band [int][Security.AccessControl.AceFlags]::InheritOnly) -and
                ([int64]$ace.AccessMask -band $replaceMask)) {
                throw "An untrusted account can replace or change a media ancestor."
            }
        }
        $Parent = $Parent.Parent
    }
}

function Get-MediaItems($Item) {
    Check-NotReparse $Item
    if (-not $Item.PSIsContainer -and $Item.LinkType -eq "HardLink") {
        throw "Media storage cannot contain hardlinks."
    }
    $Item
    if ($Item.PSIsContainer) {
        foreach ($child in (Get-ChildItem -LiteralPath $Item.FullName -Force)) {
            Get-MediaItems $child
        }
    }
}

function Protect-MediaItem($Item) {
    $existingAcl = Get-Acl -LiteralPath $Item.FullName
    if ($existingAcl.GetOwner($sidType).Value -ne $service.Value) {
        throw "Run media provisioning as the account that owns the media tree."
    }
    $acl = if ($Item.PSIsContainer) { [Security.AccessControl.DirectorySecurity]::new() }
           else { [Security.AccessControl.FileSecurity]::new() }
    $acl.SetAccessRuleProtection($true, $false)
    $inheritance = [Security.AccessControl.InheritanceFlags]::None
    if ($Item.PSIsContainer) {
        $inheritance = [Security.AccessControl.InheritanceFlags]::ContainerInherit -bor
            [Security.AccessControl.InheritanceFlags]::ObjectInherit
    }
    foreach ($sid in ($trusted | Select-Object -Unique)) {
        $rule = [Security.AccessControl.FileSystemAccessRule]::new(
            [Security.Principal.SecurityIdentifier]::new($sid),
            [Security.AccessControl.FileSystemRights]::FullControl, $inheritance,
            [Security.AccessControl.PropagationFlags]::None,
            [Security.AccessControl.AccessControlType]::Allow
        )
        $acl.AddAccessRule($rule)
    }
    if ($Item.PSIsContainer) {
        [IO.Directory]::SetAccessControl($Item.FullName, $acl)
    } else {
        [IO.File]::SetAccessControl($Item.FullName, $acl)
    }
}

$rootPath = [IO.Path]::GetFullPath($MediaRoot)
if ($rootPath.StartsWith("\\") -or
    [IO.DriveInfo]::new([IO.Path]::GetPathRoot($rootPath)).DriveType -ne [IO.DriveType]::Fixed) {
    throw "Media storage must be on a local fixed volume."
}
$root = Get-Item -LiteralPath $rootPath -Force
if (-not $root.PSIsContainer -or $null -eq $root.Parent) {
    throw "Media storage must be a directory below a volume root."
}
Check-Parents $root.Parent
Check-NotReparse $root
$items = if ($RootOnly) { @($root) } else { @(Get-MediaItems $root) }
if ($Mode -eq "Provision") {
    foreach ($item in $items) { Protect-MediaItem $item }
}
foreach ($item in $items) {
    $acl = Get-Acl -LiteralPath $item.FullName
    if ($acl.GetOwner($sidType).Value -ne $service.Value -or
        ($item.FullName -eq $root.FullName -and -not $AllowInheritedRoot -and -not $acl.AreAccessRulesProtected)) {
        throw "Media storage must be service-owned with a protected root ACL."
    }
    $serviceAllowed = $false
    $inheritsToChildren = $false
    foreach ($ace in (Get-AllowAces $acl)) {
        if ($ace.SecurityIdentifier.Value -notin ($trusted + $ownerRights)) {
            throw "Media storage grants permissions to an untrusted account."
        }
        if ($ace.SecurityIdentifier.Value -in @($service.Value, $ownerRights) -and
            ($ace.AccessMask -band [int][Security.AccessControl.FileSystemRights]::FullControl) -eq
                [int][Security.AccessControl.FileSystemRights]::FullControl) {
            $flags = [Security.AccessControl.AceFlags]
            if (-not ([int]$ace.AceFlags -band [int]$flags::InheritOnly)) {
                $serviceAllowed = $true
            }
            $inherit = [int]$flags::ContainerInherit -bor [int]$flags::ObjectInherit
            if (([int]$ace.AceFlags -band $inherit) -eq $inherit -and
                -not ([int]$ace.AceFlags -band [int]$flags::NoPropagateInherit)) {
                $inheritsToChildren = $true
            }
        }
    }
    if (-not $serviceAllowed -or ($item.PSIsContainer -and -not $inheritsToChildren)) {
        throw "The service account needs full access to media storage and its new children."
    }
}
