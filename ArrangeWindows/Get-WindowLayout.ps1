# Prints the position and size (in pixels) of the uploader's windows, so they can be placed there on startup.
# 1. Start "Start Uploader.bat" and drag the windows where you want them.
# 2. Run:  powershell -ExecutionPolicy Bypass -File ArrangeWindows\Get-WindowLayout.ps1
#    (add  -All  to list every open window if one of yours isn't shown)
param([switch]$All)

Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
public static class WinList {
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc p, IntPtr l);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern int GetWindowTextLength(IntPtr h);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [StructLayout(LayoutKind.Sequential)] struct RECT { public int L, T, R, B; }
    public static List<string[]> List() {
        SetProcessDPIAware();   // report real pixels, not scaled ones
        var rows = new List<string[]>();
        EnumWindows((h, l) => {
            if (!IsWindowVisible(h) || GetWindowTextLength(h) == 0) return true;
            var sb = new StringBuilder(256); GetWindowText(h, sb, 256);
            RECT r; GetWindowRect(h, out r);
            if (r.R - r.L < 50) return true;
            rows.Add(new[] { sb.ToString(), r.L.ToString(), r.T.ToString(), (r.R - r.L).ToString(), (r.B - r.T).ToString() });
            return true;
        }, IntPtr.Zero);
        return rows;
    }
}
"@

$pattern = 'backend|Thumbnail watcher|Dashboard|Uploader'
$rows = @()
foreach ($w in [WinList]::List()) { if ($All -or $w[0] -match $pattern) { $rows += ,$w } }   # ,$w keeps each row an array even when only one window matches
if (-not $rows) { Write-Host "No matching windows found. Start Start Uploader.bat first, or rerun with -All."; exit }

Write-Host ""
Write-Host ("{0,-45} {1,6} {2,6} {3,6} {4,6}" -f "Window title", "X", "Y", "Width", "Height")
foreach ($r in $rows) { Write-Host ("{0,-45} {1,6} {2,6} {3,6} {4,6}" -f $r[0].Substring(0, [Math]::Min(45, $r[0].Length)), $r[1], $r[2], $r[3], $r[4]) }
Write-Host ""
Write-Host "Send these numbers back (X = distance from the left edge of the screen, Y = from the top)."
Write-Host "Note: negative or very large X means the window is on another monitor."

Read-Host "Press Enter to exit"