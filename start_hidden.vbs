' Starts the job portal with no console window. Extra arguments (for example --no-browser) are passed on.
' Used by start.bat and by the Startup shortcut. Looks in its own folder, so it works from anywhere.
Option Explicit
Dim fso, shell, root, py, args, i, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = root

args = ""
For i = 0 To WScript.Arguments.Count - 1
    args = args & " " & WScript.Arguments(i)
Next

py = root & "\.venv\Scripts\pythonw.exe"
If fso.FileExists(py) Then
    cmd = """" & py & """ -m jobportal" & args
Else
    ' No virtual environment yet: let uv find it (it must already be synced; install.bat does that).
    cmd = "uv run --no-sync pythonw -m jobportal" & args
End If
' 0 = hidden window, False = do not wait
shell.Run cmd, 0, False
