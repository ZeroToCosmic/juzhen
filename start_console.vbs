Option Explicit

Dim shell, filesystem, projectRoot, runtimeRoot, pythonwPath, launcherPath, command
Set shell = CreateObject("WScript.Shell")
Set filesystem = CreateObject("Scripting.FileSystemObject")

projectRoot = filesystem.GetParentFolderName(WScript.ScriptFullName)
runtimeRoot = filesystem.BuildPath(projectRoot, "work\verify-first-upload-20260821")
pythonwPath = filesystem.BuildPath(projectRoot, ".venv\Scripts\pythonw.exe")
launcherPath = filesystem.BuildPath(runtimeRoot, "launcher.py")

If Not filesystem.FolderExists(runtimeRoot) Then
    MsgBox "Recovered runtime is missing. Restore the recovered workspace before starting.", 16, "Launcher startup failed"
    WScript.Quit 1
End If

If Not filesystem.FileExists(pythonwPath) Then
    MsgBox "Launcher environment is incomplete. Reinstall dependencies.", 16, "Launcher startup failed"
    WScript.Quit 1
End If

If Not filesystem.FileExists(launcherPath) Then
    MsgBox "Unable to find launcher.py. Reinstall the application.", 16, "Launcher startup failed"
    WScript.Quit 1
End If

shell.CurrentDirectory = runtimeRoot
command = """" & pythonwPath & """ """ & launcherPath & """"
On Error Resume Next
shell.Run command, 0, False
If Err.Number <> 0 Then
    Err.Clear
    On Error GoTo 0
    MsgBox "Unable to start launcher. Reinstall dependencies and try again.", 16, "Launcher startup failed"
    WScript.Quit 1
End If
On Error GoTo 0
