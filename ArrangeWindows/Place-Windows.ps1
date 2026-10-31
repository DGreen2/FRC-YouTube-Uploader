# Moves/resizes the uploader's windows to fixed positions (pixels). Started in the background by Start Uploader.bat.
# Each window is placed once, when it first appears, so you can still move it afterwards. Gives up after $TimeoutSec.
# Measure new positions with Get-WindowLayout.ps1 (laptop: 2560x1440 at 125% scale).
param([int]$TimeoutSec = 600)

# Title pattern (regex)                			X     		Y		Width	  Height
$layout = @(
    @{ Match = '^FRC YouTubeUploader backend'; X =    0; Y =   0;  W =  910; H =  870 },
    @{ Match = '^Thumbnail watcher';           X =    0; Y =  835; W =  910; H =  550 },
   #@{ Match = '^FRC YouTube Uploader - ';     X = 1950; Y =   50; W =  600; H =  600 },
	@{ Match = '^FRC YouTube Uploader - ';     X =  890; Y =  750; W =  600; H =  640 },
    @{ Match = 'Uploader Dashboard';           X =  820; Y =    0; W = 1750; H = 1388 },
	@{ Match = 'ffmpeg match clipper';         X = 1085; Y =    0; W = 1480; H =  770 },
	@{ Match = 'File Explo';	   	      	   X = 1475; Y =  583; W = 1090; H =  800 }

)

Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
public static class WinPlace {
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc p, IntPtr l);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern int GetWindowTextLength(IntPtr h);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern bool MoveWindow(IntPtr h, int x, int y, int w, int hgt, bool repaint);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    public static void Init() { SetProcessDPIAware(); }   // same real-pixel units that Get-WindowLayout.ps1 reports
    public static List<KeyValuePair<IntPtr, string>> Windows() {
        var list = new List<KeyValuePair<IntPtr, string>>();
        EnumWindows((h, l) => {
            if (!IsWindowVisible(h) || GetWindowTextLength(h) == 0) return true;
            var sb = new StringBuilder(256); GetWindowText(h, sb, 256);
            list.Add(new KeyValuePair<IntPtr, string>(h, sb.ToString()));
            return true;
        }, IntPtr.Zero);
        return list;
    }
    public static void Place(IntPtr h, int x, int y, int w, int hgt) {
        ShowWindow(h, 9);   // restore, in case it opened minimized or maximized
        MoveWindow(h, x, y, w, hgt, true);
    }
}
"@

[WinPlace]::Init()
$done = @{}
$deadline = (Get-Date).AddSeconds($TimeoutSec)
while ((Get-Date) -lt $deadline -and $done.Count -lt $layout.Count) {
    foreach ($win in [WinPlace]::Windows()) {
        for ($i = 0; $i -lt $layout.Count; $i++) {
            if ($done.ContainsKey($i) -or $win.Value -notmatch $layout[$i].Match) { continue }
            $p = $layout[$i]
            [WinPlace]::Place($win.Key, $p.X, $p.Y, $p.W, $p.H)
            $done[$i] = $true
        }
    }
    Start-Sleep -Milliseconds 700
}